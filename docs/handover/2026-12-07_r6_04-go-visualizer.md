# R6-04: gỡ visualizer và `pipeline_tracker` (MON-060)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-07 |
| Người thực hiện | Claude (agent) theo giao việc của chủ dự án |
| Nhánh / PR | `chore/r6-04-remove-visualizer`, chưa push, chưa có PR |
| Tiên quyết của | R6-05a trở đi; xem `docs/design/r6-v1-removal-plan.md` mục G4 |

## Thay đổi

- Xoá `app/infrastructure/logging/pipeline_tracker.py` (492 dòng), `app/domain/interfaces/tracker.py`, `scripts/visualize.py`, `scripts/generate_visualizer_traces.py`, `tests/unit/test_pipeline_tracker.py`, `tests/test_visualizer_pipeline_traces.py`, `tests/test_visualizer_token_breakdown.py`, `tests/benchmark_50_visualizer_pipeline.py`, `tests/benchmark_rag_data_utilization.py` (đo bằng khoá Redis `chisa:pipeline_history`).
- Cắt các cạnh nối:
  - `llm_logger.py`: bỏ bước tracker và phần cộng token vào trace; `request_id` của log LLM nay là trace id OpenTelemetry đang hoạt động (cùng id mà `logger.py` gắn vào log), không còn lấy từ trace visualizer. Bỏ `compute_token_breakdown` (chỉ phục vụ dashboard).
  - `memory_extractor.py`, `topic_summarizer.py`: bỏ `_record_pipeline_step` (nó đẩy fact và đoạn hội thoại vào bước tracker). Log cấu trúc `log.info/warning` vốn có vẫn giữ nguyên.
  - `main.py`: bỏ subscriber Redis `start_redis_subscriber`.
  - v1: bỏ tham số/thuộc tính `pipeline_tracker` và mọi `add_step` ở 9 stage, `RAGPipeline`, `ThinkingLoopAgent`, route `chat`/`community`, `dependencies.py`; xoá `web_search_trace_payload`.
- Bỏ cấu hình `PIPELINE_TRACE_TTL_SECONDS` (settings, `.env.example`, `DATA_GOVERNANCE.md`); gỡ `ignore_imports` thừa trong `pyproject.toml`; ratchet baseline Ruff (2.162 xuống 2.005).
- Tài liệu: `STARTUP_GUIDE.md` (mục 7), `MULTIMODAL_VISION_AND_MEMORY.md` (mục 4.E), hai tệp `about.md` của bot Discord, `DEPLOYMENT_RUNBOOK.md` thêm mục 4.1 (dọn khoá Redis).
- Test mới `tests/unit/test_mon060_visualizer_removed.py`: module tracker không import được, không còn đoạn code nào trong `app`/`scripts`/`evals` ghi hai tên Redis, `request_id` là trace id OTel. Test route 404 sẵn có (`test_visualizer_public_exposure.py`) giữ nguyên.

## Quyết định

- **Quan sát v2 được giữ**: log giao dịch LLM (COST-001) vẫn ghi mỗi lời gọi qua `log_llm_transaction` của cả ba adapter; chỉ đổi nguồn `request_id` sang OTel. Không có nội dung prompt/response trong telemetry (MON-013). Không thêm cổng mới vì cổng quan sát OTel đã đủ.
- **Hành vi v1 đổi (chấp nhận, v1 sẽ bị gỡ ở R6-06b)**: `/api/v1/chat/stream` không còn phát sự kiện `loop_thinking_started` và `loop_thinking_activated` luôn `false` (tín hiệu này sinh từ bước tracker `thinking_loop_cycle_*`). Chỉ là gợi ý giao diện; nội dung trả lời không đổi. Nếu cần giữ đến R6-06b thì phải dựng lại tín hiệu bằng cơ chế riêng.
- Trace id của SSE v1 nay là `uuid4().hex` sinh tại route, không còn lấy từ tracker.
- **Giữ theo kế hoạch G4**: dòng chặn `/api/v1/visualizer*` trong `deploy/caddy/Caddyfile` và dòng kiểm 404 trong `DEPLOYMENT_RUNBOOK.md` mục 4 (phòng thủ chiều sâu, gỡ ở R6-12/13). Không sửa SRS (MON-060, mục 10): chủ dự án sửa.
- `docs/PIPELINE_ARCHITECTURE.md`, `WALKTHROUGH.md`, `PHAN_TICH_WORKSPACE_CHI_TIET.md` còn nhắc tracker/visualizer: thuộc G11, gỡ ở R6-13. `knowledge-map.md` không có hàng nào nhắc tracker hay visualizer nên không phải sửa.

## Redis cần dọn

Code không còn ghi `chisa:pipeline_history` (list) và kênh `chisa:pipeline_events`. Trên bản triển khai đã chạy v1, chạy `EXISTS` rồi `DEL chisa:pipeline_history` một lần theo `DEPLOYMENT_RUNBOOK.md` mục 4.1 (khoá có TTL 1 giờ nên thường đã tự mất). Kênh pub/sub không lưu dữ liệu. Agent này không chạy gì lên Redis thật.

## Kiểm tra

- `python -m pytest tests/unit -q`: 2.068 test qua.
- `lint-imports`: 5 contract giữ nguyên. `mypy app evals`: không lỗi. `ruff_changed_lines --base origin/HBC`: PASS. `ruff_debt_ratchet`: PASS.

## Chưa kiểm tra

- `make test-isolated` (cần Docker) và các script gốc `tests/*.py` cần dịch vụ thật (chỉ sửa để không import tracker, không chạy).
- Giao diện web v1 khi `loop_thinking_started` không còn: nhánh `onLoopThinkingStart` ở `frontend/src/App.jsx` đơn giản không được gọi.

## Việc còn lại

- R6-12/13: gỡ dòng Caddy và dòng kiểm visualizer; xoá ba tài liệu v1 còn nhắc tracker.
- Chủ dự án: cập nhật SRS (mục 1479, 1661, 1669) khi chốt R6.
