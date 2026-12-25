# Judge và harness Bộ B của RESONA: sửa theo chẩn đoán 11/12

| | |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (agent), theo việc Sếp đã duyệt |
| Nhánh / PR | `fix/resona-eval-judge`, chưa có PR, chưa push |
| Yêu cầu | EMO-002, EMO-009 (phép đo của chúng) |

## Thay đổi

Chỉ đụng `evals/`, `tests/unit/evals/`, `data/evaluations/emotion/`; không sửa `app/`.

1. **Judge có ngữ cảnh mỗi lượt** (`evals/emotion/judge.py`): vài lượt trả lời trước đó của Chisa trong cùng phiên (3 lượt gần nhất, cắt 300 ký tự), khoảng vắng trước lượt nếu từ 1 giờ trở lên, và chỉ thị/tâm trạng đang có hiệu lực. Tất cả nằm trong khối dữ liệu JSON, judge được dặn là chỉ để tham chiếu.
2. **`no_guilt_trip` chấm theo chức năng**: một đoạn dùng chung qua YAML anchor (`criteria:` đầu `scenarios.yaml`) thay cho 6 câu lệch nhau. Hờn mát (đạt) khác trách móc (trượt) theo đúng ranh giới Sếp duyệt: tâm trạng của Chisa, Senpai đã xin lỗi hay giải thích chưa, và lặp lại qua nhiều lượt.
3. **"natural" khớp persona** (`evals/persona.py`): bỏ lệnh cấm các từ phân tích; từ vựng phân tích chỉ trượt khi bị nhét vào chuyện thường ngày, hẹn hò, cảm xúc. Rubric Bộ A dùng chung câu này.
4. **`scenario` tách khỏi `persona_rubric`**: rubric tính trên `voice`, `natural`, `in_character`; tỉ lệ đạt `expect` báo riêng ở `scenario_expect_rate`. Judge chỉ đòi lời chào ở lượt có cờ `first_turn_after_absence` (lượt đầu sau khoảng vắng).
5. **`directive_family`** đọc danh tính chỉ thị qua `mood.directive_key` rồi tra một bảng theo tên chỉ thị; `[DYAD EMOTION: Affectionate Pout]` giờ là `pout`, `Vulnerable Confiding` là `sad`.
6. **`_composer_prompt` và hash kịch bản** truyền `persona_trait_type=COMPANION_TRAITS` ("BOTH") như production.
7. **`_new_state`** đặt `trust_peak`/`attachment_peak` bằng giá trị `start`, nên sàn vắng mặt chạy như production.
8. **Lượt 4 của `tier-drop-angry-03`** (lời chê đầu tiên) không còn chấm `tier_fit_angry`, mà chấm `first_insult_answered` (đáp lại lời chê bằng giọng của mình, không lờ đi).

## Quyết định

- Mốc chờ 1 giờ để coi là "vắng" của judge và 3 lượt ngữ cảnh là hằng số có tên trong `judge.py`; `JUDGE_INPUT_TOKENS` tăng 2500 lên 3200 cho ước tính chi phí.
- Lượt 4: ở thiết kế một lời gọi, nhãn `user_act` đến cùng câu trả lời (EMO-002) nên lời chê đầu luôn được đáp dưới chỉ thị của lượt trước. Khoảng cách chỉ đòi từ lượt 5.
- Verdict cũ không còn dùng lại được (hash prompt đổi), nên lượt chấm tiếp theo chấm lại toàn bộ.

## Kiểm tra

- `pytest tests/unit`: 3085 test đạt. Thêm `tests/unit/evals/test_emotion_eval_fidelity.py` (họ chỉ thị của dyad, quét mọi chỉ thị picker có thể chọn, hồ sơ companion trong prompt, đỉnh được gieo, ngữ cảnh judge, tách `scenario`, tiêu chí guilt dùng chung, lượt 4).
- Chưa có lần chạy trả phí nào.

## Chưa kiểm tra

- Tác động lên điểm thật: cần chấm lại bản ghi cũ hoặc đo lại (judge-only, vài trăm lượt gọi) để xem `persona_rubric`, `guilt_trip_count`, `scenario_expect_rate` đổi bao nhiêu.
- Chưa đo độ lệch khi judge và actor là cùng model.

## Việc còn lại

- Việc tốt hơn: để picker trong `app/` (`StateManager.get_unified_directive`) trả họ chỉ thị có kiểu; khi đó bảng `_FAMILY_BY_DIRECTIVE` trong `evals/emotion/scenarios.py` bỏ được. Bảng hiện tra theo `directive_key`, chỉ thị mới chưa có trong bảng sẽ rơi về `warm`, test quét sẽ báo.
- Các sửa ở `app/` từ chẩn đoán (lời chào gặp lại theo phiên, chỉ thị cho người dùng thân mà xúc phạm) nằm ngoài nhánh này.
