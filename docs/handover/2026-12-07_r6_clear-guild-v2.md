# R6: `/clear` quản trị guild trên v2

| | |
|---|---|
| Ngày | 07/12/2026 |
| Người thực hiện | Claude (subagent) |
| Nhánh / PR | `feat/r6-guild-clear-v2`, chưa push, chưa có PR |
| Tham chiếu | IAM-009, SEC-DATA-002, CONV-005, [kế hoạch gỡ v1](../design/r6-v1-removal-plan.md) |

## Thay đổi

- **Endpoint (chỉ workload Discord, sau cờ `CHAT_V2_ENABLED`):**
  - `DELETE /api/v2/guilds/me/memory?mode=community|private|all`: xoá theo guild trong JWT.
  - `DELETE /api/v2/guilds/me/community-memory`: dấu vết cộng đồng của chính người gọi (`/clear mode:community scope:self`).
- **Phân quyền (giống v1):** bot kiểm tra quyền Discord rồi ký scope. `community` cần `community:clear:any`, `private` cần `chat:clear:any`, `all` cần cả hai, self cần `community:clear:self` và có `channel_id`. Thiếu scope, không phải workload/discord, hoặc `tenant_id` rỗng hay `DM` thì 403. Guild lấy từ `tenant_id` của token; tham số hay body tự khai guild bị bỏ qua.
- **Phạm vi từng chế độ:**
  - `community` + all: `ClearCommunityMemoryUseCase` (guild_memories trên Qdrant, ambient mood, topic summary, rolling buffer, bộ đếm các kênh). Không đụng trí nhớ cá nhân.
  - `private` + all: `ClearUserMemoryUseCase` cho từng thành viên của guild đó (thread, ký ức, facts, core memory, cảm xúc). Danh sách thành viên đọc từ `discord_users` theo `discord_guild_id`; khoá chủ là `discord:{guild}:{id}`.
  - `all` (nuke): hai việc trên.
  - community + self: `ClearCommunityMemoryUseCase` scope self với kênh và người từ token.
- **Cô lập:** chỉ khoá `discord:{guild của token}:*`; guild khác, DM (khoá thuần) và tài khoản web không bị chạm. Thành viên có id trùng một tài khoản web (`ensure_workload_target_allowed`) bị bỏ qua và đếm trong `members_skipped`.
- **Idempotent:** chạy lại là an toàn; trả 200 `{status: ok, members, members_pending, members_skipped}` khi xong, 202 `pending_retry` khi còn bước chưa được xác nhận (mỗi chủ có erasure job riêng). Phản hồi và log chỉ chứa số đếm.
- **Sửa lỗi nhỏ:** `ClearCommunityMemoryUseCase` nay xoá cả khoá `topic_summary:revision` (v2 đọc khoá này; còn sót thì bản tóm tắt mới có revision thấp hơn sẽ không được công bố).
- **Discord:** `clearGuildMemory`, `clearOwnCommunityMemory`; `clearCommunityMemory` và `eraseGuildMembers` (nuke, private all) gọi v2 khi `CORE_RAG_CHAT_V2` bật, cờ tắt giữ v1. Cutoff vẫn do bot đặt trước khi gọi (`guildClearCutoffCache` và `guild_clear_cutoffs`) vì v2 community đọc transcript do bot gửi, nên bot tiếp tục lọc tin cũ như v1. Community all nay báo "xoá chưa hoàn tất" khi Core trả `pending_retry` (trước đây bỏ qua kết quả). Bot chỉ xoá `discord_users` sau khi Core xác nhận xong, vì Core đọc danh sách thành viên từ chính bảng này.
- `docs/api/openapi.json` đã cập nhật.

## Quyết định

- Xử lý đồng bộ từng thành viên rồi trả 202 nếu còn dở, thay vì hàng đợi riêng: dùng lại đúng erasure job sẵn có, chạy lại để hoàn tất. Guild rất lớn có thể chạm timeout của bot (60 giây mặc định); khi đó bot báo chưa hoàn tất và lệnh chạy lại được.
- Danh sách thành viên là các thành viên bot từng gặp (bảng ánh xạ). Người chưa từng được ánh xạ không có dữ liệu để xoá.

## Kiểm tra

- `tests/unit/test_guild_memory_v2.py` (22 hàm test, có tham số hoá): non-admin 403 cho cả ba chế độ, thiếu một scope vẫn 403, principal web, tenant rỗng/DM, guild lấy từ token, cô lập guild khác/DM/web, phạm vi từng chế độ, bỏ qua thành viên trùng tài khoản web, idempotent, 202 rồi chạy lại xong, phản hồi không chứa định danh, self community, truy vấn thư mục lọc đúng guild.
- Discord: 78/78 test bot đạt (thêm test client và `eraseGuildMembers` v2).
- `pytest tests/unit`: 2095 đạt. `ruff` trên file đã đổi (file mới sạch; 3 cảnh báo E501 cũ trong `dependencies.py` không do thay đổi này), `lint-imports` 5 hợp đồng, `mypy` module đã đổi, `export_openapi` đều đạt.

## Chưa kiểm tra

- Chạy thật với Postgres, Qdrant, Redis và Discord; `make test-isolated`.

## Việc còn lại

- R6-08: xoá `routes/community.py` (`/community/clear`) và đường `clearMemory` v1 khi gỡ cờ.
