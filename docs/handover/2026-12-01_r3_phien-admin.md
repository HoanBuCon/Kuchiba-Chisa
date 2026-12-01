# Phiên Admin tách biệt khỏi phiên chat (R3)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r3-admin-session` (từ `HBC` sau PR #115), chưa có PR |
| Yêu cầu | SEC-ADM-002 (chặn đăng nhập Admin khi chưa có MFA), SEC-ADM-003, SEC-ADM-004 |

## Thay đổi

- **Phiên Admin riêng (SEC-ADM-003):** bảng `admin_sessions` (migration `e6b3c8d92f14`, sau `d5a2f7b31c86`) lưu băm SHA-256 của secret cookie và của token CSRF, không lưu secret. `POST /api/v2/admin/session/login` nhận email, mật khẩu và mã TOTP (hoặc mã khôi phục với `recovery: true`); chỉ khi đủ cả hai mới tạo phiên. TTL tuyệt đối 8 giờ, idle 30 phút (mỗi request hợp lệ làm mới đồng hồ idle, không làm mới hạn tuyệt đối). Cookie `chisa_admin`: `HttpOnly`, `Secure` (theo `AUTH_COOKIE_SECURE`), `SameSite=Strict`, path `/api/v2/admin`.
- **CSRF:** mọi request ghi (không phải GET/HEAD/OPTIONS) phải có header `X-Chisa-Client: web` (theo mẫu cookie refresh) và header `X-Admin-CSRF` khớp token trả về lúc đăng nhập (so sánh hằng thời gian trên bản băm). Thiếu hoặc sai trả 403 `csrf_failed`.
- **Thu hồi:** `POST /admin/session/logout` (cần CSRF) thu hồi phiên và xoá cookie; `AdminSessionService.revoke_all` thu hồi mọi phiên của một tài khoản. Thu hồi vai trò Admin bằng CLI tăng `authz_ver`, nên phiên cũ bị 401 ở request kế tiếp.
- **Chỉ phiên Admin mới vào được route Admin (SEC-ADM-004):** `/admin/accounts/*`, `/admin/mfa/*` và `/admin/audit/*` dùng `require_admin_permission` / `get_admin_session`, đọc cookie chứ không đọc bearer. Có header `Authorization` mà không có phiên Admin hợp lệ trả 403; không có gì trả 401. Quyền vẫn lấy từ DB (kiểm `authz_ver` của phiên). Token chat của tài khoản Admin còn bị trừ `ADMIN_ONLY_PERMISSIONS` (tính ra bằng quyền của vai trò Admin trừ quyền Chía-con, nên quyền quản trị mới như `audit:read`, `audit:export` tự động không dùng được từ phiên chat) trong `get_effective_permissions`, nên dù ai đó gắn `require_permission(ADMIN_CONSOLE)` nhầm cho route chat thì vẫn 403.
- **Step-up gắn vào phiên Admin:** `admin_step_ups.session_id` giờ là id phiên Admin; đăng nhập bằng TOTP tính là lần MFA đầu tiên của phiên. Token chat không còn dùng được để step-up.
- **Admin chưa có MFA (SEC-ADM-002):** từ chối đăng nhập (403 `mfa_enrollment_required`), trừ đường bootstrap: Admin được cấp bằng CLI (`granted_by` bắt đầu bằng `cli:`) trong 24 giờ gần nhất và chưa có yếu tố đã xác nhận thì được một phiên chỉ cần mật khẩu, `enrollment_only`, sống 30 phút, chỉ gọi được `/admin/mfa/enroll` và `/enroll/confirm`. Mọi route khác trả 403 `mfa_enrollment_required`. Xác nhận yếu tố đầu tiên nâng phiên lên phiên đầy đủ (hạn 8 giờ tính từ lúc tạo).
- **Phản hồi đăng nhập:** tài khoản không phải Admin, sai mật khẩu hay email chưa xác minh đều trả cùng 401 `invalid_credentials`. Có giới hạn tần suất theo email (dùng lại `throttle_identity` của `auth.py`, đã đổi tên bỏ dấu gạch dưới) và khoá MFA 5 lần sai có sẵn.
- **Tái cấu trúc nhỏ:** `AccountAuthService.authenticate_password` tách khỏi `login` (không đổi hành vi); `AuthzService.login_authority` đọc quyền không qua cache; `AdminMfaService.has_confirmed_factor`. OpenAPI đã xuất lại (3 route mới).

## Quyết định

- Cookie opaque + bảng riêng thay vì JWT: thu hồi và idle chỉ cần một câu lệnh, không có token tự đủ dùng ngoài DB.
- "Gắn thiết bị" hiểu là cookie `HttpOnly` riêng của trình duyệt; chưa băm user-agent/IP vào phiên (sẽ gây đăng xuất giả khi đổi mạng).
- `admin_ingestion` (`/api/v1/admin/ingestion`) vẫn dùng scope curator của v1, nằm ngoài `admin:console`; chưa đổi để giữ phạm vi.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit` | 1644 test đạt (có `tests/unit/security/test_admin_session.py`) |
| ruff trên file đã sửa | Chỉ còn các lỗi cũ của `app/application/dependencies.py` (không thuộc dòng đã sửa) |
| `ruff_changed_lines.py --base origin/HBC` | Đạt |
| mypy trên file `app/` đã sửa; `lint-imports` | Đạt (5 hợp đồng giữ nguyên) |
| `export_openapi.py --check` | Đạt sau khi xuất lại |
| Test chính | Đăng nhập cần TOTP; mã sai, thiếu mã bị từ chối; mã khôi phục dùng một lần; không phải Admin bị từ chối; bootstrap chỉ vào được enrollment và hết hạn sau 30 phút; ngoài cửa sổ bootstrap hoặc không do CLI cấp thì bị từ chối; token chat bị 403 và không mang quyền Admin; idle 30 phút; hạn tuyệt đối 8 giờ dù có hoạt động; CSRF và header client bắt buộc; logout và `revoke_all` giết phiên; thu hồi vai trò Admin giết phiên; step-up gắn với phiên |

## Chưa kiểm tra

- Chưa chạy migration `e6b3c8d92f14` và các câu `UPDATE` trên Postgres thật; chưa chạy qua trình duyệt thật (cookie `Secure` + `SameSite=Strict` qua Caddy).
- Chưa có giao diện web cho đăng nhập Admin; frontend cần gửi `X-Chisa-Client` và `X-Admin-CSRF`.

## Việc còn lại

- Allowlist IP / mạng riêng ở Caddy và rate limit riêng cho đường dẫn Admin (SEC-ADM-005): cần VPS, ghi nợ.
- WebAuthn/passkey (SEC-ADM-002, khuyến nghị).
- Email cảnh báo thiết bị mới và MFA sai nhiều lần; khoá tăng dần (SEC-ADM-009, 010).
- Dọn định kỳ các dòng `admin_sessions` đã hết hạn; hiện chỉ không dùng chúng.
- Quy trình khôi phục khi mất cả thiết bị TOTP lẫn mã khôi phục (CLI cấp lại Admin chưa xoá yếu tố cũ).
