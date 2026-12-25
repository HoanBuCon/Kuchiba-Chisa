# Second pre-refactor survey — evals, ingestion, Alembic, auth — 2026-12-25

Code surveyed: `origin/HBC` at `a30c75e` (merge of PR #194, agentic harness). Read-only survey; no source, test
or config file was changed. Companion to the [first survey](2026-12-25_pre-refactor-survey.md); findings already
listed there (R-001…R-080, V-01…V-13) are not repeated.

## 1. Tóm tắt cho Sếp

Sếp ơi, đây là lượt rà thứ hai, chỉ bốn vùng: evals, ingestion, Alembic/DB và xác thực. Kết luận chính:

- **Evals: các cổng chất lượng không nhất quán, có chỗ "đậu khi thiếu dữ liệu".** Bộ agentic mới (#194) đóng
  an toàn (thiếu số liệu = trượt, CLI thoát mã 6). Ngược lại, golden, memory và entity-link coi số liệu thiếu là
  "n/a", bỏ qua cả nhóm vắng mặt, và CLI luôn thoát 0 kể cả khi cổng chặn bị trượt. Ba mô hình tính tiền khác
  nhau, và ba lệnh trả phí (`evals.judge`, `evals.persona`, `evals.translate_queries`) không có trần chi.
- **Xác thực: lỗi `/me/preferences` 403 với token bot đã rõ gốc.** Có hai định nghĩa "member": chính sách ký ức
  coi người Discord (workload) là member (mặc định BẬT), nhưng route chỉ cho tài khoản web bật lại. Cần Sếp duyệt
  vì đổi hành vi (MEM-001/007).
- **Xác thực: khoá ký ức có thể va chạm (phòng thủ chiều sâu).** `memory_scope` được kiểm là snowflake, nhưng
  `tenant_id` và `sub` của token workload thì không, nên một token có `tenant_id="1:ch:2"` tạo đúng khoá của kênh
  Private. Chỉ ai giữ secret của bot mới làm được; harness eval memory đang dùng `sub` không phải số nên cũng
  phải đổi.
- **Ingestion: hai hệ ngoại lệ an toàn corpus, một hệ chết.** Hệ ngoại lệ cấp chunk (manifest RAG-05,
  `CorpusSafetyProvenance`) chỉ test dùng. Silver chỉ báo luật đầu tiên khớp, nên khi một luật được miễn thì luật
  thứ hai trên cùng đoạn bị che (gold quét lại nên không lọt, nhưng báo cáo silver đếm thiếu). Checksum gold được
  ghi nhưng không bao giờ được kiểm khi đọc.
- **Vòng đời phát hành corpus (ADR-0002 D-ING-1/2) chưa nối vào pipeline v2.** Không code production nào tạo
  `CorpusRelease`; bảng còn FK bắt buộc tới `pipeline_jobs` của v1; runtime chọn corpus qua biến môi trường. Cần
  Sếp quyết giữ (nối lại) hay bỏ.
- **Alembic: một head duy nhất, đúng quy tắc, nhưng chưa có test downgrade** dù STD-DATA-001 yêu cầu, và chưa
  phân loại từng migration như `DATABASE_MIGRATIONS.md` đòi. Bản đồ tri thức ghi head sai (`b3e8c1f5a926`, thực tế
  `d8f2a4c6e1b3`). Cột v1 `discord_interactions.user_message/assistant_message` đã ngừng ghi, chờ migration
  contract.
- **Kế hoạch:** 12 gói việc cho Sonnet, chia 3 đợt, các gói cùng đợt không chung file. Đợt 1 giữ nguyên hành vi.
  Mọi thay đổi hành vi nằm ở đợt 2–3 và cần Sếp duyệt trước.
- **Cần Sếp quyết:** mục 5.2 (9 câu hỏi).

### Health score per area (0–10)

| Area | Score | Why |
|---|---|---|
| Evals (`evals/**`) | 5 | Rich, well tested suites, but five suites grew separately: three cost models, five exit-code schemes, three report writers, gate semantics that disagree |
| Ingestion internals | 7 | Clear Bronze/Silver/Gold stages and fail-closed data gate; dead chunk-level exception system, unverified gold checksums, orphaned release lifecycle |
| Alembic / DB | 7 | Single head, CI runs `upgrade head` + `alembic check`; no downgrade test, no reversibility classification, pending contract migration |
| Auth (web JWT, workload, OAuth, Turnstile, admin) | 8 | Careful design (rotating refresh, PKCE + nonce + state, fail-closed Turnstile, step-up bound to session, TOTP step claiming); two policy inconsistencies and unvalidated workload claims |

### Top 5 risks

1. **S2-001/S2-002** Golden, memory and entity-link gates pass or show "n/a" on missing data, and their CLIs exit 0
   on a failed blocking gate. A broken run can look green.
2. **S2-040** `/me/preferences` refuses Discord workload principals that the memory policy treats as members (the
   known 403). Two definitions of "member" in the same router package.
3. **S2-041** Workload `tenant_id` and `sub` are not validated although they become part of the memory owner key;
   crafted values can alias a Private-channel owner key (needs the bot secret).
4. **S2-020** Chunk-level corpus-safety exception system is dead in production, and the silver scan hides a second
   rule once the first is exempted (S2-021).
5. **S2-030** Corpus release lifecycle (ADR-0002 D-ING-1/2) is not wired to v2; `corpus_releases.job_id` is a
   NOT NULL FK to v1 `pipeline_jobs`, so v1 tables cannot be dropped while the lifecycle stays.

## 2. Method and coverage

- `git fetch origin`, worktree reset to `origin/HBC` `a30c75e`; PR #194 is merged, so `evals/agentic/*` was read
  from HBC.
- Read: CONTRIBUTING, knowledge map, SRS §14, ADR-0002, the refactor handover, the first survey.
- Skills applied: `engineering:tech-debt`, `agent-skills:security-and-hardening`,
  `agent-skills:deprecation-and-migration`, `mattpocock-skills:codebase-design` (deep-module vocabulary for the
  eval consolidation packages).
- GitNexus (`Kuchiba-Chisa`) was 73 commits behind HBC; used only for an impact check on
  `ApprovedCorpusSafetyException` (6 direct / 115 total, HIGH — inflated by stale test nodes). Everything else was
  verified with Grep/Read on the merged tree. Re-index (`gitnexus analyze --index-only .`) before WP2-04/WP2-06.
- Revisions parsed with a script: 45 revisions, root `f4eea57ac3c7`, single head `d8f2a4c6e1b3` (matches
  `tests/unit/test_db01_schema_ownership.py:29`).
- `ruff --select C901` on the scope dirs: `app/infrastructure/security/google_oidc.py:123` (13),
  `app/domain/ingestion/knowledge.py:247` (11); the rest in scope is v1 (first survey §3.8).
- Not run: tests, evals, migrations against a database (read-only, no paid measurement).

Legend: **BP** = behaviour-preserving (Y) or behaviour change (N: reproducing test + separate PR). **Owner** = Y
when it touches SRS, schema, a gate verdict or user-visible policy and needs Sếp's approval.

## 3. Findings

### 3.1 Evals

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Owner |
|---|---|---|---|---|---|---|---|
| S2-001 | logic bug | high | `evals/gates.py:95-104`, `:124-127`, `:226-233` | `_gate` returns `passed=None` when the metric is missing; `evaluate_gates` and `evaluate_memory_gates` silently skip absent categories (`if category in by_category`, `if group is None: continue`). Agentic `bounded_gate` (`:65`) fails closed. Same word "gate", opposite semantics | One gate constructor with an explicit `missing="fail" | "skip"` policy; blocking gates fail closed, absent categories reported as failed blocking gates | N | Y |
| S2-002 | logic bug | high | `evals/__main__.py:109`, `evals/memory/execute.py:105`, `evals/entity_link/execute.py:119` | Golden `_run` always returns 0; memory returns 2 only when halted; entity-link always 0. Agentic exits 6 on a failed blocking gate (`evals/agentic/cli.py:130-131`) | Shared `exit_code_for(gates)` used by every suite | N | Y |
| S2-003 | logic bug | medium | `evals/gates.py:104` | `blocking = summary.n_scored >= MIN_BLOCKING_SAMPLE` uses the whole summary's count, not the metric's own denominator (e.g. a refusal rate over few refusal cases still blocks) | Pass the metric's own denominator into the gate | N | Y |
| S2-004 | logic bug | medium | `evals/gates.py` (structured/canon accuracy gates) | Accuracy gates use `accuracy` (errors excluded) rather than `accuracy_with_errors`, so transport errors raise the score | Gate on `accuracy_with_errors`, show both | N | Y |
| S2-005 | security / cost | high | `evals/judge.py:170`, `evals/persona.py:184`, `evals/translate_queries.py:39` | Paid gateway built with no estimate, no `--max-usd`, no spend tracker; golden `evals run` has no cap either | Route through one `SpendCap` (agentic style: pre-check with reserve) | N | Y |
| S2-006 | logic bug | medium | `evals/judge.py:166,172` | Judge always loads `GOLDEN_PATH` regardless of the report's `dataset_version`; `questions[case["case_id"]]` sits outside the try, so a report from another dataset crashes with `KeyError` | Load the dataset named in the report; reject on mismatch before any paid call | N | N |
| S2-007 | duplicate | medium | `evals/emotion/cost.py:10-81`, `evals/agentic/cost.py:12-53`, `evals/memory/cli.py:13`, `evals/memory/runner.py:39` | Three spend models: `BudgetTracker.ensure_room` checks after spending; `SpendCap` pre-checks with a reserve; memory `TurnSpend` mutates `tracker.spent_usd` directly. Two different `require_within_cap` signatures; defaults 25 / 1 / 2 USD | One deep `evals/cost` module (price table, estimate, pre-checked cap); suites keep only their defaults | Y (defaults kept) | N |
| S2-008 | logic bug | low | `evals/memory/judge.py:78-80` vs `evals/agentic/judging.py` | Memory judge charges only on success; agentic judging charges the reserve on failure. A failed paid call may still cost | Charge the reserve on failure everywhere (part of S2-007) | N | N |
| S2-009 | hardcoding | low | `evals/emotion/cost.py:37` | `price_for` picks the Pro price by `"pro" in model` substring | Explicit model→price table, unknown model raises | Y | N |
| S2-010 | maintainability | medium | `evals/emotion/gateway.py:24-31` | `build_gateway` temporarily assigns global `settings.DEEPSEEK_MODEL = model`; concurrent builders race | Pass the model to the gateway config copy (`settings.model_copy(update=...)`) | Y | N |
| S2-011 | extensibility | low | `evals/agentic/cost.py:9`, `evals/agentic/judging.py:11-12`, `evals/agentic/cli.py:29,34,202` | Agentic suite imports `evals.emotion.cost` / `evals.emotion.gateway`: cross-suite coupling | Move shared pieces to `evals/cost` + `evals/gateway` (with S2-007) | Y | N |
| S2-012 | duplicate | medium | `evals/report.py:31,54,94`, `evals/memory/report.py:31,43,76`, `evals/entity_link/report.py:113`, `evals/agentic/report.py:15-31,87`, `evals/emotion/compare.py:25` | `_cell`, gate row rendering and JSON+Markdown `write_report` written four to five times | One `evals/reporting.py` (cell, gate row, write pair) | Y | N |
| S2-013 | duplicate | low | `evals/dataset.py:80`, `evals/memory/dataset.py:18`, `evals/entity_link/dataset.py:17` | `_Strict(BaseModel)` (forbid extra, frozen) copied three times | Single `evals/schema.py:StrictModel` | Y | N |
| S2-014 | maintainability | low | `evals/persona.py:64`, `evals/emotion/dataset.py:66`, `evals/emotion/scenarios.py:229` | Untyped dict loaders with manual parsing next to pydantic loaders elsewhere | Pydantic models for persona/emotion datasets | Y | N |
| S2-015 | logic bug | medium | `evals/metrics.py:40-43` vs `evals/emotion/metrics.py:123-126` | Two `wilson_interval`; the golden one returns `(0.0, 0.0)` on n=0 (claims certainty), the emotion one `(0, 1)` | Keep one, `(0, 1)` on empty | N (report display) | Y |
| S2-016 | duplicate | medium | `evals/persona.py:130-154` | `_turn` and `_play` re-implement the v2 turn + SSE parse and mint their own anonymous session, beside `HttpChatV2Target` | Persona runner uses `HttpChatV2Target` | Y | N |
| S2-017 | maintainability | medium | `evals/memory/backend.py:82-112` | `_Wire(HttpChatV2Target)` subclasses to reach private `_turn`, `_observation`, `_anonymous_token`, `_client` | Give `HttpChatV2Target` a small public interface (`send_turn`, `request`) and compose | Y | N |
| S2-018 | dead code | low | `evals/targets.py:71-108`, `evals/__main__.py` (`--api v1`) | v1 `HttpChatTarget` posts to `/api/v1/chat`, which is no longer mounted | Remove with the v1 flags (first survey §3.8 gate) | Y | N |
| S2-019 | logic bug | low | `evals/targets.py:124-131` | `parse_sse` parses one JSON object per `data:` line; a multi-line `data:` event would split. Multi-turn latency is the last turn only | Accumulate `data:` lines until a blank line; record per-turn latency | N | N |
| S2-019a | dead code | low | `tests/unit/evals/test_emotion_eval_fidelity.py:568` | `_StatefulPersonal.apply_sentiment` no longer exists on `IPersonalContext` | Delete | Y | N |
| S2-019b | duplicate | low | `tests/unit/evals/test_emotion_eval_fidelity.py:39,54`, `test_emotion_judge.py:19,29`, `test_emotion_scenarios.py:25`, `test_emotion_labels.py:29`, `test_memory_backend.py:231`, `test_memory_runner.py:57` | Six local FakeComposer/FakeJudge/FakeGenerator copies beside `tests/support/fakes.py:89` | Move to `tests/support/eval_fakes.py` | Y | N |
| S2-019c | dead code | low | `data/evaluations/rag05_public_lore_golden.schema.json` | Referenced by no code or test | Delete (data file, owner check) | Y | Y |

Exit-code schemes for reference (all different): golden `EXIT_RERANKER_BILLING=2` (`evals/__main__.py:27`); emotion
`2/3/4` (`evals/emotion/__main__.py:44-45`, `evals/emotion/resilience.py:40`); memory `2/5`
(`evals/memory/execute.py:28-29`); agentic `2..6` (`evals/agentic/cli.py:42-46`). S2-002 unifies them.

### 3.2 Ingestion

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Owner |
|---|---|---|---|---|---|---|---|
| S2-020 | dead code | medium | `app/domain/models/corpus_safety_exception.py:12,24,69`, `app/domain/services/guardrails/injection_guard.py:15-18,53-66,256-321`, `app/infrastructure/ingestion/corpus_safety_exceptions.py:13`, `data/evaluations/approvals/rag05_corpus_safety_exceptions_v1.json` | Chunk-level exceptions (`ApprovedCorpusSafetyException`, `CorpusSafetyProvenance`, manifest loader) are used only by tests (`tests/unit/test_corpus_safety_exceptions.py:20`); production passes only page exceptions (`app/interface/cli/wiki_sync.py:165`) | Delete the chunk-level system and its manifest, keep page-level `ApprovedPageSafetyException`. Impact check first (re-indexed GitNexus) | Y | Y |
| S2-021 | logic bug | medium | `app/domain/ingestion/corpus_safety.py:138-159,172-177` vs `:102-115` | `scan`/`vet_infoboxes` use `_rule`, which takes the first rule from `CorpusSafetyGate.inspect`; if that rule is exempted, a second rule on the same text is never reported. `stored_findings` uses all rules. Gold rescan (`gold_stage.py:229`) still blocks, so the silver report undercounts | Make `_rule` evaluate all findings and apply exemptions per rule, like `stored_findings`; one exemption semantics | N | N |
| S2-022 | security / integrity | medium | `app/infrastructure/ingestion/gold/gold_store.py:88,95,125-126` | Manifest checksums are written but `read_chunks` / `read_knowledge` never verify them; consumers `vector_stage.py:111,136,161`, `report_stage.py:78-119` | Verify the checksum on read and raise a typed error | N | N |
| S2-023 | maintainability | low | `app/infrastructure/ingestion/bronze_store.py:49`, `silver_store.py:28-47`, gold store | Bronze pops `schema_version` without checking it; silver ignores it and defaults missing fields with `.get`; gold has none. ADR-0002 layer contracts are not enforced on read | Check `schema_version` on read, fail on unknown | N | N |
| S2-024 | duplicate | low | `bronze_store.py:39-41`, `silver_store.py:77-80`, `vector_cache.py:31-39`, `structured_store.py:40`, `entity_image_store.py:108` | Atomic gzip write copied five times; `entity_image_store` uses `with_suffix(".tmp")` on `.json.gz`, giving `.json.tmp` | One `atomic_write_bytes(path, data)` helper in `app/infrastructure/ingestion/files.py` | Y | N |
| S2-025 | duplicate | low | `app/interface/cli/wiki_sync.py:115,248,266` | Three identical `httpx.AsyncClient(...)` setups (headers, timeout, redirects); `PostgresWikiInventory(...)` and `Path(settings.INGESTION_DATA_DIR)` repeated | `_wiki_http_client()` and `_inventory()` factories | Y | N |
| S2-026 | maintainability | low | `app/interface/cli/wiki_sync.py:239,318-356` | Long `if args.command == ...` dispatch chain | `subparser.set_defaults(handler=...)` | Y | N |
| S2-027 | logic bug | low | `app/interface/cli/wiki_sync.py` (`_data_gate`: `policy, _ = load_gate_policies()`) | The retrieval policy is loaded and discarded at the data-gate step, so the CLI never shows the retrieval gate | Either run the retrieval gate there or load only the data policy | N | N |
| S2-028 | logic bug | low | `app/domain/ingestion/release_gates.py:110-115` | The knowledge-change check is skipped when `counts.get("knowledge")` is missing, unlike the rest of the data gate (fail closed) | Missing count fails the check | N | N |
| S2-029 | maintainability | low | `app/domain/ingestion/knowledge.py:247` | `build_aliases` complexity 11 (> 10, STD-PY-011) | Extract the per-source steps | Y | N |
| S2-030 | extensibility | high | `app/application/ingestion/corpus_release_lifecycle.py:57`, `app/infrastructure/database/models/ingestion.py:70-72`, `app/main.py:181` | `record_quality_report` has no caller; no production code creates a `CorpusRelease` (only `tests/integration/test_ing02_publish_rollback.py:213`); `corpus_releases.job_id` is NOT NULL FK to v1 `pipeline_jobs`; admin ingestion routes live under `/api/v1`. Runtime selects the corpus from `KNOWLEDGE_CORPUS_VERSION`. ADR-0002 D-ING-1/D-ING-2 not wired | Owner decision: wire the lifecycle to the v2 pipeline (new FK to a v2 job, `/api/v2` admin routes) or retire it with an ADR amendment | N | Y |

### 3.3 Alembic and database

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Owner |
|---|---|---|---|---|---|---|---|
| S2-031 | maintainability | medium | `docker-compose.test.yml` (migration step), `tests/` | CI runs `alembic upgrade head` and `alembic check` only. No test runs `downgrade`, although STD-DATA-001 asks to test up and down | Integration test: `upgrade head` → `downgrade -1` → `upgrade head` for every revision marked reversible | Y | N |
| S2-032 | comment / docs | medium | `docs/DATABASE_MIGRATIONS.md`, `alembic_migrations/versions/*` | The guide demands each migration be classed reversible / conditional / restore-only; no revision carries a class. Known exceptions: `7a8c9d0e1f2b` downgrade raises on purpose, `b4d6f8a0c2e5` downgrade is `pass` | Add a one-line `Reversibility:` header to each revision; the S2-031 test reads it | Y | N |
| S2-033 | comment / docs | low | `docs/knowledge-map.md:164` | Says head `b3e8c1f5a926`; real head `d8f2a4c6e1b3` | Fix the doc; point to the test as the source of truth | Y | N |
| S2-034 | dead code | medium | `app/infrastructure/database/owned_schema.py:156-158`, `discord_interactions.user_message/assistant_message` | Marked "Legacy column: no longer written"; the bot (`discord/src/.../interactionRepository.js:28`) stopped writing them. Expand done, contract pending; columns still hold old message text until the retention sweep clears it | Contract migration dropping both columns (expand/contract step 3) after confirming the retention sweep has run | N (schema) | Y |
| S2-035 | naming | low | `alembic_migrations/versions/` (`a7d3e9b2c418`, `a7d3e9b21c64`, `a7d3f1c58e29`, `a7d2e5c91b48`) | Hand-picked revision ids that differ by a few characters; `9c0e1f2a3b4d` lacks `Create Date` | Generate ids with `alembic revision` from now on (rule in the guide); do not rename old ones | Y | N |
| S2-036 | comment | low | `alembic_migrations/env.py:3,22,40` | Stale "import ALL models here in Phase 3", `sys.path.append(os.getcwd())`, bare `# type: ignore` | Clean the comment, type the function; `alembic_migrations` is outside the ratchet `SCANNED_ROOTS` (`scripts/ci/check_code_ratchets.py`) | Y | N |
| S2-037 | security / privacy | medium | `app/infrastructure/database/models/*` (e.g. `thread_turns.question/answer`, `memory_facts.object`, `accounts.email`, `discord_interactions` names) | STD-DATA-004 asks to mark PII columns; no model carries a marker, so erasure and export coverage cannot be checked by a test | Column `info={"pii": True}` convention plus a test that every marked column is covered by erasure/export | Y | Y |
| S2-038 | logic bug | low | `app/infrastructure/database/models/user.py:31-33` | `users.consent_parent_id` looks like a FK but has none by design; after the parent is erased the children fall back to default ON in `resolve_memory_policy` instead of inheriting the parent's OFF | Document the fallback in the column comment, or clear children on parent erasure (owner choice) | N | Y |
| S2-039 | performance | low | `discord/src/security/guildErasure.js:104` | `DELETE FROM discord_interactions WHERE discord_guild_id = $1` has no index on `discord_guild_id` | Add an index in the next schema migration | Y | N |

### 3.4 Auth

| ID | Cat | Sev | Location | Evidence | Proposed fix | BP | Owner |
|---|---|---|---|---|---|---|---|
| S2-040 | logic bug | high | `app/interface/api/routes/v2/preferences.py:70`, `app/interface/api/routes/v2/common.py:76-77`, `app/domain/value_objects/principal.py:38-40` | `is_member` = `authentication == "account"`, but `principal.is_guest` = `authentication == "anonymous"`. Workload principals get default ON memory (member for policy) but `PUT /me/preferences` with `enabled=true` returns 403. `memory.py:154,168,185,199,211,240` use the same narrow `is_member` | One definition: `is_member = not principal.is_guest` (or a named policy in `domain`), applied to preferences and memory routes | N | Y |
| S2-041 | security | medium | `app/infrastructure/security/jwt_authenticator.py:168-179,196-206` | `memory_scope` is validated as a snowflake because it becomes a storage key; `tenant_id` and workload `sub` are not, yet the owner key is `discord:{tenant}[:ch:{channel}]:{sub}`. `tenant_id="1:ch:2"`, `sub="3"` gives the Private owner `discord:1:ch:2:3`. Needs the bot secret (defense in depth) | Validate `tenant_id` and `sub` with `DISCORD_ID_PATTERN` for workload tokens. The memory eval `WorkloadSigner` mints `sub="ev<hex>"` (`evals/memory/credentials.py`), so it must switch to numeric ids | N | Y |
| S2-042 | maintainability | medium | `app/interface/api/routes/v2/common.py:59-73`, `app/infrastructure/database/repositories/user_repository.py:45-55` | The `owner_principal` dependency calls `record_consent_parent` (DB upsert) on every Writer request, GETs included: a write hidden in a dependency | Record the consent parent only on turn creation (where the owner first appears), or make it idempotent and cached per request | N | N |
| S2-043 | security | low | `app/interface/api/routes/auth.py:216-218` | `throttle_identity` swallows every Redis error and allows the request (fail open) for login, guest transfer and e-mail buckets, while chat admission fails closed | Keep fail-open for login availability but log at error level with a metric, and fail closed for e-mail-triggering buckets | N | Y |
| S2-044 | duplicate | low | `app/interface/api/routes/auth.py:132-143,248-253`, `app/interface/api/dependencies/security.py:36-49` | `_bearer_principal` re-implements `get_current_principal` (same 401 shape, no `request.state` cache) | Reuse `get_current_principal` with an optional variant | Y | N |
| S2-045 | naming | low | `app/interface/api/routes/auth.py:104-107` | `REFRESH_COOKIE_PATH` and `OAUTH_COOKIE_PATH_ROOT` are both `/api/v1/auth`, while every other v2 surface lives under `/api/v2`; the web client reaches auth through `API_V1_BASE` (`frontend/src/auth.js:9`) | Note in the v1 removal plan: auth is still served under `/api/v1` and is not v1 code; moving it changes cookie paths (logs users out) | Y (doc) | Y |
| S2-046 | logic bug | low | `app/interface/api/routes/auth.py:683` | `_SIGN_IN_FAILURES[type(sign_in_error)]` looks up the exact type; a subclass of one of the mapped errors would raise `KeyError` (none exist today) | Walk `type(error).__mro__` or use `isinstance` | Y | N |
| S2-047 | maintainability | low | `app/infrastructure/security/jwt_authenticator.py:249`, `app/infrastructure/security/oauth_transaction.py:11,34,43` | Module-level `jwt_authenticator` singleton and direct `settings` reads; routes import the singleton instead of a dependency, so tests patch module state | Provide the authenticator through `app/application/dependencies.py` | Y | N |
| S2-048 | maintainability | low | `app/infrastructure/security/google_oidc.py:123` | `verify_id_token` complexity 13 | Split claim checks into named helpers | Y | N |
| S2-049 | security | low | `app/infrastructure/security/jwt_authenticator.py` (workload path) | No `jti` replay check for workload tokens (lifetime 120 s, max 300 s). Accepted risk given loopback + short lifetime; record it | Document as an accepted risk in the threat model, or add a Redis `jti` set | Y (doc) | Y |
| S2-050 | comment | low | `frontend/src/auth.js:5` | Says access tokens live "only in memory/sessionStorage"; only the anonymous token is in `sessionStorage` (`:35,48`); account access tokens stay in memory | Make the comment precise | Y | N |

Verified as sound (no finding): rotating refresh cookie `HttpOnly; SameSite=Lax; Path=/api/v1/auth`
(`auth.py:155-174`); `X-Chisa-Client` CSRF guard on every cookie-bearing or account-mutating route
(`dependencies/errors.py:122-125`); admin mutations need client header plus a per-session CSRF token
(`dependencies/security.py:120-124`); OAuth with state + nonce + PKCE in a signed 10-minute cookie per provider
(`oauth_transaction.py`, `auth.py:534-577`) and link completion bound to the refresh session
(`auth.py:622-632`); Turnstile fails closed and caps token size (`turnstile.py:44-59`); TOTP step claiming and
lockout committed before raising (`admin_mfa_service.py:125-143`); step-up bound to the Admin session id
(`dependencies/security.py:182-196`); chat sessions strip `ADMIN_ONLY_PERMISSIONS` (`security.py:84-85`).

### 3.5 Counts

| Area | Findings | high | medium | low |
|---|---|---|---|---|
| Evals | 22 (S2-001…S2-019c) | 3 | 9 | 10 |
| Ingestion | 11 (S2-020…S2-030) | 1 | 3 | 7 |
| Alembic / DB | 9 (S2-031…S2-039) | 0 | 4 | 5 |
| Auth | 11 (S2-040…S2-050) | 1 | 2 | 8 |
| **Total** | **53** | **5** | **18** | **30** |

Behaviour-preserving: 32. Behaviour change: 21 (12 of them need owner approval). Owner approval overall: 17.

## 4. Work packages

Each package fits one Sonnet agent. Packages in the same wave own disjoint files. Behaviour changes carry a
failing test first and go in their own PR. Cite the requirement IDs in commits (`Refs: QUAL-008, MEM-001, ...`).

### Wave 1 (behaviour-preserving, parallel)

| WP | Findings | Owns | Notes |
|---|---|---|---|
| WP2-01 eval reporting | S2-012, S2-013 | new `evals/reporting.py`, `evals/schema.py`; `evals/report.py`, `evals/memory/report.py`, `evals/entity_link/report.py`, `evals/agentic/report.py`, `evals/emotion/compare.py`, the three `dataset.py` files | Markdown/JSON output must stay byte-identical (snapshot tests) |
| WP2-02 eval cost module | S2-007 (defaults kept), S2-009, S2-010, S2-011 | new `evals/cost.py`, `evals/gateway.py`; `evals/emotion/cost.py`, `evals/emotion/gateway.py`, `evals/agentic/cost.py`, `evals/agentic/judging.py`, `evals/agentic/cli.py`, `evals/memory/runner.py`, `evals/memory/cli.py` | Deep module: `estimate`, `SpendCap.reserve/charge`; keep `JUDGE_OUTPUT_TOKENS == evals.judge.MAX_TOKENS` test |
| WP2-03 eval targets | S2-016, S2-017 | `evals/targets.py`, `evals/persona.py`, `evals/memory/backend.py` | Public `send_turn` on `HttpChatV2Target`; no change to v1 target yet |
| WP2-04 eval test fakes | S2-019a, S2-019b | `tests/unit/evals/**`, new `tests/support/eval_fakes.py` | Test-only |
| WP2-05 ingestion I/O cleanup | S2-024, S2-025, S2-026, S2-029 | `app/infrastructure/ingestion/{bronze_store,silver_store,vector_cache,structured_store,entity_image_store}.py`, new `app/infrastructure/ingestion/files.py`, `app/interface/cli/wiki_sync.py`, `app/domain/ingestion/knowledge.py` | Keep the `.json.tmp` file name only if a test depends on it |
| WP2-06 migration hygiene | S2-032, S2-033, S2-035, S2-036 | `alembic_migrations/env.py`, `alembic_migrations/versions/*` (header comments only), `docs/DATABASE_MIGRATIONS.md`, `docs/knowledge-map.md` | Comments only in revision files; no DDL change |
| WP2-07 auth tidy | S2-044, S2-046, S2-047, S2-048, S2-050 | `app/interface/api/routes/auth.py`, `app/infrastructure/security/{jwt_authenticator,oauth_transaction,google_oidc}.py`, `app/application/dependencies.py` (authenticator provider only), `frontend/src/auth.js` (comment) | No change to claims or validation (that is WP2-10) |

### Wave 2 (behaviour changes without schema; each a separate PR with a failing test; owner approval where marked)

| WP | Findings | Owns | Depends on |
|---|---|---|---|
| WP2-08 gate semantics and exit codes | S2-001, S2-002, S2-003, S2-004, S2-015 | `evals/gates.py`, `evals/metrics.py`, `evals/emotion/metrics.py`, `evals/__main__.py`, `evals/memory/execute.py`, `evals/entity_link/execute.py`, `evals/entity_link/report.py` (verdict only) | WP2-01, owner Q1 |
| WP2-09 paid-run caps and judge dataset | S2-005, S2-006, S2-008, S2-019 | `evals/judge.py`, `evals/persona.py`, `evals/translate_queries.py`, `evals/memory/judge.py`, `evals/targets.py` (`parse_sse`) | WP2-02, WP2-03, owner Q2 |
| WP2-10 member policy and workload claims | S2-040, S2-041, S2-042 | `app/interface/api/routes/v2/{common,preferences,memory}.py`, `app/domain/value_objects/principal.py`, `app/infrastructure/security/jwt_authenticator.py` (validation), `evals/memory/credentials.py` | WP2-07, owner Q3, Q4 |
| WP2-11 corpus safety and gold integrity | S2-021, S2-022, S2-023, S2-027, S2-028 | `app/domain/ingestion/{corpus_safety,release_gates}.py`, `app/infrastructure/ingestion/gold/gold_store.py`, `app/infrastructure/ingestion/{bronze_store,silver_store}.py` (read path), `app/interface/cli/wiki_sync.py` (`_data_gate`) | WP2-05 |

### Wave 3 (schema or deletion; owner approval required)

| WP | Findings | Owns | Depends on |
|---|---|---|---|
| WP2-12 schema and dead systems | S2-020, S2-034, S2-039, S2-031 | `app/domain/models/corpus_safety_exception.py`, `app/domain/services/guardrails/injection_guard.py`, `app/infrastructure/ingestion/corpus_safety_exceptions.py`, `data/evaluations/approvals/rag05_*`, new Alembic revision, `app/infrastructure/database/owned_schema.py`, new downgrade integration test | WP2-11, owner Q5, Q6; re-index GitNexus and run impact first |

### Deferred (not assigned)

- **S2-030** corpus release lifecycle: needs an ADR-0002 decision (Q7) before any code.
- **S2-037** PII column marking: convention needs owner approval (Q8); then one package for models + coverage test.
- **S2-038** consent parent after erasure: product decision (Q9).
- **S2-043** throttle fail-open: owner choice between availability and abuse resistance (Q8-adjacent, folded into Q4).
- **S2-045**, **S2-049**: documentation of accepted state; add to the v1 removal plan and threat model when those
  docs are next touched.
- **S2-018**, **S2-019c**: removed together with the v1 flags (first survey §3.8 gate) and data clean-up.

## 5. Out of scope and open questions

### 5.1 Out of scope

Retrieval quality, persona text, Discord bot internals beyond the queries cited, frontend UI. No paid run, no
migration run against a database.

### 5.2 Questions for the owner

1. **Gate semantics (S2-001…S2-004, S2-015).** Make every blocking gate fail closed and make every eval CLI exit
   non-zero on a failed blocking gate, like the agentic suite? This changes past report verdicts if re-rendered.
2. **Spend caps (S2-005).** Add a `--max-usd` cap (default?) to `evals.judge`, `evals.persona`,
   `evals.translate_queries` and `evals run`?
3. **Member definition (S2-040).** Should a linked or unlinked Discord user (workload principal) be allowed to
   turn memory back on through `/me/preferences` and manage memory items, i.e. `member = not guest`? (MEM-001/007)
4. **Workload claim validation (S2-041, S2-043).** Reject workload tokens whose `tenant_id` or `sub` is not a
   Discord snowflake? The memory eval harness would switch to numeric fake ids. And should the e-mail throttle
   fail closed when Redis is down?
5. **Delete the chunk-level corpus-safety exception system (S2-020)** and the RAG-05 exception manifest, keeping
   only page-level exceptions?
6. **Contract migration (S2-034).** Drop `discord_interactions.user_message` and `assistant_message` now that the
   bot no longer writes them?
7. **Corpus release lifecycle (S2-030).** Wire ADR-0002 D-ING-1/D-ING-2 (auto publish/rollback) to the v2
   pipeline, or retire the lifecycle and `corpus_releases` with an ADR amendment and keep `KNOWLEDGE_CORPUS_VERSION`?
8. **PII marking (S2-037).** Approve a `info={"pii": True}` column convention with a test that erasure/export
   covers every marked column?
9. **Consent parent after erasure (S2-038).** When a server-level consent parent is erased, should its Private
   children keep inheriting OFF (store the value) or fall back to the member default ON?
