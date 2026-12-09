# RESONA v2 P3.2: thẩm định hành vi người dùng thành delta cảm xúc

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-p3-appraisal` (từ `feat/resona-v2-batch1`), chưa có PR, chưa push |
| Yêu cầu | EMO-001, EMO-002, MON-011, MON-013, STD-DOC-007; thiết kế `docs/research/resona-v2-design.md` mục 4.1–4.3 và 6 (P3.2) |

## 1. Thay đổi

- Module thuần domain mới `app/domain/services/resona/appraisal.py`: enum `UserAct` (10 giá trị) và `Strength` (low/medium/high); `appraise(state, user_act, strength, message=None) -> EmotionDelta`.
- Bảng archetype theo trạng thái (trust, attachment, mood, tỷ lệ âm) đúng mục 4.3; kênh tức thời dùng lại `ARCHETYPE_PROFILES` với headroom và ức chế joy/sadness; trần mỗi lượt 0,30 mỗi kênh, trust ±0,12, attachment ±0,05.
- Quan hệ theo bảng 4.4: lượng cộng theo hành vi và strength, attachment chờ trust, trần lượt neutral (lore dừng khi trust hoặc attachment ≥ 0,68), phạt rude/boundary_push theo strength, leo thang theo irritation và theo tỷ lệ âm, sửa chữa khi xin lỗi.
- Tin nhắn khớp `CRISIS_SIGNS` ép về `confide_sad/high`; tin nhắn chỉ được so khớp, không lưu hay log.
- `legacy_labels(user_act)` ánh xạ tất định sang cặp (reaction, user_stance) cũ.
- `sentiment_telemetry.LABEL_VALUES_BY_FIELD` thêm `user_act` và `strength` (lấy giá trị từ enum); allowlist OTel suy ra tự động.
- `EmotionEngine.update` và mọi file bị cấm không đổi; chưa nối vào lượt chat (chờ P3.1).

## 2. Quyết định

- Trả về `EmotionDelta` hiện có (kèm `reaction`, `user_stance` kiểu cũ, `intensity` = trọng số tức thời) để telemetry và eval so sánh được.
- `mood_valence` và `negative_ratio` đọc từ `EmotionState` (cột đã có từ batch 1); việc cập nhật chúng thuộc `mood.py` và `relationship.py` của agent khác.
- Bucket rò rỉ và sàn theo đỉnh thuộc `relationship.py` (P2.2), nên delta trust/attachment ở đây là lượng thô trước bucket (đúng ví dụ 4.3 dòng 1: +0,016 / +0,024).
- Dòng ví dụ 4.3 số 2 (rude lẻ, medium) cho trust −0,008 khi `negative_ratio` = 0; dòng 3 cho khoảng −0,11 khi irritation 0,55 và tỷ lệ âm 0,5.
- "Lượt rude duy nhất gần đây" được xấp xỉ bằng `negative_ratio < 0,2`.
- Chỉ áp ức chế joy/sadness trong ức chế chéo; ba luật còn lại của engine cũ (shyness, comfort, curiosity) chưa mang sang, thêm khi có số đo Bộ B.

## 3. Sự cố

- Lần đầu apology hạ irritation bị nhân headroom hai lần (−0,18 thay vì −0,30); đã sửa để giảm đúng một nửa.

## 4. Kiểm tra

- `tests/unit/test_resona_appraisal.py`: ví dụ mục 4.3, bảng archetype tham số hoá, ghi đè khủng hoảng, ánh xạ legacy, property test (hostile không tăng trust, delta trong trần, cùng vào cùng ra, không đổi state).
- `tests/unit/test_sentiment_telemetry.py`: nhãn `user_act`/`strength` được đếm và nằm trong allowlist; nhãn lạ đếm invalid.
- Ruff changed-lines, import-linter (5 hợp đồng giữ) và mypy trên file đổi đều sạch.

## 5. Chưa kiểm tra

- Chưa nối vào `turn_commit`, chưa chạy `make test-isolated`; kết quả E1 chọn schema vẫn chờ.

## 6. Việc còn lại

- P3.1 (schema v2 ở composer) sau kết quả E1; ghép `appraise` với `relationship.py` và `mood.py` khi các module đó vào.
