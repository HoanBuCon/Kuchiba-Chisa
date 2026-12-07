"""Step catalog and OTel adapter contract for the extensible AI trace (ADR-0007)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.domain.interfaces.observability import (
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.observability.steps import (
    StepKind,
    register_agent_node,
    register_step,
    register_tool_names,
    registered_agent_nodes,
    registered_step_names,
    registered_tool_names,
)
from tests.support.otel_capture import OtelCapture

_PREPARE = register_step("contract_prepare", StepKind.PREPARE)
_VALID_TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
_ZERO_TRACEPARENT = "00-" + "0" * 32 + "-" + "0" * 16 + "-01"


class TestRegistries:
    def test_registration_is_idempotent_for_same_kind(self) -> None:
        assert register_step("contract_prepare", StepKind.PREPARE) == _PREPARE
        assert "contract_prepare" in registered_step_names()

    def test_conflicting_kind_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            register_step("contract_prepare", StepKind.PERSIST)

    @pytest.mark.parametrize("name", ["", "Bad", "1step", "has space", "a-b", "x" * 41])
    def test_invalid_names_are_rejected(self, name: str) -> None:
        with pytest.raises(ValueError):
            register_step(name, StepKind.PREPARE)
        with pytest.raises(ValueError):
            register_agent_node(name)
        with pytest.raises(ValueError):
            register_tool_names([name])

    def test_node_and_tool_registries(self) -> None:
        register_agent_node("contract_node")
        register_tool_names(["contract_tool", "contract_tool"])
        assert "contract_node" in registered_agent_nodes()
        assert "contract_tool" in registered_tool_names()

    def test_name_at_limit_is_accepted(self) -> None:
        assert register_step("a" * 40, StepKind.CHECK).name == "a" * 40


class TestAdapterSpans:
    def test_step_emits_ai_step_with_registered_labels(self) -> None:
        capture = OtelCapture()
        with capture.telemetry.step(_PREPARE):
            pass
        (span,) = capture.spans_named("ai.step")
        assert span.attributes["chisa.step"] == "contract_prepare"
        assert span.attributes["chisa.step_kind"] == "prepare"

    def test_unknown_step_becomes_other(self) -> None:
        capture = OtelCapture()
        with capture.telemetry.span(
            TraceOperation.AI_STEP, TelemetryDimensions(step="never_registered")
        ):
            pass
        (span,) = capture.spans_named("ai.step")
        assert span.attributes["chisa.step"] == "other"

    def test_llm_span_is_named_chat_with_genai_attributes(self) -> None:
        capture = OtelCapture()
        dimensions = TelemetryDimensions(provider="deepseek", model_profile="flash")
        with capture.telemetry.span(TraceOperation.LLM_PROVIDER, dimensions) as handle:
            handle.set_token_usage(12, 34)
        (span,) = capture.spans_named("chat")
        assert span.attributes["gen_ai.operation.name"] == "chat"
        assert span.attributes["gen_ai.system"] == "deepseek"
        assert span.attributes["gen_ai.request.model"] == "flash"
        assert span.attributes["gen_ai.usage.input_tokens"] == 12
        assert span.attributes["gen_ai.usage.output_tokens"] == 34

    def test_llm_span_with_unknown_provider_is_bounded(self) -> None:
        capture = OtelCapture()
        dimensions = TelemetryDimensions(provider="my secret provider", model_profile="gpt-x")
        with capture.telemetry.span(TraceOperation.LLM_PROVIDER, dimensions):
            pass
        (span,) = capture.spans_named("chat")
        assert span.attributes["gen_ai.system"] == "other"
        assert span.attributes["gen_ai.request.model"] == "other"

    def test_execute_tool_uses_registered_tool_name(self) -> None:
        register_tool_names(["contract_lookup"])
        capture = OtelCapture()
        for tool in ("contract_lookup", "unregistered_tool"):
            with capture.telemetry.span(
                TraceOperation.EXECUTE_TOOL, TelemetryDimensions(tool=tool)
            ):
                pass
        known, unknown = capture.spans_named("execute_tool")
        assert known.attributes["gen_ai.tool.name"] == "contract_lookup"
        assert unknown.attributes["gen_ai.tool.name"] == "other"

    def test_mode_lane_and_node_are_bounded(self) -> None:
        register_agent_node("contract_plan")
        capture = OtelCapture()
        dimensions = TelemetryDimensions(
            mode="agentic", lane="agentic", node="contract_plan", step_kind="plan"
        )
        with capture.telemetry.span(TraceOperation.AGENT_NODE, dimensions):
            pass
        with capture.telemetry.span(
            TraceOperation.AGENT_NODE, TelemetryDimensions(mode="x", lane="y", node="z")
        ):
            pass
        good, bad = capture.spans_named("agent.node")
        assert good.attributes["chisa.mode"] == "agentic"
        assert good.attributes["chisa.lane"] == "agentic"
        assert good.attributes["chisa.node"] == "contract_plan"
        assert {bad.attributes[f"chisa.{key}"] for key in ("mode", "lane", "node")} == {"other"}

    def test_set_turn_is_a_span_attribute_only(self) -> None:
        capture = OtelCapture()
        turn_id = uuid4()
        with capture.telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()) as handle:
            handle.set_turn(turn_id)
        (span,) = capture.spans_named("chat.turn")
        assert span.attributes["chisa.turn_id"] == str(turn_id)
        assert str(turn_id) not in repr(capture.metric_reader.get_metrics_data())

    def test_link_from_traceparent(self) -> None:
        capture = OtelCapture()
        with capture.telemetry.span(
            TraceOperation.WORKER_JOB, TelemetryDimensions(), link=_VALID_TRACEPARENT
        ):
            pass
        (span,) = capture.spans_named("worker.job")
        (link,) = span.links
        assert format(link.context.trace_id, "032x") == "0af7651916cd43dd8448eb211c80319c"
        assert format(link.context.span_id, "016x") == "b7ad6b7169203331"

    @pytest.mark.parametrize("link", ["garbage", "00-zz-zz-01", "", _ZERO_TRACEPARENT])
    def test_invalid_traceparent_is_ignored(self, link: str) -> None:
        capture = OtelCapture()
        with capture.telemetry.span(TraceOperation.WORKER_JOB, TelemetryDimensions(), link=link):
            pass
        (span,) = capture.spans_named("worker.job")
        assert span.links == ()

    def test_current_traceparent_matches_active_span(self) -> None:
        capture = OtelCapture()
        assert capture.telemetry.current_traceparent() is None
        with capture.telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()):
            traceparent = capture.telemetry.current_traceparent()
        (span,) = capture.spans_named("chat.turn")
        assert traceparent is not None
        assert traceparent.split("-")[1] == format(span.context.trace_id, "032x")
        assert traceparent.split("-")[2] == format(span.context.span_id, "016x")

    def test_content_canary_never_reaches_spans(self) -> None:
        canary = "CANARY-secret@example.com-prompt-text"
        capture = OtelCapture()
        everything = TelemetryDimensions(
            route=canary, method=canary, status_class=canary, stage=canary, provider=canary,
            model_profile=canary, purpose=canary, capability_profile=canary,
            cache_outcome=canary, fallback_reason=canary, failure_class=canary,
            job_type=canary, dependency=canary, status=canary, token_type=canary,
            outcome=canary, mode=canary, lane=canary, step=canary, step_kind=canary,
            tool=canary, node=canary,
        )
        for operation in TraceOperation:
            with capture.telemetry.span(operation, everything) as handle:
                handle.set_status(canary, canary)
        assert "CANARY" not in capture.attribute_text()


def test_noop_telemetry_supports_the_new_api() -> None:
    noop = NoopOperationalTelemetry()
    with noop.step(_PREPARE) as handle:
        handle.set_turn(uuid4())
        handle.set_token_usage(1, 2)
    with noop.span(TraceOperation.WORKER_JOB, TelemetryDimensions(), link="x"):
        pass
    assert noop.current_traceparent() is None
