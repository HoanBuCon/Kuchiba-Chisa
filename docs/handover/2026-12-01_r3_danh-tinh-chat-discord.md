# Danh tính chat của bot Discord (R3)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `fix/r3-discord-chat-identity` (từ `feat/r3-discord-link-command`, PR #122), chưa có PR |
| Yêu cầu | IAM-009, MODE-002, MODE-007, CONV-001 |

## Vấn đề

Các đường chat và xoá ký ức của bot ký workload token với `sub = core_user_id` (UUID ngẫu nhiên theo từng guild). Core tra liên kết Discord theo `sub` nên không bao giờ khớp tài khoản đã liên kết: Chía-con không được mở `agentic` ở lượt chat, mọi người đều bị coi là khách. Chỉ `/whoami` dùng đúng id Discord.

## Thay đổi

- **Bot:** `askV2`, `ask` (cả nhánh v1) và `clearMemory` nhận `discordUserId` và dùng nó làm `sub`. Nơi gọi truyền id do Discord xác thực (`interaction.user.id` hoặc `message.author.id`), cùng nguồn với `/whoami`. Đường dẫn xoá (`/api/v1/chat/clear/{user_id}`) cũng dùng id Discord nên khớp kiểm tra "chỉ xoá của chính mình".
- **Xoá theo guild (`guildErasure.js`):** xoá ký ức Core theo id Discord. Vì ký ức Core giờ gắn với người dùng Discord chứ không theo guild, người còn hoạt động ở guild khác bị **bỏ qua** (chỉ xoá ánh xạ cục bộ của guild này) để một guild không xoá được ký ức của người ở guild khác.
- **Core: không đổi mã.** `get_effective_permissions` đã gọi `permissions_for_discord_user(sub)` (IAM-009) và `/api/v2/chat/turns` đã tính `can_use_agentic` từ quyền đó; `/api/v2/chat/turns` kẹp chế độ theo MODE-002/007. Lỗi nằm hoàn toàn ở phía bot.
- `core_user_id` **chỉ còn dùng cục bộ**: khoá bảng `discord_interactions`, `markCleared`, ánh xạ xoá guild, và đường cộng đồng v1 (`askCommunity`, `clearCommunityMemory`, ngoài phạm vi lát cắt này). Không còn gửi tới các đường chat/xoá.

## Quyết định: chủ thread và `channel_thread_id`

- **Chủ (`owner`) = `normalize(id Discord)` cho mọi người, cả đã liên kết lẫn chưa.** Liên kết chỉ đổi **quyền** (tài khoản, Chía-con, `chat:agentic`), không đổi chủ dữ liệu. Chủ không bao giờ là id tài khoản web, nên token bot không chạm được dữ liệu tài khoản (giữ tinh thần `ensure_workload_target_allowed`, SEC) và huỷ liên kết không làm mồ côi thread.
- **`channel_thread_id = uuid5(tenant:channel:owner)` giữ nguyên hình dạng** (CONV-001): DM là một thread mỗi người (kênh DM riêng từng người), kênh guild là một thread mỗi người nói trong mỗi kênh (định danh người nói nằm trong id). Người khác vào cùng kênh ra id khác, và các thao tác đọc thread đều lọc theo chủ nên không đọc chéo được.
- Hệ quả: ký ức dài hạn của người dùng Discord nay dùng chung giữa các guild và DM (trước đây tách theo guild bằng UUID ngẫu nhiên); thread vẫn tách theo guild/kênh. `/clear` ký ức riêng xoá theo người dùng, không theo guild.
- **Thread v2 Discord đã có:** chủ cũ là UUID theo guild nên không còn ai truy cập được (id chủ mới khác); không migrate vì dữ liệu trước v2 là dữ liệu bỏ đi (quyết định của chủ). Dữ liệu cũ đó cũng không bị `/clear` mới chạm tới; dọn bằng đặt lại môi trường hoặc xoá thủ công theo chủ cũ nếu cần.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `npm test` (bot, env như CI) | 41 test đạt (3 test mới: ký `sub` bằng id Discord cho v2 và v1, xoá bằng id Discord, xoá guild bỏ qua người ở guild khác) |
| `pytest tests/unit` | 1722 test đạt (8 test mới trong `tests/unit/security/test_discord_chat_identity.py`: Chía-con liên kết được agentic, member bị kẹp, chưa liên kết là khách, id do bot tự tạo không có quyền, chủ thread là id Discord chứ không phải tài khoản, thread kênh tách theo người, DM một thread mỗi người, xoá chỉ cho id của chính mình) |
| `lint-imports` | 5 hợp đồng giữ nguyên |
| `ruff_changed_lines.py` | Đạt |
| `export_openapi --check` | Không chạy: không đổi route |

Không gọi Discord thật.

## Chưa kiểm tra / việc còn lại

- Chưa chạy với Core và Discord thật; chưa có test tích hợp Postgres cho truy vấn `EXISTS` của xoá guild (đã kiểm bằng pool giả).
- Đường cộng đồng v1 vẫn ký bằng `core_user_id`; cần lát cắt riêng nếu muốn thống nhất.
- `/mode`, tuỳ chọn `mode` của `/ask` (MODE-009) vẫn chưa làm.
