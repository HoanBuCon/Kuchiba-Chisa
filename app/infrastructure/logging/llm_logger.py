import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any, List

from opentelemetry import trace

from app.config.settings import settings
from app.domain.context import (
    enable_clean_log,
    request_question_idx,
    request_turn_idx,
)
from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from app.infrastructure.logging.telemetry_redaction import redact_telemetry_payload

# ─── JSON Formatter ───────────────────────────────────────────────────────────

class LLMTelemetryFormatter(logging.Formatter):
    """Formats log records as JSON lines with an ISO8601 UTC timestamp."""
    def format(self, record: logging.LogRecord) -> str:
        if isinstance(record.msg, dict):
            data = redact_telemetry_payload(record.msg)
        else:
            data = {"event_type": "unstructured_telemetry"}
            
        # Ensure timestamp is ISO8601 UTC
        data["timestamp"] = datetime.now(timezone.utc).isoformat()
        return json.dumps(data, ensure_ascii=False)


# ─── Logger Initialization ────────────────────────────────────────────────────

llm_telemetry_logger = logging.getLogger("llm_telemetry")
llm_telemetry_logger.setLevel(logging.INFO)
llm_telemetry_logger.propagate = False  # Do not propagate to root logger

def _init_logger():
    if not llm_telemetry_logger.handlers:
        log_dir = os.path.dirname(settings.LLM_LOG_FILE)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            
        handler = RotatingFileHandler(
            settings.LLM_LOG_FILE,
            maxBytes=settings.LLM_LOG_MAX_BYTES,
            backupCount=settings.LLM_LOG_BACKUP_COUNT,
            encoding="utf-8"
        )
        handler.setFormatter(LLMTelemetryFormatter())
        llm_telemetry_logger.addHandler(handler)

# Initialize on module load
_init_logger()


# ─── Purpose Labels ───────────────────────────────────────────────────────────

LLM_PURPOSE_LABELS: dict[str, str] = {
    "chat_response": "Trả lời Chisa (call chính)",
    "micro_llm_query_rewrite": "Viết lại câu hỏi & Router RAG (Micro LLM)",
    "query_rewrite": "Viết lại câu hỏi (Query Rewrite)",
    "alignment_assessor": "Alignment Assessor",
    "web_search_query_extract": "Web Search · trích query",
    "summarize_conversation": "Tóm tắt hội thoại (Tool Summarize)",
    "unified_auto_summarize": "Tự động tóm tắt ngầm (Auto-Summarize)",
    "memory_extraction": "Trích xuất ký ức (Memory Extractor)",
    "memory_reconciliation": "Giải quyết mâu thuẫn ký ức (Memory Reconciliation)",
    "unknown": "LLM call (không gắn nhãn)",
}

def purpose_label(purpose: str) -> str:
    if purpose in LLM_PURPOSE_LABELS:
        return LLM_PURPOSE_LABELS[purpose]
    if purpose.startswith("thinking_loop_cycle_"):
        n = purpose.replace("thinking_loop_cycle_", "")
        return f"Loop Thinking · Cycle {n}"
    return purpose


def _current_request_id() -> str | None:
    """Correlate the clean log with the active OpenTelemetry trace (MON-013: ids only)."""
    context = trace.get_current_span().get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


# ─── Routing Logger ───────────────────────────────────────────────────────────

def _write_routing_log_sync(
    user_message: str,
    is_small_talk: bool,
    intents: List[str],
    tool_name: str,
    tool_score: float,
    tool_result: str,
    q_idx: int
) -> None:
    payload = {
        "event_type": "semantic_routing",
        "request_id": _current_request_id(),
        "question_idx": q_idx,
        "input_char_count": len(user_message),
        "is_small_talk": is_small_talk,
        "tool_score": tool_score,
        "has_tool_result": bool(tool_result),
        "tool_result_char_count": len(tool_result),
        "has_intents": bool(intents),
        "tool_name": tool_name,
    }
    llm_telemetry_logger.info(payload)

async def log_routing_transaction(
    user_message: str,
    is_small_talk: bool,
    intents: List[str],
    tool_name: str,
    tool_score: float,
    tool_result: str
) -> None:
    try:
        if not enable_clean_log.get():
            return
        q_idx = request_question_idx.get()
        await asyncio.to_thread(
            _write_routing_log_sync,
            user_message,
            is_small_talk,
            intents,
            tool_name,
            tool_score,
            tool_result,
            q_idx
        )
    except Exception as e:
        import logging as py_logging
        py_logging.getLogger(__name__).warning(f"Failed to write routing telemetry: {e}")


# ─── LLM Transaction Logger ───────────────────────────────────────────────────

def _write_log_sync(prompt: StructuredPrompt, response: LLMResponse, q_idx: int, t_idx: int) -> None:
    purpose = prompt.purpose.value
    
    # Extract retrieval metadata
    decisions = prompt.rag_decisions or {}
    retrieval_metadata = {
        "use_lore": decisions.get("use_lore", False),
        "use_memory": decisions.get("use_memory", False),
        "lore_count": len(prompt.retrieved_lore) if prompt.retrieved_lore else 0,
        "memory_count": len(prompt.retrieved_memories) if prompt.retrieved_memories else 0
    }
    
    payload = {
        "event_type": "llm_generation",
        "request_id": _current_request_id(),
        "provider": settings.LLM_PROVIDER,
        "model": response.model,
        "purpose": purpose,
        "purpose_label": purpose_label(purpose),
        "latency_ms": 0.0,  # Not tracked at this layer yet
        "prompt_tokens": response.input_tokens,
        "completion_tokens": response.output_tokens,
        "reasoning_tokens": getattr(response, "reasoning_tokens", 0),
        "total_tokens": response.input_tokens + response.output_tokens,
        "retrieval_metadata": retrieval_metadata,
        "status": "success",
        "question_idx": q_idx,
        "turn_idx": t_idx,
        "finish_reason": response.finish_reason,
        "has_structured_response": bool(response.parsed),
        "has_reasoning": bool(getattr(response, "reasoning_content", None)),
    }
    llm_telemetry_logger.info(payload)

async def log_llm_transaction(prompt: StructuredPrompt, response: LLMResponse) -> None:
    try:
        q_idx = request_question_idx.get()
        t_idx = request_turn_idx.get()
        request_turn_idx.set(t_idx + 1)

        if not enable_clean_log.get():
            return

        await asyncio.to_thread(_write_log_sync, prompt, response, q_idx, t_idx)
    except Exception as e:
        import logging as py_logging
        py_logging.getLogger(__name__).warning(f"Failed to write LLM telemetry: {e}")
