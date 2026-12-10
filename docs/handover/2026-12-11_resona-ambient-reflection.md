# RESONA v2: ghi chú không khí phòng phản ánh được tâm trạng phòng (`RESONA_V3_AMBIENT_BLEND`)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/resona-ambient-reflection` (từ `feat/resona-v2-eval-batch`), chưa có PR, chưa push |
| Yêu cầu | EMO-006, CONV-005, STD-DOC-007; thiết kế `docs/research/resona-v2-design.md` (phần ambient/community) |

## 1. Vì sao

Lượt đo Bộ B trả phí 2026-12-11: `reflects_room` tụt từ 10/12 (engine `current`) xuống 5/12 (`resona_v2`). Chỉ kịch bản `guild-lively-room-03` mang kiểm tra này (4 lượt chấm x 3 lần chạy). `not_cold_to_bystander` 15/15 xuống 14/15 là một lượt của `guild-angry-room-01` bị chấm trượt vì rò từ "cấu trúc/phân tích" và nhắc lore sai, lý do của giám khảo không nói về tâm trạng phòng, nên coi là nhiễu của mẫu, không sửa ở đây.

## 2. Nguyên nhân gốc

Cờ không làm mất ghi chú; ghi chú đến prompt nhưng nói sai. Khác biệt giữa hai engine:

- `current` đưa nguyên câu `ambient` viết tay của kịch bản ("Phòng đang thảo luận sôi nổi...") vào prompt.
- `resona_v2` bỏ câu đó và tự suy ghi chú từ kho tâm trạng phòng, nuôi bằng `stimulus_delta` của từng lượt, như production.

Offline (mô phỏng không gọi LLM, phát lại nhãn thật của lần chạy 0): sau hai lượt hỏi lore của A, phòng chỉ có `curiosity` 0,20 và `comfort` 0,53. `describe_ambient_mood` dùng ngưỡng tuyệt đối (`curiosity >= 0.50`, `joy >= 0.50`, `comfort >= 0.60`) viết khi baseline còn `joy 0.40`, `curiosity 0.20` (vẫn là mặc định trong các `.get`); baseline hiện là `joy 0.15`, `curiosity 0.10`. Mỗi lượt chỉ cộng khoảng 0,05 `curiosity`, nên phòng không bao giờ chạm 0,50: lượt 3 của B nhận câu "điềm tĩnh", các lượt sau nhận "ấm cúng". Bản ghi cho thấy mô hình đáp lại đúng ghi chú đó, nói phòng "yên ắng" (nhiều lượt trượt), hoặc trả lời phẳng. Hysteresis/`hold_directive` không liên quan (họ `family_used` luôn `warm` ở cả hai engine), và trọng số blend chỉ đổi số kênh, không đổi câu ghi chú.

## 3. Thay đổi (chỉ khi `RESONA_V3_AMBIENT_BLEND=true`)

- `ambient_manager.py`: `NoticeLevels`; `LEGACY_LEVELS` giữ đúng các ngưỡng cũ (mặc định của `describe_ambient_mood`); `AmbientMoodManager.SHIFT_LEVELS` đo từ baseline (`joy`, `curiosity`, `comfort` = baseline + 0,10; vui rộn = baseline joy + 0,20; căng thẳng và buồn giữ 0,4/0,2). Không đổi câu chữ nào của ghi chú.
- `stimulus_delta(..., gain=1.0)`: một phòng có nhiều người nói, nên một lượt của một người được nhân `gain` rồi mới kẹp ở `MAX_STIMULUS_PER_TURN`.
- Cấu hình `RESONA_AMBIENT_STIMULUS_GAIN` (mặc định 1,5, giới hạn 1 đến 3). Chỉ đọc khi cờ blend bật; cờ tắt luôn dùng 1,0 và ngưỡng cũ.
- `chat_turns.py` (`ambient_stimulus_gain`, `_notice_levels`), `dependencies.py` (`_ambient_stimulus_gain`), `evals/emotion/engines.py` (engine `resona_v2` dùng cùng ngưỡng và gain).

Cờ tắt: mọi đường chạy dùng `LEGACY_LEVELS` và gain 1,0, kết quả y như trước (có test so sánh).

## 4. Kiểm chứng

- Mô phỏng offline `guild-lively-room-03` (nhãn lần chạy 0): lượt 3, 4, 5 của B nay nhận ghi chú "sôi nổi thảo luận", lượt 7 nhận "rộn ràng, vui tươi"; trước đó là "điềm tĩnh"/"ấm cúng".
- Test: `tests/unit/test_resona_ambient_reflection.py` (13), hai test nối dây trong `tests/unit/test_community_v2.py`.
- Phòng căng thẳng (`irritation`) không đổi ngưỡng; test khẳng định ghi chú giống bản cũ.

## 5. Đo lại rẻ

```bash
python -m evals.emotion scenarios --engine resona_v2 --only guild-lively-room-03 --dry-run   # 27 lời gọi
python -m evals.emotion scenarios --engine resona_v2 --only guild-lively-room-03,guild-angry-room-01,guild-sad-member-02 --dry-run   # 78 lời gọi
```

Chạy ba kịch bản vì cùng đi qua ghi chú mới (đặc biệt `gentle_to_sad_member` trong phòng vui, vốn dễ bị đẩy sang rộn ràng).
