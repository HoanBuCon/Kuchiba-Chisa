# Reflection hằng tuần của trí nhớ (MEM-010)

| | |
|---|---|
| Ngày | 04/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-memory-reflection` (từ `integ/r5`), chưa có PR |
| Yêu cầu | MEM-010, MEM-001, MEM-006, MEM-007, MON-013 |

## Thay đổi

- Job nền `memory_reflection.v1`: mỗi tuần, với từng thành viên có trí nhớ dài hạn bật, đọc core memory hiện tại cùng 7 ngày gần nhất (ký ức ở Qdrant, dữ kiện `memory_facts` mới có hiệu lực, tóm tắt thread vừa cập nhật), nhờ LLM đề xuất mốc quan hệ mới, rồi ghi vào mục `milestones` của core memory.
- `MemoryReflector` (`app/domain/services/memory_reflection.py`) dùng lại `apply_proposal` của consolidator: chỉ thêm hoặc rút mục do chính job viết (`job_owned`), mục người dùng tự viết không đụng; tối đa 12 mục, mỗi mục 160 ký tự, loại PII, nên không vượt ngân sách 300 đến 600 token của MEM-001. Ghi qua `ICoreMemoryConsolidationStore.commit` có kiểm version; không dời watermark của consolidation.
- Lời gọi LLM đi qua gateway (`LLMPurpose.MEMORY_RECONCILIATION`); prompt tiếng Anh ngắn nằm trong module reflection. Không sửa file persona.
- Lịch: `MemoryReflectionScheduler` (`app/infrastructure/background/memory_reflection_handler.py`) chạy như một task của worker, cùng kiểu với `RoleExpirySweeper`. Mỗi `MEMORY_REFLECTION_CHECK_INTERVAL_SECONDS` (mặc định 3600) nó xếp job cho các thành viên đủ điều kiện (đang hoạt động, chưa có lựa chọn hoặc đã bật với thời hạn giữ). Khoá idempotency `memory-reflection:{user}:{năm-Wtuần}` nên các lần quét trong cùng tuần ISO không tạo thêm job; không cần bảng trạng thái lịch.
- Bật/tắt: `MEMORY_REFLECTION_ENABLED` (mặc định `false`, có trong `.env.example`). Khi tắt, scheduler không đọc DB và không xếp gì.
- Đồng ý: khách không có dòng `users` nên không được liệt kê và `ensure_consent` từ chối; thành viên tắt trí nhớ không được liệt kê. Lúc chạy job kiểm lại đồng ý (người dùng có thể tắt giữa lúc xếp job và lúc chạy); mất đồng ý thì bỏ qua êm, không retry, không gọi LLM, không ghi. Job chỉ ghi core memory của đúng `principal_id` (payload khác principal bị từ chối).
- Riêng tư: payload job chỉ chứa `user_id` và nhãn tuần; log chỉ có cờ `changed/stored`; không có nội dung prompt hay phản hồi. Thêm `memory_reflection.v1` vào danh sách `job_type` được phép của telemetry.

## Quyết định

- Mặc định TẮT: mỗi thành viên hoạt động tốn một lời gọi LLM mỗi tuần và job sửa core memory (có trong prompt mọi lượt), nên để chủ dự án bật có chủ đích. Worker hiện chưa có bộ lập lịch chung; cơ chế duy nhất kiểu định kỳ là `RoleExpirySweeper` chạy trong tiến trình worker, nên làm theo đó thay vì thêm cron/arq/apscheduler. Không cần migration.
- Tuần không có gì mới thì không gọi LLM. Ký ức Qdrant lấy tối đa 30 mục cũ nhất trong cửa sổ (giới hạn của nguồn hiện có).
- Job thua race với bản sửa tay của người dùng thì bỏ, tuần sau chạy lại.

## Kiểm tra

- `tests/unit/test_memory_reflection.py` (17): ghi cho thành viên đồng ý; bỏ qua khi tắt trí nhớ, khi rút đồng ý sau enqueue, khi principal lạ/khách; idempotent trong cùng tuần ISO (khoá và không trùng mục); đầu ra nằm trong ngân sách và không có PII; không rút mục của người dùng; không dời watermark; tuần yên tĩnh không gọi LLM; tắt cấu hình không xếp job; câu truy vấn thành viên loại người đã tắt.
- Toàn bộ `tests/unit`: 1995 pass. `lint-imports` 5 kept; ruff trên file đổi sạch (trừ lỗi UP007 sẵn có ở `settings.py`); ruff debt ratchet PASS.

## Chưa kiểm tra

- Chạy thật trên Postgres, Qdrant và LLM: truy vấn thành viên và nguồn đầu vào mới chỉ được kiểm bằng fake và biên dịch SQL. Chất lượng mốc quan hệ do LLM đề xuất chưa được đo.

## Việc còn lại

- Chủ dự án quyết định có bật `MEMORY_REFLECTION_ENABLED` ở môi trường thật không, và ghi quyết định vào SRS.
- Nếu số thành viên lớn, cân nhắc giới hạn số job xếp mỗi tick hoặc chỉ xếp cho người có hoạt động trong tuần.
