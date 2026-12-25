# SEC-DATA-003: job xoá dữ liệu vãng lai quá 30 ngày

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-07 | Claude (subagent) | `feat/sec-data-003-guest-retention`, chưa có PR |

## Thay đổi

Worker nay quét định kỳ và xoá thread của vãng lai tạo quá `GUEST_RETENTION_DAYS` (mặc định 30) ngày; FK CASCADE xoá kèm `thread_turns` và `thread_summaries` (CONV-004).

- **Đánh dấu:** cột `threads.is_guest` (migration `a7d3f1c58e29`, cộng thêm, đảo được). Khoá chủ thread của vãng lai là băm UUID5 của `web:<uuid>`, nên không thể nhận ra vãng lai từ chuỗi chủ. `chat_turns` ghi `is_guest` khi tạo thread.
- **Backfill:** chỉ thread kênh `web` mà chủ không có dòng ở `accounts` lẫn `users`. Nghi ngờ thì để `false`, và job không bao giờ xoá thread `false`.
- **Quy tắc chọn xoá** (`PostgresGuestThreadPurger`): `is_guest` và `channel = 'web'` và `created_at < now - 30 ngày` và chủ không có dòng `accounts` và không có dòng `users`. Mỗi lô chọn `ORDER BY created_at LIMIT n FOR UPDATE SKIP LOCKED`, xoá, commit.
- **Chạy định kỳ:** `GuestRetentionSweeper` chạy theo timer trong `app/worker.py` (khối đăng ký nhỏ), như `RoleExpirySweeper`. Mỗi lượt tối đa `GUEST_RETENTION_MAX_BATCHES_PER_SWEEP` lô, mỗi lô `GUEST_RETENTION_BATCH_SIZE`; còn dư thì lượt sau xoá tiếp.
- **Cấu hình:** `GUEST_RETENTION_ENABLED` (mặc định bật, vì là xoá dữ liệu cá nhân theo SRS), `_DAYS`, `_INTERVAL_SECONDS`, `_BATCH_SIZE`, `_MAX_BATCHES_PER_SWEEP`.
- **Log (MON-013):** chỉ `threads_deleted` và `batches`; không id, không nội dung.

## Quyết định

- **Không dùng hàng đợi bền.** `durable_background_jobs.principal_id` là FK `users` NOT NULL; một tác vụ hệ thống không có dòng đó. Phép xoá vốn idempotent (chạy hai lần: lần hai xoá 0) và an toàn khi nhiều worker (SKIP LOCKED), nên khoá idempotency theo ngày không thêm gì. Lệch so với yêu cầu "như `memory_reflection.v1`" có chủ đích.
- **Hạn tính từ `created_at` của thread**, không từ lượt cuối. Một thread vãng lai đang dùng sẽ bị xoá ở ngày 30; client tạo thread mới. Chặt hơn và đúng chữ SRS; nếu Sếp muốn theo thời điểm không hoạt động, đổi một điều kiện (`max(turn.created_at)`).
- **Checkpoint agent** nằm ở Redis với TTL 600 giây (`AGENT_INTERRUPT_TTL_SECONDS`, tối đa 24 giờ), ngắn hơn 7 ngày của SRS. Không có bảng Postgres nào giữ hạn mức vãng lai (không thấy model nào); TTL của khoá hạn mức trong Redis chưa được rà trong việc này. Vãng lai không có trí nhớ dài hạn (`is_guest` chặn ghi trí nhớ và job tóm tắt) và không có dòng `users`, `emotion_state`, `core_memory`.
- Ranh giới an toàn: sửa tay `is_guest` hoặc lỗi gắn nhãn không đủ để xoá dữ liệu member, vì còn ba điều kiện độc lập (kênh, `accounts`, `users`).

## Kiểm tra

- `tests/unit/test_guest_retention.py` (8): cutoff, chia lô, lô đầy cuối cùng, chạy lần hai, giới hạn lô mỗi lượt, tắt cờ, vòng `run` chịu lỗi và dừng.
- `tests/integration/test_sec_data_003_guest_retention.py` (7, Postgres thật): quá hạn bị xoá kèm lượt và tóm tắt; trong hạn giữ; member và Discord mọi tuổi giữ; thread gắn nhầm nhưng chủ có `accounts` hoặc `users` giữ; chạy hai lần; xoá theo lô. Chạy trên Postgres của `docker-compose.test.yml` (đã nằm trong `make test-isolated`).
- Migration: `upgrade`, `downgrade -1`, `upgrade` và backfill kiểm bằng tay; `alembic check` sạch.
- `pytest tests/unit` đạt (2078), `ruff` changed-lines, `lint-imports`, `mypy` module đã đổi đạt.

## Chưa kiểm tra

- `make test-isolated` trọn bộ và thời gian xoá trên bảng lớn (có index một phần `ix_threads_guest_created`).
- Phép thử `accounts.id::text` không dùng index; chấp nhận được vì chỉ chạy cho ứng viên trong lô.

## Việc còn lại

- Trace redaction 14 ngày và audit Admin ≥ 1 năm của SEC-DATA-003 không thuộc việc này.
- Khi R6-03/R6-12 sửa `app/worker.py` hoặc thêm migration, cần nối lại `down_revision` và pin head trong `tests/unit/test_db01_schema_ownership.py`.
