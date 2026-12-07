# R6-09: gỡ pipeline ingestion legacy (ING-010)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-07 |
| Người thực hiện | Claude (agent) theo giao việc của chủ dự án |
| Nhánh / PR | `worktree-agent-aea56a515fda74498` (tách từ `HBC`), chưa push, chưa có PR |
| Tham chiếu | `docs/design/r6-v1-removal-plan.md` mục G5; ING-010, ING-006, ING-008 |

## Thay đổi

- Xoá khỏi `app/` (khoảng 3.900 dòng cùng test): `application/ingestion/{orchestrator,errors,source_resolver}.py`, `stages/` (10 stage), `sync_strategies/`; `infrastructure/ingestion/{application_factory,cli,mediawiki_source,raw_storage}.py`; `application/services/entity_cache_manager.py`; `domain/interfaces/{pipeline,storage,wiki_source,wiki_sync}.py`; `domain/entities/{chunk_models,parser_models,wiki}.py`; bốn repository `postgres_{pipeline_job,chunk_state,wiki_sync_state,entity}.py` và các Protocol `IChunkStateRepository`, `IEntityRepository`, `IAliasRepository`, `IPipelineJobRepository` trong `domain/interfaces/repositories.py`.
- Bỏ target `make ingest` (trỏ vào CLI đã xoá); runbook triển khai trỏ sang `python -m app.interface.cli.wiki_sync`.
- Bỏ cấu hình `INGESTION_WIKI_API_URL`, `INGESTION_WIKI_CATEGORIES`, `INGESTION_ALLOWED_SOURCE_HOSTS`, `INGESTION_RAW_STORAGE_DIR`, `INGESTION_SOURCE_TIMEOUT_SECONDS`, `INGESTION_SOURCE_MAX_RETRIES` khỏi `settings.py`; bỏ `INGESTION_ALLOWED_SOURCE_HOSTS` khỏi `.env.example`. Không có trong `docker-compose*.yml`. Triển khai nào còn đặt các biến này vẫn chạy (`Settings` đặt `extra="ignore"`). Giữ `INGESTION_DATA_DIR`, `INGESTION_TOKENIZER_CACHE_DIR` (v2 dùng).
- Test: xoá 10 tệp chỉ kiểm code đã xoá (`test_downloader_stage`, `test_ingestion_orchestrator`, `test_sync_strategies`, `test_ingestion_cli_contract`, `test_infrastructure_ingestion_adapters`, `test_incremental_router_versioned_build`, `test_validation_stage_sensitive_data`, `test_deterministic_ingestion_ids`, `test_corpus_safety_gate`, `test_qdrant_upsert_stage`). Cắt phần còn đúng của `test_ingestion_source_governance.py` (giữ 4 test model nguồn, bỏ 2 test resolver) và `test_corpus_safety_exceptions.py` (giữ test gate, manifest, Qdrant boundary; bỏ test stage upsert).

## Đối chiếu luật legacy (điều kiện ING-010)

| Nhóm luật legacy | Kết quả | Chỗ trong v2 / lý do |
|---|---|---|
| `templates.strip` (stub, navbox, notice, reflist...) | Đã có (đổi cơ chế) | v2 xử lý HTML đã render, không phải wikitext: `silver/cleaning.yaml` `drop` (navbox, notice, mbox, reference...), `skip_sections`, `known_markup.yaml`; template điều hướng/giao diện còn được phân loại ở `templates.yaml` (chrome vs content) |
| `templates.unroll` (quote, description, character, mc...) | Đã có (đổi cơ chế) | Wiki render sẵn ra HTML; `html_cleaner` giữ quote, `repairs` xử lý `{Male=..;Female=..}`, `variant_tooltips` |
| `quality_gate.min_tokens/min_text_len/max_boilerplate_ratio` | Đã có | `gold.yaml` `min_tokens`, `chunking.py`, `page_checks.py`, `residue_patterns`, `gates.yaml` (quarantine tối đa 2%) |
| `quality_gate.boilerplate_patterns` | Bỏ có chủ đích (đã kiểm) | "Description from the official website" đã có ở `boilerplate_lines`. Hai mẫu còn lại ("is a note found during...", "for the complete properties...") không xuất hiện ở bất kỳ corpus gold nào trong `data/ingestion/gold` (grep rỗng), nên không cần |
| `entities.stopwords/blacklist` | Bỏ có chủ đích | Là bộ lọc cho trích entity bằng regex trên văn bản. v2 dựng entity từ tiêu đề trang, infobox và liên kết (`knowledge.py`, `entity_linking.py`, `PREFIX_STOPWORDS`), nên không có đầu vào rác cần chặn |
| `categories.junk_patterns/blacklist` | Đã có (đảo hướng) | v1 loại danh sách đen; v2 chỉ nhận category trong whitelist ở `families.yaml` (+ `excluded_suffixes`), nên category rác không vào |
| `observability.log_unknown_templates` | Đã có | `known_markup.yaml` + báo cáo schema-drift của silver stage |
| `taxonomy.yaml` (element, weapon, region, faction) | Đã có (đổi cơ chế) | `families.yaml` phân loại họ trang; giá trị nguyên tố/vũ khí/khu vực đến từ infobox (`structured_store`, `knowledge.py`) thay vì danh sách alias cố định |
| `category_whitelist.json` (687 giữ / 261 bỏ) | Đã có (thu hẹp) | `families.yaml` theo họ Tier A/B (ADR-0002); các category "X Story Mentions", "Cherished Item Mentions" cố ý không nhận (loại Character Mentions ở `skip_sections`) |
| `config/system_patterns.py` | Không phải luật ingestion, **giữ** | Regex ý định chat (tóm tắt, báo cáo cảm xúc, tìm web), còn được `tool_router.py` import; sẽ đi cùng G1 ở R6-06b |

Kết luận: không thiếu luật quan trọng nào, không cần chuyển cấu hình. Chưa xoá `docs/legacy/ingestion-rules/` (xem Việc còn lại).

## Quyết định

- Giữ nguyên model SQLAlchemy `WikiSyncStateModel`, `ChunkStateModel`, `PipelineJobModel`, `PipelineEventModel`, `IngestionMetricModel`, `EntityModel`, `AliasModel`, `EntityRelationshipModel` trong `models/ingestion.py`: không viết migration ở PR này, và xoá model mà bảng còn tồn tại sẽ làm `alembic check` báo lệch. Chúng thành mã mồ côi cho tới R6-12 (xoá model cùng migration drop bảng). Không còn repository hay code đọc/ghi chúng.
- `lore_parents` (model, `LoreParentRepository`, `ILoreParentRepository`): giữ, vì `corpus_release_lifecycle.py` còn dùng; chưa xác minh v2 còn ghi (việc `vector_stage`/`gold` có thay hẳn không là câu hỏi mở, mục dưới).
- `safe_page_fetcher.py`: không đụng; chỉ `dependencies.py` v1 dùng (dòng 279), còn `test_safe_page_fetcher`.
- `dependencies.py`: không có wiring nào tới phần đã xoá (grep sạch), nên không phải sửa.

## Sự cố

- Worktree được tạo từ `main` thay vì `HBC`; đã `git reset --hard HBC` (worktree sạch) trước khi làm.

## Kiểm tra

- `pytest tests/unit`: 2070 passed.
- `lint-imports`: 5 contract giữ, 0 vỡ.
- `scripts.ci.export_openapi --check`: PASS (OpenAPI không đổi).
- `ruff check` các tệp đã sửa: sạch (riêng `settings.py` còn nợ UP007 có sẵn, không động tới).

## Chưa kiểm tra

- Test tích hợp (cần Docker, đang tắt) và `ing02` publish/rollback thật.
- Chưa chạy `make lint` đầy đủ (chỉ ruff trên tệp sửa và import-linter).

## Việc còn lại

- Bảo mật egress: `mediawiki_source.py` (đã xoá) có chặn đích mạng riêng trước khi gọi và allowlist host; `mediawiki_client.py` v2 chỉ có test từ chối redirect, URL lấy từ `sync.yaml` (không từ input người dùng). Chủ dự án xem có cần thêm guard đích riêng cho v2 không.
- Xoá `docs/legacy/ingestion-rules/` (điều kiện G5 đã đủ, nhưng chưa xoá để chủ dự án xác nhận bảng đối chiếu trên).
- Xác nhận v2 còn ghi `lore_parents`; quyết định `safe_page_fetcher` (R6-06b).
- R6-12: xoá model/bảng legacy nói trên bằng migration riêng, restore-only.
- Tài liệu nhắc ingestion legacy (`docs/INGESTION_GUIDE.md`, `reports/`) giữ làm lịch sử.
