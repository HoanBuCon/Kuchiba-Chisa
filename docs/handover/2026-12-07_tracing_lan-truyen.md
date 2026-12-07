# Lan truyền trace giữa bot, Core và job nền (MON-015, MON-016)

| | |
|---|---|
| Ngày | 2026-12-07 |
| Người thực hiện | Claude (lát cắt 2D của tracing) |
| Nhánh / PR | dựa trên `feat/tracing`, chưa có PR |

## Thay đổi

- **Job nền:**
  - `PostgresTurnCommit` ghi `traceparent` W3C của span hiện tại vào `payload["trace_id"]` của job trí nhớ và job tóm tắt.
  - `RedisCommunityContext` làm tương tự cho job tóm tắt community.
  - Telemetry được tiêm qua constructor; mặc định là `NoopOperationalTelemetry`.
- **Worker:** `worker.job` mở với `link=` là giá trị đã lưu. Retry dùng lại cùng payload nên giữ cùng link.
- **Log (MON-015):** processor `_add_trace_context` (`app/infrastructure/logging/logger.py`) đã có sẵn trên `feat/tracing`: thêm `trace_id` và `span_id` khi có span, bỏ khi không. Lát này chỉ thêm test.
- **Bot (MON-016):**
  - `coreRagClient.js` sinh `traceparent` (`00-<32 hex>-<16 hex>-01`, `crypto.randomBytes`, không cho phép id toàn số 0) cho mỗi lời gọi Core.
  - Các lần thử lại của cùng một request giữ nguyên trace id.
  - Log của bot ghi `traceId` (không ghi nội dung tin nhắn).

## Quyết định

- **Không đổi schema.** Bảng `durable_background_jobs` không có cột `trace_id`; "trường có sẵn" là khoá `trace_id` trong payload JSONB (đã có ở vài payload v1, giá trị `None`). Traceparent dài 55 ký tự, nằm gọn trong giới hạn 8 KiB mỗi chuỗi. Không cần migration.
- Helper thuần ở domain: `with_trace_link` và `trace_link` trong `app/domain/models/background_job.py`. `trace_link` kiểm tra đúng định dạng W3C và loại id toàn số 0, nên giá trị cũ (v1 lưu 32 hex), rác hay sai kiểu đều bị bỏ qua, không lỗi.
- **Mỗi request Core một trace id**, không phải mỗi tin nhắn Discord. Một tin nhắn v2 chỉ gọi Core một lần (`askV2`), nên trace id của lượt chat là trace id của tin nhắn. Các lệnh như `/clear`, `/memory` là request riêng, mỗi cái một trace.
- Job reflection hằng tuần và job consolidation không gắn link: chúng không được xếp hàng từ một lượt chat.

## Kiểm tra

- `tests/unit/test_tracing_propagation.py` (11 test): job trong span có traceparent hợp lệ cùng trace id với lượt; không có span thì payload nguyên vẹn; worker span có link và giữ link khi retry; giá trị cũ hoặc sai bị bỏ qua; processor log thêm hoặc bỏ id.
- `discord/test/traceparent.test.js` (3 test): định dạng, tính duy nhất, header trên mọi request và retry giữ trace id.
- Cập nhật `test_be01_durable_worker.py` cho tham số `link=None`.
- `tests/unit` đầy đủ: 2126 passed. `npm test` trong `discord/`: 88 passed. import-linter: 5 kept.

## Chưa kiểm tra

- Chưa chạy với Jaeger thật hay Postgres thật; test dùng exporter bộ nhớ và hàng đợi giả.
- Chưa kiểm tra middleware Core đọc header `traceparent` từ bot ở môi trường chạy thật.

## Việc còn lại

- Job tóm tắt community đọc `payload["trace_id"]` và truyền vào summarizer như trace id v1; hiện chỉ dùng để log, nên traceparent đầy đủ ở đó vô hại nhưng nên dọn khi gỡ v1.
- Span phía bot (xem mục 6 của `docs/design/tracing.md`).
