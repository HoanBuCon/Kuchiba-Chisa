# P2: bot Discord tối thiểu quyền, TLS rõ ràng, bỏ nội dung tin nhắn

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-11 | Claude (subagent) | `fix/p2-discord-least-privilege`, chưa có PR |

Refs: SEC-DATA-003, ADR-0006, MEM-007 (review SEC-2, SEC-3, TG-4).

## Thay đổi

- **Role `chisa_bot`** (migration `c5e7a9b1d3f6`): tạo nếu chưa có (`NOLOGIN NOSUPERUSER ...`), `REVOKE ALL` rồi `GRANT` theo bảng: `discord_users`, `guild_settings`, `discord_interactions` (SELECT/INSERT/UPDATE/DELETE), `guild_clear_cutoffs` (SELECT/INSERT/UPDATE), cộng `USAGE` trên sequence `id` của ba bảng BIGSERIAL. Chạy lại được. Migration không đọc secret, role luôn `NOLOGIN` sau migration.
- **Cấp mật khẩu** (`app/ops/ensure_db_roles.py`): chạy sau `alembic upgrade head` ở mỗi lần `migrate` (đã nối vào lệnh service `migrate`). Có file `CHISA_BOT_DB_PASSWORD_FILE` không rỗng thì `ALTER ROLE chisa_bot LOGIN PASSWORD` (literal do server quote bằng `format('%L')`, không vào log); không có thì giữ `NOLOGIN` và log cảnh báo không kèm giá trị. Chạy lại an toàn; xoay mật khẩu = đổi secret rồi chạy lại `migrate`.
- **Dev (`make dev-start ARGS="--discord"`):** không đổi. Bot dev đọc `DATABASE_URL` trong `discord/.env` (user dev toàn quyền, Postgres local), nên không cần role `chisa_bot`; đã ghi chú trong `discord/.env.example` và `docs/STARTUP_GUIDE.md`.
- **Compose:** service `discord` chỉ mount `chisa_bot_password`, kết nối bằng user `chisa_bot`, `DATABASE_SSL_MODE: disable`. Phần ngoài khối `discord`: định nghĩa secret mới ở đầu file và service `migrate` (thêm secret + biến `CHISA_BOT_DB_PASSWORD_FILE`) vì migration cần đọc mật khẩu.
- **TLS** (`discord/src/database/ssl.js`): chỉ còn `disable` (mặc định, mạng Docker nội bộ) hoặc `verify-full` (bắt buộc `DATABASE_SSL_CA_FILE`, `rejectUnauthorized: true`). `DATABASE_SSL=true` cũ bị từ chối lúc khởi động; `rejectUnauthorized: false` không còn trong mã.
- **SEC-3, bước expand:** bot không còn ghi `user_message` lẫn `assistant_message`; chỉ lưu độ dài trong `metadata` (`message_length`, `response_length`). Migration `b4d6f8a0c2e5` cho `user_message` nullable; model `owned_schema.py` khớp (`alembic check` không lệch).
- **Retention:** `PostgresDiscordInteractionPurger` dùng lại `GuestRetentionSweeper` (thêm tham số `label`), chạy trong `app/worker.py`, `DISCORD_INTERACTION_RETENTION_ENABLED` (bật) và `_DAYS` (30), dùng chung chu kỳ và cỡ lô của guest retention. Log đổi sang `Retention sweep finished` với `sweep`, `rows_deleted`, `batches` (trước là `threads_deleted`).
- **`/clear`:** `eraseGuildMembers` đã xoá `discord_interactions` theo `discord_guild_id` khi erasure hoàn tất và giữ lại khi chưa xong; `/clear` riêng tư của một người xoá theo `core_user_id`. Chỉ thiếu test, nay đã thêm (TG-4).

## Kiểm tra

- `tests/unit/test_discord_least_privilege.py`: danh sách GRANT khớp đúng các bảng mà mã bot truy vấn (quét `discord/src`), GRANT theo bảng không có `ALL`, migration chỉ tạo role `NOLOGIN` và không chứa mật khẩu/không đọc env, provisioning chỉ đặt LOGIN khi có secret, chạy lại idempotent và theo kịp xoay secret, không có secret thì không làm gì, log không chứa mật khẩu, `migrate` chạy `ensure_db_roles` giữa `upgrade head` và `current`, chuỗi revision, expand `user_message`, compose, truy vấn xoá của purger.
- Node (`npm test` trong `discord/`, cần `CORE_RAG_WORKLOAD_JWT_SECRET`, `DISCORD_TOKEN`, `DISCORD_CLIENT_ID`, `DATABASE_URL` giả): thêm `databaseSsl.test.js`, `interactionRepository.test.js`, hai test erasure/interaction trong `guildErasure.test.js`.
- Đã sửa pin head trong `tests/unit/test_db01_schema_ownership.py` và danh sách secret của `discord` trong `test_deployment_security.py`.

## Chưa kiểm tra

- Chạy migration trên Postgres thật (không có DB trong phạm vi việc này): cần `make test-isolated`, rồi `\dp` xác nhận quyền, rồi bot đăng nhập bằng `chisa_bot`.
- Dòng cũ trong `discord_interactions` vẫn còn `user_message` cho tới khi retention 30 ngày quét; không xoá hàng loạt trong migration.

## Nợ và việc còn lại

- **Contract:** release sau phải drop `discord_interactions.user_message` (và `assistant_message`, cũng không còn ghi) bằng migration riêng, sau khi mọi bot đã chạy bản mới.
- Tên người dùng, tên guild/kênh vẫn nằm trong `discord_interactions` (không phải nội dung chat); retention 30 ngày bao phủ. Cân nhắc bỏ hẳn khi contract.
- Thiếu secret khi chạy `migrate` chỉ cảnh báo (exit 0) và bot không đăng nhập được; đã nêu trong runbook.
- Hướng triệt để hơn: đưa bốn bảng của bot ra sau API Core (SEC-2 phương án B), chưa làm.
