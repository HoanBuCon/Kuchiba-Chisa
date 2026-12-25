# Lệnh /memory của bot Discord

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-discord-memory-command` (từ `feat/r5-memory-api`), chưa có PR |
| Yêu cầu | MEM-008, MEM-009 |

## Thay đổi

- `discord/src/commands/memory.js`: lệnh `/memory` với ba lệnh con `on`, `off`, `status`. Trả lời ephemeral, tiếng Việt ngắn, luôn nói rõ "chỉ áp dụng ở server này".
- `status` gọi `GET /api/v1/chat/me/memory-consent`; `on` gọi `PUT {enabled: true, retention_days: 365}`; `off` gọi `PUT {enabled: false}` sau khi người dùng bấm nút xác nhận (30 giây không bấm hoặc bấm "Giữ lại" thì không làm gì).
- `coreRagClient.js`: thêm `getMemoryConsent` và `setMemoryConsent`, cùng cách ký workload token như `/mode` (scope `chat:write`, `subjectId` là Discord id, `tenantId` là guild). Backend tự suy ra `memory_subject` theo guild của token nên đồng ý chỉ có hiệu lực ở guild đó; trong DM thì theo Discord id.
- Lệnh tự được đăng ký vì `register-commands.js` và `loadCommands.js` đọc cả thư mục `commands/`.
- Cập nhật `help.md` và `help/home.md`.

## Quyết định

- Không đổi backend, không thêm đường xác thực mới. Lỗi dùng chung một câu cố định, không lộ chi tiết lỗi của Core.
- Chỉ người bấm lệnh mới bấm được nút xác nhận (lọc theo user id).

## Kiểm tra

- `discord/test/memoryCommand.test.js` (10): status bật và tắt, `on` gửi 365, `off` cần xác nhận (xác nhận, huỷ, hết giờ), guild được chuyển tiếp (kể cả DM), lỗi backend, giới hạn tốc độ, và phía client (URL, method, body, token).
- `npm test` trong `discord/`: 64/64 đạt. `npm run check` đạt. CI không có bước lint JS.

## Chưa kiểm tra

- Chưa chạy trên Discord thật: nút bấm, `awaitMessageComponent` và đăng ký lệnh chỉ được kiểm bằng đối tượng giả.
- Chưa gọi API thật; route `/api/v1/chat/me/memory-consent` được lấy từ mã backend, chưa chạy.
- Lệnh chưa đăng ký lên Discord (cần chạy `npm run register:commands`).
