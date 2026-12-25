# Vệ sinh nhật ký (P1, SEC-4)

| | |
|---|---|
| Ngày | 11/12/2026 |
| Nhánh | `fix/p1-log-hygiene` (chưa push, chưa có PR) |
| Yêu cầu | MON-013, STD-SEC-002 |

## Thay đổi

- `log_redaction.py` chuyển từ danh sách cấm sang **danh sách cho phép**: giá trị chuỗi/đối tượng chỉ hiện khi tên trường thuộc nhóm an toàn (trường khung, enum, handle) hoặc có hậu tố/tiền tố siêu dữ liệu (`_id`, `_count`, `_chars`, `_ms`, `has_`...). Trường lạ bị che mặc định. Số, bool, None, UUID, datetime, Enum luôn giữ; mapping được che từng mục (giữ `extra={"failure_class": ...}`). Tên chứa mật khẩu/khoá vẫn bị che dù khớp hậu tố.
- `memory_extractor.py`: log xung đột trí nhớ chỉ ghi `new_content_chars`, không ghi nội dung.
- `json_parser.py`: `raw_preview` (trích đoạn đầu ra LLM) đổi thành `raw_chars`.
- `error=str(e)` đổi thành `error_type=type(e).__name__` ở các file v2/dùng chung (topic_summarizer, image_ingestion, memory_extractor, reranker, retriever_memory, user_state_cache, redis_service, engine, search providers, qdrant_service, main, background_tasks). Thông điệp lỗi của nhà cung cấp có thể lặp lại prompt nên không còn được ghi.
- `deploy/otel/collector.yaml`: tắt pipeline `logs` và receiver `filelog/docker` cho đến khi danh sách cho phép được chứng minh (thân log json của docker là văn bản tự do, processor thuộc tính không lọc được).
- `.env.example`: thêm `LANGSMITH_TRACING=false`.

## Quyết định

- Giữ `LOG_UNSAFE_CONTENT_DEBUG` (chỉ dev, đã bị từ chối ngoài dev).
- Không sửa `docker-compose.yml`: mount `/var/lib/docker/containers` vẫn còn, vô hại khi receiver tắt; agent khác sở hữu file này. Nên đặt `LANGSMITH_TRACING=false` ở compose nếu muốn chắc chắn.

## Kiểm tra

- Test mới trong `tests/unit/security/test_log_content_redaction.py`: che trường lạ, giữ trường cho phép, mật khẩu, log memory_extractor, collector không có pipeline logs.

## Chưa làm

- Các `error=str(...)` còn lại nằm ở file chỉ v1 (chat_pipeline, chat_engine, rag/pipeline, tools, routes/chat...) sẽ bị allowlist che (`error` không thuộc danh sách) và biến mất cùng R6.
- `persona_loader.py` (2 chỗ `error=str(e)`) là nội dung được bảo vệ, không sửa; allowlist che giá trị.
- Traceback qua `exc_info` vẫn mang thông điệp ngoại lệ nguyên văn.
