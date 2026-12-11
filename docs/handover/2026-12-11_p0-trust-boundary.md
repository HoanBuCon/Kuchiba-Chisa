# P0 ranh giới tin cậy: workload không chạm tài khoản web trên v2, SSE hoàn quota, token workload ngắn hạn

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Sonnet 5.5) |
| Nhánh / PR | `fix/p0-trust-boundary` (từ `49f1570`), chưa có PR, chưa push |
| Yêu cầu | IAM-009, REL-007 (`SEC-API-003` không tồn tại trong SRS v2; không trích dẫn) |
| Nguồn | review hệ thống 2026-12-11: SEC-1, SEC-7, CR-1, CR-2, CR-3, TG-1, TG-2 |

## 1. Thay đổi

- **SEC-1 + TG-1:** `Writer` trong `chat_v2.py` nay là dependency `_owner_principal` (scope `chat:write` rồi `deny_workload_account_target` với `subject_id`). Mọi route v2 hành động thay chủ sở hữu (turn, thread, preferences, channel-mode, memory core/items/facts, channel-memory) đều dùng `Writer`, nên workload nhắm vào UUID tài khoản web nhận 403. Route `/me/channel-memory` bỏ lời gọi riêng (hành vi giữ nguyên). `/images/{sha256}` (chữ ký URL) và `/channels/mode-ceiling` (chỉ chạm cấu hình kênh, không chạm dữ liệu chủ) không qua ranh giới này; test cấu trúc khẳng định đúng hai ngoại lệ đó.
- **CR-1 + TG-2:** luồng SSE bắt thêm `Exception`: log `error_type` (tên lớp), hoàn quota, phát `turn.failed` với mã cố định `internal_error` và lời `TURN_FAILED`.
- **CR-2:** kiểm sở hữu thread trước `admit_chat`; thread lạ trả 404 mà không trừ quota.
- **CR-3:** `_require_human_for_guest_first_turn` chỉ đọc lượt của thread khách sở hữu; thread lạ coi như lượt đầu (cần Turnstile).
- **SEC-7:** `JwtAuthenticator` từ chối token workload có `exp - iat` quá `WORKLOAD_MAX_LIFETIME_SECONDS` (300 s; bot ký 120 s tại `discord/src/services/coreRagClient.js`) hoặc `iat` vượt `WORKLOAD_CLOCK_SKEW_SECONDS` (60 s) về tương lai.

## 2. Quyết định

- Session của dependency ranh giới dùng `scope="function"` để đóng trước khi stream bắt đầu, tránh giữ kết nối DB suốt luồng SSE.
- Với token workload, tắt `verify_iat` của PyJWT (nó từ chối mọi `iat` tương lai, không dung sai) và tự kiểm với hằng skew có tên. Token web giữ nguyên.
- Chưa làm: cách "cấu trúc hơn" của review (tiền tố `discord:` cho owner DM) vì cần migration khoá trí nhớ DM; chưa có `jti` replay cache.

## 3. Kiểm tra

- Test mới: `tests/unit/test_chat_v2_trust_boundary.py` (20 route x 403, test cấu trúc phủ router, Discord DM/guild vẫn chạy, SSE `RuntimeError` hoàn quota + không rò thông điệp, thread lạ không trừ quota, khách không dò thread), 5 test token trong `test_principal_boundary_and_authorization.py`.
- Hai file test cũ (`test_chat_v2_routes.py`, `test_discord_chat_identity.py`) thêm override admission cho workload vì ranh giới nay tra tài khoản.

## 4. Chưa kiểm tra

- Chạy thật với Postgres; hành vi đóng session `scope="function"` chỉ kiểm bằng test.
