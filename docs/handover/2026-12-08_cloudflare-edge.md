# Cloudflare edge: IP thật, heartbeat SSE, Tunnel tùy chọn

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/cloudflare-edge` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | STD-SEC-002, STD-DOC-007 (không đổi hành vi API) |

## 1. Thay đổi

- **IP thật sau Cloudflare.** `deploy/caddy/Caddyfile` thêm `trusted_proxies` (nạp từ `deploy/caddy/cloudflare_ips.caddy`: dải IPv4/IPv6 Cloudflare đã công bố, kèm container `cloudflared` `172.28.0.20/32`), `client_ip_headers CF-Connecting-IP X-Forwarded-For` và `trusted_proxies_strict`. Snippet `client_address` ghi đè `X-Forwarded-For` bằng `{client_ip}` và bỏ `CF-Connecting-IP` trước khi chuyển lên `app`, nên `_trusted_client_ip` của rate limiter (chỉ tin Caddy `172.28.0.10/32`) nhận đúng một địa chỉ đã kiểm. Chỉ `rate_limiter.py` đọc IP client; không chỗ nào khác đọc `X-Real-IP`.
- **Heartbeat SSE.** `app/interface/api/sse.py::with_heartbeat` bọc một async iterator và chèn `: ping\n\n` khi nguồn im quá `SSE_HEARTBEAT_SECONDS` (mặc định 15, giới hạn 1 đến 60). Áp dụng cho `POST /api/v2/chat/turns` và luồng v1 `/api/v1/chat/stream`. Khi client ngắt, tác vụ đọc đang chờ bị huỷ và nguồn được `aclose()`.
- **Parser bỏ dòng chú thích.** `frontend/src/chatV2.js` bỏ khối chỉ gồm dòng `:`; `frontend/src/App.jsx` (v1) vốn đã bỏ qua vì chỉ xử lý tên sự kiện đã biết; `discord/src/services/coreRagClient.js::parseTurnEvents` bỏ khối chú thích.
- **Cloudflare Tunnel (tùy chọn).** Dịch vụ `cloudflared` (`cloudflare/cloudflared:2026.12.0`, profile `tunnel`, `tunnel --no-autoupdate run`, token từ `CLOUDFLARE_TUNNEL_TOKEN`), IP cố định `172.28.0.20`, phụ thuộc `web`. `CHISA_SITE_ADDRESS` (mặc định `${CHISA_DOMAIN}`) đặt `:80` cho chế độ tunnel. `deploy/compose.tunnel.override.yml` bỏ `ports` của `web` bằng `!reset` (cần Compose v2.24 trở lên).
- **Tài liệu.** Mục "Cloudflare (free plan)" trong `docs/SECURITY_DEPLOYMENT.md`, đoạn tóm tắt trong `docs/DEPLOYMENT_RUNBOOK.md`; `.env.example` thêm `CHISA_SITE_ADDRESS`, `CLOUDFLARE_TUNNEL_TOKEN`, `SSE_HEARTBEAT_SECONDS`.

## 2. Quyết định

- Danh sách dải Cloudflare nằm cứng trong repo, không tải lúc chạy; làm mới thủ công theo chú thích đầu file snippet.
- Không thêm biến môi trường cho danh sách proxy tin cậy: một biến rỗng làm Caddy lỗi cú pháp, còn file mount cho phép thay danh sách mà vẫn kiểm được bằng test.
- Chạy không qua Cloudflare vẫn an toàn: Caddy bỏ qua `CF-Connecting-IP` và `X-Forwarded-For` từ mọi peer ngoài danh sách.

## 3. Sự cố

- Công cụ chạy lệnh làm mất dấu `\` kép trong script vá tạm, nên một lần các chuỗi JS `"\n"` thành xuống dòng thật và file CRLF bị chuẩn hoá nhầm; đã khôi phục và vá lại bằng script ghi qua byte.

## 4. Kiểm tra

- Unit: `tests/unit/test_sse_heartbeat.py` (heartbeat khi rảnh, không chèn khi có sự kiện, lỗi nguồn truyền ra ngoài, huỷ consumer đóng nguồn và không rò task, đóng sớm), `test_production_deployment_config.py` (trusted_proxies, `header_up`, `cloudflared` có profile và pin, không token trong repo, override). Frontend `npm test` và `npm run lint`, discord `npm test`.
- Thật: `caddy validate` (caddy:2.8-alpine) pass ở cả hai chế độ (`CHISA_SITE_ADDRESS` là hostname và `:80`). Chạy Caddy thật với một upstream echo: peer tin cậy gửi `CF-Connecting-IP: 198.51.100.7` thì upstream nhận `X-Forwarded-For: 198.51.100.7`; peer không tin cậy gửi header giả thì upstream nhận địa chỉ kết nối thật.

## 5. Chưa kiểm tra

- Chưa chạy với Cloudflare và tunnel thật (cần tài khoản và token của chủ); chưa thử `!reset` trên máy Compose cũ.
- Chưa đo xem Bot Fight Mode có chặn SSE.

## 6. Việc còn lại

- Chủ dự án làm checklist dashboard trong `docs/SECURITY_DEPLOYMENT.md`.
- Làm mới `cloudflare_ips.caddy` khi Cloudflare đổi dải.
