# RESONA v2 P3.1: lượt chat hỏi model `{user_act, strength}` và nối vào thẩm định

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-p31-user-act` (từ HBC `6371665`), chưa có PR, chưa push |
| Yêu cầu | EMO-002, EMO-001, PER-006, CON-001, MON-011, MON-013, STD-DOC-007; thiết kế `docs/research/resona-v2-design.md` mục 3, 4.2, 6 (P3.1) |

## 1. Thay đổi

- Cờ `RESONA_V3_APPRAISAL` (mặc định `false`; `settings.py`, `.env.example`, `dependencies.py`). Tắt: prompt, schema và đường engine y như trước. Bật: schema S1 và `appraisal.appraise` cho delta cảm xúc.
- `persona_v2.py`: khối `[OUTPUT FORMAT]` S1 (`user_act_format_section`), bộ định nghĩa 10 hành vi, schema `user_act_sentiment_schema`, hai builder `UserActCompanionContextBuilder` và `UserActGroundedContextBuilder` (chỉ ghi đè `build_format_section` và `get_response_schema`; `PERSONA_TEXT` và các builder cũ không đổi). Cuối khối định nghĩa là `[NGUYÊN TẮC GÁN NHÃN]`, đúng từng chữ theo bản chủ dự án duyệt.
- `knowledge/composer.py`: nhánh lore lấy schema từ `self._builder` thay vì gọi cứng `ContextBuilder`; cờ tắt cho kết quả y hệt.
- `evals/emotion/acts.py`: S1 dùng thẳng văn bản production, S2 là S1 cộng `reaction` qua tham số `extra_*`; bản chép riêng bị xoá. `USER_ACTS` và `STRENGTHS` lấy từ enum.
- `resona/acts.appraisal_labels`: đọc chặt `user_act` (phải là một trong 10) và strength. `resona/turn_update.build_mutation` nhận `appraisal_on` và `message`: decay về hiện tại, rồi cộng delta của `appraise`; chặng quan hệ và mood dùng lại đúng `act`/`strength` đó (không viết lại ánh xạ stance).
- `PostgresTurnCommit` truyền `record.question` làm `message` để ép `CRISIS_SIGNS`; tin nhắn chỉ được so khớp, không lưu hay log. `PostgresPersonalContext.apply_sentiment` nhận cờ, không có tin nhắn.
- `AmbientMoodManager.stimulus_delta`: sentiment không có `reaction` (schema mới) thì dùng `appraise`, nếu không thì giữ đường engine cũ; nhờ vậy phòng community không nhận kích thích mặc định giả khi cờ bật.
- Telemetry: counter `user_act` và `strength` đã có từ P0.4 và chạy cho schema mới; nhãn lạ đếm vào `.invalid`, không có nội dung (có test).

## 2. Quyết định

- Hai builder con thay vì tham số: cờ chọn lớp ở composition root nên phần persona hash và test hợp đồng cũ không phải đụng.
- Nhãn không đọc được (thiếu, ngoài 10 giá trị, không phải chuỗi) thì không cộng kích thích; chỉ decay theo thời gian, quan hệ và mood coi như không có hành vi. Strength thiếu hoặc sai rơi về `medium` (như `act_and_strength`).
- Khi cờ bật, trường cũ model lỡ gửi (`reaction`, `user_stance`...) bị bỏ qua. Schema nghiêm (`additionalProperties: false`, hai trường bắt buộc) vẫn từ chối chúng ở bước kiểm gateway.
- Không dùng danh sách từ khoá hay regex mới; chỉ dùng `CRISIS_SIGNS` có sẵn.

## 3. Kiểm tra

- `make test`: 2953 qua; 2 fail (`tests/test_health.py`) và 26 error là các test cần Redis/Qdrant/Postgres chạy thật, không liên quan thay đổi này. Test mới: `test_resona_user_act_schema.py` (24), `test_resona_appraisal_wiring.py` (21), sửa 1 dòng `test_sentiment_telemetry.py`.
- `make lint` sạch (ruff changed-lines, debt ratchet, 5 hợp đồng import-linter); `mypy app evals` sạch.

## 4. Chưa kiểm tra

- Chưa chạy `make test-isolated`, chưa bật cờ trên dev, chưa gọi DeepSeek thật với khối mới (kappa 0,92 là số của Bộ A trên khối chưa có `[NGUYÊN TẮC GÁN NHÃN]`; cần đo lại).

## 5. Việc còn lại

- Đo lại Bộ A với khối đã thêm nguyên tắc gán nhãn, rồi Bộ B (E2) với cờ bật.
- Đường `apply_sentiment` không có tin nhắn nên chưa ép `CRISIS_SIGNS`; chỉ dùng khi không có `PostgresTurnCommit`.
- Xoá đường S0 cùng đợt gỡ v1 (R6-12).
