# Ghi trí nhớ R5: dữ kiện có cấu trúc và lệnh "nhớ giúp"

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-memory-write` (từ `feat/r5-memory-facts`), chưa có PR |
| Yêu cầu | MEM-004, MEM-005, MEM-006, MEM-007 |

## Thay đổi

- **MEM-005/004:** prompt và schema trích xuất của `MemoryExtractor` cho phép `user_fact` kèm `fact: {subject, predicate, object}` (prompt vận hành, không phải persona). `fact` là tuỳ chọn; mỗi phần phải là chuỗi, tối đa 120 ký tự, qua lọc PII. Sai dạng thì bỏ `fact`, memory vẫn được ghi. Chỉ trí nhớ cá nhân mới ghi vào `FactLedger`, qua cổng `IFactRecorder` (cài đặt `PostgresFactRecorder`, một giao dịch riêng). Nguồn là `user_message_id` của job, độ tin cậy là importance. Lỗi ghi dữ kiện chỉ log, không làm hỏng job.
- **Idempotency:** chạy lại cùng job thì điểm Qdrant trùng id (uuid5) và `FactLedger` coi cùng object là không đổi; có test.
- **MEM-006:** `remember_request()` (domain, regex tiếng Việt và Anh, không dùng LLM) tách nội dung cần nhớ. `AdvancedTurnService` ghi ngay trong lượt qua `IExplicitMemoryWriter` (`PostgresExplicitMemoryWriter`: kiểm consent, rồi `MemoryExtractor.store_explicit`, dùng chung `_write_personal` với đường nền). Khách (MEM-007) hoặc người chưa consent không được ghi, và nhận câu từ chối thay cho lượt trả lời. Ghi lỗi thì lượt vẫn trả lời bình thường.
- Id điểm của lệnh tường minh sinh từ `turn_id` và nội dung, nên gửi lại không ghi hai lần.

## Chuỗi hiển thị mới (chỉ ở `chisa_voice.py`)

- `MEMORY_CONSENT_REQUIRED`: "Em chưa nhớ được điều này đâu Senpai, vì trí nhớ dài hạn chưa được bật. Senpai đăng nhập và đồng ý bật trí nhớ rồi nhờ em lại nhé."

## Kiểm tra

- `tests/unit/test_memory_write_paths.py` (36 test). Toàn bộ `tests/unit`: 1923 đạt. `lint-imports` 5 kept; ruff trên file đổi PASS; ratchet PASS.

## Chưa kiểm tra

- Chưa chạy `PostgresFactRecorder` và `PostgresExplicitMemoryWriter` trên Postgres/Qdrant thật (test dùng bản giả).
- Chưa đo prompt trích xuất mới với LLM thật: chưa biết tỷ lệ model trả `fact` đúng dạng.
- Chủ dự án cần duyệt câu `MEMORY_CONSENT_REQUIRED`. Mẫu regex chưa thử trên tin nhắn thật.
