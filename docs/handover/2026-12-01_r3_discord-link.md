# Lệnh /link và /whoami của bot Discord (R3)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r3-discord-link-command` (từ `origin/HBC`), chưa có PR |
| Yêu cầu | IAM-006, IAM-009, MODE-009, CH-003, CH-005 |

## Thay đổi

- **`/link` (bot):** trả lời **ẩn** (ephemeral) đường dẫn trang web nơi người dùng đăng nhập rồi bấm "Liên kết Discord" (luồng `intent=link` có sẵn). URL lấy từ cấu hình `CHISA_WEB_LINK_URL`; bỏ trống thì bot nói phần liên kết chưa mở được. Bot không nhận mật khẩu hay token trong Discord; lời nhắn có nhắc Senpai đừng gửi chúng cho ai. Chỉ chấp nhận URL `http(s)` không kèm tài khoản/mật khẩu (`parseHttpUrl`), giá trị khác coi như chưa cấu hình. Lời lẽ là hằng số cố định, giọng Chisa, không qua LLM.
- **`/whoami` (bot):** trả lời ẩn cho biết Discord đã liên kết tài khoản Chisa hay chưa và trần chế độ (Advanced hoặc Agentic). Không hiển thị id, email hay tên vai trò. Có giới hạn tốc độ riêng; lỗi Core chỉ ra câu cố định, không lộ chi tiết lỗi.
- **Endpoint Core mới, chỉ đọc:** `GET /api/v2/me/discord-link` (`app/interface/api/routes/discord_identity.py`) trả đúng `{linked: bool, mode_ceiling: "advanced"|"agentic"}`. Chỉ nhận workload credential của bot (scope `chat:write`); tài khoản web và khách bị 403. `AuthzService.discord_identity` tách trạng thái liên kết khỏi quyền (`permissions_for_discord_user` gọi lại nó, hành vi cũ giữ nguyên). Trần là `agentic` khi tài khoản đã liên kết có quyền `chat:agentic` (Chía-con), còn lại là `advanced`.
- Hợp đồng `docs/api/openapi.json` đã xuất lại (chỉ thêm route mới), `--check` đạt. Đã ghi biến mới vào `discord/.env.example`.

## Quyết định

- Dùng lại scope `chat:write` cho endpoint này thay vì thêm scope mới vào danh sách cho phép của workload, để không nới hợp đồng token; có thể tách scope riêng nếu sau này cần.
- Chủ thể (`sub`) của token `/whoami` là **id Discord thật** của người dùng, đúng IAM-009.
- Chưa làm lệnh tiền tố `c!link`/`c!whoami`; chỉ lệnh gạch chéo như yêu cầu.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `npm test` (bot) | 38 test đạt (12 test mới: trả lời ẩn, không có URL, URL không hợp lệ, đã/chưa liên kết, không lộ định danh, lỗi và giới hạn tốc độ, client Core) |
| `pytest tests/unit` | 1686 test đạt (8 test mới cho endpoint và dịch vụ) |
| `lint-imports` | 5 hợp đồng giữ nguyên |
| ruff trên file đã sửa, `ruff_changed_lines.py`, `ruff_debt_ratchet.py` | Đạt |
| `export_openapi.py --check` | PASS |

Không gọi Discord thật trong test.

## Chưa kiểm tra / việc còn lại

- Chưa đăng ký lệnh với Discord thật (`npm run register:commands`) và chưa chạy thử với Core thật.
- Chưa có VPS/tên miền công khai và chưa có trang web liên kết Discord (frontend mới có Google), nên `CHISA_WEB_LINK_URL` phải để trống cho đến khi có; đây là nợ kỹ thuật đã biết.
- **Phát hiện cần xử lý:** các đường chat hiện tại của bot (`askV2`, `ask`, `clear`) ký token với `sub = core_user_id` (UUID ngẫu nhiên theo từng guild), không phải id Discord. Vì vậy giải danh tính IAM-009 ở các đường đó sẽ không khớp tài khoản đã liên kết cho đến khi bot gửi id Discord làm `sub`. `/whoami` đã dùng đúng id Discord. Cần một lát cắt riêng (kèm kiểm tra `ensure_workload_target_allowed`).
- `/mode` và tuỳ chọn `mode` trong `/ask` (MODE-009, CH-003) chưa nằm trong lát cắt này; trang trợ giúp `/help` chưa liệt kê hai lệnh mới.
