# Đọc, xác minh và xuất audit của Admin (R3)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r3-audit-read` (từ `origin/HBC`), chưa có PR |
| Yêu cầu | SEC-ADM-007, SEC-ADM-008 (một phần), SEC-ADM-011 |

## Thay đổi

- **Quyền mới** `audit:read` và `audit:export` (đúng tên Phụ lục A), chỉ vai trò Admin. `PERMISSIONS_VERSION` tăng 1 lên 2 để snapshot quyền cũ trong Redis bị bỏ.
- **`GET /api/v2/admin/audit`** (`audit:read`): phân trang theo con trỏ `after_seq` (tăng dần theo `seq`), `limit` 1 đến 200 (mặc định 50), trả `items` và `next_cursor` (null khi hết). Lọc khớp đúng theo `action`, `actor`, `target`, và khoảng thời gian `since` (gồm) đến `until` (không gồm), cả hai phải có múi giờ. Mỗi dòng gồm `seq`, `created_at`, `actor`, `action`, `target`, `reason`, `request_id`, `detail`, `prev_hash`, `hash`; không có nội dung chat hay bộ nhớ (SEC-ADM-011).
- **`GET /api/v2/admin/audit/verify`** (`audit:read`): chạy `verify_admin_audit_chain`, trả `checked`, `intact`, `first_broken_seq`. Luôn kiểm toàn chuỗi, không chỉ phần đã lọc.
- **`GET /api/v2/admin/audit/export`** (`audit:export` và step-up MFA qua `require_step_up_mfa`; thiếu step-up trả 401 `step_up_required`): bắt buộc `since`, `until`, `reason` (SEC-ADM-008), `format` là `csv` (mặc định) hoặc `jsonl`. Kết quả xác minh chuỗi nằm ở header `X-Audit-Chain-Intact`, `X-Audit-Chain-Checked`, `X-Audit-Chain-First-Broken-Seq`, và với JSONL còn là dòng đầu `{"chain_verification": ...}`. Cột `prev_hash`, `hash` được xuất để kiểm lại ngoài hệ thống.
- **Chính việc xuất cũng được ghi audit:** thêm dòng `audit.export` (target `audit:export`, actor là Admin, lý do, `detail` gồm format, khoảng thời gian, số dòng, `chain_intact`) vào cùng giao dịch, nối vào hash chain. Dòng này nằm sau dữ liệu vừa xuất nên không có trong tệp đó.
- **Kiến trúc:** cổng `IAdminAuditLog` (`app/domain/interfaces/audit.py`), triển khai `PostgresAdminAuditLog` cạnh sink cũ; phần nối chuỗi dùng chung `_append`. Nối qua `container.admin_audit_log` và `get_admin_audit_log`. Không có migration mới.
- `docs/api/openapi.json` đã sinh lại.

## Quyết định

- **Giới hạn xuất 50.000 dòng:** vượt thì 422 `range_too_large`, từ chối trước khi ghi audit; Admin thu hẹp khoảng thời gian. Giữ phản hồi trong bộ nhớ cho đơn giản.
- **Chống CSV injection:** ô bắt đầu bằng `=`, `+`, `-`, `@`, tab hoặc CR được thêm dấu `'` đứng trước. Hệ quả: `reason` trong CSV có thể khác bản gốc nên không băm lại offline từ CSV được; dùng JSONL cho việc đó.
- **`request_id`** vẫn để trống vì chưa có middleware cấp (đã ghi ở báo cáo trước).
- Liệt kê và xuất đọc cùng lúc với người ghi mà không khoá; phân trang theo `seq` nên dòng mới chỉ nối thêm ở cuối, không làm lệch các trang trước.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| Test mới `tests/unit/security/test_admin_audit_read.py` | 403 cho Member/Chia-con ở cả ba endpoint; chỉ `audit:read` không xuất được; phân trang ổn định và không lệch khi có dòng mới; lọc theo action/actor/target/thời gian; tham số sai 422; verify báo đúng dòng bị sửa; xuất thiếu step-up 401 và không ghi audit; xuất ghi đúng một dòng audit; CSV và JSONL; chuỗi bị sửa được báo trong header và dòng đầu JSONL; chặn công thức CSV; vượt giới hạn dòng; dòng `audit.export` nối đúng hash |
| Các lệnh kiểm chung | `pytest tests/unit` 1650 test đạt; ruff trên file đã sửa chỉ còn lỗi E501/F401 cũ ở `dependencies.py` (không do thay đổi này); mypy file app đã sửa đạt; `lint-imports` 5 hợp đồng giữ nguyên; lint dòng đã đổi đạt; `export_openapi --check` đạt |

## Chưa kiểm tra

- Chưa chạy trên Postgres thật: `list_page` (lọc, thứ tự) và `record_export` chỉ được test bằng bản giả hoặc phiên giả. Cần test tích hợp cùng đợt với trigger append-only.
- Chưa có giao diện Admin Console gọi các endpoint này.

## Việc còn lại

- Xuất bản sao audit hằng ngày vào backup, chính sách lưu giữ (SEC-ADM-007).
- Các trường còn thiếu của SEC-ADM-008: session, trạng thái trước/sau, hash IP và user-agent.
- Rate limit riêng cho export nếu cần.
