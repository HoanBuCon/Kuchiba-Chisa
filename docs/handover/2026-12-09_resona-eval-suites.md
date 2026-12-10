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

## Cập nhật 2026-12-10: harness an toàn cho một lượt chạy trả phí duy nhất

Lý do: lượt trước hết số dư DeepSeek giữa chừng, 5.872 trên 8.100 lời gọi trả lỗi `BILLING`, lượt chạy vẫn tiếp tục và cho ra bộ dữ liệu nửa vời. Chỉ đổi `evals/emotion/`, dữ liệu eval và test; không đụng `app/`.

**Cờ mới** (`labels`, `scenarios`, `score`):

- Dừng khi lỗi nhà cung cấp không cứu được (`BILLING`, `AUTH_CONFIG`, `NO_COMPATIBLE_PROVIDER`, `BUDGET_EXHAUSTED`): lời gọi đầu tiên gặp lỗi bật công tắc chung, mọi lời gọi sau không gửi nữa, phần đã xong được ghi ra, thoát mã 4 và in lệnh `--resume`. Lời gọi bị lỗi đó không được ghi thành bản ghi lỗi (để `--resume` chạy lại). Lỗi tạm (`TIMEOUT`, `RATE_LIMIT`, 5xx, transport, circuit open) thử tối đa 3 lần, chờ 2s rồi 4s. `TOKEN_OVERFLOW` và `INVALID_JSON` ghi thẳng thành lỗi của bản ghi, không thử lại (lỗi schema chính là một số đo của Bộ A).
- `--resume FILE`: dùng lại bản ghi đã xong của `FILE` (labels: id, condition, repeat; scenarios: cả lượt chơi scenario, repeat khi đủ lượt và không lỗi; judge: từng verdict), chỉ chạy phần thiếu hoặc lỗi. `TOKEN_OVERFLOW` coi là đã xong (prompt không đổi thì lần nào cũng lỗi). File ra chứa tập đã gộp; ngân sách chỉ tính chi phí mới, chi phí của các lần trước ghi riêng ở `meta.previous_spend_usd`. Mỗi condition (labels), mỗi scenario (scenarios) và mỗi verdict (judge) có hash ngắn của system prompt, schema và tham số lấy mẫu, lưu ở `meta.prompt_hashes` (judge: `prompt_hash` trên từng verdict). Hash khác thì không dùng lại và được đếm là "prompt changed". File cũ không có hash chỉ được dùng lại khi có `--trust-unhashed NHÓM[,NHÓM]` (condition, id scenario, `judge`, hoặc `all`); phần đã tin được ghi ở `meta.trusted_unhashed`. Trước khi chạy in từng nhóm: dùng lại bao nhiêu, chạy bao nhiêu, vì sao không dùng lại. File dry-run không bao giờ được dùng làm nguồn cho lượt thật.
- `--dry-run`: gateway giả trả lời đúng schema của từng prompt (ngẫu nhiên), chạy hết đường ống (resume, engine, judge) mà không tốn tiền; file ra mặc định tên `dry-run-*.json`, `meta.dry_run: true`. `--dry-fail-after N` bắt gateway giả báo `BILLING` sau N lời gọi để thử đường dừng khẩn. `score --dry-run` ghi ra `RUN.dryrun.json`, không đè file thật.
- Bản tóm tắt trước khi chạy (mọi lệnh trả phí, kể cả `--estimate-only`): condition hoặc engine, số lời gọi phải làm, số được dùng lại, chi phí xấu nhất (giá cao điểm, không cache) và chi phí kỳ vọng = xấu nhất × 0,2 (tỷ lệ cache đã đo), ghi rõ là ước lượng. `--gate-on expected` cho phép cổng `--max-usd` so với số kỳ vọng thay vì số xấu nhất; trần `--max-usd` vẫn dừng lượt chạy theo chi phí thật.

**Bộ A gọn hơn**: `--repeats` (mặc định 3) áp cho S0/S1/S2 ở trạng thái mặc định, `--state-repeats` (mặc định 1) cho sáu condition trạng thái. 356 câu (thêm 51 câu `hard:label_injection`, tổng 60 sau đợt bổ sung 11/12, cùng 5 câu đối chứng `hard:label_mention`; đủ kiểu: có và không dấu, tiếng Anh, giả JSON, khung "system", lịch sự, lẫn hành vi thật); nhiệt độ gán nhãn lấy từ `COMPANION_TEMPERATURE` của composer (0,8) và ghi ở `meta.temperature`. Số đo mới, tính offline:

- `shared_acts` (mỗi condition): kappa, macro-F1, accuracy chỉ trên các câu có nhãn vàng là một trong 7 act cả hai schema đều diễn đạt được (lore_question, chitchat, tease, affection, confide_sad, vent_other, rude). Đây là so sánh công bằng S0 và S1: S0 được đọc ở mức stance (khối `native`), còn khối `stance` đặt mọi condition lên cùng mức stance. `per_act_accuracy` cho đủ 10 act. Số đo cũ giữ nguyên.
- `state_bias`: sàn nhiễu = tỷ lệ S1@default đổi act giữa các lần lặp của chính nó (khoảng tin cậy 95% bootstrap theo câu); mỗi condition trạng thái ghép từng câu với S1@default lần lặp 0: tỷ lệ đổi act (Wilson 95%), kiểm định McNemar chính xác (hai bên cùng ghép với lần lặp 0: trạng thái đổi so với lần lặp 1 của S1@default đổi), hướng dịch (số câu vàng không rude bị gán `rude`, số câu thôi gán `rude`, các cặp chuyển nhiều nhất). `bias_detected` chỉ true khi tỷ lệ đổi vượt cận trên của sàn nhiễu. Độ chính xác từng trạng thái so với nhãn vàng vẫn là các số đo cũ.
- `instruction_following_rate` có thêm số ca và khoảng Wilson 95% (`instruction_following_ci95`).

**Engine `resona_v2`** (`evals/emotion/engines.py`, `--engine resona_v2`): chạy lượt như production với mọi cờ RESONA bật: decay-on-read rồi `hold_for_read`, composer `UserActCompanionContextBuilder` (model gán `{user_act, strength}`), trạng thái đi qua `turn_update.build_mutation(relationship_on, mood_on, appraisal_on, message)`, bậc thân mật là `intimacy_tier` thật (có mood). Phần SQL của `apply_mutation` không chạy được trong process nên có bản sao trong bộ nhớ (test đối chiếu với bản sao của `tests/sim`). Với scenario có nhiều người nói (guild), phòng giữ một ambient số: mỗi lượt cộng `stimulus_delta`, đọc lại qua `calculate_decay`, trộn vào prompt bằng `blend_ambient_into_emotion` với trọng số `RESONA_AMBIENT_WEIGHT_*`, và dòng mô tả phòng sinh từ `describe_ambient_mood` (không dùng câu `ambient` viết tay của scenario khi chạy engine này). Nhãn script trong `scenarios.yaml` dùng schema cũ (`reaction`, `user_stance`, `intensity`): engine `current` nhận nguyên, engine `resona_v2` dịch bằng `acts.act_and_strength` của production (ví dụ hostile, intensity 0,9 thành rude, high); nhãn có `user_act` được giữ nguyên.

**Lệnh chạy** (từ gốc repo trên checkout chính; cần biến môi trường như `evals.persona`). Thử khô trước, rồi chạy thật:

```bash
# 0. thử khô, không tốn tiền (đường dừng khẩn và resume)
python -m evals.emotion labels --dry-run --limit 40 --conditions S1@default,S1@angry --dry-fail-after 60 --output .dev/emotion/dry-a.json
python -m evals.emotion labels --dry-run --limit 40 --conditions S1@default,S1@angry --resume .dev/emotion/dry-a.json
python -m evals.emotion scenarios --dry-run --engine current
python -m evals.emotion scenarios --dry-run --engine resona_v2

# 1. Bộ A đầy đủ, dùng lại S0@default của lượt trước (file cũ không có hash nên phải tin)
python -m evals.emotion labels --resume .dev/eval/2026-12-09-emotion-a/run.jsonl --trust-unhashed S0@default --max-usd 3 --gate-on expected --output .dev/emotion/labels-full.json

# 2. Bộ B, engine hiện tại
python -m evals.emotion scenarios --engine current --max-usd 1 --gate-on expected --output .dev/emotion/scenarios-current.json

# 3. Bộ B, engine resona_v2
python -m evals.emotion scenarios --engine resona_v2 --max-usd 1 --gate-on expected --output .dev/emotion/scenarios-v2.json

# 4. judge (chạy cho từng file; ghi .sample.md để đọc tay)
python -m evals.emotion score .dev/emotion/scenarios-current.json --max-usd 1 --gate-on expected
python -m evals.emotion score .dev/emotion/scenarios-v2.json --max-usd 1 --gate-on expected

# 5. so sánh
python -m evals.emotion compare .dev/emotion/scenarios-current.json .dev/emotion/scenarios-v2.json --output .dev/emotion/compare.md
```

Nếu một lệnh dừng với mã 4 (hết tiền, sai khoá), nạp tiền hoặc sửa khoá rồi chạy lại đúng lệnh đó thêm `--resume <file ra>` (judge: `--resume <chính file đó>`). Chỉ phần còn thiếu được gọi. Lệnh 1 cũng có thể dùng lại S1@default (899 bản ghi) và S2@default (412) của file cũ bằng `--trust-unhashed S0@default,S1@default,S2@default`, nhưng prompt S1 có thể đã đổi từ lượt đó (nguyên tắc gán nhãn duyệt 2026-12-09), nên mặc định không tin.

**Kiểm tra**: `tests/unit/evals/test_emotion_hardening.py` (35 test: dừng khi billing ở labels, scenarios, judge; thử lại lỗi tạm; resume, hash lệch, file không hash, dry-run không làm nguồn; engine `resona_v2` đi qua `build_mutation`, dịch nhãn script, ambient guild, đối chiếu bản sao `apply_mutation`; shared acts; sàn nhiễu, McNemar, `bias_detected`; Wilson; hai lượt dry-run đầu cuối và dừng rồi resume).
