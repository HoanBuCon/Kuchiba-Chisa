# `/clear` guild chạy thành job nền bền vững

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/guild-clear-job` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | IAM-009, SEC-DATA-002, REL-004, MON-013 |

## 1. Thay đổi

- **API:** `DELETE /api/v2/guilds/me/memory?mode=community|private|all` không xoá trong request nữa mà xếp một job `guild_clear.v1` vào `durable_background_jobs`, trả `202` `{status: "accepted", job_id, mode, already_queued}`. Quyền giữ nguyên (workload Discord, guild lấy từ token, scope theo mode như trước).
- **Chống trùng:** nếu cùng guild và mode đã có job `pending`, `running` hoặc `retry_scheduled` thì trả lại job đó với `already_queued: true`. Kiểm tra và xếp job chạy trong một giao dịch, tuần tự hoá bằng `pg_advisory_xact_lock` theo (guild, mode), nên hai request song song không tạo hai job. Không cần migration.
- **Trạng thái:** `GET /api/v2/guilds/me/memory/jobs/{job_id}` trả `{job_id, mode, status}` với `status` là `running`, `completed` hoặc `failed` (từ `dead_letter`). Cần token workload của guild đó và ít nhất một scope admin, rồi đủ scope của mode của job; job của guild khác hoặc không có thì `404`.
- **Worker:** `GuildClearJobHandler` (`app/infrastructure/background/guild_clear_handler.py`, đăng ký trong `app/worker.py`) dùng lại nguyên `ClearGuildMemoryUseCase`. Mỗi lần chạy commit tiến độ rồi, nếu còn bước chưa xong, ném `GuildClearIncompleteError` để hàng đợi retry (tối đa 5 lần, backoff sẵn có); hết lượt thì thành `failed`. Việc xoá vốn idempotent nên chạy lại chỉ làm phần còn dang dở. Quy tắc bỏ qua thành viên trùng tài khoản web (`ensure_workload_target_allowed`) giữ nguyên, nay nằm ở handler.
- **Use case xếp job:** `RequestGuildClearUseCase` (`app/application/usecases/request_guild_clear.py`), cổng `IGuildClearJobs` và adapter `PostgresGuildClearJobs`. Cột `principal_id` của bảng job bắt buộc trỏ tới `users.id`, nên job thuộc về một user tổng hợp cho từng guild (`uuid5("guild-clear:{guild}")`), không bao giờ là khoá thành viên: xoá thành viên xoá luôn dòng `users` của họ và sẽ kéo theo job (cascade) nếu dùng khoá đó.
- **Bot Discord:** `coreRagClient.clearGuildMemory` giờ xếp job rồi hỏi trạng thái mỗi 3 giây (tối đa 12 phút, nằm trong 15 phút của token interaction), trả `ok`, `pending_retry` (job `failed`) hoặc `in_progress` (quá hạn chờ). Nhờ vậy `eraseGuildMembers`, `/clear community all` và bản prefix không đổi luồng xử lý; chỉ thêm `onStarted`. `/clear` sửa phản hồi đã defer thành "Chisa bắt đầu dọn rồi" ngay khi Core nhận job (prefix gửi một tin trả lời), sau đó sửa tiếp thành kết quả cuối. Quá hạn chờ thì báo "vẫn đang dọn" và giữ nguyên ánh xạ thành viên; chạy lại lệnh sẽ gia nhập job đang chạy. Cấu hình: `CORE_RAG_GUILD_CLEAR_POLL_MS`, `CORE_RAG_GUILD_CLEAR_WAIT_MS`.
- `docs/api/openapi.json` đã cập nhật.

## 2. Quyết định

- Giữ `DELETE` và đường dẫn cũ (đổi `200` thành `202` có `job_id`), thêm một `GET` trạng thái thay vì đường dẫn mới cho thao tác xoá; một luồng duy nhất cho mọi quy mô guild.
- Kết quả đếm (số thành viên, bị bỏ qua, còn chờ) không còn trả về cho bot vì bảng job không có cột lưu; chỉ ghi log không chứa nội dung (MON-013), không có ID người dùng hay guild.
- Bot chỉ xoá ánh xạ `discord_users` khi job `completed`, vì Core đọc danh sách thành viên từ chính bảng đó lúc job chạy. Nếu bot khởi động lại giữa chừng, ánh xạ còn nguyên và chạy lại `/clear` là an toàn.
- Dòng `users` tổng hợp của guild (`username = system:guild-clear`, `is_active = false`) tồn tại sau lần `/clear` đầu tiên, không chứa dữ liệu. Vì không hoạt động nên job suy ngẫm ký ức hằng tuần và các vòng quét thành viên khác bỏ qua nó (sửa sau review).

## 3. Kiểm tra

- Test đơn vị mới trong `tests/unit/test_guild_memory_v2.py` (viết lại phần chạy đồng bộ): xác thực và cô lập guild của route, `202` có `job_id`, dedupe, trạng thái theo guild và scope, handler theo từng mode, thành viên trùng tài khoản web, retry sau khi lỗi từng phần, payload lệch phong bì, use case xếp job (user tổng hợp, key riêng cho từng lần, lock), truy vấn adapter giới hạn theo guild và loại job.
- Bot: `npm test` trong `discord/` (đã thêm test cho xếp job, poll, `failed`, quá hạn, lỗi 404 khi poll, `onStarted`, `inProgress`).
- `make test`, `make lint`, `make openapi-check` (xem kết quả trong báo cáo commit).

## 4. Chưa kiểm tra

- Chưa chạy với PostgreSQL, Redis, Qdrant và worker thật (`pg_advisory_xact_lock` và truy vấn JSONB chỉ kiểm tra qua biên dịch câu lệnh); chưa thử `/clear` trên guild lớn thật trong Discord.
- Chưa chạy `make test-isolated`.

## 5. Việc còn lại

- Cần worker (`app/worker.py`) đang chạy thì `/clear` guild mới được xử lý; nếu không, bot sẽ báo "vẫn đang dọn" sau 12 phút.
- Chưa có metric riêng cho job này ngoài số liệu chung của hàng đợi (REL-004).
