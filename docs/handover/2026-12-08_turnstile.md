# Cloudflare Turnstile chống bot

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/turnstile` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | IAM-004, IAM-007, STD-SEC-002, MON-013 |

## 1. Thay đổi

- **Cờ `TURNSTILE_ENABLED` (mặc định tắt)**, `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` (`SecretStr`), `TURNSTILE_TIMEOUT_SECONDS` (0 đến 15, mặc định 5). Bật thì bắt buộc đủ hai khóa; ở production khóa mẫu bị từ chối. Đã thêm vào `.env.example` và `.env.production.example`.
- **Cổng `IHumanCheck`** (`app/domain/interfaces/human_check.py`), adapter `TurnstileHumanCheck` gọi `siteverify` bằng `http_client` dùng chung, và `NoOpHumanCheck` khi tắt (`app/infrastructure/security/turnstile.py`, nối ở `AppContainer.human_check`).
- **Áp dụng** cho `POST /auth/register`, `/auth/login`, `/auth/password/forgot`, `/auth/verify-email/resend` (dependency `require_human`) và lượt chat đầu tiên của khách (`/api/v2/chat/turns`: chỉ khi phiên ẩn danh và thread chưa có lượt nào; thread mới thì không cần tra DB). Token nằm ở header `X-Turnstile-Token`. Sai hoặc thiếu: `403`, header `X-Error-Code: human_check_failed`, `detail` tiếng Việt.
- `remoteip` lấy từ hàm dùng chung `app/interface/middlewares/client_ip.py` (tách từ rate limiter, hành vi giữ nguyên).
- `GET /auth/capabilities` có thêm `turnstile_site_key` (null khi tắt); `docs/api/openapi.json` đã cập nhật.
- **Web:** `turnstile.js` tải `api.js?render=explicit` lười, chỉ khi có site key; `TurnstileWidget.jsx` trong `AuthModal` cho login/register/forgot/resend, nút gửi khoá tới khi có token, reset widget sau mỗi lần gửi. Lượt đầu của khách và nút "Gửi lại email xác minh" ngoài modal lấy token qua widget `interaction-only` (ẩn trừ khi cần tương tác).
- **CSP Caddy:** thêm `https://challenges.cloudflare.com` vào `script-src`, `connect-src` và `frame-src` (mới).
- Hướng dẫn cấu hình trong `docs/SECURITY_DEPLOYMENT.md`.

## 2. Quyết định

- **Fail closed** một chính sách cho mọi route: Cloudflare không với tới được hoặc quá hạn thì từ chối, vì các route này gửi email hoặc tốn ngân sách LLM. Tắt cờ để khôi phục khi Cloudflare sập kéo dài.
- Mã lỗi ổn định ở header `X-Error-Code` thay vì đổi `detail` thành object, để client hiện tại vẫn đọc được `detail` dạng chuỗi.
- Không có counter metric riêng (chưa có mẫu cho cổng này); chỉ log kết quả (`passed`, `failed`, `verify_unreachable`), không log token hay secret.
- Route khoá bằng dependency chạy trước thân hàm, nên token bị tiêu trước khi kiểm tra rate limit theo email; rate limit theo IP của middleware vẫn chạy trước cả hai.

## 3. Sự cố

- `tests/unit/security/test_deployment_security.py` không đọc Caddyfile; test CSP mới nằm ở `test_production_deployment_config.py` cạnh các test Caddy khác.

## 4. Kiểm tra

- `make test`: 2537 test đơn vị đạt (chạy trước commit frontend, test Caddy mới đạt riêng); `make lint`, `mypy app`, `make openapi-check` đạt.
- Frontend: `npm test` 75 đạt, `npm run lint` sạch, `npm run build` đạt.
- Test mới: adapter (thành công, từ chối, thiếu hoặc quá dài, timeout, 5xx, thân rác, log không lộ token), cấu hình (mặc định tắt, bắt buộc hai khóa, khóa mẫu ở production), bốn route auth tắt và bật, site key trong capabilities, lượt đầu của khách (thread mới, thread rỗng, đã có lượt, tài khoản, no-op), header token ở web.

## 5. Chưa kiểm tra

- Chưa chạy với widget và `siteverify` thật của Cloudflare (cần khóa và hostname của Sếp); chưa thử trên trình duyệt thật. Có thể dùng khóa kiểm thử công khai của Cloudflare để thử cục bộ.
- Chưa chạy `make test-isolated`.

## 6. Việc còn lại

- Sếp tạo widget Managed trong dashboard Cloudflare, điền khóa vào `.env`, đặt `TURNSTILE_ENABLED=true`.
- Bot Discord không dùng route này (phiên workload), không bị ảnh hưởng.
