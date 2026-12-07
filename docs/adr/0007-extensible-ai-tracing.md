# ADR-0007: Trace pipeline AI v2 dựa trên danh mục bước và GenAI semantic conventions

- Trạng thái: **Accepted**
- Ngày: 2026-12-07
- Người quyết định: chủ dự án (yêu cầu thiết kế trace mở rộng được khi pipeline AI thay đổi)
- Liên quan: MON-010, MON-012, MON-013, MON-014, MON-015, MON-016, STD-OBS-001…003, SRS §13.5; thiết kế chi tiết trong `docs/design/tracing.md`

## Bối cảnh

Hệ thống trace v1 (`pipeline_tracker`, visualizer) đã bị gỡ ở R6-04. Phần thay thế bằng OpenTelemetry mới phủ request HTTP, lời gọi LLM, rerank và job nền. Các bước của lượt chat v2 và các bước Agentic chưa có span. Ngoài ra có ba chỗ lệch SRS:

- SDK lấy mẫu 5%, trong khi §13.5 yêu cầu gửi 100%.
- Không có `chisa.lane`, dù collector dùng nó để giữ trace Agentic.
- Bot không gửi `traceparent`.

`llm_logger` của v1 vẫn ghi file riêng, trùng việc với span LLM.

Pipeline AI còn đổi nhiều (bước mới, node LangGraph mới, công cụ mới). Allowlist viết tay như `_STAGES` sẽ trôi khỏi code.

## Quyết định

1. **Giữ cổng `IOperationalTelemetry` ở domain và mở rộng tương thích ngược.**
   - Thêm các operation `chat.turn`, `ai.step`, `invoke_agent`, `agent.node`, `execute_tool`.
   - Thêm 6 nhãn có giới hạn: `mode`, `lane`, `step`, `step_kind`, `tool`, `node`.
   - Thêm `set_turn(UUID)` cho thuộc tính span `chisa.turn_id`.
   - Thêm lan truyền `traceparent` và span link cho job nền.
2. **Danh mục bước là nguồn sự thật duy nhất.**
   - Bước Advanced đăng ký bằng `register_step(name, kind)`.
   - Node LangGraph được bọc span và tự đăng ký khi dựng graph.
   - Tên công cụ lấy từ registry công cụ.
   - Allowlist của adapter suy ra từ danh mục này.
3. **Span theo OpenTelemetry GenAI semantic conventions,** ghim phiên bản 0.66b2.
   - Lời gọi LLM có tên span `chat`.
   - Content capture luôn tắt.
4. **Lấy mẫu:** SDK 100%, collector `tail_sampling`.
5. **Dev dùng Jaeger** trong compose dev. Production M0 chỉ có collector.
6. **Bot sinh và gửi `traceparent` cho mỗi tin nhắn,** chưa dùng OTel JS SDK.
7. **Gỡ `llm_logger`.**

## Hệ quả

- **Chi phí khi pipeline đổi:**
  - thêm node LangGraph hoặc công cụ: không phải sửa telemetry;
  - thêm bước Advanced: một dòng đăng ký và một `with telemetry.step(...)`.
- **Test hợp đồng** bắt tên bước chưa đăng ký, node không có span, và nội dung lọt vào telemetry.
- **Lưu lượng từ app tới collector tăng,** vì SDK gửi 100% thay vì 5%. Collector vẫn cắt bớt trước khi gửi tới backend hosted.
- **Danh mục bước là trạng thái toàn cục** đăng ký lúc import. Tên trùng phải báo lỗi ngay khi khởi động.

## Phương án đã cân nhắc

- **Gọi OTel API trực tiếp trong code ứng dụng:** vi phạm luật lớp §3.5.3 và khó test.
- **Mỗi bước một giá trị `TraceOperation`:** mỗi lần đổi pipeline phải sửa enum.
- **Callback LangChain hoặc OpenInference auto-instrumentation:** thêm phụ thuộc và khó bảo đảm không ghi nội dung (MON-013).
- **Phoenix cho dev:** nặng hơn Jaeger. Vì span đã theo GenAI conventions, có thể chuyển sau mà không đổi code.
