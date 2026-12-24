# Pre-refactor survey — 2026-12-25

Code surveyed: commit `2423038` (`chore/release-v2.0.0`, same code as `HBC`). Read-only survey; no source, test or config file was changed.

## 1. Tóm tắt cho Sếp

Sếp ơi, em đã rà toàn bộ codebase để chuẩn bị refactor. Kết luận chính:

- **Lõi v2 khá sạch.** Lớp domain/application được import-linter giữ đúng (5/5 contract đạt), mypy sạch, phần lớn hàm phức tạp quá 10 nằm ở code v1 sắp xoá. Nợ lớn nhất của v2 là kích thước: `chat_turns.py` 1.697 dòng, `AdvancedTurnService` có 27 tham số khởi tạo và khoảng 60 phương thức (GitNexus: 34 chỗ gọi trực tiếp, 90 chỗ bị ảnh hưởng, rủi ro CRITICAL).
- **Lỗi logic thật, cần PR sửa riêng kèm test tái hiện:**
  1. **Kênh Private trên Discord không cô lập ký ức** (Sếp đã duyệt hướng sửa ngày 11/12, chưa làm). Đã xác nhận trong code: bot chỉ đổi khoá người dùng cục bộ, còn mọi lời gọi Core vẫn gửi guild ID thật.
  2. **Hoàn quota sai:** một lượt đã lưu vẫn bị hoàn quota nếu lỗi xảy ra sau khi lưu, trái với chính docstring của `_QuotaCharge`.
  3. **Hạn 30 giây của lượt Advanced viết cứng.** Vì vậy tăng `LLM_REQUEST_DEADLINE_SECONDS` lên 180 (việc đang chờ Sếp duyệt trong bàn giao 11/12) **không** kéo dài được lượt Advanced. Đây là bẫy đo lường.
  4. Tên biến môi trường API v2 ở web lệch nhau giữa hai file.
- **Tài liệu lệch code:** bàn giao 11/12 ghi không khí phòng (ambient) "khoá theo (guild, kênh)". Thực tế code khoá ambient **theo guild**, chỉ topic summary và transcript theo kênh. Điều này ảnh hưởng trực tiếp tới thiết kế "cảm xúc chung theo server" sắp làm. Ngoài ra nhiều chỗ trích ADR-0010 cho việc tắt v1/bật cờ v2, trong khi ADR-0010 nói về ranh giới thân mật.
- **Hai file persona `context_builder.py`, `persona_loader.py` bị khoá theo hash git của cả file.** Sửa bất kỳ byte nào, kể cả xoá import thừa, cũng làm test đỏ. Vì vậy "sửa code xung quanh" ở hai file này cần Sếp duyệt cập nhật hash.
- **Kế hoạch:** 18 gói việc cho Sonnet, chia 3 đợt. Các gói trong cùng một đợt không có file nào chung. Đợt 1 có 10 gói nhỏ, rủi ro thấp. Đợt 2 tách các module lớn. Đợt 3 đụng RESONA và gom test.
- **Cần Sếp quyết:** mục 5.2 (8 câu hỏi).

### Health score per area (0–10)

| Area | Score | Why |
|---|---|---|
| v2 chat runtime (`chat_turns`, `chat_v2`) | 6 | Correct and well commented, but one god class, wide constructor, flag branches |
| Knowledge / retrieval v2 (`domain/services/knowledge`) | 7 | Small modules, deterministic; keyword/regex triage is the main debt |
| RESONA (`emotion_engine`, `resona/`, `state_manager`) | 5.5 | Duplicated helpers, flag plumbing in 3 places, `update` complexity 47, directive id parsed from prompt text |
| LLM gateway and adapters | 6.5 | Gateway solid; adapters classify errors by substring, string error codes |
| Composition root and config | 4.5 | 1.199-line `dependencies.py` inside `application`, dead getters, unused settings, hardcoded thresholds |
| Infrastructure (Qdrant, Redis) | 5 | 1.382-line `qdrant_service.py`, Redis keys built in several places |
| Security / IAM | 7.5 | Only sampled; nothing new found besides the Discord scope bug |
| Ingestion v2 | 7.5 | Only sampled; clean after R6-09 |
| Interface routes | 6 | Duplicated error helpers, mixed `detail` shapes, `Any` at seams |
| Discord bot | 5 | Real privacy bug, 14 copy-pasted Core calls, slash/prefix flows duplicated |
| Web frontend | 5.5 | 1.130-line `App.jsx` with v1 branches, env-name drift |
| Tests | 6.5 | Good coverage of v2; test doubles copy-pasted; 26 v1-era root tests |
| v1 legacy (kept for rollback) | 2 | Expected; tracked by `docs/design/r6-v1-removal-plan.md` |

### Top 10 risks

1. **R-001** Discord Private channels share memory and emotion with the rest of the guild (privacy promise broken).
2. **R-060** `AdvancedTurnService` is the single hub of every turn: any change ripples through 90 symbols.
3. **R-003** The Advanced turn deadline is hardcoded at 30 s and silently wins over `LLM_REQUEST_DEADLINE_SECONDS`, so the planned golden run at 180 s will still time out at 30 s.
4. **R-050** The shared-server-mood design starts from a wrong premise in the handover (ambient is already per guild).
5. **R-002** Quota refunded for stored turns.
6. **R-064** `app.shared` imports infrastructure and config, so domain modules depend on settings and OpenTelemetry without the import-linter noticing.
7. **R-011/R-010** RESONA flags are wired by hand into three classes with defaults that disagree with `settings.py`. The emotion mutation is also written twice. A new RESONA flag can easily be wired in one place and missed in another.
8. **R-062** `qdrant_service.py` mixes alias lifecycle, memory CRUD and v1 lore search; the owner already listed this split as refactor round 2.
9. **R-047** ADR-0008 §8 still says the ADV flags default off until measured, while settings turn them on. Documented decisions and code disagree.
10. **R-055** Lane and web triage rely on large keyword/regex lists (`cues.py`, `lane_router.py`), which the owner no longer accepts for new work. A structural replacement needs SRS approval and an eval.

## 2. Method and coverage

**Rules read in full:** `docs/CONTRIBUTING.md`, `docs/knowledge-map.md`, SRS §3.5.3 and §14 (all tables), ADR-0001…0010 (decision sections, full text of 0008 and 0010 change notes), `docs/design/r6-v1-removal-plan.md` §3–5, handover `2026-12-11_session-handover.md`, `2026-12-11_flags-v2-default.md`, `pyproject.toml` (ruff, mypy, import-linter), `Makefile` lint targets. Other design docs and older handovers were skimmed by heading.

**Tools run (read-only):**

| Tool | Result |
|---|---|
| `lint-imports` | 5 contracts kept, 524 files |
| `mypy app evals` (project config, non-strict) | no issues in 505 files |
| `ruff --select C901` (isolated) | 44 functions over 10; 40 of them in v1 or ingestion/ops code |
| `ruff --select BLE001,S110,ERA001,F401,PLW0603,T201,…` | 113 blind excepts (most carry a justified `noqa`), 14 `try/except/pass`, 20 unused imports, 1 commented-out line |
| grep for banners, Vietnamese comments, emoji, `os.getenv`, naive `datetime.now()`, `type: ignore` (12), `Any` (513), `cast(` (23) | counts quoted per finding |
| settings vs `.env.example` diff, settings field reference scan | 6 settings never read |
| module import scan (script in scratchpad) | modules in `app/` never imported by production code |

**GitNexus (index of `2423038`):**

- `cypher`: functions in `app/` with no inbound CALLS/IMPORTS/USES. FastAPI routes and `Depends` targets show up as false positives; every candidate was confirmed with grep.
- `cypher`: duplicate function names across files (30 groups, each reviewed).
- `cypher`: classes with no inbound edges. **Unreliable for Python**, because class imports are not linked, so it was used only as a hint.
- `impact`: `AdvancedTurnService` (34 direct / 90 total, CRITICAL), `QdrantService` (12 / 36, MEDIUM), `EmotionEngine` (11 / 38, MEDIUM).

**Read closely:** `app/application/chat_turns.py` (lines 159–1697), `app/interface/api/routes/chat_v2.py` (200–500), `_build_chat_turn_runtime` in `dependencies.py`, `turn_commit.py`, `personal_context.py`, `community_context.py`, `community_state_store.py` (key layout), `turn_appraisal.py`, `cues.py`, `lane_router.py`, `resona/mood.py` (directive key), `resona/turn_update.py` (flags), `main.py`, Discord `coreRagClient.js`, `ask.js`, `messageCreate.js`.

**Sampled only:** LLM adapters and gateway, `qdrant_service.py` (outline and callers), routes for auth and admin, frontend `App.jsx`/`adminApi.js`, test doubles, scripts.

**Not covered:** `evals/` beyond structure (two unmerged branches rewrite it), ingestion internals, Alembic, auth/MFA internals, frontend components, deploy configs.

## 3. Findings

Legend: **BP** = behaviour-preserving (yes, or no → separate bug PR with a failing test first). **Owner** = needs owner approval (persona, SRS/ADR, security gate, public API text). Locations exist at `2423038`.

### 3.1 Bugs and async correctness (separate PRs, failing test first)

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-001 | bug | high | `discord/src/events/messageCreate.js:134-142`; `discord/src/commands/ask.js:183,293`; `discord/src/services/coreRagClient.js:182-505` | Private mode sets `resolvedGuildId = CHANNEL_<id>` only for the local `ensureDiscordUser` row; `ask`/`askCommunity`/`/memory`/`/clear` all call Core with `guildId: message.guildId`, and every `createWorkloadToken` uses `tenantId: guildId`. Core keys memory by (Discord ID, guild) | One `resolveMemoryScope({channelSetting, guildId, channelId, isDM})` (Private → channel, Semi-Private/Community → guild, DM → DM), used by every Core call; test that two modes in one guild never share scope | no | 14 Core call sites, 5 bot files, `discord/test` | M | direction approved 11/12; ask about existing private-channel data already stored under the guild |
| R-002 | bug | medium | `app/interface/api/routes/chat_v2.py:398-410` | Both `except` branches call `charge.refund()` unconditionally; `_QuotaCharge` docstring (`:203`) says "never once the turn is stored". An error after the `token` events (e.g. in `_completed`) refunds a stored, charged turn | Use `refund_unless_kept()` in the two error branches; test: raise after first token, assert no refund | no | 1 route | S | — |
| R-003 | hardcode | medium | `app/application/chat_turns.py:170,833`; `app/application/llm_gateway.py:764-768`; `app/domain/interfaces/llm_provider.py:92-93` | `new_advanced_budget(ADVANCED_DEADLINE_SECONDS=30.0)` sets `deadline_at`; the gateway only applies `request_deadline_seconds` when `deadline_at is None`, so `LLM_REQUEST_DEADLINE_SECONDS` cannot extend an Advanced turn | Constructor parameter `advanced_deadline_seconds` (default 30.0, behaviour kept), then a setting `ADV_TURN_DEADLINE_SECONDS=30` wired in the composition root and `.env.example` | yes | `AdvancedTurnService` ctor | S | update the handover plan that assumes 180 s works |
| R-004 | bug | low | `frontend/src/adminApi.js:5` vs `frontend/src/App.jsx:88` | `VITE_API_BASE_URL_V2` vs `VITE_API_V2_BASE_URL`; neither is in `frontend/.env.example` | One `frontend/src/config.js` exporting `API_V1_BASE`/`API_V2_BASE` from a single documented name; add to `.env.example` | no (only when set) | 2 files | S | — |
| R-005 | bug | low | `discord/src/services/coreRagClient.js:265-281` | `askCommunity` falls back to `/api/v1/community/chat` when `discordUserId` is falsy; that route is unmounted (`main.py:50`). Callers always pass an id, so the bug is latent | Throw on missing `discordUserId` under v2; v1 branch goes with R6-05c | no | 1 method | S | — |
| R-006 | async | low | `app/interface/api/routes/chat_v2.py:460-475` | `service.serve()` reads the image file synchronously in an async route; `/uploads` (`:486`) wraps the same work in `asyncio.to_thread` | `await asyncio.to_thread(service.serve, …)` | yes | 1 route | S | — |
| R-007 | async | low | `app/application/chat_turns.py:1066-1070` | Agent task is `cancel()`ed in `finally` but never awaited, unlike `run` (`:629-631`) and `_run_decided` (`:740`) | `await asyncio.gather(task, return_exceptions=True)` after cancel; test with a cancelled consumer | yes | 1 method | S | — |

### 3.2 Duplication

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-010 | duplicate | medium | `app/infrastructure/knowledge/personal_context.py:157-174`; `app/infrastructure/database/repositories/turn_commit.py:105-120`; `app/application/chat_turns.py:1268-1289` | Same read-mutate-apply of emotion in two classes; the non-atomic fallback in `_save` runs only when `commit is None`, but production always wires `PostgresTurnCommit` (`dependencies.py:1035`) | Remove the fallback and `IPersonalContext.apply_sentiment` once the tests that use it (6 files) move to a fake `ITurnCommit` | yes | 1 port, 2 adapters, 6 test files | M | — |
| R-011 | duplicate | medium | `app/application/dependencies.py:977-990,1035-1042`; `app/domain/services/resona/turn_update.py:36-42`; `personal_context.py:53-67`; `turn_commit.py:55-61` | Four RESONA flags passed as loose bools to 3 constructors; `TurnFlags` defaults are `False` while `settings.py:240-249` defaults are `True` | One `ResonaFlags` value object built once from settings and injected; constructor defaults stay as they are, so tests keep their behaviour | yes | 3 classes + wiring | M | — |
| R-012 | duplicate | medium | `app/infrastructure/cache/redis/community_context.py:33`; `community_state_store.py:119`; `app/application/usecases/clear_community_memory.py:88`; `app/domain/services/chat_pipeline/stages/initialization_stage.py:90` (v1) | `f"chisa:guild:{guild_id}:ambient_mood"` built in 4 places; same for channel prefix | One `community_keys.py` (STD-DATA-006) used by all v2 sites; leave v1 stage to R6 | yes | 3 v2 files | S | — |
| R-014 | duplicate | low | `resona/mood.py:72`, `resona/relationship.py:124`, `resona/turn_update.py:69`; `resona/appraisal.py:183` | Three identical clamps; the `appraisal.py` one is symmetric (`±limit`) under the same name | `resona/bounds.py: clamp(value, low, high)`; rename the symmetric one `clamp_magnitude` | yes | 4 files | S | — |
| R-015 | duplicate | low | `app/domain/services/emotion_labeller.py:69`; `app/domain/services/agent_runtime/scratchpad.py:30` | Same `_fence` escaping for untrusted text (STD-AI-009) | One `guardrails/fencing.py: escape_fence()` | yes | 2 files | S | — |
| R-016 | duplicate | low | `app/application/chat_turns.py:343`; `app/infrastructure/background/thread_memory_handler.py:85` | Same turns→chat-messages conversion | Domain helper on `TurnRecord`-like protocol (`question`, `answer`) | yes | 2 files | S | — |
| R-017 | duplicate | low | `routes/auth.py:135` & `routes/admin_session.py:65` (`_require_client_header`); `admin_session.py:61`, `admin_mfa.py:57`, `admin_roles.py:74` (`_error`); `chat_v2.py:319` & `guild_memory_v2.py:40` (`_enabled`); `chat_v2.py:294`, `guild_memory_v2.py:45`, `dependencies/security.py:110` (`_denied`) | Copy-pasted HTTP error helpers, with mixed `detail` shapes (`"Access denied"` vs `{"code": …}`) | `app/interface/api/dependencies/errors.py` with the existing shapes kept per call site; RFC 9457 unification (STD-API-003) is a later API change | yes | 7 route files | S | — |
| R-018 | duplicate | low | `app/domain/services/core_memory_consolidator.py:209,223`; `app/domain/services/memory_reflection.py:97,113,122` | Parallel `_describe`/`_parse`/string-list helpers for the same proposal shape | Shared `memory/proposal_parsing.py` | yes | 2 files | S | — |
| R-019 | duplicate | medium | `discord/src/commands/ask.js:162-185` vs `:271-296`; `discord/src/commands/clear.js:146-150` vs `:357-361`, `:235` vs `:447` | Slash and prefix flows copy the same branches; magic `15` recent messages (`ask.js:34,165,274`) | Normalise interaction/message into one context object and run one flow; `RECENT_CHANNEL_MESSAGES` constant | yes | 2 commands + tests | M | — |
| R-020 | duplicate | medium | `discord/src/services/coreRagClient.js:182,225,282,312,330,346,372,391,410,435,483,505` | 12 near-identical "mint token, `requestJson`, map payload" blocks | `#callCore({path, method, scopes, scope, body})`; the seam R-001 needs | yes | 1 file, all commands | M | — |
| R-021 | duplicate | low | `app/application/dependencies.py:958/1001` (canon index), `:970/996` (dialogue index), `:968/994` (`StructuredTools`) | Same adapters built twice per runtime | Build once, reuse | yes | 1 function | S | — |
| R-022 | duplicate | medium | `app/infrastructure/llm/adapters/gemini.py:37-50`; `groq.py:32-45`; `deepseek.py`; `app/application/llm_gateway.py:867-876` | Error class chosen by substring (`"429" in str(error)`), error codes are free strings (`"AUTH_CONFIG"`, `"PROVIDER_5XX"`) matched in the gateway | `LLMErrorCode` StrEnum in domain; adapters map typed SDK status codes first, substring fallback in one shared helper; table test pins current mapping | yes | 3 adapters + gateway | M | — |

### 3.3 Dead code (production; v1 paths are in §3.8)

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-030 | dead | low | `app/application/dependencies.py:1189-1199` | `get_vector_store`, `get_entity_resolver`, `get_embedder`: 0 references in app/tests/evals/scripts | Delete | yes | none | S | — |
| R-031 | dead | low | `app/infrastructure/security/role_audit_log.py:14` | `LoggingRoleAuditSink` never imported; replaced by `postgres_role_audit.py` | Delete module | yes | none | S | — |
| R-032 | dead | low | `app/config/settings.py:40,101,109,145,152,370` | `APP_DEBUG`, `GEMINI_TIMEOUT`, `DEEPSEEK_TIMEOUT`, `OPENAI_API_KEY`, `INTENT_SEMANTIC_THRESHOLD`, `PROMPT_CHARS_PER_TOKEN` never read (`extra="ignore"`, so removal is safe) | Delete with `.env.example` lines (sync test enforces parity) | yes | settings, env sample | S | — |
| R-033 | dead | low | `app/application/chat_turns.py:1480-1481` | `_companion(recalled=…, web=…)` never passed; sole caller `:1021` | Drop parameters | yes | 1 method | S | — |
| R-034 | dead | low | `app/application/chat_turns.py:931-949` | `_compose_grounded` only forwards to `_compose` | Inline | yes | 1 call | S | — |
| R-035 | dead | low | `app/application/chat_turns.py:280`; set at `chat_v2.py:379` | `TurnRequest.is_ephemeral_reference` never read in v2 ("accepted for v1 parity") | Drop the domain field; keep the HTTP body field (OpenAPI unchanged) | yes | 1 field | S | — |
| R-036 | dead | low | `app/infrastructure/vector/qdrant/qdrant_service.py:1078,1304` | `delete_lore_by_page`, `upsert_lore`: no production caller after R6-09 (tests only) | Delete with the tests that only exercise them | yes | 3 test files | S | — |
| R-037 | dead | low | 20 F401 hits, e.g. `domain/entities/image_memory.py:8`, `domain/entities/user.py:1`, `infrastructure/llm/adapters/gemini.py:3`, `groq.py:3`, `infrastructure/database/uow.py:2`; **`domain/services/persona_loader.py:2-3`** | Unused imports | `ruff --fix` on non-protected files; `persona_loader.py` is hash-frozen | yes | 13 files | S | yes for `persona_loader.py` |
| R-038 | dead | low | `scripts/test_genai.py`, `scripts/interactive_chat.py:14,47`, `scripts/watch_tokens.py:32-42` | Gemini SDK called directly at import; v1 `/api/v1/chat` (unmounted); reads v1 `messages` and prints content (PII to stdout) | Delete (or port `interactive_chat` to `/api/v2/chat/turns`) | yes | none | S | — |

### 3.4 Naming

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-013 | naming | low | `knowledge/composer.py:71` (`-> str`) vs `knowledge/context_packer.py:147` (`-> TrustTier`); `chat_turns.py:495` | Two public `tier_of` with different return types; `chat_turns` re-implements the composer's | Rename composer's to `tier_label` and reuse it in `chat_turns` | yes | 2 modules, 1 test | S | — |
| R-040 | naming | medium | `app/application/dependencies.py:977-989,1041`; `turn_commit.py:57`; `personal_context.py:56`; vs `chat_turns.py:580` | `appraisal` is a bool in 3 places and a `TurnAppraisal` object in the service | Bools become `appraisal_enabled` | yes | 3 ctors | S | — |
| R-041 | naming | low | `app/application/chat_turns.py:542` | `AdvancedTurnService` runs companion, Advanced and Agentic lanes | Rename `ChatTurnService` during R-060 (34 direct refs) | yes | 34 refs | S | — |
| R-042 | naming | low | `knowledge/lane_router.py:15` `CHISA`; `community_context.py:28` `BOT_NAME` | Same persona name, two constants | One constant in a domain persona-identity module | yes | 2 files | S | — |
| R-043 | naming | low | `app/shared/utils/logger.py` (38 importers) vs `app/infrastructure/logging/logger.py` (40 importers) | Two import paths for the same logger | Single path after R-064 | yes | 78 files (mechanical) | M | — |
| R-044 | naming | low | `app/main.py:162-163` | OpenAPI title/description "Production-grade AI Girlfriend backend" | Neutral description; regenerates `openapi.json` (text only) | yes | OpenAPI text | S | yes (public API text) |

### 3.5 Comments and docs (STD-PY-012, drift)

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-045 | comment | low | 125 banner lines: `config/settings.py` (24), `qdrant_service.py` (11), `shared/security/vision_security.py` (10), `cache/redis/redis_service.py` (9), `main.py` (8), `tool_router.py` (7, v1), `database/engine.py` (6), `state_manager.py` (6), `emotion_engine.py` (4)… | `# ── X ──` banners | Delete; keep a one-line *why* where the banner carried meaning | yes | ~25 files | S | `state_manager.py`: string-equality test |
| R-046 | comment | low | `emotion_engine.py:72-130`; `state_manager.py:311,341-379` | Vietnamese comments/docstring in code (STD-LANG-001) | Translate to concise English *why* | yes | 2 files | S | protected-adjacent: equality test of every directive string |
| R-047 | comment | medium | `app/main.py:49`; `config/settings.py:353`; `docs/knowledge-map.md:32,34`; ADR-0008 §8 | v1-off and v2-flags-on are attributed to ADR-0010 (emotion-gated boundaries); the decision is in handover `2026-12-11_flags-v2-default.md`; ADR-0008 still says flags default off until measured | Cite the real source; add a dated change note to ADR-0008 (or a new ADR) recording the 11/12 decision | yes | docs + 2 comments | S | yes (ADR) |
| R-048 | comment | low | `pyproject.toml:44,61` | "remove entries as the R2 runtime replaces these", "moves out in R2": R2 is done, the debt remains | Re-word with the real plan (R6-06b / R-061) | yes | 1 file | S | — |
| R-049 | comment | low | `app/main.py:102,110,120,200`; `qdrant_service.py:820`; `infrastructure/search/providers.py:207`; `routes/chat_v2.py:375` | `✓` in log messages; commented-out router line (ERA001); stale "Bot users keep … on v1" comment | Remove marks and dead line; fix comment | yes | 4 files | S | — |
| R-050 | comment | medium | `docs/handover/2026-12-11_session-handover.md:89`; `domain/services/community/ambient_manager.py:51-58` | Handover says ambient is keyed (guild, channel) and the docstring is wrong. Code: ambient key is `chisa:guild:{guild}:ambient_mood` (`community_state_store.py:119`, `community_context.py:33`); only buffer, count and topic summary are per channel. The docstring is right but is a 6-line essay | Append a dated correction to the handover (do not rewrite); shorten the docstring to one sentence. Feed into the shared-mood research brief | yes | docs | S | inform owner (affects shared-mood design) |

### 3.6 Hardcoding

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-055 | hardcode | medium | `domain/services/knowledge/cues.py:10-62`; `knowledge/lane_router.py:18-38`; `domain/services/remember_intent.py`; `community/transcript_formatter.py:77` | Semantic routing by large keyword/regex lists (theory, current events, acquisition, addressing, emoji prefixes) | Structural: rely on the understander output plus entity linker, and keep regex only as a no-LLM fallback with an eval (QUAL-006). Not a refactor | no | lane choice for every turn | L | yes (SRS MODE-008/ADV-002, eval) |
| R-056 | hardcode | low | `app/application/dependencies.py:833` | `RERANK_MIN_SCORES = {"jina": 0.20, "local": -0.5}` in the composition root | Settings per reranker provider (STD-AI-011 spirit), same defaults | yes | 1 site | S | — |
| R-057 | hardcode | low | `app/main.py:174-179` | Dev CORS origins inline | `CORS_DEV_ORIGINS` setting, same default | yes | 1 site | S | — |
| R-058 | hardcode | low | `discord/src/events/messageCreate.js:125` | Vietnamese prompt "Em hãy xem và phân tích bức ảnh này…" sent as the user message for an image-only post | Move to a bot text-constants module (STD-LANG-002) unchanged | yes | 1 site | S | wording stays; owner if it should change |
| R-059 | hardcode | low | `app/main.py:50` | `V1_CHAT_ROUTES_MOUNTED` is a module constant: v1 rollback needs a code change, while every other rollback is an env flag | Leave as is until v1 deletion (R6-06b); noted so nobody "fixes" it into a new flag | — | — | — | — |

### 3.7 Design, types, tests

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Blast radius | Effort | Owner |
|---|---|---|---|---|---|---|---|---|---|
| R-060 | design | high | `app/application/chat_turns.py` (1.697 lines; class `:542-1697`, ctor `:545-581`) | One class owns mode/bulkhead, guards, planning, web orchestration, the Agentic bridge, persistence, emotion, community, SSE events. GitNexus impact 34/90 CRITICAL | Keep `AdvancedTurnService` as the façade; move pure parts into `app/application/turns/`: `events.py` (constants, `_TurnStream`, event builders), `plan.py` (`_TurnPlan`, web-need rules), `web_gather.py`, `agentic.py`, `delivery.py` (`_deliver/_store/_save/_record/_completed`), `community.py`; group ctor args into `TurnServiceDeps`. Several stacked PRs, each ≤300 lines | yes | 34 direct refs, tests in `tests/unit/test_chat_turns.py` and 10+ others | L | — |
| R-061 | design | medium | `app/application/dependencies.py` (1.199 lines); `pyproject.toml:62` ignore | Composition root lives in `application`, needs a blanket `-> app.infrastructure.**` ignore (STD-ARC-005) | Move to `app/bootstrap/` after v1 `AppContainer.chat_engine` is deleted (R6-06b); split `_build_chat_turn_runtime` into knowledge / agent / persistence builders | yes | every route importing it | L | deferred (after R6-06b) |
| R-062 | design | medium | `app/infrastructure/vector/qdrant/qdrant_service.py` (1.382 lines) | Alias lifecycle (`:128-713`), payload indexes (`:714`), memory CRUD (`:836-1006`), guild memory (`:1007`), v1 lore search (`:1090-1303`) in one class | Split into `qdrant_aliases.py`, `qdrant_payload_indexes.py`, `qdrant_memories.py`, keep `QdrantService` as a thin façade (same public methods) | yes | 12 direct / 36 total | M | — (owner listed as round 2) |
| R-063 | design | medium | `app/interface/api/routes/chat_v2.py` (829 lines) | Turns, threads, preferences, memory items/facts, channel modes, images in one router | One router per resource under the same prefix; **`make openapi-check` must stay byte-identical** (keep include order, tags, operation ids) | yes | OpenAPI paths | M | — |
| R-064 | design | medium | `app/shared/utils/logger.py:1`, `shared/utils/background_tasks.py:13`, `shared/utils/maintenance_tasks.py:10`, `shared/security/vision_security.py:22-23`; `pyproject.toml:38-89` | `app.shared` imports infrastructure and config; 38 domain/application modules import the shared logger, so domain transitively loads `settings` and OpenTelemetry. Contracts pass because `app.shared`/`app.config` are outside them and `allow_indirect_imports = true` | `app/shared/logging.py` = `structlog.get_logger` only (configuration stays in infrastructure); point the logger `ignore_imports` entries at it and delete them; add a contract "app.shared imports no app layer" | yes | 78 importers (mechanical) | M | — |
| R-065 | design | low | `domain/services/context_budget_manager.py:265`; `context_builder.py:601` (frozen); v1: `tool_router.py`, `intent_classifier.py`, `rag/thinking_loop.py`, `attachment_manifest.py`, `llm_generation_stage.py` | Domain reads the global `settings` singleton | Inject values; v1 ones go with R6 | yes | 1 v2 file | S | `context_builder.py`: yes (hash) |
| R-066 | design | low | `pyproject.toml:79-83` | SDK contract forbids `openai`, `groq` only; `google.genai` (Gemini adapter) is not covered | Add `google.genai` to `forbidden_modules` | yes | CI only | S | — |
| R-067 | design | medium | `app/domain/services/emotion_engine.py:247` | `EmotionEngine.update`: complexity 47, 15+ parameters incl. 4 boolean flags; used by v2 via `resona/turn_update.py`, `ambient_manager.py:121` | Extract steps (stance base, archetype, synergy, clamp) behind the same signature; property tests first (STD-TEST-006 "Cảm xúc") | yes | 11 direct / 38 total | L | — |
| R-068 | design | low | `application/llm_gateway.py:325` (`stream`, 23), `:181` (`execute`, 13); `adapters/deepseek.py:270` (27), `:98` (25) | Long retry/fallback loops | Extract attempt/phase helpers; behaviour pinned by existing gateway tests | yes | gateway | M | — |
| R-069 | design | low | `frontend/src/App.jsx` (1.130 lines; `CHAT_V2` branches at `:87,464,465,601,683,724,745,747,773,809,825,873,895`) | God component carrying the v1 branch | Split after R6-05b removes `VITE_CHAT_V2` | yes | web | M | deferred |
| R-070 | design | medium | `app/domain/services/resona/mood.py:58-100`; `resona/posture.py:73`; `resona/turn_update.py:22-25,83` | Directive identity (hysteresis key) is recovered by regex from the rendered prompt header produced by `StateManager` | `StateManager` returns `(key, text)`; `mood` compares keys. Every directive string must stay byte-identical (golden test over all states) | yes | 3 modules | M | yes (touches `state_manager.py`) |
| R-075 | types | low | `routes/chat_v2.py:205,253,585`; `dependencies.py:53,80`; `turn_commit.py:51-52`; `[tool.mypy]` has no `strict` | `Any` at v2 seams (513 `Any` in `app/`); STD-PY-002 asks strict for new/modified modules | Typed Protocols for admission/runtime/policy; per-module `strict = true` overrides for touched v2 modules | yes | v2 seams | M | — |
| R-076 | types | low | `app/application/chat_turns.py:869,1036,1138,1578` | `assert` as runtime invariant (stripped under `-O`) | Explicit narrowing or `RuntimeError` | yes | 1 file | S | — |
| R-080 | tests | low | `RecordingTelemetry` in `tests/unit/agent_tools/test_agent_budget_progress.py`, `knowledge/test_llm_question_understander.py`, `knowledge/test_lore_theory_web.py`, `test_chat_turns.py`, `test_ops02_health_security_telemetry.py`, `test_sentiment_telemetry.py`; `FakeComposer`, `MemoryCache`, `FakeCache`, `FakeSession` ×3 each | Copy-pasted test doubles; `tests/support/` holds only `otel_capture.py` | `tests/support/fakes.py`; migrate file by file | yes | ~20 test files | M | — |

### 3.8 v1 removal candidates (separate list; owner rule: flags off, code kept for now)

Already inventoried in `docs/design/r6-v1-removal-plan.md` (G1–G12); still present at `2423038`:

| ID | What | Where | Gate |
|---|---|---|---|
| V-01 | 12-stage pipeline, `ChatEngine`, intent/tool routing, v1 RAG (`pipeline`, `thinking_loop`, `assessor`, `retriever_lore`, `entity_resolver`, `entity_sync`…), v1 tools, `lore_answer_cache`, `attachment_manifest` | `app/domain/services/chat_pipeline/`, `chat_engine.py`, `intent_classifier.py`, `tool_router.py`, `rag/*`, `tools/*` | R6-06b; holds 40 of the 44 C901 hits |
| V-02 | v1 routes and schemas, `input_limits` | `routes/chat.py`, `routes/community.py`, `schemas/{chat,community,attachments}.py`, `application/security/input_limits.py` | R6-06b |
| V-03 | `_warm_up_v1_entity_graph` and `V1_CHAT_ROUTES_MOUNTED` | `app/main.py:50,63-76,197-199` | R6-06b |
| V-04 | `QdrantService.search_lore` + `_calibrated_rrf` | `qdrant_service.py:1090-1303` | with V-01 |
| V-05 | Legacy composer branch when `RESONA_V3_APPRAISAL=false` | `dependencies.py:53-77` (`else` branch). The plain builders stay: `Labelled*` builders inherit them (`persona_v2.py:247-251`) | after soak |
| V-06 | Legacy ambient path when `RESONA_V3_AMBIENT_BLEND=false` (`LEGACY_LEVELS`, `synthesize_ambient_into_emotion`, gain 1.0) | `chat_turns.py:1634-1646`; `dependencies.py:48-50`; `ambient_manager.py:45` | after soak |
| V-07 | Text-appended web sources when `CHAT_CITATIONS_V2=false` | `chat_turns.py:452-453` | after soak |
| V-08 | Flag-off branches of `decay_on_read`/`mood_on`/`relationship_on`/`appraisal_on` | `resona/turn_update.py`, `resona/intimacy.py` | after soak + RESONA property tests |
| V-09 | Web v1 branches (`VITE_CHAT_V2`) | `frontend/src/App.jsx` (13 sites), `memoryApi.js` | R6-05b |
| V-10 | Bot v1 branches (`usesChatV2`, `ask` v1, `askCommunity` v1, `CORE_RAG_CHAT_PATH`) | `discord/src/services/coreRagClient.js:175-300`, `config/env.js:74-75` | R6-05c |
| V-11 | v1-era root tests and benchmarks (26 files: `tests/test_20_*`, `test_50_*`, `total_test.py`, `benchmark_*`) | `tests/*.py` | with the code they cover |
| V-12 | v1-only dependencies to re-check | `requirements.txt:21,26,44,58,68,77,132` (`courlan`, `duckduckgo_search`, `htmldate`, `jusText`, `lxml_html_clean`, `mwparserfromhell`, `trafilatura`) | R6-13 |
| V-13 | import-linter legacy ignores for `image_ingestion`, `retriever_image_memory`, `visual_memory_ingestion` | `pyproject.toml:46-51` | with V-01 |

### 3.9 Counts

| Severity | Count |
|---|---|
| critical | 0 |
| high | 2 (R-001, R-060) |
| medium | 18 |
| low | 39 |
| **total** | **59** (+13 v1 removal items) |

| Category | Count | IDs |
|---|---|---|
| bug | 4 | R-001, R-002, R-004, R-005 |
| async | 2 | R-006, R-007 |
| hardcode | 6 | R-003, R-055–R-059 (R-059 is a note) |
| duplicate | 12 | R-010–R-012, R-014–R-022 |
| dead | 9 | R-030–R-038 |
| naming | 6 | R-013, R-040–R-044 |
| comment | 6 | R-045–R-050 |
| design | 11 | R-060–R-070 |
| types | 2 | R-075, R-076 |
| tests | 1 | R-080 |
| v1-removal | 13 in §3.8 | V-01…V-13 |

## 4. Work packages

Rules for every package:

- Branch off `HBC` in its own worktree.
- Conventional Commits with one scope; `Refs:` IDs.
- Short handover in `docs/handover/` (STD-DOC-007).
- Run `make lint`, `make test ARGS="<paths>"`, `venv/Scripts/mypy app evals`, `lint-imports`, and `make openapi-check` on every Python package; `npm test` in `discord/` or `frontend/` for Node packages.
- Bug items: the failing test is the first commit, and the bug PR is separate from refactor PRs.
- Nobody touches `evals/`: `feat/eval-agentic-harness` and `feat/eval-memory-e9` rewrite `evals/{__main__,dataset,gates,report,runner,scoring,targets}.py` and `tests/unit/evals/`. Nobody edits `context_builder.py` or `persona_loader.py`: both are hash-frozen.

### Wave 1 (parallel, no shared files)

| WP | Goal | Findings | Files owned | Tests / checks | Done when | Rollback risk |
|---|---|---|---|---|---|---|
| WP-01 | **Bug:** Discord memory scope per channel mode | R-001 (+ R-020 seam) | `discord/src/services/coreRagClient.js`, new `discord/src/services/memoryScope.js`, `discord/src/events/messageCreate.js`, `discord/src/commands/{ask,memory,clear}.js` (scope lines only), `discord/test/memoryScope.test.js` | `npm test` (discord); new test: Private vs Semi-Private in one guild never share `tenant_id` | every Core call takes `tenantId` from the resolver | medium: changes where Private memories live; owner answers Q1 first |
| WP-02 | **Bug:** quota refund; plus non-blocking image read | R-002 (bug PR), R-006 (refactor PR) | `app/interface/api/routes/chat_v2.py` (lines 398-410, 460-475), `tests/unit/test_chat_v2_*` (new test file) | `make test ARGS="tests/unit -k chat_v2"`, openapi-check | failing test turns green; no OpenAPI diff | low |
| WP-03 | Dead code sweep (backend) | R-030, R-031, R-032, R-036, R-037 (non-protected), R-045 for `settings.py` and `qdrant_service.py` | `app/application/dependencies.py` (lines 1189-1199 only), `app/infrastructure/security/role_audit_log.py`, `app/config/settings.py`, `.env.example`, `app/infrastructure/vector/qdrant/qdrant_service.py` (two methods + banners), the F401 files except `persona_loader.py`, `gemini.py` and `groq.py` (those two go to WP-09), tests that only cover the deleted methods | full `make test`, `test_sync_env`, lint, mypy | ruff F401 count = 1 (protected file only) | low |
| WP-04 | Comment and log hygiene | R-045 (other files), R-046, R-049 | `app/main.py`, `app/shared/security/vision_security.py`, `app/infrastructure/cache/redis/redis_service.py`, `app/infrastructure/database/engine.py`, `app/domain/services/emotion_engine.py` (comments only), `app/domain/services/state_manager.py` (comments only), `app/infrastructure/search/providers.py`, `app/interface/api/routes/auth.py` (banners) | add `tests/unit/test_state_manager_strings_frozen.py`: snapshot every directive/caption string before editing; `test_persona_contract`; lint | zero `# ──` banners outside v1 dirs; directive snapshot unchanged | very low |
| WP-05 | Logging seam and layer contracts | R-064, R-066, R-048 | new `app/shared/logging.py`, `app/shared/utils/logger.py`, `app/shared/utils/{background_tasks,maintenance_tasks}.py`, `app/application/security/{account_email,chat_admission}.py`, `app/application/usecases/clear_user_memory.py`, `pyproject.toml` | `lint-imports` with the new contract; full tests (structlog output unchanged) | 3 logger ignore entries gone; `app.shared` contract kept | low |
| WP-06 | Domain helper dedup | R-014, R-015, R-018 | `app/domain/services/resona/{mood,relationship,appraisal,turn_update}.py` (clamp lines), new `resona/bounds.py`, `app/domain/services/emotion_labeller.py`, `app/domain/services/agent_runtime/scratchpad.py`, new `guardrails/fencing.py`, `core_memory_consolidator.py`, `memory_reflection.py` | `make test ARGS="tests/unit -k 'resona or labeller or scratchpad or reflection or consolidat'"` | no duplicate private helper names left in these modules | very low |
| WP-07 | Community keys and naming | R-012, R-042, R-050 (docstring + handover note) | new `app/infrastructure/cache/redis/community_keys.py`, `community_context.py`, `community_state_store.py`, `app/application/usecases/clear_community_memory.py`, `app/domain/services/community/ambient_manager.py` (docstring), `app/domain/services/knowledge/lane_router.py` (constant import only), new domain persona-identity constant module, `docs/handover/2026-12-11_session-handover.md` (appended note) | community and clear tests, `test_v2_isolated_from_v1` | one key builder for v2 | very low |
| WP-08 | Interface error helpers | R-017 | new `app/interface/api/dependencies/errors.py`, `routes/{auth,admin_session,admin_mfa,admin_roles,guild_memory_v2}.py`, `dependencies/security.py` | RBAC matrix tests, admin security suite, openapi-check | response bodies identical (snapshot test per helper) | low |
| WP-09 | LLM error codes | R-022, R-037 for `gemini.py`/`groq.py` | `app/domain/interfaces/llm_provider.py` (enum), `app/infrastructure/llm/adapters/{gemini,groq,deepseek}.py` (translation only), `app/application/llm_gateway.py` (`classify_llm_failure` only), new table test | gateway + adapter tests, `test_be02_llm_gateway` | mapping table test pins the current result for every case | low |
| WP-10 | Web config drift | R-004 | new `frontend/src/config.js`, `frontend/src/adminApi.js`, `frontend/src/App.jsx` (lines 86-88 only), `frontend/.env.example` | `npm test` (frontend) | one documented v2 base name | low |

### Wave 2 (after wave 1 is merged)

| WP | Goal | Findings | Files owned | Tests / checks | Done when | Rollback risk |
|---|---|---|---|---|---|---|
| WP-11 | Decompose the turn service (3–4 stacked PRs) | R-007 (bug PR first), R-060, R-003 (ctor parameter, default 30.0), R-013, R-016, R-033, R-034, R-035, R-041, R-076 | `app/application/chat_turns.py`, new `app/application/turns/*.py`, `app/domain/services/knowledge/composer.py` (`tier_label` rename), `app/infrastructure/background/thread_memory_handler.py` (`_history`), tests importing private names | `make test ARGS="tests/unit"` (all chat-turn, agent, knowledge suites), mypy, lint-imports, `make test-isolated` once at the end | each PR ≤300 lines; `chat_turns.py` < 600 lines; public `AdvancedTurnService`/`TurnRequest`/`TurnEvent` imports unchanged (re-export) | medium: hub symbol, GitNexus CRITICAL; run `impact` before each PR |
| WP-12 | Split the `chat_v2` router | R-063 | `app/interface/api/routes/chat_v2.py`, new `routes/v2/{turns,threads,preferences,memory,channels,images}.py`, `app/main.py` (include lines) | `make openapi-check` must be **identical**; RBAC matrix; route tests | OpenAPI diff empty | medium: path order in the OpenAPI document |
| WP-13 | Split the Qdrant adapter | R-062 | `app/infrastructure/vector/qdrant/qdrant_service.py`, new sibling modules | Qdrant unit + integration (`make test-isolated`) | façade keeps every public method; file < 600 lines | medium |
| WP-14 | Discord flow dedup | R-019, R-020 (rest), R-058 | `discord/src/commands/{ask,clear}.js`, `discord/src/services/coreRagClient.js`, new `discord/src/config/texts.js` | `npm test` (discord) | one ask flow, one clear flow | low |
| WP-15 | Composition root tidy | R-011, R-021, R-040, R-056, R-057 (setting field only) | `app/application/dependencies.py`, `app/config/settings.py`, `.env.example`, `app/infrastructure/knowledge/personal_context.py`, `app/infrastructure/database/repositories/turn_commit.py`, `app/domain/services/resona/turn_update.py` (`TurnFlags` → `ResonaFlags`), `app/application/turn_appraisal.py` (not `app/main.py`) | full tests, `test_sync_env`, mypy | flags built once; no duplicate adapters | low |

Wave-2 ownership note: WP-12 owns `app/main.py`, so R-057 (CORS setting) moves to WP-12 and WP-15 adds only the setting field.

### Wave 3

| WP | Goal | Findings | Files owned | Tests / checks | Done when | Rollback risk |
|---|---|---|---|---|---|---|
| WP-16 | One emotion write path | R-010, R-003 wiring (`ADV_TURN_DEADLINE_SECONDS`) | `app/application/turns/delivery.py` (from WP-11), `app/domain/interfaces/personal_context.py`, `personal_context.py`, `dependencies.py`, `settings.py`, `.env.example`, the 6 tests using `apply_sentiment` | `test_rel07_turn_commit` (integration), RESONA property tests, `make test-isolated` | no `apply_sentiment`; deadline configurable with the same default | low |
| WP-17 | RESONA internals | R-067, R-070 | `app/domain/services/emotion_engine.py`, `app/domain/services/state_manager.py` (code only), `resona/{mood,posture,turn_update}.py` | snapshot from WP-04 must not change; Hypothesis property tests (bounds, monotonic decay, "B unchanged by A") written **before** the change; `evals.emotion` dry run only (no paid run) | `update` complexity ≤ 10 per helper; directive keys typed | medium: emotional behaviour; owner approval for R-070 |
| WP-18 | Test doubles and type seams | R-080, R-075, R-068 | new `tests/support/fakes.py`, the ~20 test files listed in R-080 (excluding `tests/unit/evals/`), `app/application/llm_gateway.py` (`stream`/`execute` extraction), typed Protocols for `chat_v2` helpers (now in `routes/v2/*`) | full `make test`, mypy with per-module `strict` overrides | doubles defined once; touched modules pass `--strict` | low |

### Deferred (not assigned)

- **R-061** composition-root relocation: after R6-06b deletes `AppContainer.chat_engine`.
- **R-055** keyword triage replacement: SRS/eval decision.
- **R-069** `App.jsx` split: after R6-05b.
- **R-044** OpenAPI text: needs owner approval.
- **R-047** ADR fix: needs owner approval.
- **R-059** `V1_CHAT_ROUTES_MOUNTED`: leave until v1 deletion.
- **V-01…V-13**: follow the R6 plan order.

## 5. Out of scope and open questions

### 5.1 Out of scope

- Public HTTP API, DB schema/Alembic, eval metric definitions.
- `evals/` (two unmerged branches).
- Prompt-as-versioned-asset migration (STD-AI-002). This is a bigger persona change.
- RFC 9457 error unification. This changes response bodies.
- Full security audit. Only a focused look was done: the route and uploads traversal guard (`uploaded_images.py:43-44`) are fine, and the community workload check (`chat_v2.py:260-291`) is fine.

### 5.2 Questions for the owner

1. **R-001:** memories already written from Private channels sit under the guild scope. After the fix: leave them (guild keeps them), move them to the channel scope, or erase them?
2. **R-003:** the 180 s measurement plan does not extend Advanced turns past 30 s. Should the golden run set the new `ADV_TURN_DEADLINE_SECONDS` instead, and to what value?
3. **Frozen persona files:** may an agent update `FROZEN_PROMPT_BLOBS` in `test_persona_contract.py` for code-only edits (unused `os`/`re` in `persona_loader.py:2-3`; `settings` read in `context_builder.py:601`)? Without approval these two files stay untouched.
4. **R-047:** record the 11/12 "v1 off, v2 flags on" decision as a change note on ADR-0008, or as a new ADR-0011?
5. **R-050:** the shared-server-mood research should start from "ambient is already per guild; Semi-Private does not read it at all". Agreed?
6. **R-070:** may `StateManager` return a typed directive key next to the unchanged text?
7. **R-044:** OpenAPI description text "Production-grade AI Girlfriend backend": keep or neutralise?
8. **R-055:** open an SRS item for replacing keyword triage, or keep it as accepted debt?
