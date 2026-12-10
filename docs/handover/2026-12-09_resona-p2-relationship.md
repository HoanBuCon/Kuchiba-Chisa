# RESONA v2 P2.2/P2.3: quan hệ theo hành vi, vắng mặt theo đỉnh, mood và vùng trễ chỉ thị

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-p2-relationship` (từ `feat/resona-v2-batch1`), chưa có PR, chưa push |
| Yêu cầu | EMO-001, EMO-008, STD-DOC-007; thiết kế `docs/research/resona-v2-design.md` mục 4.4, 4.5, 6 (P2.2, P2.3) |

## 1. Thay đổi

- **P2.2** `app/domain/services/resona/relationship.py` (thuần domain): lượng cộng theo hành vi, bucket rò rỉ (trust 0,065, attachment 0,12, half-life 8 giờ), cổng attachment theo trust, trần 0,68 cho `lore_question` (riêng từng chiều), phạt theo strength, irritation và tỷ lệ âm (EMA 0,15), sửa chữa khi xin lỗi, trần mỗi lượt, vắng mặt (72 giờ không giảm, sàn attachment 60% đỉnh half-life 30 ngày, sàn trust 0,5 + 0,7 (đỉnh - 0,5) half-life 60 ngày, trust dưới 0,5 tự lành half-life 3 ngày). Mọi tham số là hằng số có tên.
- **P2.3** `resona/mood.py`: valence một trục (bảng theo hành vi, làm mượt 0,25, decay về 0,1 half-life 6 giờ), `directive_key` (đọc tiêu đề khối chỉ thị, không phụ thuộc câu chữ, tối đa 32 ký tự), `hold_directive` (vùng trễ biên 0,05).
- `resona/acts.py`: nhãn hành vi và `act_and_strength`. Sentiment chưa có `user_act` thì map từ stance (neutral thành `lore_question`, lựa chọn thận trọng) và strength từ intensity.
- `resona/turn_update.py`: `build_mutation` dùng chung cho `PostgresTurnCommit._move_emotion` và `PostgresPersonalContext.apply_sentiment`. Cờ tắt hết thì trả đúng mutation cũ (tám delta của engine).
- Cờ `RESONA_V3_RELATIONSHIP`, `RESONA_V3_MOOD` (mặc định `false`; `settings.py`, `.env.example`, `dependencies.py`). Cờ quan hệ bật: trust/attachment và các cột đỉnh, bucket, tỷ lệ âm lấy từ module; sáu kênh mood vẫn do engine. Cờ mood bật: ghi `mood_valence`, `last_directive`; khi đọc, `PostgresPersonalContext` đưa trạng thái qua `hold_for_read`.
- Test: `tests/unit/test_resona_relationship.py`, `test_resona_mood.py` (kèm property test hypothesis), `test_resona_v3_wiring.py`; mô phỏng `tests/sim/resona_v3_sim.py`, `test_resona_v3_trajectories.py`.

## 2. Số đo mô phỏng (trung vị 5 seed, ngày đầu đạt bậc)

| Kịch bản | T4 | T5 | A3 | A4 | A5 |
|---|---|---|---|---|---|
| Trung bình 30/ngày | 4 | 6 | 4 | 6 | 7 |
| Nói năng thô 5% | 5 | 8 | 4 | 6 | 8 |
| Nhẹ 8/ngày, 3 ngày/tuần | 12 | 22 | 15 | 22 | 29 |
| Nặng 150/ngày | 3 | 5 | 3 | 4 | 5 |
| Chỉ hỏi lore | không | không | 6 | không | không |

Bảng vắng mặt từ đỉnh 1,0/1,0 (7/14/30/90/180 ngày) khớp thiết kế trong 0,02. Quay lại sau 30/90/180 ngày cần khoảng 13/52/63 lượt ở nhịp 30 lượt/ngày (thiết kế: 13/33/45). Số lần đổi chỉ thị mỗi 10 lượt khi nhãn nhiễu 20%/40%: 1,83/2,40 (tắt) xuống 1,12/1,43 (bật).

## 3. Quyết định và lệch so với thiết kế

- Trần trung tính áp riêng cho trust và attachment; áp chung thì người chỉ hỏi lore kẹt ở A2, trái bảng thiết kế (A3 ngày 6).
- Irritation của phạt lấy giá trị đã decay trước lượt; tỷ lệ âm lấy giá trị trước lượt (khớp ví dụ -0,008).
- Vùng trễ dùng một biên 0,05 cho mọi kênh, chưa tăng biên theo hướng ngược mood. Cách làm: thử dịch từng kênh ±0,05, nếu ra đúng chỉ thị cũ thì giữ; nhờ vậy không cần sửa `state_manager.py` (không thêm hook nào). Số hiển thị trong prompt có thể lệch tối đa 0,05 khi giữ.
- Mood chưa dùng để chọn archetype hay câu baseline (thuộc P3.2 và P4.1); mới chỉ được lưu.
- Sau quay lại 90/180 ngày phục hồi chậm hơn thiết kế vì bucket attachment; chưa chỉnh tham số.

## 4. Kiểm tra

- `tests/unit` và `tests/sim`: 2758 qua. Ruff changed-lines PASS, import-linter 5 hợp đồng giữ, mypy sạch trên các file nguồn đã sửa.

## 5. Chưa kiểm tra

- Chưa chạy `make test-isolated`, chưa thử cờ trên Postgres thật; cờ chưa bật trên dev.

## 6. Việc còn lại

- P3.2 (`appraisal`) thay ánh xạ stance bằng `user_act`; P4.1 dùng mood và `last_directive` cho câu chữ; duyệt tham số nhịp (Q1-Q3).

## 7. Ghi chú thay đổi 2026-12-09: nhịp gắn bó theo chất lượng

Chủ dự án chốt: "một tuần từ đáy lên đỉnh" là mức trung bình, không có trần theo ngày. Bucket 8 giờ trước đây là trần ngầm (người ấm áp nhất cũng cần 6-9 ngày). Nay bucket chỉ còn là lớp chống cày trong một phiên (capacity 0,12/0,22, half-life 1,5 giờ) và lượng cộng mỗi lượt tăng theo act và strength (hệ số riêng 0,45/1,0/1,8 trong `relationship.py`; `acts.STRENGTH_FACTORS` giữ nguyên cho phạt và mood). Kết quả mô phỏng: trung bình 6-7 ngày, người ấm áp 2-3 ngày, người nhiều lượt nhanh hơn, người chỉ chitchat nhẹ chậm hơn nhiều, chỉ lore vẫn dừng ở T3/A3. Hệ quả: người nhẹ (8 lượt/ngày, 3 ngày/tuần) mất hơn một tháng, quay lại sau vắng mặt cần nhiều lượt hơn trước. Chi tiết trong `docs/research/resona-v2-design.md` mục 4.4.
