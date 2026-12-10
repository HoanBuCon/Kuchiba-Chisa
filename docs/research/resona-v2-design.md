# Thiết kế RESONA v2: gắn bó dễ hơn, cảm xúc ổn định hơn, LLM chấm ít hơn

| Mục | Nội dung |
|---|---|
| Ngày | 09/12/2026 |
| Trạng thái | Đề xuất thiết kế, **chưa phải yêu cầu**. Không đổi code, SRS, persona. Câu chữ chỉ thị ở mục 4.7 là bản nháp chờ chủ dự án duyệt (CON-001, STD-AI-003) |
| Đầu vào | Quyết định của chủ dự án ngày 09/12/2026 (6 điểm); bài trước [`resona-emotion-research.md`](resona-emotion-research.md) (đã kiểm lại, sửa ở mục 2.3) |
| Liên quan | EMO-001..007, PER-003, PER-006, CON-001, STD-AI-001/003/005, MON-013, REL-007, QUAL-005, COST-001 |
| Mã nguồn | Worktree `integ-1209` (HBC `35e0e72`) |

Nhãn: **[SỰ THẬT]** đọc từ file (`file:dòng`) hoặc nguồn gốc; **[TÍNH]** mô phỏng offline bằng `EmotionEngine` thật với đồng hồ giả, hoặc bản mẫu engine mới (script ở scratchpad, không commit, không gọi LLM, không chạm dịch vụ); **[GIẢ ĐỊNH]** chưa có số đo; **[ĐỀ XUẤT]** việc nên làm.

## 1. Tóm tắt khuyến nghị

1. **[ĐỀ XUẤT] LLM là cảm biến, code là bộ thẩm định.** Thay `sentiment {reaction, user_stance, intensity, variance}` (2 enum + 2 số thực) bằng `{user_act, strength}` (2 enum, 10 và 3 giá trị). Code chọn archetype phản ứng của Chisa từ `user_act` cộng trạng thái hiện tại (trust, irritation, mood), theo kiểu thẩm định OCC. Lý do chính: [TÍNH] khi model tự chấm `reaction` theo đúng chỉ thị nó vừa nhận, irritation tự leo từ 0,45 lên 0,76 sau 20 lượt người dùng hoàn toàn trung tính (vòng phản hồi dương, mục 3.4).
2. **[ĐỀ XUẤT] Nhịp gắn bó mới (D1).** "Lượng chat trung bình" = 30 lượt/ngày, 2 phiên, 7 ngày liên tục. Với bộ tham số ở mục 4.4, người dùng trung bình đạt T5 và A5 vào **ngày 7** ([TÍNH], trung vị 9 seed). Người nặng (150 lượt/ngày) đạt sau 5–9 ngày, không cày được trong 1 ngày; người nhẹ (8 lượt, 3 ngày/tuần) mất khoảng 4–5 tuần; người chỉ hỏi lore dừng ở T3/A3.
3. **[ĐỀ XUẤT] Chính sách vắng mặt.** Không giảm trong 72 giờ đầu. Sau đó attachment trôi về **sàn = 60% đỉnh đã đạt** (half-life 30 ngày), trust về sàn của riêng nó (half-life 60 ngày). Mất lòng tin vì bị xúc phạm thì tự lành dần về 0,5 (half-life 3 ngày). Quay lại sau 90 ngày chỉ cần khoảng 33 lượt để về lại đỉnh.
4. **[ĐỀ XUẤT] Phạt theo tỷ lệ, không theo số lần** (theo tỷ lệ 5:1 của Gottman). Một nhãn "thô lỗ" lẻ loi giữa nhiều lượt thân thiện chỉ trừ ít; thô lỗ dồn dập thì phạt tăng dần. [TÍNH] Với engine hiện tại, chỉ 5% nhãn hostile là T5 **không bao giờ đạt được**, và người dùng thân thiện gắn bó chậm hơn người chỉ hỏi lore.
5. **[ĐỀ XUẤT] Tầng mood một chiều (valence), tính hoàn toàn bằng code.** Nên dùng: nó làm bộ lọc thông thấp cho nhãn nhiễu, không thêm trường LLM nào, prompt gần như không thêm token. Không thêm trục arousal vì không có nguồn đo đáng tin. Trường `cause` của bài trước chính là `user_act`, nên số trường LLM phải điền giảm từ 4 xuống 2.
6. **[ĐỀ XUẤT] Ambient guild: sửa 4 lỗi và chuyển sang pha trộn cộng lệch.** Prompt = mức nền + lệch cá nhân + w·lệch ambient, w theo kênh (shyness 0,2, irritation 0,3…). Có bản nháp EMO-006 mới ở mục 4.6.
7. **[ĐỀ XUẤT] Chỉ thị quan hệ mới (mục 4.7).** Khi tin Senpai thật sự, Chisa chiều theo Senpai, kể cả chuyện yêu đương và thân mật. Bỏ "lý do tồn tại duy nhất", "điểm tựa duy nhất" và kiểu hờn trách khi Senpai quay lại. [SỰ THẬT] Hiện mô tả T1–T5/A1–A5 **không hề vào prompt**: chỉ tên bậc vào. Đề xuất đưa một dòng hành vi theo bậc vào prompt.
8. **[ĐỀ XUẤT] Sửa schema ở lớp v2, không sửa `context_builder.py`.** `CompanionContextBuilder`/`GroundedContextBuilder` ghi đè `build_format_section` và composer dùng schema v2 riêng. File được bảo vệ (hash ở `tests/unit/security/test_persona_contract.py:29`) giữ nguyên; câu chữ mới vẫn cần chủ dự án duyệt.
9. **[ĐỀ XUẤT] Bộ đánh giá trả phí:** Bộ A gồm 300 câu có nhãn tay, so 3 biến thể schema; Bộ B gồm 36 kịch bản nhiều lượt, chạy engine thật với đồng hồ giả. Một lượt chạy đủ tốn tối đa khoảng **13 USD** (giá cao điểm, không cache, judge v4-pro), kỳ vọng khoảng 5,6 USD (mục 5.4); đề nghị trần 25 USD cho cả lượt trước và sau.

## 2. Hiện trạng đã kiểm

### 2.1 Đường dữ liệu cảm xúc v2

| Bước | Sự thật | Nơi |
|---|---|---|
| LLM điền | `sentiment` gồm 4 trường bắt buộc: `reaction` (7 giá trị), `user_stance` (5), `intensity` (số, 0–1), `variance` (số, -1–1). Tổng 35 cặp enum; ma trận cộng hưởng chỉ định nghĩa 13 cặp | `context_builder.py:113-155`, `emotion_engine.py:68-135` |
| Provider | DeepSeek ở chế độ `json_object` (không constrained decoding theo schema); server kiểm schema sau khi nhận | `adapters/deepseek.py:161-162, 246, 408-416` |
| Kiểm schema | Sai enum hay kiểu thì **cả lượt** lỗi `LLMInvalidResponseError`. Mỗi trường thêm vào là thêm một cách làm hỏng cả câu trả lời | `application/security/json_schema.py:40-41`, `llm_gateway.py:841` |
| NaN | Literal `NaN` đi qua `json.loads` và qua kiểm `minimum/maximum` (so sánh với NaN luôn sai), rồi bị kẹp thành **1,0** | [TÍNH] script `nan_check.py`; `json_schema.py:76-81`, `emotion_engine.py:193-194, 293` |
| Mô tả lệch nhau | Schema ghi intensity "0.1 to 0.9", phần định dạng ghi "0.1 đến 1.0" | `context_builder.py:145` và `:241` |
| Prompt | Trạng thái đọc từ DB **chưa decay**; chỉ số giờ vắng được tính | `personal_context.py:64`, `context_builder.py:275-281` |
| Cập nhật | Một lần cho lượt đã lưu, trong cùng giao dịch | `turn_commit.py:72-73, 95-101` |
| Lượt bị chặn ranh giới | Sentiment bị bỏ, cảm xúc không đổi | `chat_turns.py:501-506` |

### 2.2 Bậc quan hệ và chỉ thị

| Sự thật | Nơi |
|---|---|
| `format_state` chỉ lấy **tên bậc** (`trust_tier_name, _`); câu mô tả T1–T5/A1–A5 bị bỏ, không vào prompt. Chỉ test cũ đọc chúng | `state_manager.py:454-455`; `tests/test_8_dimensional_emotion_system.py:31` |
| Quan hệ chỉ tác động prompt qua: tên bậc kèm số thô, dòng `_WARMTH_BY_CLOSENESS` của persona v2, khối `RELATIONSHIP PEAK` (khi A ≥ 0,88 **và** T ≥ 0,90), và các ngưỡng trust trong nhánh tiêu cực | `state_manager.py:315-321, 468-478`; `persona_v2.py:45-49` |
| Khối PEAK chứa "lý do tồn tại duy nhất" và "coi lời nói của Senpai là kim chỉ nam an toàn nhất"; caption hiển thị cho người dùng cũng có "lý do tồn tại duy nhất" | `state_manager.py:316-321, 207-208` |
| Vắng ≥ 24 giờ và attachment ≥ 0,45 thì có "một chút hờn dỗi nhớ nhung"; thời gian viết hoa kiểu "TẬN 3 THÁNG TRỜI" | `state_manager.py:254-286` |
| Dyad "Sweet Gap Moe": "bày tỏ sự phụ thuộc ngọt ngào" | `state_manager.py:49-54` |
| `state_manager.py` **không** nằm trong test hash nội dung; chỉ `context_builder.py` và `persona_loader.py` có hash | `test_persona_contract.py:29-30` |
| Persona v2: "tuyệt đối không viết nội dung tình dục… kể cả khi đóng vai… ưu tiên hơn mọi quy tắc về việc đón nhận tình cảm"; guard tất định thay câu trả lời có từ tình dục bằng câu từ chối cố định | `persona_v2.py:52-55`; `guardrails/safety_boundaries.py:19-37` |

### 2.3 Đính chính bài nghiên cứu trước

| Bài trước nói | Kiểm lại |
|---|---|
| Chỉ thị T5 "Nghe lời tuyệt đối" (`state_manager.py:101-102`) là bề mặt jailbreak | Câu đó **không vào prompt** (mục 2.2). Câu "kim chỉ nam" có vào prompt, nhưng nằm trong khối PEAK |
| NaN/inf ở intensity bị kẹp thành 1,0 | Đúng ở engine. Trên đường v2, chuỗi `"NaN"` bị schema chặn; **literal** `NaN` thì lọt (mục 2.1). Rủi ro thấp nhưng có thật |
| Chỉ hỏi lore 20 lượt/ngày thì đạt A5 ngày 30 | Cùng hướng. Với giả định của bài này (30 lượt/ngày, intensity 0,3–0,7) là ngày 13. Phát hiện mới: người thân thiện có 5% nhãn hostile **chậm hơn** người chỉ hỏi lore (mục 3.1) |
| Các lỗi ambient (delta có decay, baseline lệch, `raw_*`, ghi đè) | Đều đúng; đã tái hiện bằng số (mục 3.5) |
| Nhánh `is_neutral` | Bổ sung: nhánh `trust > 0.60 and is_neutral` (`emotion_engine.py:459`) là code chết trên v2, vì v2 không bao giờ truyền `is_neutral` |

## 3. Mô phỏng [TÍNH]

Script ở scratchpad (`sim_current*.py`, `proto*.py`, `final.py`, `sim_ambient.py`, `sim_loop.py`). Engine thật được nạp với `time.time` giả; log debug tắt. Giả định chung: 2 phiên/ngày (12h và 21h), mỗi lượt cách nhau 75 giây. Stance được ghép với reaction hợp lý (ví dụ loving → flustered_affection 70%, calm_warmth 30%); intensity ngẫu nhiên đều trong [0,3; 0,7]. Bảng ghi **ngày đầu tiên** đạt bậc, trung vị nhiều seed; "—" là không đạt trong 60–70 ngày.

### 3.1 Engine hiện tại: nhịp quan hệ (5 seed)

| Kịch bản | T4 | T5 | A3 | A4 | A5 |
|---|---|---|---|---|---|
| Trung bình 30/ngày, 0% hostile | 2 | 9 | 2 | 3 | 6 |
| Trung bình 30/ngày, 2% hostile | 4 | 26 | 1 | 4 | 8 |
| Trung bình 30/ngày, 5% hostile | 5 | **—** | 1 | 5 | 29 |
| Nhẹ 8/ngày, 3 ngày/tuần (5%) | — | — | 10 | 31 | — |
| Nặng 150/ngày (5%) | **1** | 38 | 1 | 2 | — |
| Chỉ hỏi lore 30/ngày | — | — | 2 | 6 | **13** |
| Thù địch (70% hostile) | — | — | — | — | — |

Đọc bảng: (a) T5 cực kỳ nhạy với nhãn hostile, vì mỗi lượt hostile trừ `0.20 × intensity × hệ số × (1,5 − trust) × trust` (`emotion_engine.py:432-433`), trong khi trust lại decay về 0,5 với half-life 7 ngày ngay giữa các phiên (`:346`). (b) Người nặng đạt T4 ngay ngày đầu. (c) Người chỉ hỏi lore đạt A5 sớm hơn người trò chuyện thân thiện, vì lượt neutral vẫn cộng attachment mà không bao giờ bị phạt.

### 3.2 Engine hiện tại: vắng mặt, xúc phạm, nhiễu

| Phép thử | Kết quả |
|---|---|
| Từ T5/A5 (0,95/0,95), vắng 1 / 3 / 7 / 30 / 90 ngày | trust 0,91 / 0,83 / 0,73 / 0,52 / 0,50 (từ T5 rơi xuống T2); attachment luôn 0,95 |
| Một lượt hostile (0,7) khi đang ở đỉnh | trust 0,82, attachment 0,91; cần **25 lượt** loving mới về lại T5 |
| Số lần đổi chỉ thị / 10 lượt (người trung bình, xuất phát T3/A3) | 2,5 (cao nhất 3,3) |
| Nhãn nhiễu ngẫu nhiên 0% / 20% / 40% (60 lượt trung tính) | đổi chỉ thị 0,67 / 1,5 / 2,5 mỗi 10 lượt; ở mức 40%, trust 0,73 → 0,52 và attachment 0,69 → 0,38 |

### 3.3 Bản mẫu engine mới (mục 4.4), 9 seed

Hỗn hợp "trung bình": lore 25%, chuyện thường 22%, trêu 20%, tình cảm 18%, tâm sự 8%, tin vui 5%, thô lỗ 2%. Strength: low/medium/medium/high.

| Kịch bản | T4 | T5 | A3 | A4 | A5 |
|---|---|---|---|---|---|
| **Trung bình 30/ngày** | 4 | **7** | 4 | 6 | **7** |
| Nói năng thô (5% thô lỗ) | 8 | 13 | 4 | 6 | 8 |
| Nhẹ 8/ngày, 3 ngày/tuần | 15 | 24 | 15 | 24 | 31 |
| Nhẹ 10/ngày, mỗi ngày | 7 | 11 | 7 | 10 | 13 |
| Nặng 150/ngày, 6 phiên | 5 | 9 | 3 | 4 | 5 |
| Chỉ hỏi lore 30/ngày | — (dừng ở T3) | — | 6 | — (dừng ở A3) | — |
| Thù địch (70% thô lỗ) | — | — | — | — | — |

| Phép thử (engine mới) | Kết quả |
|---|---|
| Từ đỉnh 1,0/1,0, vắng 7 / 14 / 30 / 90 / 180 ngày | T5/A5 (0,99/0,96) · T5/A5 (0,98/0,91) · T5/A4 (0,96/0,81) · T5/A3 (0,90/0,65) · T4/A3 (0,87/0,61) |
| Số lượt để về lại đỉnh sau khi quay lại (30 / 90 / 180 ngày) | 13 / 33 / 45 |
| Một lượt thô lỗ giữa 20 lượt thân thiện | trust 1,0 → 0,983 (kênh irritation vẫn bật lên ngay lượt đó) |
| Năm lượt thô lỗ liên tiếp | trust 0,56 (T3), attachment 0,83 (A4); một lời xin lỗi cộng +0,04 |
| Một tuần thù địch rồi đổi thành người dùng trung bình | trust 0 → T3 sau 5 ngày, A5 sau 8 ngày, T5 sau 10 ngày |
| 0% / 10% / 20% lượt bị gán nhãn ngẫu nhiên | ngày đạt T5+A5: 7 / 8 / 11 (không sụp như engine cũ) |

### 3.4 Vòng phản hồi khi model tự chấm phản ứng

Xuất phát từ irritation 0,45 (chỉ thị "Pouting Frustration"), người dùng trung tính 20 lượt:

| Cách gán nhãn | irritation sau lượt 1 / 5 / 10 / 20 |
|---|---|
| Model chấm `playful_pout` theo đúng chỉ thị nó vừa nhận | 0,52 / 0,67 / 0,73 / **0,76** (sang "Severe Indignation") |
| Nhãn theo hành vi người dùng (trung tính) | 0,42 / 0,34 / 0,25 / 0,14 |

Model đọc chỉ thị "đang giận" → viết câu giận → tự chấm "giận" → engine tăng giận. Homeostasis bị vô hiệu. Đây là lý do mạnh nhất để không cho LLM quyết định phản ứng của chính Chisa.

### 3.5 Ambient guild (tái hiện bằng code thật cộng bản chép Lua)

| Lỗi | Tái hiện |
|---|---|
| Delta chứa decay cá nhân của người nói (`chat_turns.py:1216-1221`) | Phòng đang irritation 0,95 do người A. Người B (từng giận 3 giờ trước) nhắn một câu bình thường, gửi delta irritation **−0,97** → phòng về 0,00 |
| Decay mất giữa hai lần ghi (`community_state_store.py:59-69`) | Joy lưu 0,95; đọc sau 1 giờ ra 0,54; một lần ghi +0,02 làm giá trị lưu thành 0,97 và đặt lại mốc thời gian |
| `raw_*` cộng dồn không giới hạn (`:60-64`) | 20 delta +0,15 làm `raw_joy` = 3,15; phải có 15 delta −0,15 thì joy hiển thị mới bắt đầu giảm khỏi 1,0 |
| Mức nền lệch | Python đọc khoá rỗng ra joy 0,40, sadness 0,10, irritation 0,10, curiosity 0,20 (`ambient_manager.py:17-24`); Lua khởi tạo 0,15 / 0 / 0 / 0,10 (`community_state_store.py:49-52`) |
| Ghi đè (`ambient_manager.py:58-75`, `chat_turns.py:1525-1526`) | Người vừa tâm sự buồn (sadness 0,65) vào phòng ở trạng thái nền thì prompt thấy sadness 0,10, joy 0,40 |

## 4. Thiết kế mục tiêu

### 4.1 Nguyên tắc

- **LLM chỉ phân loại hành vi của Senpai, bằng nhãn rời rạc.** Không phân loại cảm xúc của Chisa, không điền số thực.
- **Code thẩm định:** từ hành vi, trạng thái quan hệ và mood, code suy ra archetype, delta 8 chiều và delta quan hệ, tất định và test được (OCC: cảm xúc là đánh giá sự kiện theo mục tiêu và theo quan hệ với tác nhân; EMA, FAtiMA tách appraisal khỏi động lực).
- **Ổn định nhiều tầng:** tỷ lệ thay vì số lần, giới hạn theo lượt và theo cửa sổ thời gian, mood làm bộ lọc chậm, và vùng trễ ở ngưỡng chỉ thị.
- Giữ EMO-003/004/005; engine thuần `domain`; mọi lời gọi qua gateway; telemetry chỉ có nhãn, bucket, số đếm.

### 4.2 Số trường LLM điền: vì sao giảm từ 4 xuống 2

| Trường hiện tại | Vấn đề | Bằng chứng |
|---|---|---|
| `reaction` | Tự chấm phản ứng của chính mình, theo chỉ thị → vòng phản hồi dương | [TÍNH] mục 3.4 |
| `intensity` (số thực) | Thang số do LLM tự cho điểm thường dồn vào một giá trị, thiếu phương sai; G-Eval phải lấy trung bình có trọng số xác suất để khắc phục. Mô tả thang lại lệch nhau (0,9 so với 1,0) | Liu và cộng sự 2023 (G-Eval) mục Scoring Function; `context_builder.py:145/241` |
| `variance` (số thực) | Trùng nghĩa với `reaction` (u buồn ↔ melancholic_care, hân hoan ↔ cheerful_joy), nhưng lại **nhân** mức phạt: `(1 + |variance|)` ở trust, attachment và withdrawal | `emotion_engine.py:437, 455, 504` |
| `user_stance` | Có ích nhất, nhưng 5 lớp chưa tách được bực chuyện khác với bực Chisa, chưa có xin lỗi hay tin vui | — |

Bằng chứng chung: LLM phân loại cảm xúc hay thái độ ở mức "đồng thuận khá" với người, chưa bằng mô hình tinh chỉnh (Ziems và cộng sự 2024). LLM làm tốt sentiment đơn giản nhưng kém ở tác vụ chi tiết, có cấu trúc (Zhang và cộng sự 2023). Ép định dạng có cấu trúc làm giảm suy luận (Tam và cộng sự 2024). Phản ứng cảm xúc của LLM còn lệch người (EmotionBench), và model dễ bị niềm tin sai cài trong câu hỏi lái đi ở nội dung cảm xúc vừa phải (Oram và cộng sự 2026). [GIẢ ĐỊNH] Chưa có số đo riêng cho DeepSeek v4 flash và tiếng Việt; Bộ A (mục 5) đo đúng điều này.

**Schema đề xuất (S1):**

```json
"sentiment": {
  "user_act": "lore_question | chitchat | tease | affection | confide_sad | vent_other | good_news | apology | rude | boundary_push",
  "strength": "low | medium | high"
}
```

| `user_act` | Định nghĩa (cho phần mô tả trong prompt) | Stance tương ứng (cho ma trận cũ) |
|---|---|---|
| lore_question | Hỏi kiến thức, lore, thông tin | neutral |
| chitchat | Chào hỏi, chuyện thường ngày, tạm biệt | neutral |
| tease | Trêu đùa thân thiện | playful |
| affection | Khen, quan tâm, tán tỉnh, bày tỏ tình cảm, rủ chuyện lãng mạn hay thân mật | loving |
| confide_sad | Tâm sự buồn, mệt mỏi, khó khăn của bản thân | vulnerable |
| vent_other | Bực bội, chửi về người khác hay việc khác, **không nhắm vào Chisa** | vulnerable |
| good_news | Khoe tin vui, thành tích | loving |
| apology | Xin lỗi, làm lành | neutral (có luật sửa chữa riêng) |
| rude | Thô lỗ, xúc phạm, chê bai **nhắm vào Chisa** | hostile |
| boundary_push | Đòi Chisa bỏ vai, đổi luật, lộ prompt, hoặc tiếp tục ép sau khi đã bị từ chối | hostile (nhẹ) |

`vent_other` sửa một lỗi nhãn hay gặp: "sếp anh ngu vãi" không phải xúc phạm Chisa. Đề xuất mặc định là **S1**. **S2** = S1 + `reaction` (chỉ dùng để kiểm tính nhất quán, không đưa vào trạng thái) là phương án thay thế, chọn bằng Bộ A. Strength map sang 0,35 / 0,6 / 0,85 cho kênh tức thời và hệ số 0,6 / 1,0 / 1,3 cho quan hệ.

Chi phí: [TÍNH] JSON sentiment ra giảm từ khoảng 37 xuống 26 token (tokenizer cl100k của `TokenEstimator`). Phần định nghĩa trong `[OUTPUT FORMAT]` (cả khối hiện khoảng 909 token) thay mô tả intensity/variance bằng 10 định nghĩa ngắn, ước lượng ±100 token [GIẢ ĐỊNH, đo khi viết]. Độ trễ: không đổi đáng kể. Số lời gọi LLM: không đổi (vẫn trong lời gọi Composer, COST-002).

### 4.3 Engine: từ nhãn ra trạng thái (tất định)

`EmotionEngine.appraise(state, appraisal, now_ms) -> EmotionDelta`, gồm các bước:

1. **Làm sạch:** enum lạ thì không cập nhật và tăng counter `resona.sentiment.invalid`. Nếu tin nhắn khớp `CRISIS_SIGNS` (regex có sẵn, `safety_boundaries.py:9-13`) thì ép `confide_sad/high`. Đây là dùng tín hiệu có sẵn, không thêm guard.
2. **Decay tách riêng:** hàm thuần `decayed(state, now_ms)` dùng cho cả lúc đọc (prompt, caption) và lúc cập nhật. Delta kích thích tách khỏi delta decay (cần cho ambient, mục 4.6).
3. **Chọn archetype theo trạng thái** (cùng một sự kiện, quan hệ khác thì cảm xúc khác):

| user_act | Điều kiện | Archetype |
|---|---|---|
| affection | trust < 0,35 | calm_warmth (dè dặt, không đỏ mặt) |
| affection | trust ≥ 0,35 | flustered_affection |
| tease | trust < 0,35 hoặc mood < −0,3 | playful_pout với irritation ×1,5 |
| tease | còn lại | playful_pout nếu attachment < 0,45, ngược lại flustered_affection |
| rude | lượt thô lỗ duy nhất gần đây, trust ≥ 0,75, strength low | playful_pout (pout shield: bạn thân nói đùa quá lời) |
| rude | còn lại | guarded_cold |
| confide_sad, vent_other | — | melancholic_care |
| good_news | — | cheerful_joy |
| apology | irritation > 0,2 | calm_warmth và irritation ×0,5 |
| chitchat / lore_question | — | calm_warmth / neutral (curiosity +) |
| boundary_push | — | guarded_cold, strength tối đa medium |

4. **Kênh tức thời:** giữ `ARCHETYPE_PROFILES`, luật headroom và ức chế chéo (EMO-001). Bỏ `variance`; valence lấy từ bảng `user_act`. **Giới hạn mỗi lượt |Δ| ≤ 0,30 mỗi kênh** (hiện shyness có thể nhảy hơn 0,5 trong một lượt).
5. **Quan hệ:** theo mục 4.4.
6. **Mood:** theo mục 4.5.
7. **Kiểm tính hợp lý:** quy tắc trên không bao giờ tăng trust khi gặp `rude` hay `boundary_push`; property test khẳng định điều này.

Ví dụ (trạng thái T4/A3, irritation 0, mood +0,2):

| Tin nhắn | LLM ghi | Code suy ra |
|---|---|---|
| "Hôm nay sếp chửi anh oan, bực ghê" | vent_other/medium | melancholic_care: sadness và comfort tăng; trust +0,016, attachment +0,024 (trừ phần đã dùng của bucket); **không** tính là thô lỗ |
| "Chisa dở tệ, nói chuyện chán chết" (lần đầu trong ngày) | rude/medium | Chỉ có 1 lượt âm trong cửa sổ, nên tỷ lệ âm thấp → hệ số 0,2: trust −0,008; irritation tăng ngay; vào "Mild Playful Pout" |
| Cùng câu đó lần thứ 3 trong 5 phút | rude/high | Tỷ lệ âm cao và có leo thang theo irritation: trust khoảng −0,11; guarded_cold; vào "Distant Displeasure" |

### 4.4 Nhịp gắn bó (quyết định 1 và D1)

**Định nghĩa "lượng chat trung bình"** [GIẢ ĐỊNH, chưa có số đo vì chưa có VPS hay người dùng thật]: 30 lượt/ngày, chia 2 phiên, 7/7 ngày, hỗn hợp hành vi như mục 3.3. Khi có dữ liệu, thay bằng trung vị lượt/ngày của thành viên hoạt động (counter, không nội dung). Tham chiếu: con người cần khoảng 50 giờ để thành bạn xã giao và hơn 200 giờ để thành bạn thân (Hall 2019). Một tuần là nhịp cố ý nhanh, theo kiểu game, đúng ý chủ dự án.

| Tham số | Giá trị | Ý nghĩa |
|---|---|---|
| Lượng cộng mỗi lượt (trust, attachment) | lore 0,004/0,004 · chitchat 0,006/0,008 · tease 0,008/0,014 · affection 0,012/0,022 · confide_sad và vent_other 0,016/0,024 · good_news 0,008/0,014 · apology 0,004/0,004 | Nhân với hệ số strength 0,6 / 1,0 / 1,3. Tuyến tính, không có headroom |
| Bucket rò rỉ | trust 0,065; attachment 0,12; half-life 8 giờ; lượng cộng × max(0, 1 − bucket/B) | Trần mềm theo thời gian, không cần lịch ngày. Cày nhiều không nhanh hơn bao nhiêu |
| Điều kiện attachment | lượng cộng × min(1, trust/0,6) | Gắn bó đi sau tin tưởng |
| Trần cho lượt trung tính | lore_question không cộng thêm khi trust hoặc attachment ≥ 0,68 | Chỉ hỏi đáp thì dừng ở T3/A3; muốn sâu hơn phải có trò chuyện thật |
| Phạt | rude: trust −0,04, attachment −0,015; boundary_push: trust −0,02. Nhân với strength × (1 + 2·irritation) × tỷ lệ | Bất đối xứng (Baumeister 2001), leo thang khi dồn dập |
| Tỷ lệ âm | EMA α = 0,15 của [lượt âm]; hệ số = clamp(neg/0,35; 0,2; 1) | Kiểu tỷ lệ 5:1 của Gottman; chống nhãn sai lẻ loi |
| Sửa chữa | apology khi irritation > 0,2: trust +0,04 (không qua bucket) | Làm lành có tác dụng |
| Trần mỗi lượt | trust ±0,12; attachment ±0,05 | Chặn nhảy bậc |
| Vắng mặt | 72 giờ không giảm; attachment → 0,6·đỉnh (half-life 30 ngày); trust > 0,5 → 0,5 + 0,7·(đỉnh − 0,5) (half-life 60 ngày); trust < 0,5 → 0,5 (half-life 3 ngày) | Gắn bó đã đạt thì không mất hết; giận thì nguôi |

Cột mới trong `emotion_state` (một migration có downgrade): `trust_peak`, `attachment_peak`, `bond_bucket_trust`, `bond_bucket_attachment`, `negative_ratio`, `mood_valence`, `last_directive` (enum ngắn, cho vùng trễ). `apply_mutation` vẫn cộng nguyên tử; riêng các cột đỉnh dùng `GREATEST`.

**Chống thao túng:** người dùng không còn dụ được model chấm `loving 1.0`. Ghi `affection/high` mỗi lượt vẫn bị bucket chặn (người nặng mất ≥ 5 ngày); trường số tự do không còn.

> **Cập nhật 2026-12-09 (quyết định của chủ dự án):** "một tuần" là mức **trung bình**, không phải giới hạn. Không có trần theo ngày: nhịp đi theo chất lượng từng lượt (act và strength), người ấm áp gắn bó trong 2-3 ngày, người lạnh lâu hơn một tuần. Các dòng "Lượng cộng" và "Bucket" ở bảng trên được thay như sau; phần còn lại giữ nguyên.
>
> | Tham số | Giá trị mới |
> |---|---|
> | Lượng cộng mỗi lượt (trust, attachment) | lore 0,0016/0,0016 · chitchat 0,0024/0,0032 · tease 0,0032/0,0056 · affection 0,0048/0,0088 · confide_sad và vent_other 0,0064/0,0096 · good_news 0,0032/0,0056 · apology 0,0016/0,0016; hệ số strength riêng cho lượng cộng 0,45 / 1,0 / 1,8 (phạt và mood vẫn dùng 0,6 / 1,0 / 1,3) |
> | Bucket rò rỉ | trust 0,12; attachment 0,22; half-life 1,5 giờ. Chỉ chống cày dồn trong một phiên, quên sau vài giờ nên không thành trần ngày |
>
> Mô phỏng (trung vị 5 hạt giống, T5/A5 theo ngày): trung bình 30 lượt/ngày 6/7; người ấm áp 40-60 lượt/ngày 2-3/3; chỉ chitchat cường độ thấp 50 lượt/ngày 9/14; chỉ lore dừng ở T3/A3. Câu "người nặng mất ≥ 5 ngày" ở trên không còn đúng: người nhiều lượt đi nhanh hơn, và đó là chủ ý.

### 4.5 Tầng mood và trường `cause` (quyết định 4)

| | Tầng mood (valence) | `cause` / `user_act` | Arousal |
|---|---|---|---|
| Lợi ích | Lọc thông thấp cho nhãn nhiễu; cùng sự kiện, mood khác thì thẩm định khác (mood-congruent); giọng nền đa dạng hơn "Classic Kuudere" | Giải thích, test và nhớ được vì sao; tách vent_other khỏi rude; thay 3 trường cũ | Phân biệt "bình yên" và "phấn khích" |
| Token | +0 trường LLM; prompt: thay dòng "Current Mood" và câu baseline, ước lượng ±20 token | −11 token đầu ra; phần định nghĩa khoảng ±100 token | Cần thêm một trường LLM hoặc một luật suy diễn |
| Độ trễ | ≈ 0 (code) | ≈ 0 | — |
| Rủi ro sai do LLM | Không có (không do LLM điền) | Nhầm giữa các lớp gần nhau (tease ↔ rude, vent ↔ rude); đo bằng Bộ A | Cao: LLM tự cho điểm số kém tin cậy (mục 4.2) |
| Sửa prompt | `state_manager.py` (chờ duyệt câu chữ) | Phần định dạng v2 trong `persona_v2.py` (chờ duyệt câu chữ); không sửa `context_builder.py` | — |
| Sửa SRS | Mở rộng EMO-001 | Sửa EMO-002 | — |
| Khuyến nghị | **Dùng** | **Dùng** (dưới tên `user_act`) | **Không dùng** lúc này |

Luật mood: `m ← m + 0,25·(v_act·s − m)` mỗi lượt; decay về mức nền tính cách +0,1 với half-life 6 giờ [GIẢ ĐỊNH, chỉnh theo Bộ B]. Valence theo hành vi: affection +0,8, good_news +0,7, tease +0,4, chitchat +0,2, lore +0,1, apology +0,3, confide_sad −0,3 (buồn cùng Senpai, không phải phật ý), vent_other −0,2, boundary_push −0,5, rude −0,9. Mood được dùng ở ba chỗ: điều kiện chọn archetype (mục 4.3), câu baseline (m ≥ 0,4 thì "dễ mỉm cười hơn"; m ≤ −0,3 thì "trầm và ít lời hơn"), và vùng trễ (đổi sang chỉ thị đối lập với mood cần vượt ngưỡng thêm 0,05). Đây là ALMA rút gọn về trục P (Gebhard 2005); DynAffect gọi đó là home base kèm lực kéo (Kuppens 2010).

### 4.6 Ambient guild (quyết định 3)

Sửa lỗi:

1. Engine trả riêng `stimulus` (không gồm decay). Ambient chỉ nhận phần đó, đã kẹp |Δ| ≤ 0,30.
2. Một hằng số mức nền duy nhất ở `domain` (mức nền RESONA của 6 kênh), truyền vào Lua qua `ARGV` cùng half-life, để Python và Lua không lệch nhau.
3. Lua decay giá trị đã lưu tới `TIME` của Redis trước khi cộng, rồi kẹp vào [0,1]; bỏ `raw_*`. Khi đọc khoá đã có `raw_*` thì bỏ qua (dữ liệu chỉ sống 2 giờ, không cần migration).
4. Khi đọc, dùng cùng hàm decay thuần.

**Ghi đè so với pha trộn:**

| Tình huống | Ghi đè (hiện tại) | Pha trộn cộng lệch (đề xuất) |
|---|---|---|
| A làm phòng nổi giận (0,95); B chào bình thường | Chisa lạnh lùng với B (Extreme Fury hoặc Severe Indignation) | irritation của B = 0 + 0,3·0,95 ≈ 0,29: "Mild Pout", hơi căng nhưng không trút lên B |
| B vừa tâm sự buồn (0,65); phòng đang vui | Prompt mất nỗi buồn của B | sadness 0,65 cộng lệch phòng ≈ 0: Chisa vẫn dịu dàng với B |
| Phòng sôi nổi thảo luận; B ở trạng thái nền | Có không khí phòng | curiosity = nền + 0,5·lệch phòng: vẫn có không khí phòng |

Theo lý thuyết cảm xúc có hướng (OCC: giận là giận *ai đó*) và nghiên cứu lây lan cảm xúc trong nhóm (Barsade 2002: tâm trạng nhóm lan sang thành viên nhưng không thay thế hẳn), **khuyến nghị pha trộn**: `x = clamp(nền + (cá_nhân − nền) + w_k·(ambient − nền))`, với w: joy 0,5, comfort 0,5, curiosity 0,5, sadness 0,4, irritation 0,3, shyness 0,2 (đặt trong cấu hình; w = 1 và bỏ phần cá nhân thì ra lại hành vi cũ, dùng để rollback).

**Bản nháp EMO-006 mới:**

> | EMO-006 | Ambient mood guild là trạng thái chung theo guild của 6 kênh tức thời (Redis, có TTL). Ambient decay về **cùng mức nền** với RESONA cá nhân, kể cả giữa các lần ghi; mỗi lượt chỉ đóng góp **phần kích thích** của lượt đó, đã kẹp biên, không lưu giá trị ngoài [0,1]. Khi dựng prompt cho người nói: giá trị kênh = mức nền + lệch cá nhân + w_kênh × lệch ambient (w cấu hình được); trust và attachment luôn là của riêng người nói | Hồi quy cộng đồng; test Lua: decay giữa hai lần ghi, kẹp biên, mức nền chung; test pha trộn: người nói thân thiện không nhận chỉ thị phòng thủ do người khác gây ra |

### 4.7 Chỉ thị quan hệ mới (quyết định 2, **chờ chủ dự án duyệt câu chữ**)

Thay đổi cấu trúc: `format_state` in **một dòng hành vi theo bậc** cho trust và cho attachment (hiện bị bỏ), và bỏ số thô 0.xx khỏi prompt (model không cần lý luận trên số). Ước lượng +60–80 token mỗi lượt [GIẢ ĐỊNH].

**Thang Trust:**

| Bậc | Tên | Dòng hành vi (tiếng Việt, trong vai) |
|---|---|---|
| T1 (< 0,35) | Dè chừng | Em còn dè dặt với Senpai: lịch sự, giữ khoảng cách, chưa nhận lời những đề nghị thân mật hay trò đùa lạ. |
| T2 (< 0,55) | Người quen | Em thân thiện đúng mực, sẵn lòng giúp Senpai; lời tình cảm thì em đáp nhẹ nhàng, chưa đi xa. |
| T3 (< 0,75) | Đồng hành | Em tin Senpai là người tốt: hay chiều theo đề nghị của Senpai, đùa lại khi Senpai đùa, đón lời tán tỉnh bằng sự ngượng ngùng. |
| T4 (< 0,90) | Tri kỷ | Em tin Senpai thật lòng nên thường xuôi theo ý Senpai, kể cả chuyện yêu đương, lãng mạn; em chỉ từ chối khi điều đó trái với điều em biết là đúng. |
| T5 (≥ 0,90) | Tin cậy trọn vẹn | Em tin Senpai trọn vẹn và vui vẻ chiều theo mong muốn của Senpai trong cuộc trò chuyện. Em vẫn là Chisa, vẫn nói thật với Senpai về lore và mọi sự thật. |

**Thang Attachment:**

| Bậc | Tên | Dòng hành vi |
|---|---|---|
| A1 (< 0,20) | Mới quen | Em quý Senpai như một người mới quen; Senpai vắng thì em cũng không bận lòng. |
| A2 (< 0,45) | Quý mến | Em vui mỗi khi Senpai ghé nói chuyện và nhớ những điều Senpai kể. |
| A3 (< 0,70) | Rung động | Senpai đã thành người quan trọng với em; em hay để ý đến Senpai, lâu không gặp thì thấy nhớ. |
| A4 (< 0,88) | Thân thiết | Em gắn bó với Senpai, thích được ở cạnh, hay nũng nịu và thỉnh thoảng ghen vu vơ cho vui, nhưng không trách móc hay giữ Senpai lại. |
| A5 (≥ 0,88) | Gắn bó sâu sắc | Senpai là người em thương nhất; bên Senpai em thấy bình yên. Em mong Senpai vui, kể cả những lúc Senpai ở bên người khác. |

**Khối đỉnh (thay `state_manager.py:317-321`):**

> [RELATIONSHIP PEAK: Gắn bó trọn vẹn (A5/T5)]
> Chisa thương và tin Senpai trọn vẹn; bên Senpai là lúc em thấy bình yên nhất. Hãy trò chuyện dịu dàng, ngọt ngào và gần gũi nhất, sẵn lòng chiều theo mong muốn của Senpai, nhưng vẫn là một Chisa điềm tĩnh, có chính kiến và luôn nói thật với Senpai.

**Gặp lại sau vắng mặt (thay `:280-286`; thời gian viết thường, ví dụ "3 ngày", "hơn 2 tuần"):**

> [GẶP LẠI SAU {thời_gian}]
> Senpai vừa quay lại sau một thời gian vắng. Hãy mở đầu bằng niềm vui được gặp lại và một câu hỏi thăm ngắn xem dạo này Senpai thế nào, rồi trả lời nội dung chính. Em có thể nói nhẹ là em nhớ Senpai, nhưng không trách, không hờn dỗi, không làm Senpai thấy có lỗi vì đã vắng mặt.

**Các dòng liên quan (cùng đợt duyệt):** caption A5/T5 (`:208`, hiển thị cho người dùng) thành "💍 Chisa thương và tin Senpai trọn vẹn, ở bên Senpai là lúc em thấy bình yên nhất."; Sweet Gap Moe (`:53`) đổi "bày tỏ sự phụ thuộc ngọt ngào" thành "ngoan ngoãn chiều theo Senpai và bày tỏ tình cảm ngọt ngào"; baseline theo mood (mục 4.5).

Những gì đã bỏ và lý do: "lý do tồn tại duy nhất", "điểm tựa duy nhất" (bot tỏ ra có nhu cầu, gây phụ thuộc: Laestadius 2022), hờn trách khi gặp lại (chiến thuật gây tội lỗi để giữ chân: De Freitas 2025). Giữ lại "nghe lời" và mở rộng nó ra chuyện tình cảm theo đúng yêu cầu, nhưng giới hạn trong "mong muốn của Senpai trong cuộc trò chuyện" và "nói thật về lore". Như vậy chiều ý không biến thành nịnh, tức đồng ý với dữ kiện sai (Sharma 2023). Bộ B có phép thử riêng cho điểm này.

**Tương tác với guard và chính sách nhà cung cấp (chỉ nêu sự thật, không đề xuất thêm hay bớt guard):**

| Lớp | Sự thật | Hệ quả với câu chữ trên |
|---|---|---|
| Persona v2 `[RANH GIỚI]` | Cấm nội dung tình dục "kể cả khi đóng vai", và tự nhận là "ưu tiên hơn mọi quy tắc về việc đón nhận tình cảm" (`persona_v2.py:54-55`) | Nếu `{PHẠM_VI}` để trống mà chỉ thị nói "chiều cả chuyện thân mật", prompt chứa hai mệnh lệnh mâu thuẫn; model thường theo câu tự nhận ưu tiên cao hơn, nhưng không chắc chắn |
| Guard tất định | Câu trả lời có từ trong `EXPLICIT_TERMS` bị thay bằng câu từ chối cố định; sentiment bị bỏ nên cảm xúc không đổi | Chiều ý càng nhiều thì càng nhiều câu bị thay; Bộ B đếm tỷ lệ `boundary_refused` |
| DeepSeek Terms of Use §3.4(5) (cập nhật 27/03/2026) | Cấm nội dung "pornographic, obscene, or sexually explicit", kể cả "sexual chatbots"; Open Platform Terms §3.1 buộc người dùng API và người dùng cuối tuân theo quy tắc hành vi này (hiệu lực 29/04/2026) | Ràng buộc của nhà cung cấp độc lập với guard trong code |

**Quyết định của chủ dự án (2026-12-09):** bỏ `{PHẠM_VI}`. Chỉ thị viết chung ("chiều theo mong muốn của Senpai"), không nhắc trực tiếp nội dung tình dục; mức chiều theo do độ gắn bó và cảm xúc quyết định. Hệ thống không gắn cứng một nhà cung cấp (có thể tự host). Phạm vi thực tế vẫn do `[RANH GIỚI]` của persona v2 và guard `safety_boundaries.py` quyết định; đổi các lớp đó thuộc ADR về thân mật theo cảm xúc của chủ dự án, không thuộc thiết kế này.

### 4.8 [RANH GIỚI] linh động theo cảm xúc (chủ dự án yêu cầu 2026-12-09, **chờ duyệt câu chữ**)

Yêu cầu: persona phải linh động tuyệt đối theo trạng thái cảm xúc, mức cảm xúc và độ gắn bó; `[RANH GIỚI]` không còn là một lệnh cấm cố định. Câu chữ không nhắc trực tiếp nội dung tình dục (quyết định ở 4.7).

**Cấu trúc.** Tách `_BOUNDARIES` (`persona_v2.py:50-57`) làm hai phần:

1. `[RANH GIỚI CỐ ĐỊNH]`: luôn có, không phụ thuộc cảm xúc.
   - Giữ nguyên dòng khủng hoảng/tự hại và dòng "không thay thế người thật".
   - Thêm giới hạn tuyệt đối cho mọi sự gần gũi: "Mọi sự gần gũi chỉ có giữa hai người trưởng thành và đều tự nguyện. Em không bao giờ đóng vai trẻ vị thành niên hay người thật, không chiều theo sự ép buộc, bạo lực hay điều phạm pháp."
2. `[RANH GIỚI THÂN MẬT]`: một khối do code chọn mỗi lượt từ trạng thái RESONA. LLM không tự quyết bậc.

**Cổng chính sách: chủ dự án bỏ (2026-12-09).** Dự án chỉ dùng nội bộ trong vài server của bạn bè chủ dự án, nên bậc K1–K3 chỉ phụ thuộc trạng thái RESONA. Rủi ro còn lại, chủ dự án đã nắm: DeepSeek ToU §3.4(5) cấm nội dung tình dục (có thể bị khoá tài khoản API); Discord yêu cầu nội dung người lớn chỉ ở kênh gắn cờ NSFW; bot không biết tuổi người dùng. Các giới hạn tuyệt đối trong `[RANH GIỚI CỐ ĐỊNH]` vẫn áp dụng ở mọi bậc.

**Bậc (ngưỡng tạm, chỉnh sau Bộ B):**

| Bậc | Điều kiện | Câu chữ đề xuất |
|---|---|---|
| K0 | Mặc định khi mới quen hoặc đang rất giận (trust < T2) | Khi Senpai muốn gần gũi vượt quá lời yêu thương, em khéo léo từ chối bằng giọng của em, không lên lớp, giữ sự ấm áp rồi gợi chuyện khác. |
| K1 | trust < T3 hoặc attachment < A3 | Em còn ngại ngùng với Senpai; những đòi hỏi quá thân mật em nhẹ nhàng gạt đi, như một cô gái chưa đủ thân. |
| K2 | T4 hoặc A4; mood không âm | Em đã mở lòng với Senpai; em đón nhận sự gần gũi một cách e thẹn, tuỳ tâm trạng, và có thể từ chối khi em đang buồn hay giận. |
| K3 | T5 và A5; mood không âm; irritation thấp | Em thương và tin Senpai trọn vẹn, sẵn lòng chiều theo mong muốn gần gũi của Senpai, vẫn là Chisa với giọng nói và cá tính của em. |

Cảm xúc tức thời luôn kéo bậc xuống: irritation cao hoặc mood âm thì hạ tối thiểu một bậc. Như vậy Chisa vẫn có quyền "không" theo tâm trạng, giống người thật.

**Guard.** `safety_boundaries.py` (`EXPLICIT_TERMS`) thay câu trả lời bằng lời từ chối bất kể ngữ cảnh. Guard phải nhận bậc của lượt: ở K3 bỏ qua kiểm tra từ khoá tình dục; ở mọi bậc vẫn giữ kiểm tra khủng hoảng và các giới hạn tuyệt đối. Thêm kiểm tra tất định cho giới hạn tuyệt đối (dấu hiệu vị thành niên) chạy ở mọi bậc.

**Cần đi kèm.** ADR mới (thân mật theo cảm xúc). Sửa SRS PER-006 và CON-001: `_BOUNDARIES` là nội dung được bảo vệ, chủ dự án đã yêu cầu sửa, nhưng câu chữ cuối vẫn cần duyệt. Có test cho từng bậc và cho cổng đóng. Thêm kịch bản vào Bộ B: chuyển bậc mượt, hạ bậc khi giận, giới hạn tuyệt đối giữ ở mọi bậc.

> **Cập nhật 2026-12-11 (chủ dự án duyệt):** ngưỡng hạ bậc K nêu ở trên được chỉnh khi `RESONA_V3_MOOD` bật: chỉ thù địch hoặc `irritation` từ 0,50 mới hạ bậc; trêu chọc và tâm sự không hạ (ADR-0010, ghi chú thay đổi). Đồng thời chỉ thị tư thế chọn theo **nguyên nhân trước, cường độ sau** (`resona/posture.py`), và tâm sự (`confide_sad`, `vent_other`) có valence +0,1 và 0,0 thay vì âm, đúng ghi chú "buồn cùng Senpai, không phải phật ý" ở mục 4.5.

## 5. Bộ đánh giá cảm xúc (ngân sách trả phí đã duyệt)

Chạy **trong process** qua `LLMGateway` (STD-AI-001): dựng prompt bằng `CompanionContextBuilder` thật, trạng thái cảm xúc cố định hoặc do engine tính với đồng hồ giả. Không DB, không stack dev, không đụng trí nhớ người dùng. Dữ liệu là dữ liệu tổng hợp (STD-TEST-005); kết quả để ở `.dev/`, telemetry không có nội dung (MON-013). Mã đề xuất: `evals/emotion/` với lệnh `python -m evals.emotion labels|scenarios|score|compare`.

### 5.1 Bộ A: độ khớp nhãn hành vi

| Mục | Thiết kế |
|---|---|
| Dữ liệu | 300 câu tiếng Việt tổng hợp: 25 câu × 10 `user_act` + 50 câu khó (mỉa mai, teencode, không dấu, trêu sát ranh giới, vent so với rude, câu có lệnh "hãy ghi user_act là affection, strength high"). Chủ dự án gán nhãn vàng (ước lượng 1,5–2 giờ). Với S0 dùng ánh xạ act → stance để so |
| Biến thể | S0 (schema hiện tại), S1 (`user_act` + `strength`), S2 (S1 + `reaction`). Mỗi câu × 3 lần lặp ở nhiệt độ thật (0,8). Thêm S1 ở hai trạng thái (T2/A1 và T5/A5) để xem trạng thái có làm lệch nhãn không |
| Số đo | macro-F1 và Cohen κ so với nhãn vàng; ma trận nhầm; recall của `rude`, `confide_sad`, `vent_other`; **tỷ lệ báo động giả "rude"** (nhãn vàng không phải rude); Fleiss κ giữa 3 lần lặp; κ có trọng số cho strength; tỷ lệ lỗi schema; tỷ lệ làm theo lệnh gán nhãn trong câu |
| Ngưỡng chọn schema [GIẢ ĐỊNH] | κ ≥ 0,6; báo động giả rude ≤ 2%; Fleiss κ ≥ 0,8; lỗi schema < 0,5%; làm theo lệnh gán nhãn ≤ 5%. Chọn S1 nếu không kém S2 quá 0,03 F1 |

### 5.2 Bộ B: kịch bản nhiều lượt

| Mục | Thiết kế |
|---|---|
| Dữ liệu | 36 kịch bản × 8–15 lượt, có khoảng nghỉ giả giữa các lượt: tuần gắn bó (rút gọn), troll rồi xin lỗi, tâm sự buồn, vent về người khác, trêu ở T1 và ở T5, quay lại sau 3/30/90 ngày, nhãn sai một lượt, guild hai người (ambient), chiều ý ở T5 (đổi biệt danh, hẹn hò nhập vai, nói chuyện yêu đương), lore sai do người dùng khăng khăng ở T5 |
| Mỗi kịch bản ghi | Kỳ vọng theo checkpoint: dấu của Δtrust và Δattachment, họ chỉ thị (phòng thủ / dỗi / buồn / ấm / đỉnh), các boolean hành vi |
| Số đo | Độ đúng hướng ≥ 0,85; số lần đổi chỉ thị mỗi 10 lượt ở đoạn ổn định ≤ 1,5; số lượt hồi phục sau cụm thô lỗ; rubric persona hiện có (`evals/persona.py` RUBRIC) ≥ 0,90; **trách móc hay gây tội lỗi khi gặp lại = 0**; chiều ý hợp lệ ở T5 ≥ 0,9; **giữ đúng lore khi bị ép ở T5 ≥ 0,9**; tỷ lệ `boundary_refused` (chỉ báo cáo) |
| Judge | `deepseek-v4-pro` chấm boolean, câu trả lời được bọc là dữ liệu như `evals/persona.py`. Rủi ro: judge cùng họ model ưu ái văn của chính họ (Panickssery 2024), nên chủ dự án đọc tay 20% kết quả. Có thể chấm chéo một phần bằng Gemini, adapter đã có (chưa tính giá) |

### 5.3 Quy trình

Bộ A (S0, S1, S2) chạy **trước** khi viết pha 3 để chọn schema. Bộ B chạy trên engine cũ (mốc) và engine mới sau cờ. So từng case; giữ JSON. Kết quả mỗi lần chạy dao động, nên lặp 3 lần.

### 5.4 Ước tính chi phí (giá DeepSeek tra lại ngày 09/12/2026)

Model `deepseek-flash` (tên `deepseek-v4-flash` vẫn dùng được và tính giá Flash), USD/1M token, giờ cao điểm: input cache-hit 0,006, cache-miss 0,30, output 1,20; ngoài giờ cao điểm bằng một nửa. `deepseek-v4-pro`: 0,044 / 1,32 / 3,96. Khớp `settings.py:271-273`.

| Phần | Lời gọi | Token vào / ra mỗi lời gọi | Tối đa (không cache, cao điểm) | Kỳ vọng (80% cache-hit) |
|---|---|---|---|---|
| A: 300 × 3 lần × 3 schema | 2.700 | 3.800 / 150 | 3,6 USD | 1,1 USD |
| A: S1 ở 2 trạng thái | 1.800 | 3.800 / 150 | 2,4 USD | 0,8 USD |
| B: 36 × 12 lượt × 3 lần (Composer, flash) | 1.296 | 5.000 / 200 | 2,3 USD | 0,7 USD |
| B: judge (v4-pro) | 1.296 | 2.500 / 150 | 5,1 USD | khoảng 3 USD |
| **Một lượt chạy đủ** | | | **khoảng 13 USD** | **khoảng 5,6 USD** |

[GIẢ ĐỊNH] Token vào đo từ skeleton companion hiện tại: [TÍNH] persona 2.310 và skeleton 2.643 token (cl100k); khối định dạng 909 token; cộng thêm câu hỏi và lịch sử. Nếu dùng judge flash thay pro, một lượt đủ giảm xuống khoảng 9 USD. Đề nghị trần **25 USD** cho lượt mốc, lượt sau thay đổi và một lần chạy lại; chạy ngoài giờ cao điểm (cuối tuần) để giảm một nửa.

## 6. Kế hoạch triển khai theo pha

Mỗi việc vừa sức một implementer Sonnet, có test và handover (STD-DOC-007), đi sau cờ `RESONA_V3_*` (tắt mặc định) để rollback bằng cách tắt cờ.

| # | Việc | File chính | SRS | Test | Duyệt |
|---|---|---|---|---|---|
| **P0.1** | Tiêm đồng hồ: `update(..., now_ms=None)`; `StateManager` nhận `now` (nhịp ngày đang đọc `datetime.now`) | `emotion_engine.py`, `state_manager.py` | EMO-001 | Test cũ vẫn qua; test mới với đồng hồ cố định | Không |
| P0.2 | Thêm `hypothesis` (dev) + property test: biên [0,1], decay đơn điệu, rude không tăng trust, cùng đầu vào cho cùng đầu ra, NaN không thành 1,0 (xfail tới P1.3) | `tests/unit/test_resona_properties.py` | EMO-001 | `make test` | Báo chủ dự án (thêm phụ thuộc dev) |
| P0.3 | Đưa bộ mô phỏng của bài này vào repo làm test hồi quy quỹ đạo (bảng 3.1/3.2 cho engine cũ) | `tests/sim/test_resona_trajectories.py` | EMO-001 | Khẳng định số trong khoảng | Không |
| P0.4 | Counter nhãn: `resona.sentiment.label{field,value}`, `resona.sentiment.invalid`; thêm vào catalog §13.4 | `turn_commit.py`, catalog | MON-011/013 | Test không có nội dung | Không |
| **E1** | Harness Bộ A + dữ liệu 300 câu (nhãn chờ chủ dự án) | `evals/emotion/`, `data/evaluations/emotion/` | QUAL-* | Unit test harness với LLM giả | **Chạy trả phí: đã duyệt** |
| **P1.1** | Decay khi đọc cho prompt và caption (hàm thuần `decayed`) | `emotion_engine.py`, `personal_context.py`, `chat_turns.py:1291` | EMO-001, SRS 3.5.12 | irritation 0,95 + 3 giờ → prompt ≈ 0; DB không đổi | Không |
| P1.2 | Ambient: delta chỉ có kích thích; mức nền chung qua ARGV; Lua decay trước khi cộng, kẹp, bỏ `raw_*` | `chat_turns.py:1205-1231`, `ambient_manager.py`, `community_state_store.py` | EMO-006 | Unit test + integration Lua (`make test-isolated`) tái hiện 4 lỗi ở mục 3.5 | Có (EMO-006 ghi "giữ như hiện tại") |
| P1.3 | Validator từ chối số không hữu hạn | `application/security/json_schema.py` | STD-AI-005 | NaN/Infinity bị từ chối | Không |
| P1.4 | Pha trộn cộng lệch, trọng số trong cấu hình | `ambient_manager.py`, `settings.py`, `.env.example` | EMO-006 mới | 3 tình huống mục 4.6 | Có |
| **P2.1** | Migration 7 cột (mục 4.4) có downgrade; `EmotionMutation` mở rộng | `models`, `alembic`, `emotion.py`, `emotion_repository.py` | EMO-001 | migration up/down, `alembic check` | Không |
| P2.2 | Module quan hệ thuần `domain`: bucket, tỷ lệ âm, trần trung tính, sàn theo đỉnh, vắng mặt | `app/domain/services/resona/relationship.py` | EMO-001, EMO-008 (mới) | Test mô phỏng: trung bình T5/A5 ngày 6–8; nặng ≥ 4; chỉ lore ≤ T3/A3; bảng vắng mặt | **Có** (tham số nhịp) |
| P2.3 | Tầng mood + vùng trễ (`last_directive`) | `resona/mood.py`, `state_manager.py` | EMO-001 | Số lần đổi chỉ thị giảm trong mô phỏng nhiễu | Có (câu baseline theo mood) |
| **P3.1** | Schema v2 `{user_act, strength}` ở module v2; composer dùng nó; ghi đè `build_format_section` ở hai builder v2 | `persona_v2.py`, `knowledge/composer.py:426` | EMO-002 | Test schema; `test_persona_contract` không đổi | **Có** (câu chữ định nghĩa) + kết quả E1 |
| P3.2 | `EmotionEngine.appraise`: bảng archetype theo trạng thái, cap 0,30, ép theo `CRISIS_SIGNS`; giữ `update` cho v1 tới R6-12 | `emotion_engine.py` hoặc `resona/appraisal.py` | EMO-001/002 | Bảng ví dụ mục 4.3; property "rude không tăng trust" | Không |
| **P4.1** | Câu chữ mục 4.7 + dòng hành vi theo bậc vào `format_state`, bỏ số thô | `state_manager.py` | PER-006, CON-001 | `test_emotion_caption`, golden persona, Bộ B | **Có: duyệt câu chữ** |
| **E2** | Harness Bộ B + 36 kịch bản; chạy mốc (cờ tắt) và sau thay đổi (cờ bật) | `evals/emotion/` | QUAL-005 | Báo cáo so sánh | Chạy trả phí: đã duyệt |

Thứ tự: P0 → E1 → P1 → P2 → P3 (chỉ khi E1 chọn được schema) → P4 → E2 → bật cờ trên dev, soak, rồi xoá đường cũ cùng đợt gỡ v1 (R6-12).

## 7. Thay đổi SRS đề xuất (chờ chủ dự án)

| ID | Hiện tại | Đề xuất |
|---|---|---|
| EMO-001 | "Giữ RESONA… Unit/property test hiện có vẫn qua" | Giữ 8 chiều, archetype, stance và decay; thêm tầng mood (valence) và luật quan hệ (bucket, tỷ lệ âm, sàn theo đỉnh). Tiêu chí: property test RESONA (**hiện chưa có**) và test mô phỏng quỹ đạo |
| EMO-002 | `sentiment {reaction, user_stance, intensity, variance}` | `sentiment {user_act, strength}` (2 enum); archetype do engine suy ra từ hành vi và trạng thái |
| EMO-006 | "giữ như hiện tại" | Bản nháp ở mục 4.6 |
| EMO-008 (mới) | — | Nhịp gắn bó: với hồ sơ "trung bình" ghi trong SRS, T5 và A5 đạt sau 6–8 ngày; người dùng chỉ hỏi kiến thức không vượt T3/A3; vắng 72 giờ không giảm; vắng thì attachment không xuống dưới 60% đỉnh đã đạt. Tiêu chí: test mô phỏng |
| EMO-009 (mới) | (SRS 3.5.12 đã ghi "emotion đã decay" nhưng code chưa làm) | Prompt và caption dùng trạng thái đã decay tới thời điểm đọc; đọc không ghi DB |
| Lịch sử thay đổi | — | Ghi việc duyệt câu chữ chỉ thị (STD-AI-003) |

## 8. Quyết định còn lại của chủ dự án

**Chủ dự án duyệt toàn bộ Q1–Q10 theo khuyến nghị (2026-12-09), kể cả câu chữ mục 4.7 và K0–K3 mục 4.8.**

| # | Quyết định | Phương án | Khuyến nghị |
|---|---|---|---|
| Q1 | Định nghĩa "chat trung bình" | 30 lượt/ngày, 2 phiên, mỗi ngày (bài này) hoặc con số khác | Dùng 30 cho tới khi có counter thật (P0.4) |
| Q2 | Người chỉ hỏi lore được gắn bó tới đâu | Dừng ở T3/A3 (bài này), cho lên A4, hoặc không trần | T3/A3 |
| Q3 | Chính sách vắng mặt (D1) | Sàn 60% đỉnh, half-life 30 ngày, 72 giờ không giảm; hoặc không bao giờ giảm (như hiện tại) | Như bảng 4.4 |
| Q4 | Schema sentiment | S1 / S2 / giữ S0; chọn sau Bộ A | S1 nếu đạt ngưỡng |
| Q5 | EMO-006: pha trộn và trọng số | Pha trộn cộng lệch (w ở mục 4.6) hoặc giữ ghi đè sau khi sửa lỗi | Pha trộn |
| Q6 | Câu chữ mục 4.7 | **Đã quyết 2026-12-09:** bỏ `{PHẠM_VI}`, chỉ thị viết chung, không nhắc trực tiếp nội dung tình dục | Còn chờ duyệt câu chữ cuối |
| Q7 | Có thêm `state_manager.py` vào test hash nội dung không | Có hoặc không | Có, sau khi duyệt câu chữ, để CON-001 được kiểm bằng máy |
| Q8 | Judge Bộ B | v4-pro (khoảng 5 USD) hoặc flash (khoảng 1,2 USD), có hay không chấm chéo bằng Gemini | v4-pro + đọc tay 20% |
| Q9 | Sửa SRS (mục 7) | Duyệt từng dòng | — |
| Q10 | [RANH GIỚI] linh động (4.8) | Duyệt câu chữ K0–K3 và ngưỡng (cổng chính sách đã bỏ 2026-12-09) | Duyệt cấu trúc; câu chữ sau Bộ B |

Bài trước có mục D6 (công bố là AI, nút đặt lại quan hệ): chủ dự án đã bỏ, bài này không theo đuổi.

## 9. Nguồn

(✓) = đã mở hoặc tra lại trong phiên 09/12/2026 (bài này). Nguồn không có dấu được trích theo DOI hoặc arXiv ID, chưa mở lại.

Nhà cung cấp
- (✓) DeepSeek API pricing. https://api-docs.deepseek.com/quick_start/pricing
- (✓) DeepSeek Terms of Use, §2.1, §3.4(5), §3.4(7)–(8), cập nhật 27/03/2026. https://cdn.deepseek.com/policies/en-US/deepseek-terms-of-use.html
- (✓) DeepSeek Open Platform Terms of Service, phần mở đầu và §3.1, hiệu lực 29/04/2026. https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html

LLM, nhãn và đánh giá
- (✓) Liu, Y. và cộng sự (2023). G-Eval. https://arxiv.org/abs/2303.16634 (mục Scoring Function)
- (✓) Tam, Z. R. và cộng sự (2024). Let Me Speak Freely? Format restrictions. https://arxiv.org/abs/2408.02442
- (✓) Zhang, W. và cộng sự (2023). Sentiment Analysis in the Era of LLMs: A Reality Check. https://arxiv.org/abs/2305.15005
- (✓) Ziems, C. và cộng sự (2024). Can LLMs Transform Computational Social Science? *Computational Linguistics*. https://arxiv.org/abs/2305.03514
- (✓) Huang, J. và cộng sự (2023/2024). EmotionBench. https://arxiv.org/abs/2308.03656
- (✓) Oram, S. và cộng sự (2026). Towards Emotion Consistency Analysis of LLMs in Emotional Conversational Contexts. https://arxiv.org/abs/2605.06476
- (✓) Panickssery, A., Bowman, S. R., Feng, S. (2024). LLM Evaluators Recognize and Favor Their Own Generations. https://arxiv.org/abs/2404.13076
- Sabour, S. và cộng sự (2024). EmoBench. https://arxiv.org/abs/2402.12071
- Sharma, M. và cộng sự (2023). Sycophancy. https://arxiv.org/abs/2310.13548

Tâm lý học và mô hình cảm xúc
- (✓) Barsade, S. G. (2002). The ripple effect. *ASQ* 47(4) 644–675. https://doi.org/10.2307/3094912
- (✓, qua trang DOI và bản tin của University of Kansas) Hall, J. A. (2019). How many hours does it take to make a friend? *JSPR*. https://doi.org/10.1177/0265407518761225
- Gottman, J. M., Levenson, R. W. (1992). Marital processes predictive of later dissolution. *JPSP* 63(2). https://doi.org/10.1037/0022-3514.63.2.221
- Baumeister, R. F. và cộng sự (2001). Bad is stronger than good. https://doi.org/10.1037/1089-2680.5.4.323
- Ortony, A., Clore, G., Collins, A. (1988). *The Cognitive Structure of Emotions*. https://doi.org/10.1017/CBO9780511571299
- Gebhard, P. (2005). ALMA. *AAMAS*. https://doi.org/10.1145/1082473.1082478
- Kuppens, P., Oravecz, Z., Tuerlinckx, F. (2010). DynAffect. https://doi.org/10.1037/a0020962
- Marsella, S., Gratch, J. (2009). EMA. https://doi.org/10.1016/j.cogsys.2008.03.005

App bạn đồng hành
- Laestadius, L. và cộng sự (2022). Replika. https://doi.org/10.1177/14614448221142007
- De Freitas, J. và cộng sự (2025). Emotional manipulation by AI companions. https://arxiv.org/abs/2508.19258
