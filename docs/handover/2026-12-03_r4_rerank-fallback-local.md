# Reranker dự phòng local (RERANKER_FALLBACK)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-rerank-fallback` (từ `feat/r4-discord-mode`), chưa có PR |
| Yêu cầu | REL-005, RAG-05, PERF-009 |

## Thay đổi

- Cấu hình mới `RERANKER_FALLBACK` (`""` mặc định, hoặc `local`). Ví dụ `RERANKER_PROVIDER=jina` + `RERANKER_FALLBACK=local` + `RERANKER_MODEL=Xenova/ms-marco-MiniLM-L-12-v2`.
- `FallbackCrossEncoderReranker` (`app/infrastructure/rag/fallback_cross_encoder_reranker.py`): chạy reranker chính trước; lỗi (hết tiền, key sai, timeout, 5xx) thì chạy local; local cũng lỗi hoặc chưa có model thì ném `RerankerUnavailableError` của reranker chính, `retriever_lore` giữ thứ tự fused như cũ.
- Cooldown `PRIMARY_COOLDOWN_SECONDS = 300` chỉ sau lỗi BILLING hoặc AUTH; hết hạn thì thử lại reranker chính.
- Local dựng lười ở lần dự phòng đầu tiên. Local là `InferenceCrossEncoderReranker` cũ (model nằm trong inference service, cũng nạp lười ở lần gọi đầu).
- Telemetry: `CounterSignal.RERANKER_SERVED` với `outcome` thuộc `primary | fallback | fused` (đã vào danh sách cho phép ở `otel.py`).
- `RerankerFailureKind.AUTH`: HTTP 401/403 không phải hết tiền nay thành AUTH (trước là PROVIDER); ánh xạ sang `provider_auth` / `auth_config`.
- `.env.example` có `RERANKER_FALLBACK`.

## Quyết định

- Dùng lại cài đặt có sẵn (`RERANKER_MODEL`, `RERANKER_TIMEOUT_SECONDS`, `RERANKER_BATCH_SIZE`, giới hạn ứng viên của `RAGTuning`), không thêm cài đặt mới cho 2 luồng, 20 ứng viên, 600 ký tự.
- `data_boundary` của lớp bọc theo reranker chính (REMOTE), nên bằng chứng không công khai vẫn bị chặn trước khi gọi bất kỳ reranker nào.
- Không dùng `RERANKER_FALLBACK=local` khi `RERANKER_PROVIDER=local` (bỏ qua, không bọc).

## Kiểm tra

- Test đơn vị: 9 test mới trong `tests/unit/test_fallback_cross_encoder_reranker.py`; sửa 3 ca 403 trong `test_api_cross_encoder_reranker.py` sang AUTH. Toàn bộ `tests/unit`: 1859 passed.
- `lint-imports` 5 kept; ruff debt ratchet PASS (2145 so với 2162); OpenAPI check PASS.

## Chưa kiểm tra

- Chưa chạy thật với Jina hay model L12, chưa đo chất lượng hay độ trễ (chủ dự án hoãn đo).
- Chưa cắt 600 ký tự mỗi đoạn và chưa đặt 2 luồng riêng cho local: dùng `INFERENCE_THREADS` và giới hạn hiện có của inference service.

## Việc còn lại

- Nếu cần, thêm cắt ký tự cho đường local sau khi đo.
