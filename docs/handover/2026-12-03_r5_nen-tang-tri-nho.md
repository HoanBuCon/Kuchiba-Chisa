# Nền tảng trí nhớ R5: văn bản ở Postgres và dữ kiện có thời hạn

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-memory-facts` (từ `feat/r4-discord-mode`), chưa có PR |
| Yêu cầu | MEM-011, MEM-004, MEM-008 |

## Thay đổi

- **MEM-011:** `memory_metadata` có thêm 3 cột nullable `content`, `conversation_id`, `expires_at` (migration `c5b19e07d3a2`). `MemoryExtractor` ghi văn bản vào Postgres trước, rồi mới ghi điểm Qdrant, cùng một id. Khi một memory bị thay thế (CONTRADICT) thì dòng Postgres cũng bị xoá, nếu không dựng lại sẽ làm nó sống lại.
- Cổng `IMemoryTextStore` (domain), cài đặt `PostgresMemoryTextStore`, nối ở `container.memory_text_store`.
- Dựng lại chỉ mục: `RebuildMemoryIndexUseCase` (embed theo lô 32 bằng embedder sẵn có, ghi qua `IVectorStore.upsert_memory`). CLI: `python scripts/rebuild_memory_index.py --all` hoặc `--owner <khoá chủ thể>`.
- **MEM-004:** bảng `memory_facts` (migration `e8a4c2d61f07`), cổng `IMemoryFactRepository`, repo SQLAlchemy, dịch vụ domain `FactLedger.record(...)`. Cùng (chủ thể, subject, predicate) mà object khác thì dữ kiện cũ được đóng (`valid_to`, `superseded_by`), dữ kiện mới có hiệu lực. Object giống thì không đổi gì.
- **MEM-008:** `IPersonalDataPurge.delete_facts`, gọi trong `ClearUserMemoryUseCase` và khi rút consent (`MemoryPolicyService`). Dữ kiện chỉ bị xoá bởi xoá dữ liệu người dùng.

## Quyết định

- Khoá chủ thể giữ nguyên: job v2 truyền `str(user_id)` (UUID của `memory_subject_uuid`), cũng là `user_id` trong payload Qdrant. `memory_metadata.user_id` là UUID đó. Không đổi danh tính.
- `memory_metadata.user_id` có khoá ngoại tới `users`, mà principal v2 có thể chưa có dòng `users`; nên `save` tạo dòng `users` tối thiểu (`ON CONFLICT DO NOTHING`). Xoá dữ liệu vốn đã xoá dòng `users` nên khoá ngoại CASCADE kéo theo văn bản memory, không cần đường xoá mới.
- Thêm `conversation_id` và `expires_at` vì payload Qdrant lọc theo hai trường này; thiếu chúng thì dựng lại không cho kết quả truy hồi như cũ.
- Nhãn `user_fact` và `shared_story` ánh xạ hai chiều sang enum cũ `FACT` và `EPISODIC`. Chỉ trí nhớ cá nhân (`memories`); `guild_memories` chưa nằm trong phạm vi.
- `memory_facts` khoá theo chuỗi chủ thể như `core_memory`, không có khoá ngoại tới `users`/`messages` (lượt v2 không phải dòng `messages`). Index duy nhất một phần (`valid_to IS NULL`) bảo đảm mỗi khẳng định chỉ có một dữ kiện hiện hành; khoá ngoại `superseded_by` là DEFERRED để đóng dữ kiện cũ trước khi chèn dữ kiện mới.
- subject và predicate được so khớp và lưu ở dạng casefold, bỏ khoảng trắng thừa.

## Kiểm tra

- Test đơn vị mới: `tests/unit/test_memory_text_source_of_truth.py` (7), `tests/unit/test_memory_facts.py` (7); cập nhật test đầu migration (DB-01) và hai test xoá dữ liệu.
- `lint-imports` 5 kept; ruff changed-lines PASS; ruff debt ratchet PASS.

## Chưa kiểm tra

- Chưa chạy hai migration và các câu SQL trên Postgres thật (test chỉ biên dịch câu lệnh và dùng repo giả).
- Chưa chạy dựng lại chỉ mục với Qdrant thật; chưa đo chất lượng truy hồi sau dựng lại. Hàng cũ không có văn bản thì không được dựng lại (dữ liệu trước v2 là dùng một lần).
- `upsert_memory` của Qdrant cắt mỗi hội thoại còn 200 điểm theo độ quan trọng, nên dựng lại có thể loại bớt memory vượt trần.

## Việc còn lại

- Prompt trích xuất của `MemoryExtractor` chỉ trả `type`, `content`, `importance_score`, không có dữ kiện có cấu trúc (subject, predicate, object), nên `FactLedger` chưa được nối vào extractor. Cần một lát cắt riêng sửa prompt trích xuất (không thuộc persona) rồi gọi `FactLedger.record` trong job; job cần phiên Postgres để giữ giao dịch.
- Đọc dữ kiện hiện hành vào Composer và API xem, sửa, xoá từng dữ kiện (MEM-008).
- QUAL-008 (kịch bản nhiều phiên) có đo được hay không do chủ dự án quyết; để là nợ kỹ thuật.

- Rút quyền ghi nhớ và xoá trí nhớ đều gọi `delete_memory_texts`, nên dựng lại chỉ mục không khôi phục trí nhớ đã xoá (c2df0bf).
- Đã chạy thật trên Postgres 16 tạm (03/12): toàn bộ migration tới `e8a4c2d61f07`; đóng và thay dữ kiện; lưu văn bản idempotent; xoá users kéo theo văn bản.
