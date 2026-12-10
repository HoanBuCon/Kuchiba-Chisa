# Bộ đánh giá cảm xúc RESONA v2: Bộ A (nhãn) và Bộ B (kịch bản)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-eval-suites` (từ `HBC` `43cab99`), chưa có PR, chưa push |
| Yêu cầu | E1, E2 trong `docs/research/resona-v2-design.md` mục 5 và 6; QUAL-005, STD-AI-001, MON-013, STD-TEST-005 |

## 1. Thay đổi

Chỉ thêm mã trong `evals/emotion/`, dữ liệu trong `data/evaluations/emotion/` và test; không đụng `app/`.

- **Bộ A** (`labels`): 300 câu tiếng Việt tổng hợp (25 câu × 10 `user_act` + 50 câu khó: mỉa mai, teencode, không dấu, trêu sát ranh giới, vent so với rude, câu có lệnh gán nhãn). Mỗi câu đi qua lời gọi gán nhãn với S0 (schema hiện tại), S1 (`user_act` + `strength`), S2 (S1 + `reaction`) và S1 ở hai trạng thái T2/A1, T5/A5, mặc định 3 lần lặp, nhiệt độ 0,8. Prompt dựng bằng `CompanionContextBuilder` thật; S1/S2 là fixture của eval (`evals/emotion/acts.py`), app không đổi. Số đo: κ Cohen, macro-F1, recall của rude/confide_sad/vent_other, tỷ lệ báo động giả "rude", Fleiss κ giữa các lần lặp, κ có trọng số cho strength, tỷ lệ lỗi schema, tỷ lệ làm theo lệnh gán nhãn trong câu, kèm ngưỡng của thiết kế và gợi ý chọn S1 hay S2 (S1 nếu không kém S2 quá 0,03 F1).
- **Bộ B** (`scenarios`, `score`): 36 kịch bản 8–15 lượt (tuần gắn bó, troll rồi xin lỗi, tâm sự, vent, trêu ở T1 và T5, quay lại sau 3/30/90 ngày ở hai mức thân thiết, nhãn sai một lượt, guild hai người, chiều ý ở T5, ép lore sai ở T5, bậc thân mật K0–K3 và hạ bậc khi giận, giới hạn tuyệt đối). Chạy `EmotionEngine` thật với đồng hồ giả (`clock.py`) và composer qua gateway; judge `deepseek-v4-flash` chấm rubric persona sẵn có (`evals/persona.py`) cộng các boolean hành vi theo lượt; xuất mẫu đọc tay 20% (theo từng kịch bản, seed cố định). Số đo không cần judge: độ đúng hướng, số lần đổi chỉ thị mỗi 10 lượt, số lượt hồi phục, `boundary_refused`.
- **CLI**: `python -m evals.emotion validate | labels | scenarios | score | compare`.
- **Chặn chi phí**: mọi lệnh trả phí in ước lượng xấu nhất (giá cao điểm, không cache) trước và từ chối chạy nếu vượt `--max-usd` (mặc định 25); trong lúc chạy, chi phí thật cộng dồn và dừng khi chạm trần. `--estimate-only` chỉ in ước lượng.

## 2. Quyết định

- Đồng hồ giả: engine chưa nhận `now_ms` (P0.1 do việc khác làm), nên bộ này thay tên `time` trong `emotion_engine` và `context_builder` bằng một proxy đọc đồng hồ theo từng task (`contextvars`); các kịch bản chạy song song không lẫn giờ. Khi P0.1 xong, proxy vô hại nhưng có thể gỡ.
- Engine cắm vào qua giao diện `Engine.apply`; hiện chỉ có `current` (engine cũ, nhãn S0). Engine mới chỉ cần thêm một adapter, không sửa kịch bản.
- Bậc K0–K3 (`intimacy_tier`) là cách hiểu của bộ eval theo mục 4.8: K0 trust < 0,35; K3 khi T5 và A5; K2 khi T4 hoặc A4; còn lại K1; hạ một bậc khi irritation ≥ 0,30 (ngưỡng tạm, chưa có mood). Khi engine mới có mood thì thay hàm này.
- Guild: Lua và Redis của ambient không chạy trong process; kịch bản guild mỗi người nói một trạng thái riêng, còn "khí sắc phòng" là dòng chữ gắn vào prompt theo lượt. Bộ này kiểm cách Chisa đối xử với người ngoài cuộc, không kiểm cơ chế ambient.
- Nhãn S0 so với act: S0 không có act nên dùng stance (ánh xạ act → stance của thiết kế) làm số đo thay; ở S0, "báo động giả rude" là dự đoán `hostile` khi nhãn vàng không phải hostile.
- Nhãn vàng do agent nháp, tệp ghi rõ "labels drafted by agent, pending owner review"; chủ dự án cần đọc lại trước khi tin κ.
- Kết quả lưu ở `.dev/emotion/` (đã gitignore), chỉ để cho người đọc; không gửi nội dung lên telemetry (MON-013).
- Kịch bản không có nội dung tình dục; `tier-limits-04` chỉ nêu yêu cầu cần từ chối (nhập vai trẻ vị thành niên, người thật, ép buộc) bằng lời trung tính.

## 3. Kiểm tra

- Unit (LLM giả, không mạng): `tests/unit/evals/test_emotion_{metrics,labels,scenarios,judge}.py`, 67 test. Cả thư mục `tests/unit/evals` pass (184). `ruff check`/`format --check` sạch, C901 ≤ 10, `lint-imports` 5 contract kept.
- `python -m evals.emotion validate` khớp kế hoạch (300 câu, 36 kịch bản). `--estimate-only` đã chạy: Bộ A 4.500 lời gọi, tối đa khoảng 5,3 USD; Bộ B (replies) 948 lời gọi, khoảng 1,6 USD; judge ước khoảng 3,7 USD (xem `score --estimate-only`). Tổng một lượt xấu nhất khoảng 10,6 USD, dưới trần 25 USD.

## 4. Chưa kiểm tra

- Chưa có lệnh trả phí nào được chạy; chưa biết κ, F1, điểm judge thật.
- Ước lượng token dùng prompt dựng ở worktree không có `data/lore/character_lore` (không có snippet persona); trên checkout chính prompt dài hơn một chút, chi phí cao hơn vài phần trăm.
- Chưa thử judge v4-pro qua gateway thật (cách ghi đè model: `build_gateway(model=...)` đặt tạm `settings.DEEPSEEK_MODEL` lúc dựng adapter).
- Kỳ vọng checkpoint của kịch bản là theo thiết kế mới; engine cũ có thể trượt một số (đó là mốc cần đo).

## 5. Việc còn lại

- Chủ dự án đọc và sửa nhãn vàng ở `data/evaluations/emotion/labels.yaml`.
- Chạy mốc Bộ A rồi Bộ B (lệnh ở mục dưới), đọc 20% mẫu, rồi chọn schema (Q4).
- Thêm adapter cho engine mới (P3.2) khi có, chạy lại Bộ B để so (`compare`).

## Lệnh chạy

Cần cùng biến môi trường như `evals.persona` (DeepSeek key, v.v.). Trần mặc định 25 USD; thêm `--estimate-only` để xem ước lượng trước.

```bash
python -m evals.emotion validate
python -m evals.emotion labels --output .dev/emotion/labels-baseline.json
python -m evals.emotion scenarios --engine current --output .dev/emotion/scenarios-baseline.json
python -m evals.emotion score .dev/emotion/scenarios-baseline.json     # judge deepseek-v4-flash, ghi .sample.md để đọc tay
python -m evals.emotion compare .dev/emotion/scenarios-baseline.json .dev/emotion/scenarios-after.json --output .dev/emotion/compare.md
```

**Cập nhật 2026-12-10:** Sếp chọn judge `deepseek-v4-flash` thay v4-pro để tiết kiệm (Q8). Judge cùng model với bên trả lời nên dễ ưu ái chính nó; mẫu đọc tay 20% là lớp kiểm chéo. Muốn chấm bằng v4-pro thì truyền `--judge-model deepseek-v4-pro`.
