# Kế hoạch gỡ v1 (R6 — Dọn dẹp)

| | |
|---|---|
| Ngày | 07/12/2026 |
| Phạm vi | Kiểm kê và trình tự gỡ code, dữ liệu, cấu hình và tài liệu của hệ v1; diễn tập rollback |
| Trạng thái | Đề xuất, **chưa duyệt**. Không có dòng code nào bị sửa trong PR này |
| Cơ sở | SRS v2 mục 10 (R6), MON-060, ING-010, OPS-006, REL-006, OPS-005, STD-DATA-001, STD-OPS-002/003; [kiến trúc mục tiêu](target-architecture.md) mục 7; [bản đồ tri thức](../knowledge-map.md) |

Cổng thoát R6 theo SRS: **không còn import legacy; rollback đã diễn tập**. Tài liệu này chia việc thành các PR nhỏ, mỗi PR tự xanh và tự lùi được.

Phương pháp: dựng đồ thị import bằng AST trên `app/` (kể cả import trong hàm), lấy gốc "giữ" là mọi route không phải `chat`/`community`, `chat_turns`, `worker`, `main`, composition root (trừ hai property v1), CLI, ops; phần không tới được là ứng viên xoá. Sau đó grep tay từng nhóm để bắt phụ thuộc động, cấu hình, test, script, deploy. Số liệu là của nhánh `HBC` ngày 07/12/2026; chạy lại đồ thị trước mỗi PR.

## 1. Kết luận quan trọng

1. **Chưa gỡ được ngay.** v1 vẫn là đường duy nhất cho bốn việc mà v2 chưa làm (mục 2). Các việc này là điều kiện tiên quyết P1–P4, không thuộc "gỡ" nhưng chặn "gỡ".
2. **Celery chỉ còn là vỏ cấu hình**: `CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND` ở `settings.py`, `.env.example`, `docker-compose.test.yml`, `scripts/dev_stack.py`, `tests/conftest.py`. `celery`/`kombu`/`billiard` **không còn** trong `requirements*.txt`. Phần OPS-006 gần như xong, chỉ dọn cấu hình.
3. **Visualizer đã tắt ở route** (`main.py` không mount, Caddy chặn `/api/v1/visualizer*`). Còn lại: `pipeline_tracker.py` (492 dòng), khoá Redis `chisa:pipeline_history`/kênh `chisa:pipeline_events`, script và test. `pipeline_tracker` còn bị nối từ `main.py` (subscriber), `llm_logger.py` (dùng chung cho cả ba adapter LLM v2), `memory_extractor.py`, `topic_summarizer.py`: phải tách trước khi xoá.
4. **Worker v2 đang phụ thuộc v1**: `app/worker.py` gọi `container.chat_engine._unified_auto_summarize` (job `PRIVATE_SUMMARY`) và `container.community_state_store`. Xoá `ChatEngine` mà chưa gỡ hai chỗ này làm worker không khởi động.
5. **Test bảo mật trỏ vào stage v1**: `test_persona_contract`, `test_injection_guard`, `test_pii_consent_policy`, `test_grounding_citations`, `test_memory_default_on`, `test_safe01_adversarial_suite`, `test_chat_admission`, `test_sse_output_contract`, `test_principal_boundary_and_authorization` import `chat_pipeline`/`chat_engine`/`rag.pipeline`. Xoá code mà không chuyển test sang v2 sẽ làm mất kiểm thử hợp đồng persona (CON-001, STD-AI-003) và an ninh. **Chuyển test trước, xoá sau.**
6. **Gộp `thread_turns` vào `messages` là phần rủi ro dữ liệu duy nhất.** `messages` hiện gắn `conversations` và `users` (mô hình v1, FK `user_id`), `thread_turns` là bảng một-dòng-một-lượt. Cần ADR và chuỗi expand → migrate → contract (STD-DATA-001), làm **sau** khi v1 không còn ghi `messages`.

## 2. Điều kiện chặn: v1 còn làm mà v2 chưa làm

| # | Việc | Bằng chứng | Hướng đề xuất |
|---|---|---|---|
| P1 | Ảnh đính kèm và "ephemeral reference" trên Discord | `discord/src/services/coreRagClient.js` `usesChatV2()` trả `false` khi có ảnh hoặc tham chiếu; `chat_v2.py` không nhận `images` | Làm đường ảnh cho v2 (SRS có `images?` trong `POST /chat/turns`) **hoặc** chủ dự án duyệt bỏ tính năng. Cần quyết định |
| P2 | Kênh `community` của Discord | `askCommunity` gọi `/api/v1/community/chat`; trạng thái ở `RedisCommunityStateStore`, `ambient_manager`, `topic_summarizer`, job `COMMUNITY_*` | CONV-005 bắt buộc giữ tính năng cộng đồng. Cổng hoá thành nguồn ngữ cảnh cho v2 (kiến trúc mục tiêu mục 7) hoặc duyệt bỏ |
| P3 | Đồng ý trí nhớ của web | `memoryApi.js` gọi `GET/PUT /api/v1/chat/me/memory-consent`; `chat_v2.py` chưa có `/me/preferences` (SRS mục 8.1) | Thêm `GET/PUT /api/v2/me/preferences` rồi đổi client |
| P4 | Xoá lịch sử/bộ nhớ từ Discord và web | `CORE_RAG_CLEAR_PATH_TEMPLATE=/api/v1/chat/clear/{user_id}`; `App.jsx` gọi `/chat/clear` | Dùng `DELETE /api/v2/threads/{id}` và `/me/memory/*`; Discord cần ánh xạ lệnh `/clear` |
| P5 | Công cụ nội bộ còn dùng v1 | `evals/targets.py` (`/api/v1/chat`), `scripts/dev_stack.py` (smoke `/api/v1/chat`, `/chat/clear`) | Đổi sang `/api/v2/chat/turns`; chạy cùng PR gỡ cờ |

`/api/v1/auth/*` và `/api/v1/admin ingestion` (`sources`, `releases/*`) **không thuộc phạm vi gỡ**: v2 vẫn dùng (Google/Discord OAuth callback, anonymous-session, publish/rollback corpus). Chỉ nhóm `chat` và `community` dưới `/api/v1` bị gỡ. Đổi tiền tố `/api/v1` của auth/admin là việc riêng, cần oasdiff và không nằm trong R6.

## 3. Kiểm kê theo nhóm

Quy ước: **Gỡ** = xoá; **Chuyển/Giữ** = v2 còn dùng, phải di dời hoặc tách khỏi v1 trước. "Dòng" là số dòng hiện tại.

### G1. Pipeline 12 stage và đường chat `/api/v1`

| Mục | Đường dẫn | Dòng |
|---|---|---|
| Gỡ | `app/domain/services/chat_pipeline/` (13 stage + `context.py` + `stage.py`) | ~2.400 |
| Gỡ | `app/domain/services/chat_engine.py` (`ChatPipeline`, `ChatEngine`, `ChatEngineBusyError`) | 589 |
| Gỡ | `intent_classifier.py`, `tool_router.py`, `rag/query_rewriter.py`, `rag/entity_resolver.py`, `models/intent_result.py`, `entities/dictionary.py` | ~1.000 |
| Gỡ | `rag/pipeline.py`, `rag/thinking_loop.py`, `rag/assessor.py`, `rag/lore_fusion.py`, `rag/retriever_lore.py`, `rag/retriever_guild_memory.py`, `rag/retriever_image_memory.py`, `rag/deterministic_reranker_fallback.py` | ~2.400 |
| Gỡ | `domain/services/tools/` (tool v1: web_search, summarize, emotion_report), `lore_answer_cache.py`, `attachment_manifest.py` (cả hai chỉ còn stage v1 dùng) | ~1.000 |
| Gỡ | `interface/api/routes/chat.py` (626), `schemas/chat.py`, `schemas/attachments.py`; `application/security/input_limits.py` | ~800 |
| Gỡ | `AppContainer.chat_engine` (`dependencies.py` dòng 184–441), `get_chat_engine`, `get_entity_resolver`, import `ChatEngine` ở đầu file | ~280 |
| **Chuyển/Giữ** | `rag/base.py` (`Evidence`, `RAGContext`...: `domain/entities/community.py` dùng), `rag/retriever_memory.py` (`infrastructure/knowledge/personal_context.py` và `dependencies.py` dùng), `rag/reranker.py` (retriever_memory dùng) | ~700 |
| **Chuyển/Giữ** | `rag/__init__.py` đang re-export `RAGPipeline`, `ThinkingLoopAgent`...: mọi import `app.domain.services.rag.*` kéo cả pipeline vào. Thu gọn thành rỗng | 33 |
| **Chuyển/Giữ** | `context_builder.py`, `persona_loader.py` (nội dung bảo vệ, nguyên văn), `state_manager.py`, `emotion_engine.py`, `budget_mode.py`, `context_budget_manager.py`, `token_cost.py`, `guardrails/`, `chisa_voice.py`: v2 dùng trực tiếp | giữ |
| **Chuyển/Giữ** | `memory_extractor.py` (v2 dùng; có import `pipeline_tracker` cần bỏ, đang nằm trong `ignore_imports` của import-linter) | giữ |
| Tách | `app/main.py` dòng 116–124: warm-up `entity_sync` + `EntityResolver` chỉ phục vụ v1 (đọc `data/chunks/chunks.jsonl`, ghi `data/lore/entities.json`) | xoá khối |

- **v2 import lại gì từ v1** (đã grep): chỉ `rag.base`, `rag.retriever_memory`, `rag.reranker`, `context_builder`, `persona_loader`, `state_manager`, `emotion_engine`, `memory_extractor`. Không có import nào từ `chat_pipeline/`. Ngoại lệ là `worker.py` (đã nêu) và `lore_answer_cache.py` → `chat_pipeline.context` (cùng bị gỡ).
- **DB**: không bảng nào chỉ thuộc nhóm này. Bảng `conversations`/`messages` thuộc G10. Khoá Redis: `chisa:answer_cache:lore:*` (lore_answer_cache), `user_state_cache`, private summary cache: hết hạn theo TTL, cần xác nhận TTL trước khi coi là tự sạch.
- **Cấu hình chỉ v1 dùng**: `SSE_TIMEOUT`, `SSE_MAX_QUEUE_SIZE`, `CHAT_MAX_MESSAGE_CHARS`, `VISION_MAX_*`, `MAX_RESPONSE_TOKENS`, `INTENT_SEMANTIC_THRESHOLD`, `INTENT_ENABLE_L3_SEMANTIC`, `PROMPT_CHARS_PER_TOKEN`. Kiểm bằng grep: các biến này không còn tham chiếu nào ở code giữ. Cần soát lại chuỗi dùng động (`getattr`) trước khi xoá.
- **Rủi ro: cao.** Diện tích lớn nhất, và gỡ route làm client cũ lỗi 404. Giảm bằng cách gỡ cờ theo ba bước (mục 5, R6-05, R6-06).
- **Ràng buộc lớp**: các dòng `ignore_imports` trong `pyproject.toml` liên quan (`image_ingestion`, `retriever_image_memory`, `memory_extractor -> pipeline_tracker`, `clear_community_memory`) phải xoá cùng lúc, nếu không import-linter báo thừa (STD-ARC-001).

### G2. Cộng đồng v1 (phụ thuộc quyết định P2)

| Mục | Đường dẫn | Dòng |
|---|---|---|
| Gỡ (sau P2) | `routes/community.py`, `schemas/community.py`, `application/usecases/clear_community_memory.py` | ~400 |
| Gỡ (sau P2) | `infrastructure/cache/redis/community_state_store.py`, `domain/services/community/ambient_manager.py`, `domain/interfaces/community_state.py`, `domain/models/community_state.py` | ~350 |
| **Giữ có điều kiện** | `community/topic_summarizer.py`, `community/transcript_formatter.py`, `domain/entities/community.py`: nếu CONV-005 chọn "chuyển thành nguồn ngữ cảnh v2" thì giữ và nối vào `chat_turns` |  |

- **Worker**: `topic_summarizer` và `community_state_store` được `worker.py` dùng cho job `COMMUNITY_SUMMARY`, `COMMUNITY_STATE`.
- **DB**: không bảng Postgres riêng; trạng thái nằm Redis và Qdrant (`guild_memories`). `guild_memories` là kho dữ liệu người dùng: nếu bỏ tính năng phải xoá theo workflow erasure (SEC-DATA-002), không để mồ côi.
- **Cấu hình**: `COMMUNITY_MAX_*` (6 biến) chỉ route community dùng; scope JWT `community:write`, `community:clear:self`, `community:clear:any` ở `jwt_authenticator.py`.
- **Rủi ro: cao** vì là quyết định sản phẩm. Phương án rẻ nhất để R6 không chờ: **tách R6 thành R6a (không đụng community) và R6b (community)**, mục 5 làm theo hướng này.

### G3. Loại job nền v1

`BackgroundJobType`: `MEMORY_EXTRACTION`, `PRIVATE_SUMMARY`, `COMMUNITY_SUMMARY`, `USER_STATE_CACHE`, `PRIVATE_SUMMARY_CACHE`, `COMMUNITY_STATE` chỉ được sinh bởi `background_task_stage.py` và `chat_engine.py` (v1). `VISUAL_MEMORY` cũng do stage v1 sinh nhưng `visual_memory_ingestion` còn trong worker: cần xác nhận v2 có sinh không trước khi gỡ.

- **Giữ**: `THREAD_MEMORY_EXTRACTION`, `CORE_MEMORY_CONSOLIDATION`, `THREAD_SUMMARY`, `MEMORY_REFLECTION`.
- **Quy trình gỡ loại job** (an toàn cho hàng đợi bền, REL-004): (1) gỡ nơi sinh job, (2) chờ hết `pending`/`retry_scheduled` và dead-letter được xử lý, (3) mới xoá handler, enum, nhãn trong `otel.py`. Nếu xoá enum khi hàng còn job cũ, worker làm hỏng dòng job.
- **Chuyển**: `BackgroundTurnSourceReader` (`job_handlers.py`) đọc `Message`/`Conversation` của v1; v2 dùng `thread_turns` qua `thread_memory_handler`. Phần đọc `Message` chết cùng v1.
- **DB**: bảng `durable_background_jobs` giữ; dòng cũ loại bị gỡ phải được dọn bằng lệnh có audit, không `DROP`.
- **Rủi ro: trung bình.**

### G4. Visualizer và `pipeline_tracker` (MON-060)

| Mục | Đường dẫn |
|---|---|
| Gỡ | `app/infrastructure/logging/pipeline_tracker.py` (492), `app/domain/interfaces/tracker.py` |
| Gỡ | `scripts/visualize.py`, `scripts/generate_visualizer_traces.py` (536), `scripts/watch_emotions.py`, `scripts/watch_tokens.py`, `scripts/interactive_chat.py` (kiểm: có dùng tracker/v1 không) |
| Gỡ | test: `test_pipeline_tracker.py`, `test_visualizer_*` (3 tệp), `test_visualizer_public_exposure.py` (đổi thành test khẳng định route không tồn tại), `benchmark_50_visualizer_pipeline.py` |
| **Tách trước** | `llm_logger.py` import `current_trace_var` và `pipeline_tracker` (ba adapter v2 `deepseek`, `gemini`, `groq` gọi `log_llm_transaction`): bỏ phần trace, giữ log giao dịch LLM (COST-001) |
| **Tách trước** | `main.py` dòng 78: `asyncio.create_task(pipeline_tracker.start_redis_subscriber())`; `memory_extractor.py:737`; `topic_summarizer.py:405` |
| Giữ tạm | `deploy/caddy/Caddyfile` dòng chặn `/api/v1/visualizer*` và dòng kiểm trong `DEPLOYMENT_RUNBOOK.md`: giữ thêm một bản phát hành như phòng thủ chiều sâu, rồi gỡ ở R6-12 |

- **Redis**: khoá `chisa:pipeline_history` (list), kênh pub/sub `chisa:pipeline_events`. MON-060 yêu cầu "không còn route/khoá Redis tương ứng": cần một bước `DEL chisa:pipeline_history` có trong runbook, kèm test khẳng định không còn đoạn code ghi khoá này.
- **DB/cấu hình**: không có.
- **Rủi ro: thấp** nếu tách `llm_logger` đúng. Test hiện có (`test_telemetry_redaction`, `test_be02_llm_gateway`) dùng `pipeline_tracker`: sửa sang gateway/telemetry.

### G5. Ingestion legacy (ING-010)

| Mục | Đường dẫn | Dòng |
|---|---|---|
| Gỡ | `application/ingestion/orchestrator.py`, `errors.py`, `source_resolver.py`, `stages/` (10 stage), `sync_strategies/` | ~1.600 |
| Gỡ | `infrastructure/ingestion/application_factory.py`, `cli.py`, `mediawiki_source.py`, `raw_storage.py`; `application/services/entity_cache_manager.py`; `config/system_patterns.py`; `domain/interfaces/{pipeline,storage,wiki_source,wiki_sync}.py`; `domain/entities/{chunk_models,parser_models,wiki}.py` | ~900 |
| Gỡ | repository `postgres_pipeline_job.py`, `postgres_chunk_state.py`, `postgres_wiki_sync_state.py`, `postgres_entity.py` và model tương ứng trong `models/ingestion.py` | ~500 |
| **Giữ** | control plane và data plane v2: `corpus_release_lifecycle.py`, `source_governance.py`, `silver_stage.py`, `gold_stage.py`, `vector_stage.py`, `image_stage.py`, `structured_stage.py`, `report_stage.py`, `wiki_sync.py`; `domain/ingestion/*`; `infrastructure/ingestion/{bronze_store,mediawiki_client,gold,silver,...}`; `interface/cli/wiki_sync.py` | giữ |
| **Cần xem lại** | `lore_parents` (model, repository): vẫn được `corpus_release_lifecycle.py` và `dependencies.py` tham chiếu; xác nhận v2 còn ghi/đọc không. `app/infrastructure/search/safe_page_fetcher.py` (174): chỉ `dependencies.py` v1 dùng, nhưng có `test_safe_page_fetcher` bảo mật SSRF; so với `web_search_adapter` của Agentic trước khi xoá |

- **Điều kiện tiên quyết** (ING-010: "xoá sau khi lấy lại các luật cần thiết"): đối chiếu `docs/legacy/ingestion-rules/{pipeline_rules.yaml,taxonomy.yaml,category_whitelist.json}` với data plane v2 và ghi kết quả vào handover. Mục nào chưa có trong v2 thì chuyển trước khi xoá.
- **DB, bảng chỉ legacy** (xác nhận bằng grep trên `app/`): `chunk_state`, `pipeline_jobs`, `pipeline_events`, `ingestion_metrics`, `wiki_sync_state`, `entities`, `aliases`, `entity_relationships` (`models/ingestion.py`). Bảng `ingestion_sources`, `corpus_releases`, `corpus_release_*`, `wiki_pages`, `wiki_page_silver`, `lore_parents`, `kb_*` thuộc v2: giữ.
- **Cấu hình**: `INGESTION_WIKI_CATEGORIES`, `INGESTION_ALLOWED_SOURCE_HOSTS`, `INGESTION_RAW_STORAGE_DIR`, `INGESTION_SOURCE_TIMEOUT_SECONDS`, `INGESTION_SOURCE_MAX_RETRIES`, `INGESTION_WIKI_API_URL` (không còn dùng).
- **Test**: `tests/unit/ingestion/` gồm 10 tệp import stage legacy (`test_downloader_stage`, `test_ingestion_orchestrator`, `test_sync_strategies`, `test_ingestion_cli_contract`, `test_infrastructure_ingestion_adapters`, `test_incremental_router_versioned_build`, `test_validation_stage_sensitive_data`, `test_deterministic_ingestion_ids`, `test_corpus_safety_gate`, `test_ingestion_source_governance`), cùng `test_qdrant_upsert_stage`, `test_corpus_safety_exceptions`. Một phần kiểm luật v2 (corpus safety, source governance): phải xem từng tệp, chuyển phần còn đúng, không xoá cả thư mục.
- **Số dòng**: ~2.500 dòng ở `app/` còn lại, thấp hơn "khoảng 7.700" của ING-010 vì phần lớn đã được thay ở R1.
- **Rủi ro: thấp–trung bình.** Dữ liệu `data/ingestion/` và Qdrant không bị đụng. Cần cẩn thận `application/ingestion/vector_stage.py`: `dependencies.py` và CLI v2 vẫn import.

### G6. Celery (OPS-006)

Không có code và không có phụ thuộc. Chỉ dọn:

- `app/config/settings.py` dòng 277–279; `.env.example` dòng 175–177; `docker-compose.test.yml` dòng 68–69; `scripts/dev_stack.py` dòng 141–142; `tests/conftest.py` dòng 33–34; tài liệu nhắc Celery (SRS lịch sử, báo cáo BE-01).
- Redis DB 1 và 2 không còn dùng: xoá khỏi sơ đồ DB Redis trong runbook nếu có.
- **Rủi ro: rất thấp.** Nên làm đầu tiên để có một PR xanh nhanh và chứng minh quy trình.

### G7. Cờ chuyển đổi v2

| Cờ | Nơi | Hành động cuối |
|---|---|---|
| `CHAT_V2_ENABLED` | `settings.py:230`, `chat_v2.py` (`_enabled` ở mọi route), `dependencies.py:781`, `docker-compose.yml`, handover và tài liệu | Xoá cờ, `_enabled`; giữ yêu cầu `KNOWLEDGE_CORPUS_VERSION` |
| `VITE_CHAT_V2` | `frontend/src/App.jsx` (≥ 10 nhánh), `frontend/.env.example` | Xoá nhánh v1, `getStoredConversations`, `/chat/stream`, `/chat/history`, `/chat/emotions`, `/chat/clear` |
| `CORE_RAG_CHAT_V2`, `CORE_RAG_CHAT_V2_PATH`, `CORE_RAG_CHAT_PATH`, `CORE_RAG_CLEAR_PATH_TEMPLATE` | `discord/src/config/env.js`, `coreRagClient.js` (`usesChatV2`, `ask`), `docker-compose.yml:310-312`, `discord/test/coreRagChatV2.test.js` | Xoá `usesChatV2` và nhánh v1 của `ask` sau P1; `askCommunity` theo P2 |

Bắt buộc **lật mặc định thành bật** và để soak trước khi xoá (R6-05a). Lật mặc định chỉ là đổi cấu hình, lùi được bằng biến môi trường; xoá code thì không.

### G8. Frontend

`App.jsx` dùng `BASE=/api/v1` cho `/chat/stream`, `/chat/history/{id}`, `/chat/emotions/{id}`, `/chat/clear/{id}` khi `CHAT_V2=false`; `auth.js` dùng `/api/v1/auth` (giữ); `memoryApi.js` dùng `/api/v1/chat/me/memory-consent` (P3). Cần `npm test` pass sau khi gỡ nhánh. Không có DB.

### G9. Discord

`coreRagClient.js`: `ask` (v1), `askCommunity`, `chatPath`, `clearPathTemplate`; `commands/clear.js`, `ask.js`, `events/messageCreate.js` rẽ nhánh theo `mode === 'community'`. Test: `coreRagChatV2.test.js` (kiểm hành vi rẽ nhánh, đổi thành chỉ v2). Giữ nguyên: `getDiscordLinkStatus`, `channel-mode`, `mode-ceiling` (v2).

### G10. DB: gộp `thread_turns` vào `messages` và gỡ bảng legacy

> **Đã quyết (ADR-0006, CONV-006):** giữ `thread_turns` làm kho duy nhất, gỡ `messages` và `conversations`; không cần dual-write hay backfill, chỉ thêm `memory_metadata.source_turn_id`. Phần đề xuất bên dưới được ADR thay thế.

Hiện trạng (đã đối chiếu model):

- `messages(id, conversation_id FK conversations, user_id FK users, role, content, rewritten_content, token_count, is_success, media_metadata, created_at...)`, một dòng cho mỗi tin; `memory_metadata.source_message_id` có FK sang `messages`.
- `thread_turns(id, thread_id FK threads, turn_id, question, answer, mode_requested, mode_effective, lane, status, downgrade_reason, llm_calls, tool_calls, input/cached/output tokens, cost_usd, citations, degraded, created_at)`, một dòng cho mỗi lượt, `UNIQUE(thread_id, turn_id)` (REL-003). Người dùng: `thread_store.py`, `thread_memory_handler.py`, `thread_summary_handler.py`, `chat_v2.py`, `turn_commit.py`.
- Chỗ còn dùng `Message`/`Conversation`: `clear_user_memory`, `memory_policy` (qua `IConversationRepository`), `BackgroundTurnSourceReader`, `memory_metadata`, v1 (chết cùng G1).

Đề xuất (cần ADR mới, ví dụ ADR-0006, vì đổi mô hình lưu trữ): **`messages` thành bảng tin theo thread** có `thread_id`, `turn_id`, `role`, `content`; **dữ liệu cấp lượt** (lane, mode, usage, citations, degraded, status) ghi trên dòng `assistant` của lượt, bảng giữ `UNIQUE(thread_id, turn_id, role)`. Cách khác là giữ hai bảng và chỉ xoá `conversations`; ADR phải cân nhắc: gộp làm truy vấn cửa sổ ngắn hạn theo token (CONV-002) tự nhiên hơn, nhưng làm dòng assistant nặng và phức tạp hoá REL-007 (một giao dịch lưu lượt + cảm xúc + outbox). **Phương án và hình dạng bảng do chủ dự án duyệt**; tài liệu này chỉ cố định trình tự.

Chuỗi (STD-DATA-001, tương thích app trước, STD-OPS-002):

1. **Expand**: migration thêm cột nullable (`thread_id`, `turn_id`, cột cấp lượt) vào `messages`, nới `conversation_id`/`user_id` thành nullable; index và unique mới. Có `upgrade`/`downgrade` hoàn chỉnh (thuần cộng thêm, đảo được).
2. **Dual-write**: `turn_commit` ghi cả `thread_turns` và `messages` trong cùng giao dịch. Đọc vẫn từ `thread_turns`.
3. **Backfill + đối chiếu**: tác vụ chạy một lần, idempotent theo `(thread_id, turn_id)`, sinh hai dòng `messages` từ mỗi `thread_turns`; kiểm đếm và băm nội dung. `memory_metadata.source_message_id` hiện NULL với dữ liệu v2 hay không: kiểm trước.
4. **Chuyển đọc** sang `messages` sau cờ; soak.
5. **Contract**: ngừng ghi `thread_turns`; migration `DROP TABLE thread_turns`, và (sau khi xoá v1) `DROP conversations`, bỏ `user_id`. **Đây là migration phân loại restore-only** theo `DATABASE_MIGRATIONS.md`: bắt buộc backup đã kiểm chứng khôi phục trước khi chạy.
6. **Xoá bảng legacy** (G5, cùng `user_stats` nếu xác nhận không dùng; `users` còn cho account? xác nhận): một migration riêng, cũng restore-only.

Bắt buộc sau mỗi bước: `alembic check`, test migration up/down, `test_db01_schema_ownership`, tích hợp `test_conv01_thread_store`, `test_rel07_turn_commit`, `test_mem05_thread_memory_job`, và test erasure (SEC-DATA-002) vì bảng chứa nội dung người dùng. Dữ liệu trước v2 đã được chủ dự án xác nhận là rác và đã xoá; chỉ dữ liệu thread v2 từ R2 trở đi cần backfill.

### G11. Tài liệu v1

| Hành động | Tài liệu |
|---|---|
| Gỡ (kèm bản lưu ở git history) | `docs/PIPELINE_ARCHITECTURE.md` (361 dòng, mô tả `chat_pipeline/`), `docs/WALKTHROUGH.md` (360), `docs/PHAN_TICH_WORKSPACE_CHI_TIET.md` (149), `docs/legacy/INGESTION_GUIDE_v1.md` |
| Viết lại hoặc cập nhật | `docs/STARTUP_GUIDE.md` (283, nhắc visualizer), `docs/MULTIMODAL_VISION_AND_MEMORY.md` (nhắc `pipeline_tracker`; ảnh theo P1), `docs/DEPLOYMENT_RUNBOOK.md` (dòng visualizer), `README.md`, `docs/knowledge-map.md` (mục 2, 4, 5, 10, 11), `docs/design/target-architecture.md` mục 7, `discord/src/assets/docs/about.md`, `discord/src/assets/docs/help/about.md` |
| Giữ làm lịch sử | `reports/SRS_Kuchiba_Chisa.md` (SRS v1.1) và các báo cáo xác minh; chỉ thêm ghi chú "đã gỡ ở R6" nếu cần |
| Gỡ khi hết hiệu lực | `docs/legacy/ingestion-rules/` sau khi xong điều kiện G5 |
| Chủ dự án sửa | SRS (không sửa ở PR này): mục 8.1 "song song v1", mục 13.10, trạng thái R6; khoá `/api/v1` còn lại |

README và knowledge-map phải đúng sau mỗi PR (CONTRIBUTING: bản đồ tri thức là điểm vào), không dồn hết về cuối.

### G12. Test, script, deploy, quan sát

- **Test gốc `tests/*.py` thời v1** (khoảng 28 tệp: `test_20/30/50_*pipeline*`, `test_8_dimensional_emotion_system`, `test_sota_semantic_router_production`, `test_tiered_query_rewrite_and_routing`, `test_time_decay_and_sse_streaming`, `benchmark_*`, `total_test.py`...): import `chat_engine`/`chat_pipeline`/`rag`. Phân loại từng tệp: (a) gỡ, (b) có giá trị riêng (cảm xúc RESONA, trí nhớ) thì viết lại trên `chat_turns`/domain. Xác nhận bằng chạy `pytest --collect-only` trước/sau.
- **Test bảo mật phải chuyển, không gỡ** (mục 1, điểm 5): giữ hợp đồng, đổi đối tượng sang `chat_turns`, `GroundedComposer`, guard.
- **Unit v1**: `test_rag_pipeline`, `test_thinking_loop_vector_db`, `test_intent_classifier`, `test_tool_router`, `test_query_rewrite_invariants`, `test_entity_resolver`, `test_td025_lore_answer_cache`, `test_unified_auto_summarize`, `test_user_state_cache`, `test_be03_state_handlers`, `test_community_pipeline`, `test_ambient_emotion_dynamics`, `test_text_to_image_memory_retrieval`, `test_rag_evidence_model`, `test_multimodal_vision_pipeline`, `test_td035_maintenance_tasks`: gỡ cùng code mà chúng kiểm (mỗi tệp đi cùng PR xoá module tương ứng). `test_cross_encoder_reranking` và `test_reranker_vietnamese` gắn `retriever_lore` nhưng kiểm reranker v2: đổi đối tượng, không gỡ.
- **Middleware và quan sát**: `rate_limiter.py` (nhãn `POST:chat`, `POST:chat.stream`, `POST:community.chat`, `DELETE:community.clear`, 7 đường `/api/v1/chat*`, `/api/v1/community*`), `observability.py` và `otel.py` (danh sách route/job type có nhãn cho v1), `deploy/observability/alerts.yaml` (biểu thức `chisa_route=~"/api/v1/chat|/api/v1/chat/stream|/api/v2/chat/turns|..."` xuất hiện ≥ 10 lần), `dashboards/rag-llm.json`. Gỡ nhãn v1 **sau** khi route biến mất, và chạy kiểm `scripts/ci/check_runbooks.py` + test observability (`test_ops02_*`). Nếu cảnh báo vẫn lọc route v1 sau khi gỡ thì cảnh báo SLO mù lặng: kiểm bằng diễn tập cảnh báo (mục 6).
- **OpenAPI**: `docs/api/openapi.json` phải đổi cùng PR xoá route (`make openapi-check`); oasdiff báo phá vỡ tương thích chủ ý: ghi trong PR (STD-TEST-006).
- **CI/lint**: bỏ các mục ignore import-linter tương ứng và hạ `.ci/ruff_debt_baseline.json` (ratchet) theo phần code đã xoá.
- **Phụ thuộc**: `duckduckgo_search`, `mwparserfromhell`, `trafilatura`, `htmldate`, `courlan`, `jusText`, `lxml_html_clean` ở `requirements.txt`: kiểm lại phụ thuộc nào chỉ còn tool/ingestion v1 dùng (v2 dùng `web_search_adapter` và ingestion bronze/silver); dùng `pip-audit` và import grep, rồi gỡ ở PR dọn cuối (OPS-006, STD-SEC-006).

## 4. Việc phải di dời trước khi xoá (tóm tắt)

| Từ | Đến / cách làm | Vì sao |
|---|---|---|
| `rag/base.py`, `rag/retriever_memory.py`, `rag/reranker.py` | Một chỗ ở lớp tri thức v2 (ví dụ `domain/services/knowledge/` hoặc `memory/`); cập nhật `personal_context.py`, `dependencies.py`, `domain/entities/community.py` | `rag/__init__` kéo cả pipeline v1 vào |
| `llm_logger.py` | Bỏ `pipeline_tracker`/`current_trace_var`, giữ `log_llm_transaction` | ba adapter v2 dùng |
| `memory_extractor.py` (:737), `topic_summarizer.py` (:405) | Bỏ lời gọi tracker | tracker bị gỡ |
| `worker.py` | Bỏ `PRIVATE_SUMMARY` handler (`chat_engine._unified_auto_summarize`) và, theo P2, các handler community | `ChatEngine` bị gỡ |
| `main.py` | Bỏ subscriber tracker và khối warm-up entity | chỉ phục vụ v1 |
| `BackgroundTurnSourceReader` | Tách phần đọc `Message` v1 | chết cùng `conversations` |
| `dependencies.py` | Xoá hai property v1, đồng thời làm composition root gọn (STD-ARC-005) | là điểm nối duy nhất tới v1 |
| Test bảo mật (mục 1.5) | Đổi đối tượng sang v2 | giữ hợp đồng persona và an ninh |

## 5. Trình tự PR đề xuất

Quy tắc chung: mỗi PR nhánh từ `HBC`, Conventional Commits, `Refs:` ID SRS, có handover ngắn (STD-DOC-007), tự chạy `make lint`, `make test`, `make openapi-check`; PR có migration chạy thêm `make test-isolated`. Mỗi PR **xoá hoặc đổi một loại thứ**, không trộn. Các PR P-x là việc tính năng nằm ngoài "gỡ" nhưng chặn "gỡ".

**Tiên quyết (tính năng v2, ngoài phạm vi xoá):** P1 ảnh/ephemeral trên v2 hoặc quyết định bỏ; P2 community (CONV-005) hoặc quyết định bỏ; P3 `/api/v2/me/preferences`; P4 ánh xạ `/clear` sang v2; P5 `evals/targets.py`, `dev_stack.py` sang v2. Kèm ADR gộp bảng (G10).

| PR | Nội dung | Phụ thuộc | Tự xanh nhờ | Lùi | ID SRS |
|---|---|---|---|---|---|
| **R6-01** | Dọn cấu hình Celery (G6) | không | không đụng logic | revert | OPS-006 |
| **R6-02** | Chuyển test bảo mật/persona/injection/PII/grounding/SSE/principal sang đối tượng v2 (`chat_turns`, composer, guard) và giữ test hash persona nguyên; **chưa xoá code** | không | chỉ thêm/đổi test, v1 còn nguyên | revert | CON-001, STD-AI-003, PER-002, SEC-RAG-*, STD-TEST-006 |
| **R6-03** | Tách v2 khỏi v1: di dời `rag.base/retriever_memory/reranker`, thu gọn `rag/__init__`, tách `llm_logger`/`memory_extractor`/`topic_summarizer` khỏi tracker, bỏ subscriber và warm-up entity ở `main.py`; xoá các `ignore_imports` đã thừa | R6-02 | hành vi không đổi, import-linter xanh | revert | STD-ARC-001, STD-ARC-006, STD-PY-013 |
| **R6-04** | Gỡ visualizer: `pipeline_tracker`, script, test, khoá Redis (kèm bước `DEL` trong runbook); thêm test "không còn route/khoá" | R6-03 | nhóm đã tắt ở route, không ai gọi | revert code; khoá Redis mất vĩnh viễn nhưng chỉ là lịch sử debug | MON-060 |
| **R6-05a** | **Lật mặc định** `CHAT_V2_ENABLED=true`, `VITE_CHAT_V2=true`, `CORE_RAG_CHAT_V2=true` trong cấu hình triển khai; đổi `evals/targets.py`, `dev_stack.py` sang v2. Soak ≥ 7 ngày, theo dõi 5xx, độ trễ, quota | P1, P3, P4, P5 | chỉ đổi cấu hình và công cụ | đặt cờ về `false` (một biến môi trường mỗi dịch vụ) | R6 (gate), CH-001, REL-001 |
| **R6-05b** | Xoá `VITE_CHAT_V2` và nhánh v1 ở frontend; cập nhật `npm test` | R6-05a | v2 là đường duy nhất khi `true` | revert (image web cũ) | R6, CONV-001 |
| **R6-05c** | Xoá `CORE_RAG_CHAT_V2`/nhánh v1 của `ask`, `CORE_RAG_CHAT_PATH`, `CORE_RAG_CLEAR_PATH_TEMPLATE` ở Discord; sửa `coreRagChatV2.test.js` | R6-05a (+P1) | test bot | revert (image bot cũ) | R6, CH-002/004 |
| **R6-06a** | **Gỡ mount** `chat`/`community` router khỏi `main.py` (code còn, trả 404); cập nhật OpenAPI; bỏ job v1 sinh ra | R6-05b/c, P2 | chưa xoá code nên lùi bằng một dòng | thêm lại `include_router` | R6, OPS-005 |
| **R6-06b** | Xoá toàn bộ G1 (pipeline, engine, intent, tool_router, rag v1, tools v1, schemas, route, hai property trong `dependencies.py`, `input_limits`) cùng test kèm theo; bỏ cấu hình chỉ v1 | R6-06a soak ≥ 7 ngày; **diễn tập rollback 1** | import-linter, openapi-check, `make test-isolated` | revert + image trước (mục 6) | R6, STD-ARC-004, ADV-009 |
| **R6-07** | Gỡ loại job v1 theo quy trình G3: xác nhận hàng rỗng, xoá handler/enum/nhãn; sửa `worker.py` | R6-06b | worker khởi động, `chisa-job-lag` im lặng | revert; job cũ không còn | REL-004, SEC-DATA-002 |
| **R6-08** | Xoá community v1 theo P2 (G2): route đã gỡ, nay xoá store, ambient, scope JWT, `COMMUNITY_*`; nếu chọn giữ thì PR này **chỉ** nối `topic_summarizer` vào `chat_turns` và xoá phần còn lại | P2, R6-07 | test hồi quy cộng đồng (CONV-005) | revert | CONV-005, SEC-DATA-002 |
| **R6-09** | **Đã xong 2026-12-07** (đối chiếu luật legacy: không thiếu mục nào, xem handover `2026-12-07_r6_09-go-ingestion-legacy.md`). Gỡ ingestion legacy (G5) sau khi đối chiếu luật legacy; thêm biến cấu hình `INGESTION_*` bị xoá vào ghi chú | không đụng v1 chat | test ingestion v2, `ing02` publish/rollback | revert | ING-010, ING-006, ING-008 |
| **R6-10** | **Expand** gộp bảng (G10 bước 1) + dual-write (bước 2) | ADR duyệt, R6-06b | migration chỉ cộng thêm, app trước chạy được | `alembic downgrade` (đảo được) hoặc image trước | CONV-001, REL-003, REL-007, STD-DATA-001 |
| **R6-11** | Backfill + đối chiếu + chuyển đọc (bước 3–4) sau cờ cấu hình | R6-10 | kiểm đếm/băm, test `conv01`, `rel07`, `mem05` | đặt cờ đọc về `thread_turns` (vẫn dual-write) | CONV-002, CONV-004, SEC-DATA-002 |
| **R6-12** | **Contract**: bỏ `thread_turns`, `conversations`, `user_id`; bỏ bảng legacy (G5) trong migration riêng; cập nhật erasure | R6-11 soak; **diễn tập rollback 2** (restore-only) | `alembic check`, test migration, erasure | khôi phục từ backup đã kiểm chứng | STD-DATA-001, SEC-DATA-002, SEC-DATA-004, STD-OPS-002 |
| **R6-13** | Tài liệu v1 (G11), nhãn route/job v1 ở middleware, `alerts.yaml`, dashboard, runbook, Caddyfile; dọn phụ thuộc không dùng; gác cổng CI cấm import module legacy | R6-12 | `check_runbooks`, test observability | revert | R6 (gate), MON-060, STD-DOC-004, OPS-006 |
| **R6-14** | Diễn tập tổng thể (mục 6), ghi bằng chứng, cập nhật knowledge-map, báo cáo bàn giao R6 | R6-13 | không đổi code | n/a | R6 (gate), OPS-005, REL-006, STD-OPS-003 |

Ghi chú:

- R6-01…R6-04 độc lập với quyết định sản phẩm và có thể làm ngay. R6-05 trở đi chờ các tiên quyết.
- R6-09 và R6-10…R6-12 không phụ thuộc lẫn nhau; có thể làm xen kẽ. Không gộp migration của G10 với G5.
- Nếu P2 chưa quyết, vẫn hoàn thành R6a = R6-01…R6-07 + R6-09; R6-08 và phần community của R6-06b dời sang R6b.
- Cổng CI cuối (R6-13): thêm hợp đồng import-linter `forbidden` cho `app.domain.services.chat_pipeline`, `chat_engine`, `rag.pipeline`, `pipeline_tracker`, `application.ingestion.orchestrator`..., và một kiểm grep chuỗi `celery`, `visualizer`, để "không còn import legacy" là kiểm tự động, không phải lời hứa (STD-GOV-005).

## 6. Diễn tập rollback

SRS đòi "rollback đã diễn tập" (R6), cùng REL-006 (corpus rollback ≤ 1 thao tác), OPS-005 (rollback image), STD-OPS-003 (mỗi phát hành có kế hoạch rollback), STD-OPS-002 (migration tương thích ngược), SEC-DATA-004 (backup có diễn tập khôi phục, RPO ≤ 24 giờ, RTO ≤ 4 giờ), STD-DOC-004 (runbook rollback). Hiện **chưa có VPS** (knowledge-map mục 17): diễn tập chạy trên hạ tầng cô lập (`docker-compose.test.yml` hoặc staging khi có), và phải lặp lại trên VPS thật khi có.

Diễn tập làm **ba lần**: một lần trước R6-06b, một lần trước R6-12, một lần tổng thể ở R6-14. Mỗi lần ghi vào `docs/handover/` kèm số đo.

1. **Đóng băng điểm lùi.** Gắn tag git `pre-r6-<bước>` và image có tag version + git SHA (STD-GIT-005). Ghi `alembic current` và băm số dòng các bảng chính (`threads`, `thread_turns`, `messages`, `durable_background_jobs`, `corpus_releases`).
2. **Backup và khôi phục thật.** `pg_dump` (hoặc bản sao đang dùng ở runbook), khôi phục vào cơ sở dữ liệu dùng một lần, so sánh số dòng và băm; chạy `alembic current` và `alembic check` trên bản khôi phục. Đo RTO/RPO. Chỉ khi qua bước này mới được chạy migration restore-only (R6-12).
3. **Lùi image trên schema đã expand.** Với schema ở trạng thái sau R6-10 (đã expand), chạy **image trước R6** (có v1) và khẳng định: `/api/v1/chat`, `/api/v2/chat/turns`, worker và Discord bot hoạt động, tức migration tương thích ngược với app trước (STD-OPS-002).
4. **Downgrade từng migration.** Chạy `alembic downgrade` qua từng revision mới (R6-10 đảo được; R6-12 phải từ chối hoặc ghi rõ restore-only). Phân loại từng migration: *reversible / conditionally reversible / restore-only* trong `DATABASE_MIGRATIONS.md`.
5. **Lùi cờ và route.** Trước R6-06b: đặt `CHAT_V2_ENABLED=false` và các cờ client về `false`, khẳng định v1 phục vụ lại; thêm lại `include_router` ở R6-06a. Sau R6-06b chỉ còn lùi bằng image.
6. **Hàng đợi job.** Đưa một job loại bị gỡ vào hàng ở bản cũ, chạy bản mới, khẳng định không dead-letter bất ngờ; chạy lại cho từng loại tại R6-07. Kiểm `chisa-job-lag` không nổ giả.
7. **Corpus alias (REL-006).** Publish một release thử rồi rollback bằng đúng một thao tác có step-up (SEC-ADM-006) và kiểm audit (ADM-005, SEC-ADM-009 gửi email); xác nhận ingestion mới sau R6-09 không làm đổi hành vi publish/rollback.
8. **Cảnh báo và quan sát (MON, OTEL hosted ổn định).** Sau R6-13, bắn thử lỗi 5xx và độ trễ trên `/api/v2/chat/turns`, khẳng định `alerts.yaml` đã đổi vẫn đến Admin (MON-034); khẳng định không còn khoá `chisa:pipeline_history` và route visualizer trả 404.
9. **Erasure.** Sau R6-12, chạy xoá dữ liệu người dùng và thread, xác minh không còn dòng ở `messages`, Qdrant, Redis, ảnh (SEC-DATA-002, CONV-004).
10. **Ghi bằng chứng.** Một báo cáo bàn giao theo mẫu IndexBeast: lệnh đã chạy, kết quả, số đo, việc còn lại; cập nhật runbook rollback (STD-DOC-004) và, nếu cần, trình chủ dự án bản đổi SRS (SRS do chủ dự án sửa).

## 7. Ánh xạ yêu cầu SRS theo bước

| ID | Nội dung | PR chính |
|---|---|---|
| R6 (mục 10) | Gỡ pipeline, visualizer, ingestion legacy, Celery; diễn tập rollback | toàn bộ; đóng ở R6-14 |
| OPS-006 | Gỡ Celery, kombu, billiard | R6-01, R6-13 |
| MON-060 | Gỡ visualizer, lịch sử pipeline Redis | R6-04, R6-13 |
| ING-010 | Xoá ingestion legacy sau khi lấy lại luật cần thiết | R6-09 |
| CON-001, STD-AI-003, PER-002 | Persona bảo vệ giữ nguyên văn, test hợp đồng | R6-02 (bảo vệ), R6-06b (không đụng) |
| CONV-001…005 | Thread, cửa sổ token, xoá thread, cộng đồng | R6-08, R6-10…R6-12 |
| REL-003, REL-007 | Idempotency và giao dịch một lượt khi đổi bảng | R6-10, R6-11 |
| REL-004 | Hàng đợi bền khi gỡ loại job | R6-07 |
| REL-006, OPS-005, STD-OPS-003 | Rollback corpus bằng alias, rollback image, kế hoạch rollback | mục 6, R6-14 |
| SEC-DATA-002, SEC-DATA-004 | Erasure bao phủ bảng mới, backup/khôi phục | R6-07, R6-08, R6-12 |
| STD-DATA-001, STD-OPS-002 | Expand → migrate → contract, tương thích ngược | R6-10…R6-12 |
| STD-ARC-001, STD-ARC-004, STD-ARC-005 | Phân lớp, không còn `ChatContext`, một composition root | R6-03, R6-06b, R6-13 |
| STD-GOV-005, STD-TEST-006 | Kiểm tự động, kiểm bắt buộc theo loại thay đổi | R6-02, R6-13 |
| STD-DOC-004, STD-DOC-007 | Runbook rollback, handover mỗi tính năng | R6-14, mọi PR |
| CH-001, CH-002, CH-004, IAM-009 | Kênh web/Discord chạy chỉ qua v2 | R6-05a/b/c |

Chưa có ID SRS riêng cho việc "gộp `thread_turns` vào `messages`"; chỉ nằm ở knowledge-map mục 17. Đề nghị chủ dự án ghi vào SRS cùng ADR G10 (không sửa SRS ở PR này).

## 8. Rủi ro lớn nhất

| # | Rủi ro | Mức | Giảm bằng |
|---|---|---|---|
| 1 | Gỡ v1 khi Discord còn cần ảnh, community, clear (P1, P2, P4) làm bot hỏng | Cao | Các tiên quyết; R6-05a lật cờ và soak; không xoá khi chưa xong |
| 2 | Mất kiểm thử persona/an ninh khi xoá stage v1 | Cao | R6-02 làm trước, test hash persona giữ nguyên |
| 3 | Migration contract phá dữ liệu thread v2 (restore-only) | Cao | Expand/dual-write/backfill/đối chiếu; backup đã kiểm chứng khôi phục; ADR; diễn tập 2 |
| 4 | `worker.py` phụ thuộc `ChatEngine` và job cũ trong hàng | Trung bình | R6-03/R6-07; quy trình gỡ loại job; kiểm hàng rỗng |
| 5 | Cảnh báo SLO và dashboard lọc theo route v1 nên mù khi route đổi | Trung bình | Đổi `alerts.yaml` cùng PR; bắn thử cảnh báo (mục 6.8) |
| 6 | `rag/__init__` kéo cả pipeline vào mọi import của v2 | Trung bình | R6-03 trước mọi việc xoá |
| 7 | Gỡ nhầm thứ v2 dùng (`lore_parents`, `safe_page_fetcher`, `user_stats`, `users`, `VISUAL_MEMORY`) | Trung bình | Danh sách "cần xem lại"; chạy lại đồ thị import trước mỗi PR; test tích hợp |
| 8 | Chưa có VPS nên diễn tập chưa phản ánh thật | Trung bình | Diễn tập cô lập ngay, lặp lại trên VPS khi có; R6 chưa đóng cho tới đó |

## 9. Điều cần chủ dự án quyết định

1. Discord ảnh/ephemeral reference: xây cho v2 hay bỏ (P1).
2. Cộng đồng Discord: chuyển thành ngữ cảnh v2 hay bỏ (P2), kéo theo `guild_memories`.
3. Hình dạng `messages` sau gộp (mục G10) và số ADR.
4. Giữ hay đổi tiền tố `/api/v1` cho auth và admin ingestion (đề xuất giữ, ngoài R6).
5. Route v1 sau R6-06a trả 404 hay 410 Gone kèm lời nhắn (đề xuất 404 vì không còn client nào).

## Ghi chú thay đổi

- 2026-12-25: refactor (PR #177) tách `routes/chat_v2.py` thành `app/interface/api/routes/v2/` (`turns`, `threads`, `preferences`, `memory`, `channels`, `images`). Quyết định không đổi; các nhắc tới `chat_v2.py` ở trên nay ứng với các module đó.
