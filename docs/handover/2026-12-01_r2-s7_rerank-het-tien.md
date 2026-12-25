# Reranker hết tiền: phân loại billing và chốt chặn trước lượt đo

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude (REL-005, MON-012) |
| Nhánh | `fix/r2-rerank-billing` (từ `HBC`), chưa có PR |

## Hiện tượng

- Số dư trả trước của khoá Jina hết. Jina trả HTTP 403 với body `{"detail":"Insufficient account balance...","code":"AUTHZ_INSUFFICIENT_BALANCE"}` suốt nhiều giờ.
- `api_cross_encoder_reranker.py` gộp mọi mã khác 429 vào `RerankerFailureKind.PROVIDER`, nên các lượt đo âm thầm chạy theo thứ tự fusion (cờ degraded `rerank_jina_provider`) và trông như retrieval bị tụt chất lượng.

## Thay đổi

- **Loại lỗi mới `RerankerFailureKind.BILLING`** (`reranker.py`). Adapter nhận diện billing khi status 402, hoặc 403 mà body JSON có `code == "AUTHZ_INSUFFICIENT_BALANCE"`. Body hỏng, không phải object, hay mã khác thì vẫn là `PROVIDER`. Log chỉ ghi tên provider và status, không ghi body.
- **Cờ degraded** thành `rerank_jina_billing` (ghép từ giá trị của loại lỗi, không cần sửa `lore_search.py`). Đường `retriever_lore.py` ánh xạ sang lý do `provider_billing` và lớp lỗi `billing` (nhãn `billing` đã có sẵn trong danh sách cho phép của otel). Thêm `provider_billing` vào danh sách `fallback_reason` của `otel.py`, nếu không nhãn sẽ bị gộp thành `other`.
- **Chốt chặn eval** (`evals/reranker_preflight.py`, gọi ở đầu `python -m evals run`): một lệnh rerank nhỏ (1 câu hỏi, 2 tài liệu ngắn) tới reranker đang cấu hình. Nếu báo billing thì in thông báo ra stderr và thoát mã 2 (`EXIT_RERANKER_BILLING`) trước khi chạy ca nào. Bỏ qua khi reranker là `disabled`, `local`, hoặc thiếu khoá. Lỗi khác billing (timeout, 5xx...) không chặn, vẫn hiện ở cờ degraded. Không gọi LLM.

## Quyết định

- Chỉ chặn khi billing: các lỗi tạm thời không nên làm hỏng cả lượt đo, còn hết tiền thì kéo dài và im lặng nên cần dừng cứng.
- Chốt chặn đặt trong `evals/` (không đụng đường chạy của app) và dùng lại factory của app để cùng một cấu hình với backend.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| Adapter | 403 kèm `AUTHZ_INSUFFICIENT_BALANCE` và 402 thành `BILLING`; 403 mã khác, 403 body không phải JSON hoặc không phải object, và 500 kèm mã đó vẫn là `PROVIDER` (HTTP giả lập, không gọi Jina) |
| Chốt chặn | Billing thì ném `RerankerBillingError` sau đúng 1 lần gọi 2 tài liệu; thành công và lỗi khác thì qua; `disabled`/`local` thì không gọi; `evals run` thoát mã 2 và không chạy ca nào |

## Chưa kiểm tra

- Chưa gọi Jina thật (cố ý, theo yêu cầu); định dạng 403 dựa trên phản hồi đã ghi nhận trong sự cố.
- Chưa có cảnh báo vận hành cho `rerank_*_billing` ngoài cờ degraded và log `reranker_billing_exhausted`.
