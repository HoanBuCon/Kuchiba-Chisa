# Admin Console tối thiểu (web) (R3)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r3-admin-console` (từ `feat/r3-admin-session`, PR #120), chưa có PR |
| Yêu cầu | SEC-ADM-002, SEC-ADM-006, ROLE-002, ROLE-004 (giao diện; ADM-001 phía web) |

## Thay đổi

- **Đường dẫn riêng `/admin`** (`frontend/src/main.jsx`): chỉ khi `pathname` đúng `/admin` mới tải `AdminConsole.jsx` (lazy, tách chunk). Giao diện chat không có liên kết nào tới đây. Caddy đã có `try_files ... /index.html` nên mở thẳng `/admin` chạy được.
- **Client API `frontend/src/adminApi.js`** (không phụ thuộc React, nhận `fetchImpl` để test):
  - Đăng nhập `POST /api/v2/admin/session/login` (email, mật khẩu, mã TOTP hoặc mã khôi phục với `recovery: true`). Token CSRF trả về chỉ nằm trong bộ nhớ; mọi request ghi gửi `X-Chisa-Client: web` và `X-Admin-CSRF`. Cookie phiên là `HttpOnly` nên trang không đọc được. Request đọc (GET) không gửi hai header này.
  - `withStepUp(call, promptCode)`: khi gặp 401 `step_up_required` thì hỏi mã, gọi `/mfa/verify` (hoặc `/mfa/verify/recovery`), rồi thử lại đúng một lần; nếu thử lại vẫn bị từ chối thì báo lỗi, không lặp.
  - `requireReason`: lý do rỗng hoặc quá 1000 ký tự bị chặn ngay ở client, trước khi gọi mạng (grant, revoke, export). Đây chỉ là tiện lợi; máy chủ vẫn kiểm (422).
  - Lỗi được đổi sang tiếng Việt thuần theo `detail.code` hoặc mã HTTP; không hiện nội dung thô của máy chủ.
  - `createOneTimeReveal`: giữ mã khôi phục, đọc một lần rồi xoá.
- **Giao diện `frontend/src/AdminConsole.jsx`** (Bootstrap sẵn có, không thêm thư viện):
  - Đăng nhập Admin; nếu máy chủ trả `enrollment_only` thì chuyển sang đăng ký MFA (`/mfa/enroll`, hiện URI `otpauth://` dạng chữ vì dự án chưa có thư viện QR; xác nhận bằng mã 6 chữ số). Mã khôi phục hiện một lần kèm cảnh báo "hãy lưu ngay", mất khỏi bộ nhớ khi bấm "Tôi đã lưu". Xác nhận xong phiên đã nâng cấp nên vào thẳng console.
  - Tra cứu tài khoản theo UUID (email đã che, trạng thái, xác minh, liên kết) rồi cấp hoặc thu hồi Chía-con với lý do bắt buộc và hạn tuỳ chọn.
  - Audit: lọc theo action, actor, target, khoảng thời gian; phân trang con trỏ (trước/sau); nút kiểm tra chuỗi băm; xuất CSV hoặc JSONL (cần lý do và step-up), tải qua `Blob`, hiện kết quả `X-Audit-Chain-Intact`.
  - Hộp nhập mã step-up hiện khi cần; đăng xuất gọi `/session/logout` và xoá token CSRF.

## Quyết định

- Không dùng router mới: một phép so khớp `pathname` ở `main.jsx` là đủ cho một trang riêng.
- Không lưu gì vào `localStorage` hay `sessionStorage` (CSRF chỉ trong bộ nhớ); tải lại trang là đăng nhập lại. Chấp nhận để giữ an toàn.
- Mã khôi phục chỉ được giữ trong state của bước đó, không ghi log, không lưu.
- Email, mật khẩu và mã không được đưa vào URL; mọi giá trị người dùng nhập vào đường dẫn đều qua `encodeURIComponent`.
- Địa chỉ API lấy từ `VITE_API_BASE_URL_V2` (mặc định `/api/v2` cùng origin, bắt buộc để cookie `Path=/api/v2/admin` và `SameSite=Strict` hoạt động); không ghi cứng host.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `npm test` (node --test) | 30 test đạt, trong đó 9 test mới ở `frontend/test/adminApi.test.js` |
| `npm run lint` | Đạt, không cảnh báo |
| Test mới | CSRF và `X-Chisa-Client` có trên request ghi, không có trên GET; lý do trống bị chặn trước khi gọi mạng với grant, revoke, export; step-up: hỏi mã, verify, thử lại một lần; dùng endpoint khôi phục; huỷ hộp mã giữ nguyên lỗi; không lặp vô hạn; lỗi đổi sang tiếng Việt; logout xoá token; xuất gửi lý do và đọc header chuỗi băm; mã khôi phục chỉ đọc được một lần |

## Chưa kiểm tra

- Chưa chạy trình duyệt thật: chưa nhìn bố cục, responsive, chưa thử với API và cookie `Secure` + `SameSite=Strict` qua Caddy. Chưa có test render component (dự án chưa có thư viện test React); logic nằm ở `adminApi.js` để test được bằng test runner sẵn có.
- Chưa chạy `vite build`.
- Dùng `datetime-local` (giờ địa phương của trình duyệt, đổi sang UTC khi gửi).

## Việc còn lại

- Allowlist IP hoặc mạng riêng cho `/admin` ở Caddy (SEC-ADM-005, O4).
- Hiển thị QR cho URI TOTP nếu sau này thêm thư viện.
- Giao diện cho thao tác Admin khác (khoá tài khoản, corpus, quota) khi API có.
- Cảnh báo hết phiên idle 30 phút trên giao diện (hiện chỉ hiện lỗi 401 khi gọi tiếp).
