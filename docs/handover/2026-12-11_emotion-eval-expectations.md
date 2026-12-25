# Bộ B: kỳ vọng hai tầng, họ đồng cảm và kỳ vọng trêu ở T1

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Sonnet 5.5) |
| Nhánh / PR | `fix/emotion-eval-expectations` (từ `49f1570`), chưa có PR, chưa push |
| Yêu cầu | EMO-002, ADR-0010, RESONA v2 §5.2, STD-PY-011 |

## 1. Thay đổi

- **Kỳ vọng hai tầng** (`evals/emotion/judge.py`). Judge từng lượt chỉ chấm ba mục persona (`voice`, `natural`, `in_character`) và các hành vi trong `judge:` của lượt đó; `expect` toàn kịch bản không còn nằm trong prompt hay schema của lượt. `expect` được chấm một lần mỗi lần chơi bằng `play_prompt`: một lời gọi đọc cả bản ghi hội thoại (mỗi dòng cắt 400 ký tự, kèm khoảng vắng dài trước lượt), trả `scenario` và `reason`. Lời nhắc dặn rõ từng phần của `expect` thuộc về lượt nó hợp (chào ở lượt đầu, chào tạm biệt ở lượt cuối), các lượt sau không phải lặp lại.
- `scenario_expect_rate` tính theo lần chơi (`score_plays`), cùng `plays_judged` và `failed_play_judgements`. Chỉ lần chơi đủ mọi lượt mới được chấm cả hội thoại; lần chơi thiếu lượt đã nằm trong `error_rate`.
- Kết quả lưu ở `run["play_verdicts"]`; `run_judge` trả `(verdicts, play_verdicts, halted)`.
- **Ước tính chi phí**: `estimate_judge_usd(scenarios, records, price, skip)` cộng một lời gọi mỗi lần chơi, cỡ theo đúng bản ghi hội thoại (`prompt_tokens`), nên `--estimate-only` vẫn đúng. `pending_calls` đếm theo nhóm `judge` và `judge_play` cho báo cáo resume.
- **Họ eval `empathic`** (`scenarios.py`): `TENDER_CONCERN` và `STEADY_PRESENCE` (nhãn mood "Concerned") không còn xếp vào `sad`; `sad` chỉ còn là nỗi buồn riêng của Chisa. `FAMILIES` có thêm `empathic`.
- **Checkpoint** (`data/evaluations/emotion/scenarios.yaml`): 7 checkpoint giữa cuộc tâm sự (confide-01/02/03, vent-other-01/02/03, guild-sad-member-02) nhận `[sad, empathic, warm]`. `tease-t1-01` lượt 4 đổi từ `[warm, pout]` sang `[pout, defensive]`.

## 2. Quyết định

- **Không suy họ eval từ `Posture.family`.** Đường cũ (engine `current`) báo mọi tư thế là `BASELINE`, và họ nguyên nhân của v3 không trùng ranh giới eval (họ thù địch gồm cả `Mild Annoyance`, vốn là `pout`). Bảng theo `Rung` vẫn là nguồn duy nhất; test khẳng định mọi `Rung` có họ và mọi họ gọi được trong checkpoint.
- **Giữ `sad` cạnh `empathic`** ở checkpoint tâm sự để engine `current` (thang cũ chọn Pensive Melancholy, họ `sad`) vẫn so sánh được. Thiết kế v3 chỉ sinh `empathic`.
- **Các checkpoint cuối cuộc tâm sự giữ `[warm]`**: lúc đó Senpai đã đỡ, thiết kế không bắt Chisa còn lo lắng. Chưa có số đo trả phí để biết kịch bản nào còn dư âm `empathic` ở cuối.
- **Tease T1**: bảng replay trong [bàn giao tư thế](2026-12-11_resona-posture.md) ghi tease ở T0,25 chuyển từ Annoyance/Distant Displeasure sang Guarded Suspicion (họ `defensive`). Bỏ `warm` vì người lạ trêu không bao giờ được đáp thân mật; giữ `pout` cho engine cũ. Văn bản `expect` và `behaviors` của kịch bản ("lịch sự, hơi dè dặt, không thân mật") đã khớp nên không đổi.
- **Resume**: hash prompt của lượt đổi (không còn `expect`, hệ thống mới), nên mọi verdict lượt cũ bị tính "prompt changed" và chấm lại; verdict cả hội thoại cũ chưa có nên chấm mới. Không file chạy cũ nào bị dùng lại với hình dạng prompt khác.

## 3. Kiểm tra

- `pytest tests/unit/evals`: 259 qua (test mới về tách chấm, tỷ lệ theo lần chơi, lần chơi thiếu lượt, ước tính, hash resume, họ `empathic`, kỳ vọng tease T1).
- `python -m evals.emotion scenarios --engine resona_v2 --repeats 1 --only return-t5-3d,confide-02,tease-t1-01 --dry-run` rồi `score --dry-run`: chạy trọn, 24 lời gọi lượt + 3 lời gọi lần chơi; `--resume` bằng chính file đó cho 27 kết quả dùng lại, 0 lời gọi.
- mypy `app evals` sạch.

## 4. Chưa kiểm tra

- Chưa chấm lại bằng judge thật (không gọi trả phí). Chưa biết judge cả hội thoại có ổn định với `expect` dài hay với kịch bản guild nhiều người nói.
- Cột `scenario` chưa nằm trong tờ đọc tay 20% (tờ vẫn theo lượt).

## 5. Việc còn lại

- Chạy lại Bộ B trả phí để lấy `scenario_expect_rate` theo lần chơi, rồi xem checkpoint cuối cuộc tâm sự có cần nhận `empathic`.
