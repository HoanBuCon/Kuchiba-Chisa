# Trí nhớ dài hạn bật mặc định cho thành viên

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-memory-default-on` (từ `feat/r5-memory-facts`), chưa có PR |
| Yêu cầu | MEM-001, MEM-007, MEM-008 |

## Thay đổi

- Chủ dự án quyết định (03/12): mọi thành viên (principal không ẩn danh) có trí nhớ dài hạn mặc định, giữ 365 ngày. Hằng số `DEFAULT_MEMORY_RETENTION_DAYS` và `MemoryPrivacyPolicy.member_default()` ở `app/domain/models/privacy.py`.
- `SqlAlchemyPrivacyPreferenceRepository.get_memory_policy` trả `member_default()` khi chưa có dòng. `consented_at` vẫn null, nên GET `/chat/me/memory-consent` hiện `enabled: true, retention_days: 365`. Lựa chọn tắt đã lưu luôn thắng; tắt vẫn xoá trí nhớ qua `MemoryPolicyService.update`.
- Khách (`principal.is_guest`, thuộc tính mới của `PrincipalContext`) luôn tắt. Một chỗ quyết định duy nhất: `resolve_memory_policy(repo, user_id, is_guest=...)` ở `app/domain/services/memory_policy_resolution.py`, không đọc kho khi là khách. Dùng ở `MemoryPolicyService.get` (bắt buộc truyền `is_guest`), `PostgresPersonalContext.load` (v2) và `InitializationStage` (v1, qua `ChatContext.is_guest`).
- Khách có truy cập được v1: token ẩn danh mang scope `chat:write`, nên `/api/v1/chat` và `/chat/stream` mở cho khách. `is_guest` được đi từ route qua `ChatEngine` vào `ChatContext` (mặc định ở route là `True`, an toàn khi quên). PUT consent bật bởi khách trả 403.

## Quyết định

- Job nền không tự biết ai là khách; khách không bao giờ tạo job: v2 `_worth_remembering` chặn, v1 `BackgroundTaskStage` dùng policy đã tắt. `ensure_consent` giờ chấp nhận thành viên chưa có dòng.
- `recall_memory` (công cụ agent) đã từ chối khách sẵn qua `scope.is_guest`; không đổi.
- Bot Discord (`workload`) không phải khách nên có trí nhớ mặc định như thành viên.

## Kiểm tra

- Test mới: `tests/unit/security/test_memory_default_on.py` (11); sửa test consent cũ để dùng principal `account`.
- Chưa kiểm: tải thật trên Postgres và Qdrant; SRS chưa ghi quyết định này (chủ dự án sẽ ghi). Hợp đồng OpenAPI không đổi (không đổi schema).
