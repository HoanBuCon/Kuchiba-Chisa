# Bản đồ tri thức hệ thống Kuchiba Chisa

Tài liệu này giúp người mới, hoặc một phiên AI khác, hiểu nhanh và đúng toàn bộ hệ thống trước khi sửa code. Mọi khẳng định ở đây đã được đối chiếu với code trên `HBC` và báo cáo bàn giao đến ngày 07/12/2026; chỗ nào là mục tiêu của SRS mà code chưa làm thì ghi rõ. Khi tài liệu này mâu thuẫn với SRS, SRS thắng (STD-GOV-002); khi mâu thuẫn với code, hãy tin code rồi sửa tài liệu.

## 1. Đọc theo thứ tự này

| # | Tài liệu | Vì sao |
|---|---|---|
| 1 | `.claude/CLAUDE.md` → [`CONTRIBUTING.md`](CONTRIBUTING.md) | Quy tắc bắt buộc cho người và agent: lớp, nội dung bảo vệ, quy trình Git |
| 2 | Tài liệu này | Bức tranh toàn hệ thống và trạng thái thật |
| 3 | [SRS v2](SRS_Chisa_v2_Advanced_Agentic_RAG.md) | Nguồn sự thật. Đọc mục 2, 3, 10, 14 trước; mục 4 tra theo mã yêu cầu |
| 4 | [`r2-plan.md`](r2-plan.md) | Trạng thái R2, số đo, cổng thoát |
| 5 | [`handover/`](handover/README.md) | Báo cáo bàn giao từng tính năng: quyết định, kiểm tra, việc còn lại |
| 6 | [`adr/`](adr/) | 5 quyết định kiến trúc đã chấp nhận |
| 7 | [`design/target-architecture.md`](design/target-architecture.md) | Kiến trúc mục tiêu và lựa chọn công nghệ; thứ tự việc sẽ làm |
| 8 | [`research/`](research/wuwa-simulator.md) | Nghiên cứu cho backlog, không phải yêu cầu. Hiện có: Wuthering Waves Simulator (BL-001) |

## 2. Hệ thống là gì

Chisa là bạn trò chuyện nhập vai nhân vật Kuchiba Chisa (game Wuthering Waves), có cảm xúc 8 chiều (RESONA) và trí nhớ, đồng thời trả lời lore có trích dẫn từ Fandom wiki. Kênh: web SPA và bot Discord. Một chủ dự án kiêm Admin duy nhất (CON-004). Mục tiêu triển khai là một VPS 4 vCPU / 8 GB; **hiện chưa có VPS**.

Quyết định gốc của chủ dự án (SRS, "Quyết định đã chốt"):

- **Hai chế độ:** Advanced RAG (mặc định, ai cũng dùng) và Agentic RAG (chỉ Chía-con và Admin). Mỗi lượt chạy đúng một chế độ.
- **Bốn lớp người dùng:** khách vãng lai, thành viên, Chía-con (vai trò do Admin cấp theo ID tài khoản), Admin (MFA).
- **Dữ liệu trước v2 đã xoá** ngày 31/10/2026; v2 khởi tạo sạch. Fandom wiki là nguồn tri thức duy nhất.

## 3. Trạng thái hiện tại

| Hạng mục | Trạng thái |
|---|---|
| Người dùng đang chạy trên | Mặc định **v2** sau R6-05a; v1 (`/api/v1/chat`, `/api/v1/chat/stream`, `/api/v1/community/chat`) còn mã làm đường lùi nhưng **không gắn route** mặc định (`V1_CHAT_ROUTES_MOUNTED=False`, quyết định 11/12, [bàn giao](handover/2026-12-11_flags-v2-default.md)) |
| v2 | Code R2–R5 và các tiên quyết R6 (ảnh, community, preferences, clear) xong, **mặc định đã bật** (R6-05a): `CHAT_V2_ENABLED` (API), `VITE_CHAT_V2` (web), `CORE_RAG_CHAT_V2` (bot); lùi về v1 bằng đặt biến đó là `false`. Chưa xoá code v1 (chờ soak ≥ 7 ngày) |
| Cờ v2 | Từ 11/12 ([bàn giao](handover/2026-12-11_flags-v2-default.md), ghi chú trong ADR-0008) bật mặc định: `RESONA_V3_*`, `ADV_SUBQUERIES/CONTEXT_PACKER/PARENT_EXPANSION/CORRECTIVE/WEB`, `ENTITY_LINK_HAN_VIET`, `MEMORY_REFLECTION_ENABLED`. `ADV_WEB` vẫn không chạy khi `ENABLE_PAID_SEARCH=false` hoặc thiếu khoá Tavily |
| Lộ trình | R0, R1, R3 xong |
| R2, R4, R5 | Code xong, **chưa đo cổng thoát** (KNW-009 đã có, bật mặc định sau `ENTITY_LINK_HAN_VIET=true` theo ADR-0010) |
| R6 | Đang làm: xong P1–P5, R6-01…R6-04 (#133, #134); tiếp theo R6-05a lật cờ và soak. Xem [`handover/2026-12-07_handover-tong-hop.md`](handover/2026-12-07_handover-tong-hop.md) |
| Cổng thoát R2 | Xem [`r2-plan.md`](r2-plan.md): chưa có lượt đo hợp lệ; xem mục 17 |
| Corpus đang dùng (dev) | `2026.12.04-1`: Tier A+B, 20.970 chunk, 2.947 trang, 8.670 thực thể; `item` và `location` chỉ vào kho cấu trúc. Chọn bằng `KNOWLEDGE_CORPUS_VERSION` |
| Hoàn tác corpus | Đặt `KNOWLEDGE_CORPUS_VERSION=2026.11.04-1` trong `.env`, rồi `make dev-stop` và `make dev-start` |
| Trí nhớ | Mặc định bật cho thành viên (365 ngày), khách luôn tắt; reflection hằng tuần (MEM-010) bật mặc định (`MEMORY_REFLECTION_ENABLED=true`, ADR-0010) |
| Lệnh | Mọi thứ qua `make` (xem [`CONTRIBUTING.md`](CONTRIBUTING.md)); script `./chisa` không còn |
| Nợ kỹ thuật đã ghi | PERF-003 (TTFT) chờ VPS; xem mục 17 |

## 4. Kiến trúc thực tế so với mục tiêu

```
              Web SPA (React/Vite)           Discord bot (Node, discord.js)
                    │  web JWT                       │  workload JWT (HS256, 120 s)
                    └───────────────┬────────────────┘
                                    ▼
   Caddy ──► FastAPI app  (middleware: RequestBodyLimit · RateLimit · Observability)
               │
               ├─ /api/v1  ── ChatPipeline 12 stage (v1, đang phục vụ người dùng)
               │                 + auth, community, admin ingestion
               └─ /api/v2  ── ChatTurnService (v2, sau cờ)
                                ├─ triage: lane_router (tất định)
                                ├─ làn companion ─► GroundedComposer.compose_companion
                                └─ làn advanced ─► AdvancedRetrieval ─► Composer + grounding
               │
   ┌───────────┼──────────────┬──────────────┬───────────────────┐
   ▼           ▼              ▼              ▼                   ▼
Postgres    Qdrant 1.20    Redis          Inference svc       LLM Gateway
(dữ liệu,   (lore, memory) (rate limit,   (embed e5-small,    (DeepSeek; Groq,
 job bền)                   cache, quota)  ADR-0004)           Gemini dự phòng)
   ▲
   └── worker (hàng đợi bền BE-01 trên bảng durable_background_jobs)
```

**Khác biệt quan trọng giữa SRS và code** (đừng giả định SRS đã được hiện thực):

| SRS mô tả | Code hiện tại |
|---|---|
| LangGraph cho làn Agentic (ADR-0005; bộ điều phối và Advanced là Python thuần) | Đã dùng cho vòng plan-act-check (R4, #124) |
| Sự kiện qua **Redis Streams**, nối lại SSE được | SSE trả thẳng từ route; chưa nối lại được (CH-001 chưa đủ) |
| Outbox, job memory/summary/reflection cho v2 | Đã có outbox, job trích xuất trí nhớ, job summary cuộn và reflection hằng tuần cập nhật core memory (MEM-010, bật mặc định theo ADR-0010) |
| Agentic subgraph, evidence ledger, interrupt | Có từ R4 (xem mục 17); lượt bị hạ về Advanced khi thiếu vai trò hoặc kênh đặt trần |
| RBAC 4 vai trò, Discord OAuth, Admin MFA | Có từ R3 (cùng tài khoản email/Google và phiên ẩn danh); Discord OAuth tắt chờ tên miền |
| Celery | Không dùng; hàng đợi bền tự viết |

## 5. Bố cục mã nguồn và quy tắc lớp

Quy tắc lớp (SRS 3.5.3, import-linter kiểm trong CI): `domain` không import lớp nào; `application` chỉ import `domain`; chỉ composition root (`app/application/dependencies.py`, `app/main.py`) import `infrastructure`.

| Thư mục | Trách nhiệm |
|---|---|
| `app/main.py` | Tạo FastAPI, gắn middleware và router |
| `app/application/dependencies.py` | Composition root: dựng mọi service, gồm runtime v1 (`ChatPipeline`) và v2 (`_build_chat_turn_runtime`) |
| `app/application/chat_turns.py` | `ChatTurnService`: điều phối một lượt chat v2 (chế độ, guard, triage, truy hồi, Composer, guard an toàn, lưu, sự kiện) |
| `app/application/turns/` | Các bước của lượt chat: `contracts`, `events`, `history`, `planning`, `gathering`, `preparation`, `answers`, `composing`, `delivery` (commit nguyên tử lượt + cảm xúc), `conversation`, `agentic` |
| `app/domain/services/knowledge/` | v2: `lore_search`, `advanced_retrieval`, `question_router`, `structured_tools`, `composer`, `lane_router` |
| `app/domain/services/chat_pipeline/` | v1: 12 stage (khởi tạo, intent, cache, tool routing, RAG, dựng context, che PII, gọi LLM, cảm xúc, lưu, cập nhật cache, job nền) |
| `app/domain/services/guardrails/` | Injection guard, che PII, claim/citation guard, lắp câu trả lời có căn cứ, guard ranh giới an toàn |
| `app/domain/services/` (gốc) | `context_builder.py`, `persona_loader.py` (**bảo vệ**), `persona_v2.py`, `chisa_voice.py`, `emotion_engine.py`, `state_manager.py`, `core_memory.py` |
| `app/domain/ingestion/` | Logic thuần của ingestion: chunk, khử trùng, entity linking, gate phát hành, báo cáo |
| `app/application/ingestion/` | Các stage ingestion và vòng đời phát hành corpus |
| `app/infrastructure/` | Postgres (models, repositories), Qdrant, Redis, LLM adapter, inference client, bảo mật, observability, ingestion I/O |
| `app/interface/` | Route API, middleware, CLI `wiki_sync`, service inference |
| `evals/` | Bộ đánh giá: golden, judge căn cứ, persona, retrieval gate |
| `frontend/`, `discord/` | Web React và bot Node |
| `deploy/` | Caddy, OTEL collector, alert, SLO, dashboard |

## 6. Một lượt chat v2 đi như thế nào

`POST /api/v2/chat/turns` (body: `message`, `turn_id`, `thread_id?`, `mode_override?`) → `app/interface/api/routes/v2/turns.py` (các route v2 khác ở `routes/v2/`):

1. **Ingress:** `require_scope("chat:write")`, `admit_chat` (quota theo người và theo IP cho khách), `RateLimitMiddleware` (phủ cả `/api/v2`). Bot không gửi thread id: route suy ra một thread cố định cho mỗi người mỗi kênh (`channel_thread_id`, uuid5).
2. **Idempotent:** cùng `turn_id` trong thread thì phát lại kết quả đã lưu, không gọi LLM lần nữa (CH-004). Bot suy `turn_id` từ id tin nhắn Discord.
3. **Chế độ:** `resolve_mode` ra Advanced hoặc Agentic theo vai trò, thread, `/mode` và trần của kênh (MODE-002, MODE-009).
4. **Che PII** trên tin nhắn trước mọi provider; **injection guard**: nếu chặn thì trả `INPUT_BLOCKED`.
5. **Triage** (`lane_router.choose_lane`, tất định): trò chuyện rõ ràng → làn companion; còn lại → làn advanced. Sự kiện `turn.started` báo làn.
6. **Làn companion:** lịch sử thread + trí nhớ (nếu có consent) → `CompanionContextBuilder` (persona v2 + hồ sơ Chisa) → LLM.
7. **Làn advanced:** `AdvancedRetrieval.retrieve`:
   - dịch câu hỏi sang tiếng Anh (LLM, có cache Redis) → entity linking → truy hồi lai dense + BM25 + kênh thực thể, gộp bằng RRF có trọng số phía Qdrant → rerank Jina top 15, fallback MiniLM local → ngưỡng abstain;
   - `QuestionRouter` (tất định): liệt kê quest hay Resonator từ kho có cấu trúc; câu hỏi nêu chapter không có trong corpus thì abstain;
   - thiếu bằng chứng thì mở rộng một lần sang thoại (ADV-007).
8. **Composer:** danh sách do server trình bày (không gọi LLM); còn lại LLM viết câu trả lời tự do `{response, sentiment}` qua `GroundedContextBuilder` từ các nguồn đánh số (đoạn kho rồi kết quả web, mỗi nguồn kèm tầng) và ghi `[n]` sau câu dựa vào nguồn. Server (`guardrails/natural_answer.py`) bỏ `[n]` không có nguồn, bỏ câu có tên riêng hoặc con số lạ, đánh số lại theo thứ tự xuất hiện; không còn câu nào hoặc không có nguồn nào thì abstain (SRS 2.6.0).
9. **Guard ranh giới an toàn** (`safety_boundaries.py`): lời tình dục rõ ràng → câu từ chối; dấu hiệu tự hại mà câu trả lời chưa chỉ tới người giúp → nối lời nhắn hỗ trợ.
10. **Lưu** `thread_turns` (citation snapshot, số lời gọi LLM, làn) → **RESONA** cập nhật cảm xúc đúng một lần cho lượt đã lưu (nhãn hành vi do bộ gán nhãn riêng gán từ đầu lượt, được chờ tối đa `RESONA_LABEL_WAIT_SECONDS` trước Composer để prompt đã thấy tác động của tin nhắn; xem `app/application/turn_appraisal.py`) → stream `token` theo câu → `turn.completed` (`response`, `citations`, `emotions`, `emotion_caption`).

Ngân sách: tối đa **2 lời gọi LLM** mỗi lượt (dịch + Composer), hạn 30 giây.

## 7. Tri thức và ingestion

Nguồn duy nhất: Fandom wiki (ADR-0002). Lệnh: `python -m app.interface.cli.wiki_sync <plan|sync|clean|assemble|embed|load|structured|images|report|gate|status>`.

```
Fandom API ─► bronze (data/ingestion/bronze/<page_id>/, theo revid)
          ─► silver (cleaner silver-14, app/config/ingestion/cleaning.yaml)
          ─► gold (data/ingestion/gold/<version>/: chunks, knowledge, manifest)
          ─► vectors (cache theo nội dung; chỉ embed chunk mới)
          ─► Qdrant staging: lore_canon__<version>, lore_dialogue__<version>
          ─► gate (data gate + retrieval gate) ─► report (Corpus Explorer)
structured: infobox của toàn wiki ─► Postgres kb_entities, kb_aliases, kb_quests, kb_glossary, kb_location_edges
```

- Corpus có version kiểu `2026.12.04-1`. Runtime v2 đọc version từ `KNOWLEDGE_CORPUS_VERSION`.
- Tier A (`2026.11.04-1`): khoảng 1.054 trang, 9.872 chunk, 8.049 thực thể.
- Tier A+B (`2026.12.04-1`, đang dùng trên dev): 2.947 trang, 20.970 chunk, 8.670 thực thể; `item` và `location` chỉ vào kho cấu trúc, chưa tải ảnh location.
- Gate cấu hình ở `app/config/ingestion/gates.yaml`; ngoại lệ an toàn cần chủ dự án duyệt.
- Embedding: `intfloat/multilingual-e5-small` fp32 qua inference service (`INFERENCE_URL`, cổng 8090).

## 8. LLM

- Mọi lời gọi qua `LLMGateway` (`app/application/llm_gateway.py`, STD-AI-001): retry, circuit breaker, bulkhead, fallback, ngân sách theo lượt, phân loại lỗi `LLMFailureClass` (gồm `billing` khi provider hết tiền).
- Adapter: `deepseek.py` (chính), `groq.py`, `gemini.py`. Chọn bằng `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDERS`.
- Đầu ra luôn có schema; làn có căn cứ dùng tool-calling bắt buộc (`submit_grounded_answer`).
- Reranker chọn bằng `RERANKER_PROVIDER`; khi chạy dev dùng Jina (dịch vụ trả trước, theo ưu tiên của chủ dự án).

## 9. Persona, cảm xúc, trí nhớ

| Thành phần | Ghi chú |
|---|---|
| `context_builder.py`, `persona_loader.py` | **Nội dung bảo vệ** (CON-001): giữ nguyên văn, test hash file ở `tests/unit/security/test_persona_contract.py`. Đây là persona v1 |
| `persona_v2.py` | Persona v2 (chủ dự án duyệt 04/11): lõi nguyên văn từ v1 (test so từng dòng, hash nội dung) + quy tắc "anh" là Senpai, ngọt ngào theo độ thân thiết, ranh giới an toàn, quy tắc từng làn. Chỉ runtime v2 dùng |
| `chisa_voice.py` | Câu cố định do server viết theo giọng Chisa (PER-005): abstain, khung trích dẫn, lỗi, từ chối an toàn |
| RESONA | `emotion_engine.py`, `state_manager.py`: 8 chiều cảm xúc, mức Trust/Attachment, chỉ thị hành vi đưa vào prompt. Avatar 3D trên web đọc `emotions`/`mood_valence` của `turn.completed`; sửa chiều cảm xúc, ngưỡng tâm trạng hay payload thì đọc [`design/avatar-resona-contract.md`](design/avatar-resona-contract.md) |
| Trí nhớ | Core memory (Postgres, sửa tay qua `/api/v2/me/memory/core`); recall từ Qdrant `memories`. Thành viên bật mặc định (365 ngày, SRS v2.3.2), tắt thì xoá; khách luôn tắt (`resolve_memory_policy`). Reflection hằng tuần (MEM-010) bật mặc định (`MEMORY_REFLECTION_ENABLED=true`). `/memory` trên Discord tách theo (Discord ID, guild) và chọn lời cho máy chủ hay tin nhắn riêng |

Xưng hô bất biến: Chisa xưng "Em", gọi người dùng "Senpai" (PER-003).

## 10. Dữ liệu

- **Postgres** (đầu migration `14152f92fab2`; nguồn đúng là `tests/unit/test_db01_schema_ownership.py`): tài khoản và phiên (`accounts`, `account_identities`, `auth_sessions`, `account_tokens`, `users`); hội thoại v1 (`conversations`, `messages`); v2 (`threads`, `thread_turns`, `thread_summaries`, `core_memory`); cảm xúc (`emotion_state`); quyền riêng tư (`user_privacy_preferences`, `erasure_jobs`); hàng đợi (`durable_background_jobs`); ingestion (`wiki_*`, `ingestion_sources`…); tri thức có cấu trúc (`kb_*`); legacy (`pipeline_jobs`, `chunk_state`, `entities`…).
- **Qdrant:** `lore_canon__<version>`, `lore_dialogue__<version>`, `memories`, `guild_memories`, `image_memories`.
- **Redis:** rate limit, quota, cache bản dịch và trạng thái.
- **Đĩa:** `data/ingestion/` (bronze, silver, gold, vectors, images, reports); `.dev/` cho dữ liệu dev và kết quả đo.
- **Xoá dữ liệu:** xoá trí nhớ hoặc rút consent sẽ xoá cả thread và core memory v2 (`clear_user_memory.py`, `memory_policy.py`).

## 11. API và kênh

| Nhóm | Đường dẫn |
|---|---|
| Auth (v1, dùng chung) | `/api/v1/auth/*`: register, login, verify-email, password, Google/Discord OAuth, anonymous-session, guest-transfer (IAM-008), refresh, logout, capabilities |
| Chat v1 (không gắn mặc định) | `/api/v1/chat`, `/chat/stream`, `/chat/history/{id}`, `/chat/emotions/{id}`, `/chat/clear/{id}`, memory-consent |
| Cộng đồng v1 (không gắn mặc định) | `/api/v1/community/chat`, `/community/clear/{guild}` |
| Ingestion admin | `sources` (dưới `/api/v1`) |
| v2 | `POST /api/v2/chat/turns` (SSE), `/api/v2/threads[/{id}][/turns]`, `/api/v2/me/memory/core` |

Sự kiện SSE v2: `turn.started` → `evidence.added`… → `token`… → `turn.completed` hoặc `turn.failed`. Hợp đồng OpenAPI ở `docs/api/openapi.json` (CI kiểm drift; xuất lại bằng `PYTHONPATH=. python scripts/ci/export_openapi.py`).

**Discord:** bot ký workload JWT bằng `CORE_RAG_WORKLOAD_JWT_SECRET`; principal `kind=workload` không bị coi là khách. Kênh "community" dùng luồng cộng đồng v1 (transcript, topic summary, ambient mood). Không có allowlist guild trong beta; giới hạn nằm ở quota và ranh giới của Core.

## 12. Bảo mật và quyền riêng tư

- Principal có `source` (web/discord), `kind` (user/workload), `authentication` (anonymous/account/workload) và scope.
- Rate limit theo principal và route (gom path parameter để không tạo khoá mới); admission quota theo ngày; giới hạn kích thước body.
- Che PII trước mọi provider; injection guard trên tin nhắn và lịch sử; prompt-leakage guard trên đầu ra.
- Không có secret trong repo (gitleaks trong CI quét cả lịch sử commit của PR).
- Telemetry không chứa nội dung prompt hay câu trả lời (MON-013).

## 13. Vận hành và giám sát

- Compose production: `postgres`, `redis`, `qdrant`, `inference`, `model-warmup`, `app`, `worker`, `discord`, `web` (image Caddy: phục vụ SPA, TLS và reverse proxy `/api` tới `app`), `otel-collector`, `docker-socket-proxy`, `migrate`. Giới hạn RAM tổng khoảng 6,4 GB (CON-003, `scripts/ci/check_ram_budget.py`).
- Giám sát: OTEL → collector; alert và SLO ở `deploy/observability/`; mỗi alert phải có runbook ở `docs/runbooks/` (CI kiểm). Nhãn route bị giới hạn bởi danh sách `_ROUTES` trong `app/infrastructure/observability/otel.py`: route mới phải thêm vào đó, nếu không sẽ thành `other`.
- Env: `make env` (`scripts/sync_env.py`) đồng bộ `.env`, `discord/.env`, `frontend/.env` với file mẫu; luôn hiện kế hoạch và hỏi trước khi ghi; `--tidy`, `--generate-secrets`, `--dry-run`, `--yes`, `--only`. Mọi trường `Settings` phải có trong `.env.example` (test kiểm).
- Dev: `make dev-start|dev-status|dev-stop` (Makefile là cổng vào duy nhất; `make help`) (Postgres, Redis, Qdrant, inference, backend, worker, frontend). **Backend dev không tự nạp lại code**: sửa code xong phải `stop` rồi `start`.

## 14. Đánh giá và cổng chất lượng

| Công cụ | Dùng để |
|---|---|
| `python -m evals run --base-url URL --api v2 --output DIR` | Chấm golden (`data/evaluations/golden_v2/golden_v2.yaml`, `golden-v2.7`, 202 case, 37 ca mới chưa xác nhận; xem [thiết kế](evaluation/golden-v2.7-design.md)) qua HTTP |
| `python -m evals.judge REPORT.json` | QUAL-001/002 bằng LLM judge; claim nghiêm trọng phải đọc tay |
| `python -m evals.persona run/score/compare` | 33 kịch bản persona, rubric, bản so sánh trước/sau |
| `python -m evals.retrieval --version V --gate` | Retrieval gate không tốn LLM (Hit@5, MRR@10) |

Chạy eval cần stack dev với `CHAT_V2_ENABLED=true KNOWLEDGE_CORPUS_VERSION=<v>` và nới rate limit, quota **chỉ ở dev**. Golden chỉ được sửa nhãn khi chủ dự án duyệt, và phải nâng `dataset_version`. Kết quả mỗi lần chạy dao động; so theo từng case và giữ JSON ở `.dev/`. Chi phí đo thực tế rất thấp: pha persona 99 mẫu kèm chấm tốn khoảng 0,03 USD trên DeepSeek.

## 15. Quy trình phát triển

- Nhánh từ `HBC` (không có `develop`; `freeze/chisa-v1` đóng băng). Conventional Commits tiếng Anh, có `Refs: <mã yêu cầu>`.
- Mỗi tính năng: test + báo cáo bàn giao trong cùng PR (STD-DOC-007).
- CI: `changed-lines-lint`, `convention-gates`, `web-client-tests`, `discord-bot-tests`, `secret-scan`, `isolated-verification` (`make test-isolated`: unit, mypy, import-linter, OpenAPI, cùng Postgres/Redis/Qdrant tạm).
- Trước khi đẩy: `git add` file mới, rồi chạy `GITHUB_BASE_REF=HBC python scripts/ruff_changed_lines.py` và `scripts/ruff_debt_ratchet.py`; `make lint` chạy đúng các bước lint của CI (changed-lines, ratchet, import-linter); `make test-isolated` thì không.
- Không ghi đè lịch sử nhánh đã đẩy (amend, force-push) khi chưa được chủ dự án cho phép.

## 16. Bẫy đã gặp

| Bẫy | Cách tránh |
|---|---|
| So khớp tiếng Việt sau khi bỏ dấu làm "mẹ/tổ" khớp đại từ, "muộn" khớp "muốn" | Giữ dấu khi so khớp từ khoá |
| `pageprops` của Fandom chứa `<!--IWLINK n-->` thay cho link interwiki | Cleaner lấy giá trị từ DOM (`silver-14`) |
| Embedding một mình không phân biệt được claim bị đổi tên hay phủ định | Kiểm nguyên văn tên, số, phủ định trước |
| Backend dev không tự nạp lại code | Khởi động lại stack trước khi đo |
| File ghi bằng LF trên Windows làm Git báo sửa đổi | Giữ CRLF như bản gốc |
| Chuỗi giống khoá trong workflow hay test làm gitleaks đỏ cả PR | Sinh giá trị lúc chạy |
| Golden dao động giữa các lần chạy | Hỏi lại nhiều lần trước khi kết luận |
| Scope commit có dấu phẩy (`fix(agent,memory)`) làm đỏ convention-gates | Mỗi commit một scope |
| Trong chuỗi YAML nháy kép, `\b` bị hiểu thành ký tự backspace | Viết `\\b` |
| Code v2 import nhầm module v1 | `tests/unit/test_v2_isolated_from_v1.py` chặn; tra `impact` bằng GitNexus trước khi xoá v1 |

## 17. Việc mở chính

Cập nhật 07/12/2026.

- **Khảo sát lần 2 (25/12/2026, đã merge #193–#218):** việc còn lại và đề xuất (xoá tài khoản web, xuất dữ liệu, các lỗ hổng PII còn lại, đo có phí, nợ code) ghi ở [`handover/2026-12-25_refactor_khao-sat-lan-2.md`](handover/2026-12-25_refactor_khao-sat-lan-2.md) mục 7.

- **Cổng R2 (nợ kỹ thuật, chủ dự án hoãn 01/12/2026):** chưa có lượt đo hợp lệ. Hai lượt 15/11 và 17/11 chạy khi key Jina hết số dư (403 `AUTHZ_INSUFFICIENT_BALANCE`), nên rerank rơi về thứ tự gộp. Đo dev, holdout và judge đúng một lần khi key Jina còn số dư; `python -m evals run` giờ dừng sớm nếu reranker hết tiền (#116). Holdout 0,97 (15/11) vẫn dùng được; `lore-226` là lỗi truy hồi đã biết.
- **R3 còn thiếu:** thông báo cấp/thu hồi vai trò (ROLE-005, cần email), mã QR cho TOTP, allowlist Caddy cho Admin (cần VPS). MFA, phiên Admin, audit, Admin Console, đăng nhập và `/link` Discord đã xong (#112–#122). Ký ức cá nhân trên Discord tách theo (Discord ID, guild) (#125).
- **Nợ kỹ thuật vì chưa có VPS và tên miền** (chủ dự án chưa thuê, 17/11/2026):
  - PERF-003 (TTFT) và mọi số đo hiệu năng, RAM trên Linux (CAP-001).
  - Đăng nhập Discord OAuth: cần redirect `https://<tên miền>/api/v1/auth/discord/callback` trong Discord Developer Portal và ba biến `DISCORD_OAUTH_*`. Code đã có, đang tắt.
  - Google OAuth trên môi trường thật: redirect phải là HTTPS trên tên miền.
  - Ảnh thực thể trong Discord embed (KNW-010): cần URL gốc công khai cho link ảnh đã ký.
  - Email thật: xác minh email, khôi phục mật khẩu, thông báo vai trò (ROLE-005) cần tên miền gửi thư.
  - Giám sát hosted (OTEL M0), sao lưu và diễn tập rollback trên server.
- **Nợ đo lường (chủ dự án hoãn, 03/12/2026):** code đã có nhưng chưa đo, chỉ chạy khi chủ dự án duyệt vì tốn tiền hoặc cần VPS:
  - Cổng R2: QUAL-001…004 trên golden v2.6 và judge, khi key Jina còn số dư.
  - Cổng R4: QUAL-007 (chất lượng Agentic), CAP-001 (RAM, tải), COST-002 (chi phí thật mỗi lượt Agentic so với trần $0,01).
  - ASM-001: DeepSeek gọi công cụ khi bật thinking, chạy thật một lần.
  - AGT-012: load test "Agentic bão hoà không làm p95 của Advanced tăng quá 10%"; TTL lease 180 s chưa dựa trên số đo.
  - AGT-008: planner có hỏi lại đúng lúc không; `web_search` có được gọi đúng câu không (cần LLM thật).
  - Reranker L12 cục bộ: Recall@5, MRR, độ trễ p50 trên golden của Chisa (số 86,6% và +1,5 s là của Elden Ring).
  - R5: QUAL-008 (trí nhớ nhiều phiên), retrieval trên corpus Tier B và eval entity linking có/không alias Hán-Việt (KNW-009, E9).
- **Nợ khác:** `rarity` trống vì giá trị là ảnh; nhãn infobox dễ đọc (#90) chỉ có hiệu lực khi phát hành corpus mới; provider LLM dự phòng ở backlog BL-003.
- **R4 Agentic:** đã có registry công cụ (#118), vòng lặp plan-act-check trên LangGraph (#124), và trong #127: trần chi phí, metric `chisa.agent.*`, sự kiện `agent.step`, bulkhead theo process, công cụ `expand_context`, `recall_memory`, `web_search` (gọi theo nhu cầu, tắt cho lore, kết quả web là ngữ cảnh không tin cậy, không bao giờ là trích dẫn lore), interrupt và resume bằng `ask_user` (AGT-008, checkpoint Redis có TTL), lệnh `/mode` và trần chế độ theo kênh (MODE-009). Persona v2.1 coi dữ liệu web là không tin cậy (chủ dự án duyệt 03/12). Bulkhead toàn cục qua Redis (AGT-012, lease có TTL, tắt khi `AGENT_MAX_CONCURRENT_TURNS_GLOBAL=0`) và chuỗi reranker dự phòng Jina → L12 → thứ tự gộp (`RERANKER_FALLBACK=local`) cũng đã có, chưa đo. ASM-001 (DeepSeek gọi công cụ khi bật thinking) chưa chạy thật. Bài học từ Elden Ring: `docs/research/elden-ring-agentic-lessons.md` mục 8.
- **Reranker local (code đã có 03/12/2026, chưa đo):** dùng L12 (`Xenova/ms-marco-MiniLM-L-12-v2`) qua adapter FastEmbed có sẵn làm dự phòng khi Jina hết tiền hoặc quá hạn: Jina → L12 → RRF. Chưa đo trên Chisa. Chi tiết: `docs/research/elden-ring-agentic-lessons.md` mục 9.
- **Backlog công cụ (sau R4):** `set_conditions` và khuôn bảng so sánh cho Composer, đi cùng BL-001/002; `run_python` chỉ khi có ADR sandbox. Mục 10 của báo cáo trên.
- **R5 (đã merge #128):** nền tảng trí nhớ (văn bản ở Postgres, Qdrant dựng lại được), fact có thời hạn hiệu lực, API và cài đặt web, `/memory` Discord, mặc định bật cho thành viên, reflection hằng tuần, Tier B vào corpus `2026.12.04-1`. Chưa làm hoặc chưa đo: KNW-009, golden v2 cho quest, NPC, echo, weapon, retrieval trên corpus mới. Chủ dự án chưa quyết có bật `MEMORY_REFLECTION_ENABLED` ở môi trường thật.
- **R6 (đang làm):** xong P1–P5, R6-01…R6-04, che PII ở gateway, `/clear` guild v2, xoá thread khách quá 30 ngày (SEC-DATA-003). ADR-0006/CONV-006: `thread_turns` là kho tin nhắn duy nhất, `messages`/`conversations` v1 sẽ bị xoá ở R6-12 (chỉ lùi bằng restore). Còn R6-05a…R6-14 theo [`design/r6-v1-removal-plan.md`](design/r6-v1-removal-plan.md). Nợ: vision thật qua gateway chưa chạy, KNW-009 cần eval E9 trước khi bật.

## 18. Thuật ngữ

| Từ | Nghĩa |
|---|---|
| Senpai | Cách Chisa gọi mọi người dùng |
| Chía-con | Vai trò được dùng Agentic RAG |
| Làn (lane) | Đường xử lý trong một lượt: companion hoặc advanced (sau này thêm agentic) |
| Abstain | Chisa từ chối trả lời vì thiếu bằng chứng; là câu trả lời đúng khi nguồn không có |
| Grounding | Mỗi dữ kiện trong câu trả lời phải bám một trích dẫn nguyên văn |
| RESONA | Hệ cảm xúc 8 chiều tất định của Chisa |
| Tier A / B | Phạm vi trang wiki: A là cốt lõi (khoảng 1.054 trang), B là mở rộng (R5) |
| Bronze / silver / gold | Ba tầng dữ liệu ingestion: thô, đã làm sạch, đã đóng gói thành corpus |
