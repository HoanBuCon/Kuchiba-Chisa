# API xem, sửa, xoá trí nhớ cá nhân và dữ kiện

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-memory-api` (từ `feat/r5-memory-facts`), chưa có PR |
| Yêu cầu | MEM-008, MEM-007 |

## Thay đổi

Sáu route dưới `/api/v2/me/memory`, cùng cổng `CHAT_V2_ENABLED`, quyền `Writer` và khoá chủ thể `memory_subject` như route core memory:

- `GET /items?limit&offset`: trí nhớ cá nhân (id, type, content, importance, created_at), mới nhất trước; `limit` 1..100 (mặc định 20), `offset` >= 0.
- `PATCH /items/{id}`: sửa nội dung (1..2000 ký tự, cắt khoảng trắng). Ghi Postgres trước, rồi embed lại và `upsert_memory` cùng point id.
- `DELETE /items/{id}`: xoá ở Postgres rồi Qdrant. `DELETE /items`: xoá hết trí nhớ cá nhân của người gọi.
- `GET /facts?history=false|true`: dữ kiện hiện hành, hoặc toàn bộ kèm `valid_from`, `valid_to`, `superseded_by`.
- `DELETE /facts/{id}`: xoá một dữ kiện.

Logic nằm ở `ManagePersonalMemoryUseCase`; route chỉ đổi dạng dữ liệu. Cổng `IMemoryTextStore` thêm `list_page`, `update_content`, `delete_for_owner`, `delete_all_for_owner`; `IMemoryFactRepository` thêm `delete_one`. `OpenAPI` đã xuất lại.

## Quyết định

- **Id của người khác trả 404**, không bao giờ 403: các câu SQL lọc theo cả id lẫn chủ thể nên không phân biệt được "không có" với "của người khác".
- **Vãng lai** (MEM-007): hai danh sách trả rỗng, sửa và xoá từng mục trả 404, xoá tất cả là no-op 204. Khác với route core memory (403) vì ở đây vãng lai không có gì để quản lý.
- **Xoá dữ kiện nằm giữa chuỗi `superseded_by`:** dữ kiện cũ trỏ tới nó được nối sang `superseded_by` của nó rồi mới xoá (khoá ngoại không có CASCADE). Dữ kiện cũ giữ nguyên `valid_to`: xoá một giá trị không làm giá trị trước đó "sống lại". Xoá dữ kiện đang hiện hành thì dữ kiện đóng trước đó có `superseded_by = NULL` và vẫn là lịch sử.
- **`DELETE /items` không dùng `ClearUserMemoryUseCase`:** use case đó xoá cả lịch sử chat, cảm xúc, thread, core memory, dữ kiện và dòng `users`, quá rộng cho "xoá trí nhớ cá nhân". Dùng thẳng `delete_all_for_owner` và `delete_by_user("memories", ...)`.
- Không ghi nội dung trí nhớ vào log hay telemetry (MON-013); use case và route không log gì.
- `memory_payload` (trước là `_payload`) trong `rebuild_memory_index.py` thành hàm công khai để sửa và dựng lại dùng chung một payload.

## Kiểm tra

- `tests/unit/test_personal_memory_management.py` (13): cô lập chủ thể (404, không đụng dữ liệu), sửa thì embed lại và upsert đúng point id, xoá chạm cả hai kho, lịch sử dữ kiện, vãng lai, giới hạn phân trang, cổng cờ, câu SQL nối lại chuỗi.

## Chưa kiểm tra

- Chưa chạy các câu SQL mới (`UPDATE ... RETURNING`, nối lại chuỗi, `rowcount`) trên Postgres thật; test chỉ dùng kho giả và biên dịch câu lệnh.
- Chưa chạy với Qdrant và embedder thật. Sửa xong mà embed hoặc upsert lỗi thì Postgres đã mới còn index cũ; `rebuild_memory_index.py --owner` sửa lại.
- Upsert khi sửa chỉ mang các trường của `StoredMemory`, nên các trường phụ khác trong payload Qdrant (như `emotion`) không được giữ, giống lúc dựng lại.
- Chưa có UI.
