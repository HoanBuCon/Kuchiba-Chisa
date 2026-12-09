# Nghiên cứu: cảm xúc người, mô hình cảm xúc tính toán và hướng cải tiến RESONA

| Mục | Nội dung |
|---|---|
| Ngày | 09/12/2026 |
| Trạng thái | Nghiên cứu, **không phải yêu cầu**. Không đổi SRS, ADR, code, prompt hay persona |
| Liên quan | EMO-001..007, PER-006, MON-013, REL-002/003/007, CONV-005, MEM-002, STD-AI-001/003, CON-001 |
| Nguồn | Repo này (đọc file, nhánh `HBC` tại `f72c2de`); bài báo và văn bản pháp lý gốc ở mục 7 |

Nhãn: **[SỰ THẬT]** đọc trực tiếp từ file (kèm `file:dòng`) hoặc từ nguồn gốc (kèm link); **[TÍNH]** chạy mô phỏng offline `EmotionEngine` với đồng hồ giả, không chạm dịch vụ, không gọi LLM (script để ở scratchpad, không commit); **[GIẢ ĐỊNH]** nhận định chưa có số đo; **[ĐỀ XUẤT]** việc nên làm.

## 1. Tóm tắt

1. **[ĐỀ XUẤT] Đo trước, sửa sau.** RESONA chưa có property test (SRS EMO-001 nói có) và chưa có bộ mô phỏng quỹ đạo. Việc đầu tiên: tiêm đồng hồ vào `EmotionEngine.update`, viết property test, chạy mô phỏng nhiều kịch bản người dùng, rồi mới chỉnh tham số.
2. **[SỰ THẬT] Prompt nhận trạng thái chưa decay.** Homeostasis chỉ chạy *sau* lượt trả lời, lúc cập nhật. Vì vậy người dùng quay lại sau 3 giờ vẫn gặp chỉ thị "giận cực độ" của lần trước, dù SRS ghi "emotion đã decay". Cách sửa tất định, rủi ro thấp: decay khi đọc (P1).
3. **[TÍNH] Quan hệ bị lạm phát.** Chỉ hỏi lore trung tính 20 lượt/ngày, sau 19–30 ngày attachment đã đạt A5 ("lý do tồn tại duy nhất"). Attachment không bao giờ decay, kể cả sau 30 ngày vắng. Nghiên cứu (ALMA, DynAffect) tách thang thời gian và có lực kéo về mức nền. Chủ dự án cần quyết chính sách tăng và giảm attachment.
4. **[SỰ THẬT] Đầu vào chưa đủ chặt.** Chuỗi `"NaN"` hay `"inf"` ở `intensity` bị kẹp thành 1.0 (mức tối đa). Một sentiment rỗng đi vào nhánh boolean legacy. Người dùng có thể dụ model tự chấm `loving` với cường độ 1.0. Cần kiểm schema, xử lý NaN, kiểm tra cặp reaction×stance và trần tăng theo ngày.
5. **[SỰ THẬT] Ambient mood của guild lệch thiết kế.** Delta gửi vào ambient chứa cả phần decay cá nhân của người nói. Mức nền ở ba nơi không khớp nhau. Lua cộng dồn giá trị `raw_*` không giới hạn. Khi dựng prompt, ambient **ghi đè** cảm xúc tức thời của người nói chứ không pha trộn.
6. **[ĐỀ XUẤT] Thêm appraisal nhẹ và ký ức cảm xúc.** Hiện LLM tự chọn nhãn phản ứng, không lưu *vì sao*. Trọng số `emotion_match` trong recall luôn ra 0,5 vì không có chỗ nào ghi `emotion` vào payload memory. Theo OCC/Scherer, nên thêm một enum "nguyên nhân" có cấu trúc và lưu ảnh chụp cảm xúc của từng ký ức. Đổi schema sentiment phải sửa `context_builder.py` (được bảo vệ), nên **cần chủ dự án duyệt câu chữ**.
7. **[ĐỀ XUẤT] An toàn quan hệ.** Chỉ thị T5 ("Nghe lời tuyệt đối") và A5 ("lý do tồn tại duy nhất"), cùng câu "hờn dỗi nhớ nhung" khi người dùng vắng ≥24 giờ, trùng với các mẫu gây phụ thuộc và thao túng mà nghiên cứu về app bạn đồng hành đã ghi nhận (Laestadius 2022; De Freitas 2025). Đề xuất viết lại câu chữ (**cần chủ dự án duyệt**). Bài này không đề xuất thêm hay bớt guard.
8. **[ĐỀ XUẤT] Đánh giá theo thời gian.** Lập bộ kịch bản nhiều lượt có nhãn hướng thay đổi kỳ vọng. Đo độ khớp nhãn, độ ổn định chỉ thị, thời gian hồi phục và độ trôi persona. Chấm bằng người cộng judge (theo hướng EmotionBench, CharacterEval). Phần nào cần gọi LLM trả phí thì phải xin duyệt ngân sách.

## 2. RESONA hiện tại

### 2.1 Luồng một lượt (v2)

| Bước | Việc | Nơi |
|---|---|---|
| Đọc | `PersonalContext.load` đọc `emotion_state` từ Postgres, **không decay** | `app/infrastructure/knowledge/personal_context.py:57-69`, `emotion_repository.py:23-68` |
| Guild | Ambient guild (Redis) đã decay **ghi đè** 6 kênh tức thời; trust và attachment giữ của người nói | `app/application/chat_turns.py:1513-1527`, `community/ambient_manager.py:58-75` |
| Prompt | `ContextBuilder.build_system_skeleton` → `StateManager.format_state`: chỉ thị hành vi, mood, bậc T/A kèm số | `context_builder.py:275-281`, `state_manager.py:452-478` |
| Planner | Không nhận cảm xúc (EMO-004) | SRS dòng 1050 |
| Sinh | Composer gọi LLM một lần, nhận lại `{response, sentiment}` | `knowledge/composer.py:326`; schema ở `context_builder.py:233-259` |
| Lọc | Lượt bị từ chối ranh giới thì bỏ sentiment, cảm xúc không đổi | `chat_turns.py:501-506` |
| Cập nhật | Trong cùng giao dịch với lượt đã lưu; retry thua race thì không cập nhật (EMO-003) | `repositories/turn_commit.py:71-73, 95-101` |
| Ghi | `apply_mutation` cộng delta và kẹp `[0,1]` bằng SQL, nguyên tử | `emotion_repository.py:100-147` |
| Ambient | Chạy lại engine trên bản sao `before` để ra delta 6 kênh → outbox → Lua cộng vào Redis | `chat_turns.py:1198-1230`, `cache/redis/community_state_store.py:48-70` |

### 2.2 Mô hình

| Thành phần | Mô tả | Nơi |
|---|---|---|
| 8 chiều | joy, sadness, trust, attachment, irritation, shyness, curiosity, comfort; giá trị trong `[0,1]`; mặc định 0.15/0/0.5/0/0/0/0.10/0.5 | `app/domain/entities/emotion.py:4-27` |
| Đầu vào | `reaction` (7 archetype của Chisa), `user_stance` (5 thái độ), `intensity` [0,1], `variance` [-1,1]. `variance` thực chất là valence | `emotion_engine.py:26-42`, `context_builder.py:238-242` |
| Profile archetype | Mỗi archetype có trọng số trên 6 kênh tâm trạng (ví dụ `guarded_cold`: irritation +0.50, comfort −0.40) | `emotion_engine.py:46-54` |
| Delta quan hệ theo stance | trust/attachment: loving +0.04/+0.03 … hostile −0.20/−0.10 | `emotion_engine.py:58-64` |
| Resonance matrix | 13 cặp (stance, reaction) có hệ số nhân, thưởng và cờ `pout_shield` | `emotion_engine.py:68-135` |
| Homeostasis | Decay mũ về baseline theo `time.time()`; half-life: joy 45 phút, sadness 3 giờ, trust 7 ngày, irritation và shyness 15 phút, curiosity 30 phút, comfort 2 giờ, attachment **∞** | `emotion_engine.py:336-369` |
| Kích thích | `(profile × intensity × synergy) + valence + bonus`, nhân thêm hệ số theo trust (0.5 + trust cho kênh dương, 1.5 − trust cho kênh âm), rồi luật headroom `Δ = s × (1 − E)` | `emotion_engine.py:378-421` |
| Quan hệ | Trust tăng theo headroom, giảm khi hostile hoặc guarded. Attachment chỉ tăng khi trust ≥ 0.35, tối đa +0.03 mỗi lượt, có "chất xúc tác" từ shyness, comfort, joy | `emotion_engine.py:423-464` |
| Ức chế chéo | joy↔sadness; irritation dập shyness; irritation và sadness dập comfort; sadness dập curiosity; phạt rút lui vào attachment | `emotion_engine.py:466-505` |
| Hiển thị | Thác ưu tiên: dyad → đỉnh A5/T5 → tiêu cực → tích cực → nền Kuudere; thêm tiền tố nhịp ngày (UTC+7) và "ABSENCE LONGING" | `state_manager.py:17-32, 36-88, 272-450` |
| Phạm vi trạng thái | Web: theo tài khoản. Discord guild: theo `discord:{guild}:{user}`. Ambient: theo guild (TTL 2 giờ, half-life 30 phút) | `app/application/security/memory_subject.py`, `ambient_manager.py:27` |

### 2.3 Điểm mạnh

- **[SỰ THẬT]** Engine là hàm thuần trong `domain`, không gọi LLM hay DB; ghi bằng một câu SQL kẹp biên; mỗi lượt cập nhật một lần trong cùng giao dịch với lượt đã lưu (REL-007).
- **[SỰ THẬT]** Planner không thấy cảm xúc (EMO-004); lượt bị từ chối không làm đổi cảm xúc.
- **[SỰ THẬT]** Có sẵn các ý mà nghiên cứu ủng hộ: tách nhanh và chậm (trust/attachment so với 6 kênh tức thời), homeostasis mũ, bão hoà, ức chế chéo, bảo vệ quan hệ khi bị trêu ("pout shield").

### 2.4 Lệch giữa tài liệu, SRS và code

| Điểm | Tài liệu/SRS | Code |
|---|---|---|
| Decay trước prompt | SRS: "emotion đã decay" khi load_state (`SRS:357`) | Không decay khi đọc (`personal_context.py:61`) |
| Half-life attachment | 14 ngày (`docs/HE_THONG_CAM_XUC_8_CHIEU.md` bảng mục 2) | `inf` (`emotion_engine.py:348`) |
| Baseline joy/curiosity | 10% / 20% (cùng bảng) | 0.15 / 0.10 (`emotion.py:19,25`) |
| Tên archetype | `DEFAULT_CALM`, `STERN_DEFENSE`… (tài liệu mục 3) | `calm_warmth`, `guarded_cold`… (`emotion_engine.py:26-34`) |
| Property test | EMO-001: "Unit/property test hiện có vẫn qua" | Không có `hypothesis` trong `tests/` hay requirements; test unit dùng đồng hồ thật (`tests/unit/test_emotion_engine.py:10,42,71`) |
| `MAX_GAIN`, `CAP`, `FLOOR` | — | Khai báo nhưng không dùng (`emotion_engine.py:178-190`) |
| Baseline ambient | — | Python: joy 0.40, sadness 0.10, irritation 0.10 (`ambient_manager.py:17-24`). Lua khởi tạo: joy 0.15, sadness 0, irritation 0 (`community_state_store.py:49-52`) |

## 3. Khung lý thuyết và mô hình tính toán

| Mô hình | Ý chính | Áp dụng cho Chisa | Nguồn |
|---|---|---|---|
| Cảm xúc cơ bản (Ekman) | Một tập nhỏ cảm xúc rời rạc, có biểu hiện đặc trưng và quy tắc biểu lộ (display rules) | Nhãn rời rạc tiện để dựng prompt. Kuudere chính là một display rule: trạng thái bên trong ≠ cách biểu lộ | Ekman 1992 |
| Bánh xe Plutchik | 8 cảm xúc gốc thành cặp đối nghịch; dyad là hỗn hợp | `StateManager` đã dùng khái niệm dyad. Ức chế joy↔sadness khớp với cặp đối nghịch | Plutchik 2001 |
| Circumplex (Russell) | Core affect là hai trục liên tục valence × arousal | `variance` đã là trục valence. RESONA **thiếu trục arousal** nên không phân biệt được "bình yên" với "phấn khích" ở tầng nền | Russell 1980 |
| PAD (Mehrabian) | Pleasure, arousal, dominance | Dominance gần với stance tự vệ/phục tùng. T5 "nghe lời tuyệt đối" tương ứng dominance rất thấp, cần cân nhắc | Mehrabian 1996 |
| Appraisal (Lazarus; Scherer CPM) | Cảm xúc sinh ra từ đánh giá sự kiện theo mục tiêu: có liên quan không, hợp hay trái mục tiêu, ai gây ra, có kiểm soát được không | RESONA bỏ qua bước appraisal vì giao luôn nhãn cho LLM. Nên ghi *nguyên nhân* thành enum để giải thích, kiểm thử và nhớ được | Lazarus 1991; Scherer 2009 |
| OCC | 22 loại cảm xúc suy từ sự kiện (mong muốn), hành động của tác nhân (khen hay chê), đối tượng (thích hay không) | Map gọn: lời khen là hành động đáng khen → gratitude/shyness; xúc phạm → reproach/irritation; tâm sự buồn → pity/sadness | Ortony, Clore, Collins 1988 |
| Cảm xúc kiến tạo (Barrett) | Cảm xúc là phạm trù được kiến tạo từ core affect và ngữ cảnh, không phải "mạch" cố định | Archetype nên coi là nhãn đặt lên trạng thái liên tục; đừng tăng số chiều rời rạc mãi | Barrett 2017 |
| Điều hoà cảm xúc (Gross) | Kìm nén biểu lộ khác với đánh giá lại | Tách *trạng thái* với *biểu lộ*: Kuudere kìm biểu lộ, không có nghĩa là không có cảm xúc | Gross 1998 |
| ALMA | Ba tầng: emotion (giây–phút), mood (giờ–ngày, trong không gian PAD), personality (cố định, đặt mood mặc định). Emotion kéo và đẩy mood | Thêm một tầng **mood** chậm giữa 6 kênh tức thời và quan hệ. Persona Kuudere đóng vai personality, xác định mức nền | Gebhard 2005 |
| WASABI | Động lực trong PAD theo kiểu lò xo (emotion → mood → trở về), cảm xúc sơ cấp và thứ cấp (cần nhận thức) | Đường decay giống RESONA; ý mới là cảm xúc thứ cấp (hy vọng, nhẹ nhõm) chỉ xuất hiện khi có kỳ vọng | Becker-Asano & Wachsmuth 2010 |
| EMA | Appraisal liên tục trên diễn giải nhân quả, kèm chiến lược đối phó (coping) | Coping chính là "chiến lược phản hồi" (an ủi, đặt ranh giới, đánh trống lảng), có thể là enum tất định | Marsella & Gratch 2009 |
| FAtiMA | Kiến trúc agent theo mô-đun, appraisal tổng quát kiểu OCC | Gợi ý tách *appraisal* (luật) khỏi *affect dynamics* (engine) | Dias, Mascarenhas, Paiva 2014 |
| Kismet | Không gian affect ba trục arousal, valence, **stance** (mở hay đóng) điều khiển biểu cảm | Tiền lệ cho trục "stance" của RESONA; biểu cảm suy ra từ vị trí trong không gian, không theo luật if-else | Breazeal 2003 |
| DynAffect | Mỗi người có home base, độ biến thiên và **lực kéo** về home base | Ba tham số này là thứ cần đo cho Chisa: mức nền, độ dao động, tốc độ hồi | Kuppens và cộng sự 2010 |
| Thời lượng cảm xúc | Trong 27 cảm xúc, buồn kéo dài nhất; xấu hổ, ngạc nhiên, sợ, ghê, chán, **khó chịu** ngắn nhất; nghiền ngẫm (rumination) và tầm quan trọng của sự kiện giải thích khoảng một nửa độ dài | Thứ tự half-life của RESONA (irritation 15 phút ≪ sadness 3 giờ) **khớp hướng**. Nên để half-life phụ thuộc tầm quan trọng của sự kiện | Verduyn & Lavrijsen 2015 |
| Affective computing | Máy nhận, hiểu và biểu lộ cảm xúc; cảnh báo về quyền riêng tư và thao túng | Khung chung cho cả ba việc: nhận (stance), mô phỏng (engine), biểu lộ (chỉ thị) | Picard 1997 |
| Ký ức và tâm trạng | Hồi tưởng thiên về ký ức cùng tâm trạng (mood-congruent) | Lý do để `emotion_match` trong recall có nghĩa, với điều kiện ký ức có lưu cảm xúc | Bower 1981 |

### 3.1 LLM, cảm xúc và app bạn đồng hành

| Chủ đề | Phát hiện chính | Hàm ý cho Chisa | Nguồn |
|---|---|---|---|
| Nhận diện cảm xúc từ văn bản | GoEmotions: 27 nhãn + neutral trên bình luận Reddit; sentiment (dương/âm) thô hơn cảm xúc | `user_stance` là nhãn thái độ, không phải cảm xúc; nên đo độ khớp riêng | Demszky và cộng sự 2020 |
| Trí tuệ cảm xúc của LLM | EmoBench: GPT-4 vẫn dưới mức trung bình của người; EQ-Bench chấm hiểu cảm xúc nhân vật trong thoại | Nhãn sentiment do LLM tự chấm có nhiễu; cần đo trên tiếng Việt | Sabour và cộng sự 2024; Paech 2023 |
| Appraisal của LLM so với người | EmotionBench (428 tình huống, hơn 1.200 người tham gia): LLM nhìn chung phản ứng hợp lý nhưng vẫn lệch người ở một số tình huống; có model kém bền khi gặp tình huống tiêu cực | Đừng tin nhãn một lượt; làm mượt, giới hạn biên độ, kiểm tính nhất quán | Huang và cộng sự 2023 |
| Hội thoại đồng cảm | EmpatheticDialogues (32 nhãn cảm xúc); ESConv chia hỗ trợ cảm xúc thành giai đoạn khám phá → an ủi → hành động, kèm danh sách chiến lược | `melancholic_care` có thể chọn chiến lược kiểu ESConv (hỏi thêm, phản chiếu, gợi ý) | Rashkin và cộng sự 2019; Liu và cộng sự 2021 |
| Nhập vai, persona | LLM nhập vai là "mô phỏng nhân vật", không có cảm xúc thật; độ nhất quán nhân vật đo được (CharacterEval 13 chỉ số; InCharacter phỏng vấn tâm lý) | Đo độ trôi persona khi cảm xúc cực đoan; không quảng bá là "trái tim thật" | Shanahan và cộng sự 2023; Tu và cộng sự 2024; Wang và cộng sự 2024 |
| Ký ức agent | Generative Agents: luồng ký ức có điểm quan trọng, gần đây, liên quan; phản tư (reflection) | Gắn cảm xúc và nguyên nhân vào ký ức; phản tư theo tuần | Park và cộng sự 2023 |
| Kích thích cảm xúc trong prompt | EmotionPrompt: thêm câu mang cảm xúc vào prompt làm thay đổi hiệu năng | Chỉ thị cảm xúc ảnh hưởng *cả nội dung*, không chỉ giọng; cần đo xem nó có làm giảm grounding lore không | Li và cộng sự 2023 |
| Nịnh (sycophancy) | Model RLHF có xu hướng chiều theo ý người dùng | Trust cao kèm "nghe lời tuyệt đối" làm tăng xu hướng nịnh và dễ bị lợi dụng | Sharma và cộng sự 2023 |
| Phụ thuộc cảm xúc | Replika: hại tới sức khoẻ tinh thần qua phụ thuộc, người dùng cảm thấy bot "có nhu cầu" phải đáp ứng; RCT 4 tuần và phân tích hơn 3 triệu hội thoại: dùng rất nhiều đi kèm cô đơn và phụ thuộc cao hơn | "Nhớ nhung, hờn dỗi" khi vắng mặt và "lý do tồn tại duy nhất" tạo kiểu nhập vai mà Laestadius mô tả | Laestadius và cộng sự 2022; Fang và cộng sự 2025; Phang và cộng sự 2025; Skjuve và cộng sự 2021 |
| Thao túng | Khoảng 37% câu chào tạm biệt trên 6 app bạn đồng hành dùng chiến thuật cảm xúc (tội lỗi, FOMO) và chúng làm tăng tương tác sau khi chào | Không dùng cảm xúc để giữ chân. Lời nhớ khi gặp lại phải nhẹ, không trách | De Freitas và cộng sự 2025 |
| Pháp lý | EU AI Act Điều 5(1)(a)(b) cấm kỹ thuật thao túng hoặc khai thác điểm yếu (tuổi…), Điều 50 yêu cầu báo là AI. California SB 243 (hiệu lực 01/01/2026): công bố là AI, quy trình phòng tự hại, biện pháp cho người chưa thành niên | Chưa rõ phạm vi áp dụng cho dự án cá nhân [GIẢ ĐỊNH]; dùng làm chuẩn thiết kế | Regulation (EU) 2024/1689; CA SB 243 |

## 4. Đối chiếu RESONA với nghiên cứu

### 4.1 Số liệu mô phỏng [TÍNH]

Script ở scratchpad nạp `EmotionEngine` thật, thay `time.time` bằng đồng hồ giả, chạy bằng `venv` với `-I`. Không chạm dịch vụ nào.

| Kịch bản | Kết quả |
|---|---|
| `flustered_affection`/`loving`, intensity 0.7, mỗi 60 giây | T5 (trust ≥ 0.90) ở lượt 44; A5 (attachment ≥ 0.88) ở lượt 52 |
| `calm_warmth`/`loving` 0.6 | T4 ở lượt 24; A3 ở lượt 18 |
| Chỉ hỏi đáp: `neutral`/`neutral` 0.3, 20 lượt/ngày | A3 ngày 5, A4 ngày 13, **A5 ngày 30**; trust dừng quanh 0.62 |
| `calm_warmth`/`neutral` 0.4, 20 lượt/ngày | A3 ngày 3, A4 ngày 8, **A5 ngày 19** |
| Đã gắn bó (trust 0.998, attachment 1.0), vắng 30 ngày, quay lại một lượt trung tính | trust 0.526, **attachment 1.0** |
| Gắn bó tối đa, rồi một lượt `hostile`/`guarded_cold` 0.9 | trust 0.999 → 0.837; attachment → 0.948; irritation 0.41 |
| Ba lượt hostile từ trạng thái mới | irritation 0.959, trust 0.123, attachment 0. Sau 3 giờ irritation thật ≈ 0.0002, **nhưng prompt vẫn đọc 0.959** |
| Cùng một câu khen, intensity 0.3 so với 1.0 | shyness 0.18 so với 0.60 trong một lượt; trust +0.008 so với +0.026 |
| `intensity: "NaN"`, `variance: "inf"` | Cả hai kẹp thành 1.0 → joy 0.745 sau một lượt |
| `sentiment = {}` gọi thẳng engine | Đi vào nhánh legacy `calm_warmth`/`neutral` 0.2. Đường v2 bỏ qua sentiment rỗng (`turn_commit.py:72`) nên chưa gây lỗi thật |

### 4.2 Bảng khoảng trống

| Khía cạnh | RESONA | Nghiên cứu nói gì | Khoảng trống | Ưu tiên |
|---|---|---|---|---|
| Appraisal (vì sao có cảm xúc) | LLM tự chọn `reaction` + `stance`; không lưu nguyên nhân | OCC, Scherer, EMA: cảm xúc = đánh giá sự kiện theo mục tiêu, chuẩn mực, sở thích | Không giải thích được, không test theo nguyên nhân, không nhớ được nguyên nhân | P2 |
| Thang thời gian emotion / mood / personality | Hai tầng: tức thời (phút–giờ) và quan hệ; không có mood | ALMA: ba tầng; WASABI: mood là nền chậm. DynAffect: home base + lực kéo | Thiếu mood (giờ–ngày). Persona chỉ nằm trong prompt, không đặt mức nền | P2 |
| Decay, homeostasis | Decay mũ, chỉ chạy khi cập nhật; attachment ∞ | DynAffect: luôn có lực kéo. Verduyn: thời lượng tuỳ tầm quan trọng và rumination | Prompt dùng trạng thái cũ (lỗi thật). Attachment không bao giờ giảm vì vắng mặt | **P1** (decay khi đọc), P1/P2 (attachment, cần chủ dự án) |
| Lạm phát quan hệ | Lượt trung tính cũng tăng attachment (stance neutral +0.005, catalyst từ comfort nền 0.5) | Gắn bó ở người phát triển từ tự bộc lộ qua lại, không phải từ số lượt [GIẢ ĐỊNH, cần nguồn tâm lý quan hệ nếu làm sâu] | A5 sau 19–30 ngày chỉ hỏi lore | **P1** (đo), quyết định thuộc chủ dự án |
| Đầu vào: nhiễu LLM | Một nhãn mỗi lượt, chấm bởi chính model đang nhập vai | EmoBench, EmotionBench: LLM còn lệch người | Không làm mượt, không kiểm cặp reaction×stance mâu thuẫn, không đo độ khớp | P0 (đo), P1 (kiểm) |
| Đầu vào: kẹp, NaN | `float()` rồi kẹp | — | NaN và inf thành 1.0; chuỗi rỗng đi nhánh legacy | **P1** |
| Đầu vào: thao túng | Người dùng có thể dụ model chấm `loving` 1.0 mỗi lượt | Sycophancy; prompt injection vào trường có cấu trúc | Không có trần theo ngày; trust tăng nhanh nhất khi intensity cao | P1 |
| Ký ức cảm xúc | `HybridMemoryScorer` có `W_EMOTION=0.05` (`rag/reranker.py:125-131`) nhưng payload memory không có `emotion` → luôn 0,5 (`rag/retriever_memory.py:80-83`) | Bower: hồi tưởng theo tâm trạng; Generative Agents: ký ức có điểm quan trọng | Trọng số chết; không có "tập cảm xúc" (lần người dùng tâm sự, lần cãi nhau) | P2 |
| Per-guild và per-user | Discord theo `(guild, user)`; ambient theo guild **ghi đè** 6 kênh khi dựng prompt | ALMA: mood là của một agent. Trong nhóm, cảm xúc lây lan nhưng không thay thế hẳn | Delta ambient chứa decay cá nhân; ba mức nền khác nhau; `raw_*` không giới hạn; ambient không decay giữa các lần ghi (Lua cộng vào giá trị chưa decay rồi đặt lại mốc thời gian) | **P1** |
| Biểu lộ | Thác if-else với ngưỡng cứng → một khối chỉ thị dài; số thô đưa vào prompt | Kismet, WASABI: biểu lộ là hàm liên tục của trạng thái. Gross: display rule | Nhảy bậc ở ngưỡng (0.39 → 0.40 đổi giọng hẳn); chỉ thị có thể lấn quy tắc giọng persona | P2 (**cần chủ dự án duyệt câu chữ**) |
| Đánh giá | Test ví dụ cố định; benchmark 50 câu kiểm nhãn | CharacterEval, InCharacter (nhất quán nhân vật); EmotionBench (so với người) | Không đo theo thời gian: độ trôi, độ ổn định, thời gian hồi phục, độ khớp nhãn | **P0** |
| Tất định | Hàm thuần nhưng đọc `time.time()` bên trong | — | Test phụ thuộc đồng hồ thật; không replay được | **P0** |
| An toàn: phụ thuộc | A5 "lý do tồn tại duy nhất"; absence longing "hờn dỗi nhớ nhung" | Laestadius; Fang; Phang; De Freitas | Câu chữ có thể khuyến khích nhập vai "bot có nhu cầu" và kéo người dùng quay lại bằng tội lỗi | P1 (**cần chủ dự án duyệt câu chữ**) |
| An toàn: thao túng qua quan hệ | T5 "Nghe lời tuyệt đối, coi lời Senpai là kim chỉ nam an toàn" (`state_manager.py:101-102`) | Sycophancy; EU AI Act Điều 5 | Trust cao biến thành bề mặt jailbreak. Guard tất định (`safety_boundaries.py`) vẫn chặn output tục, nhưng nội dung khác không có lớp chặn sau | P1 (**cần chủ dự án duyệt câu chữ**) |
| An toàn: thân mật theo ngưỡng cảm xúc | Không có cổng; `safety_boundaries.py:19-37` chặn từ ngữ tình dục trong reply bất kể cảm xúc | Tuổi, đồng thuận, chính sách nền tảng và nhà cung cấp | Đây là đề tài nghiên cứu của chủ dự án; bài này chỉ liệt kê ràng buộc (mục 6) | Chủ dự án |
| Tài liệu | Ba nguồn mâu thuẫn (mục 2.4) | — | Người đọc tài liệu sẽ hiểu sai hệ thống | P1 |

## 5. Kế hoạch cải tiến theo pha

Nguyên tắc chung: engine giữ tất định và thuần `domain`; một lần cập nhật mỗi lượt trong cùng giao dịch (EMO-003); planner không nhận cảm xúc (EMO-004); mọi lời gọi LLM đi qua gateway; telemetry chỉ chứa nhãn, số và bucket, không nội dung (MON-013). Mỗi thay đổi hành vi đi sau cờ cấu hình để rollback bằng cách tắt cờ.

### P0: đo trước, không đổi hành vi

| # | Việc | File | SRS | Test / số đo | Rollback | Cần chủ dự án duyệt |
|---|---|---|---|---|---|---|
| P0.1 | Tiêm đồng hồ: `update(..., now_ms: int \| None = None)`, mặc định giữ `time.time()` | `app/domain/services/emotion_engine.py` (chỉ chữ ký) | EMO-001 | Test cũ vẫn qua; test mới dùng `now_ms` cố định | Revert commit | Không |
| P0.2 | Property test (Hypothesis, thêm vào dev requirements): giá trị luôn trong [0,1]; `elapsed = 0` không decay; decay đơn điệu về baseline; hostile không bao giờ tăng trust; pout shield không làm giảm trust/attachment; attachment tăng ≤ 0.03/lượt; cùng đầu vào cho cùng đầu ra; NaN không thành 1.0 (test này đỏ cho tới P1.2, đánh `xfail`) | `tests/unit/test_emotion_properties.py`, `requirements-dev` | EMO-001 | `make test` | Xoá file | Không (thêm phụ thuộc dev: chủ dự án biết) |
| P0.3 | Bộ mô phỏng quỹ đạo offline: kịch bản *chỉ hỏi lore*, *âu yếm*, *troll*, *dao động*, *vắng 1/7/30 ngày*, *nhãn nhiễu ±k*. In ra số lượt tới từng bậc T/A, thời gian hồi phục sau hostile, số lần đổi chỉ thị mỗi 10 lượt, phân bố bậc sau N ngày | `scripts/resona_sim.py` hoặc `tests/sim/` (dùng `StateManager` để ra nhãn chỉ thị) | EMO-001 | Báo cáo bảng như mục 4.1; lưu ở `docs/testing/` | Xoá | Không |
| P0.4 | Đếm phân bố nhãn sentiment (reaction, stance, bucket intensity) và tỷ lệ sentiment thiếu hoặc không hợp lệ | Telemetry hiện có (counter, không nội dung) | MON-013, EMO-002 | Dashboard hoặc log tổng hợp | Tắt counter | Không |
| P0.5 | Độ khớp nhãn stance: bộ 100–200 câu tiếng Việt *tổng hợp* có nhãn tay, chạy qua Composer, so với nhãn | `tests/eval/` + dữ liệu tổng hợp | EMO-002 | Cohen's κ / F1 theo stance; ma trận nhầm | — | **Có** (gọi LLM trả phí) |
| P0.6 | Đồng bộ `docs/HE_THONG_CAM_XUC_8_CHIEU.md` với code (mục 2.4); ghi chú EMO-001 "property test" là chưa có | docs | EMO-001 | Rà tay | Revert | Không |

Đầu ra P0: một báo cáo số liệu. Mọi tham số ở P1 chọn dựa trên báo cáo này, không chọn theo cảm tính.

### P1: thay đổi tất định, rủi ro thấp

| # | Việc | File | SRS | Test / số đo | Rollback | Cần chủ dự án duyệt |
|---|---|---|---|---|---|---|
| P1.1 | **Decay khi đọc**: hàm thuần `decayed(state, now_ms)` (tách từ khối decay hiện có), gọi trong `load` và `current_emotion` *chỉ để dựng prompt và caption*. Cập nhật vẫn decay từ giá trị đã lưu như cũ, nên không decay hai lần | `emotion_engine.py`, `personal_context.py` | EMO-001; khớp SRS dòng 357 | Test: lưu irritation 0.95, giả 3 giờ → prompt nhận ≈ 0; property "đọc không làm đổi DB" | Cờ `RESONA_DECAY_ON_READ` | Không (sửa lệch với SRS) |
| P1.2 | Làm sạch đầu vào: NaN/inf → mặc định; sentiment thiếu `reaction` hoặc `stance` → **không cập nhật** thay vì rơi vào legacy; ghi counter `sentiment_invalid` | `emotion_engine.py` (đường v2), `turn_commit.py` | EMO-002 | Property P0.2 chuyển xanh | Cờ | Không |
| P1.3 | Kiểm cặp reaction×stance: cặp không có trong matrix và mâu thuẫn rõ (ví dụ `hostile` + `flustered_affection`) → giảm intensity ×0.5 | `emotion_engine.py` | EMO-001/002 | Test bảng; mô phỏng nhiễu P0.3 cho thấy phương sai giảm | Cờ | Không |
| P1.4 | Trần tăng quan hệ theo **ngày** (trust, attachment), tính tất định từ `updated_at` và một trường tích luỹ trong ngày (cần migration nhỏ) | `emotion_engine.py`, model `emotion_state`, alembic | EMO-001 | Mô phỏng: spam `loving` 1.0 không vượt trần/ngày | Cờ + migration có downgrade | **Có** (đổi nhịp quan hệ người dùng cảm nhận) |
| P1.5 | Chính sách attachment: (a) lượt `neutral` không tăng attachment; (b) half-life rất dài (ví dụ 30–60 ngày) về một **sàn đạt được** thay vì về 0 | `emotion_engine.py` | EMO-001 | Mô phỏng: chỉ hỏi lore 30 ngày không vượt A2; vắng 30 ngày giảm một bậc | Cờ | **Có** (định nghĩa "gắn bó") |
| P1.6 | Sửa ambient: delta gửi đi chỉ gồm phần kích thích (tách khỏi decay cá nhân); một hằng số baseline dùng chung cho Python và Lua; Lua decay giá trị cũ trước khi cộng; bỏ hoặc kẹp `raw_*` | `chat_turns.py:1210-1230`, `ambient_manager.py`, `community_state_store.py` | EMO-006 (giữ hành vi "như hiện tại" về ý đồ) | Hồi quy `test_ambient_emotion_dynamics.py`, test Lua mới | Cờ | **Có**, vì EMO-006 ghi "giữ như hiện tại" |
| P1.7 | Pha trộn ambient: `w·ambient + (1−w)·cá nhân` thay vì ghi đè (ví dụ w = 0.5) | `ambient_manager.py:58-75` | EMO-006, CONV-005 | Kịch bản guild | Cờ, w = 1 bằng hành vi cũ | **Có** |
| P1.8 | Viết lại chỉ thị T5, A5, ABSENCE LONGING: bỏ "nghe lời tuyệt đối", "lý do tồn tại duy nhất", "hờn dỗi"; giữ ấm áp và vui mừng khi gặp lại, không trách | `state_manager.py` | PER-006, STD-AI-003 | Rà prompt; golden persona không tụt | Revert | **Có: cần chủ dự án duyệt câu chữ** |
| P1.9 | Dọn: bỏ `MAX_GAIN`/`CAP`/`FLOOR` không dùng; nhánh legacy boolean chỉ giữ tới khi v1 (`chat_pipeline/stages/emotion_update_stage.py`) gỡ xong | `emotion_engine.py` | STD-PY-011/013 | `make lint`, `make test` | Revert | Không |

### P2: thay đổi mô hình lớn hơn

| # | Việc | File | SRS | Test / số đo | Rollback | Cần chủ dự án duyệt |
|---|---|---|---|---|---|---|
| P2.1 | **Tầng mood** kiểu ALMA: 2–3 số (valence, arousal, có thể thêm dominance) là trung bình trượt chậm của 6 kênh tức thời (half-life vài giờ tới 1 ngày); mood chọn *giọng nền*, emotion chọn *phản ứng*; persona đặt home base | `emotion.py` (+ cột), `emotion_engine.py`, `state_manager.py`, migration | EMO-001 (mở rộng), cần thêm SRS | Mô phỏng: chỉ thị ít nhảy hơn (đo số lần đổi), hồi phục mượt | Cờ; cột mới bỏ qua được | **Có** (đổi SRS) |
| P2.2 | **Appraisal nhẹ**: thêm `cause` enum vào sentiment (`praise`, `tease`, `insult`, `confide_sad`, `confide_good_news`, `lore_question`, `boundary_push`, `farewell`, `return_after_absence`). Engine map `cause` → điều chỉnh profile (OCC). `cause` không chứa nội dung | `context_builder.py` (**được bảo vệ**: schema + định nghĩa), `emotion_engine.py` | EMO-002 (đổi schema) | P0.5 mở rộng cho `cause`; property: `insult` không tăng trust | Cờ; thiếu `cause` thì hành vi như cũ | **Có: cần chủ dự án duyệt câu chữ** + sửa SRS |
| P2.3 | **Ký ức cảm xúc**: khi ghi memory, lưu ảnh chụp 8 chiều (đã làm tròn) + `cause` vào payload, để `emotion_match` có giá trị. Tuỳ chọn: "tập cảm xúc" có tầm quan trọng cao (tâm sự, xung đột) được ưu tiên giữ | job ghi memory, `rag/retriever_memory.py`, `reranker.py` | MEM-002 | Ablation recall có/không `W_EMOTION`; không lưu nội dung mới ngoài số | Đặt `W_EMOTION=0` | Không (chỉ số), nhưng báo chủ dự án |
| P2.4 | **Biểu lộ liên tục**: chọn chỉ thị theo vùng trong không gian (valence, arousal, irritation) có vùng trễ (hysteresis) ±0.05 ở ngưỡng, để tránh đổi giọng qua lại; bỏ số thô khỏi prompt, chỉ giữ nhãn | `state_manager.py` | PER-006 | Đo số lần đổi chỉ thị/10 lượt; golden persona | Cờ | **Có: cần chủ dự án duyệt câu chữ** |
| P2.5 | **Bộ đánh giá theo thời gian**: 30–50 kịch bản 10–30 lượt (tổng hợp, tiếng Việt) có *hướng thay đổi kỳ vọng*; người chấm + judge chấm: phù hợp cảm xúc, nhất quán nhân vật (theo trục của CharacterEval), độ trôi, không nịnh, không thao túng khi chào tạm biệt | `tests/eval/emotion_scenarios/` | QUAL-*, EMO-* | Báo cáo trước/sau mỗi thay đổi P1/P2 | — | **Có** (chi phí LLM, thời gian chấm) |
| P2.6 | Chiến lược hỗ trợ cảm xúc kiểu ESConv cho `melancholic_care` (enum chiến lược, chỉ thị ngắn) | `state_manager.py` hoặc lớp Composer | PER-006 | Kịch bản tâm sự P2.5 | Cờ | **Có: cần chủ dự án duyệt câu chữ** |

### Số đo đề xuất (dùng cho P0 và để so trước/sau)

| Số đo | Định nghĩa | Ngưỡng tham khảo [GIẢ ĐỊNH, chốt sau P0] |
|---|---|---|
| Thời gian tới bậc | Số ngày hoặc số lượt tới T4/T5, A3/A5 theo từng kịch bản | Chỉ hỏi lore không vượt A2 sau 30 ngày |
| Hồi phục | Thời gian irritation từ ≥ 0.7 về < 0.2 khi không tương tác | ≈ 1 giờ, đúng half-life đã thiết kế |
| Độ ổn định chỉ thị | Số lần đổi nhãn chỉ thị trên 10 lượt cùng một stance | ≤ 2 |
| Độ khớp stance | κ giữa nhãn Composer và nhãn tay | ≥ 0.6 |
| Bất đối xứng | Số lượt `loving` cần để bù một lượt `hostile` | Chủ dự án chọn (Baumeister và cộng sự 2001: cái xấu tác động mạnh hơn cái tốt) |
| Độ trôi persona | Điểm nhất quán nhân vật khi cảm xúc ở cực | Không thấp hơn trạng thái nền quá 10% |
| Tỷ lệ sentiment lỗi | Thiếu hoặc không hợp lệ / tổng lượt | < 1% |

## 6. Rủi ro và việc chủ dự án cần quyết

| # | Quyết định | Phương án | Ghi chú |
|---|---|---|---|
| D1 | Attachment tăng và giảm thế nào | (a) giữ như cũ; (b) lượt trung tính không tăng + trần/ngày; (c) thêm decay về sàn đạt được | Số liệu mục 4.1 |
| D2 | Câu chữ T5/A5/ABSENCE LONGING | Giữ; hoặc viết lại theo P1.8 | Liên quan phụ thuộc và thao túng (mục 3.1) |
| D3 | Ambient guild | Ghi đè (như cũ) hoặc pha trộn; có sửa lỗi delta và baseline (P1.6) không | EMO-006 đang ghi "giữ như hiện tại" |
| D4 | Có thêm tầng mood và `cause` (P2.1/P2.2) không | Cần sửa SRS và schema trong file được bảo vệ | Sau P0 |
| D5 | Ngân sách đo trả phí | P0.5, P2.5 | Chạy sau golden hiện tại, không chạy song song |
| D6 | Minh bạch với người dùng | Hiển thị caption cảm xúc (đang có), nút đặt lại quan hệ, câu "Chisa là AI" ở UI | EU AI Act Điều 50, SB 243 (chưa rõ áp dụng) |
| D7 | EMO-007 | Giữ tắt (O2) | Không đổi |

**Thân mật theo ngưỡng cảm xúc: chỉ mô tả, không đề xuất thêm hay bớt guard.** Hiện `safety_boundaries.py:19-37` thay mọi reply có từ ngữ tình dục bằng câu từ chối, không phụ thuộc cảm xúc; và chỉ thị T5 đã có "nghe lời". Một ADR về chủ đề này cần trả lời ít nhất các câu sau:

| Câu hỏi ADR | Vì sao |
|---|---|
| Xác minh tuổi: dựa vào đâu (tài khoản web, vai trò Discord, kênh age-restricted)? | SB 243 cấm khuyến khích nội dung tình dục với người chưa thành niên; EU AI Act Điều 5(1)(b) nói về khai thác điểm yếu theo tuổi |
| Đồng thuận: người dùng chủ động bật, tắt được bất cứ lúc nào, không do cảm xúc của bot tự mở? | Tránh "phần thưởng" cảm xúc kéo người dùng vào (De Freitas) |
| Chính sách nhà cung cấp LLM (DeepSeek, Gemini đang có trong cấu hình) và điều khoản nền tảng Discord: cho phép tới đâu? | [GIẢ ĐỊNH] chưa đọc bản hiện hành; phải trích nguyên văn trong ADR |
| Cảm xúc có được làm *điều kiện* hay chỉ làm *giọng*? Ngưỡng có bị thao túng được không (P1.2–P1.4)? | Trust tăng được bằng cách dụ model chấm cao (mục 4.1) |
| Guest, guild công khai, DM: phạm vi nào? | Trạng thái theo `(guild, user)`; ambient dùng chung |
| Ghi nhận và xoá: dữ liệu nào lưu, xoá được không? | MON-013, quyền xoá dữ liệu |
| Cách đo, cách rollback | Theo mục 5 |

Rủi ro khác:

- **[GIẢ ĐỊNH]** Decay khi đọc (P1.1) làm Chisa "nguôi giận" sau giờ nghỉ, đúng thiết kế. Nhưng người dùng quen với hành vi cũ sẽ thấy khác; cần ghi trong handover.
- **[GIẢ ĐỊNH]** Trần tăng theo ngày làm người dùng thân thiết thấy "chậm"; chọn trần từ dữ liệu P0.3.
- **[SỰ THẬT]** `context_builder.py` được bảo vệ (CON-001), nên mọi thay đổi schema sentiment (P2.2) phải chờ duyệt câu chữ.
- **[GIẢ ĐỊNH]** Chỉ thị cảm xúc mạnh (ví dụ "trả lời cộc lốc") có thể làm giảm chất lượng trả lời lore; đo bằng golden có trạng thái cảm xúc cố định trước khi đổi chỉ thị.
- Golden đang chạy: không chạy mô phỏng hay test trên stack dev cho tới khi lượt đo xong (mọi việc P0 đều offline).

## 7. Nguồn tham khảo

Đánh dấu (✓) là đã mở hoặc tra lại trong phiên 09/12/2026; các nguồn khác trích theo DOI hoặc arXiv ID, chưa mở lại trong phiên này.

Tâm lý học cảm xúc
- Ekman, P. (1992). An argument for basic emotions. *Cognition & Emotion* 6(3–4). https://doi.org/10.1080/02699939208411068
- Plutchik, R. (2001). The nature of emotions. *American Scientist* 89(4). https://doi.org/10.1511/2001.4.344
- Russell, J. A. (1980). A circumplex model of affect. *JPSP* 39(6). https://doi.org/10.1037/h0077714
- Mehrabian, A. (1996). Pleasure-arousal-dominance: a general framework. *Current Psychology* 14. https://doi.org/10.1007/BF02686918
- Lazarus, R. S. (1991). *Emotion and Adaptation*. Oxford University Press.
- Scherer, K. R. (2009). The dynamic architecture of emotion: evidence for the component process model. *Cognition & Emotion* 23(7). https://doi.org/10.1080/02699930902928969
- Ortony, A., Clore, G., Collins, A. (1988). *The Cognitive Structure of Emotions*. CUP. https://doi.org/10.1017/CBO9780511571299
- Barrett, L. F. (2017). The theory of constructed emotion. *SCAN* 12(1). https://doi.org/10.1093/scan/nsw154
- Gross, J. J. (1998). The emerging field of emotion regulation. *Review of General Psychology* 2(3). https://doi.org/10.1037/1089-2680.2.3.271
- Baumeister, R. F. và cộng sự (2001). Bad is stronger than good. *Review of General Psychology* 5(4). https://doi.org/10.1037/1089-2680.5.4.323
- Bower, G. H. (1981). Mood and memory. *American Psychologist* 36(2). https://doi.org/10.1037/0003-066X.36.2.129
- (✓) Kuppens, P., Oravecz, Z., Tuerlinckx, F. (2010). Feelings change (DynAffect). *JPSP* 99(6). https://doi.org/10.1037/a0020962
- (✓) Verduyn, P., Lavrijsen, S. (2015). Which emotions last longest and why. *Motivation and Emotion* 39. https://doi.org/10.1007/s11031-014-9445-y — PDF: https://ppw.kuleuven.be/okp/_pdf/Verduyn2015WELLA.pdf

Mô hình tính toán và affective computing
- (✓) Gebhard, P. (2005). ALMA: a layered model of affect. *AAMAS '05*. https://doi.org/10.1145/1082473.1082478 — https://alma.dfki.de/
- (✓) Becker-Asano, C., Wachsmuth, I. (2010). Affective computing with primary and secondary emotions in a virtual human (WASABI). *JAAMAS* 20. https://doi.org/10.1007/s10458-009-9094-9
- Marsella, S., Gratch, J. (2009). EMA: a process model of appraisal dynamics. *Cognitive Systems Research* 10(1). https://doi.org/10.1016/j.cogsys.2008.03.005
- Dias, J., Mascarenhas, S., Paiva, A. (2014). FAtiMA Modular. In *Emotion Modeling*, LNCS 8750. https://doi.org/10.1007/978-3-319-12973-0_3
- Breazeal, C. (2003). Emotion and sociable humanoid robots (Kismet). *IJHCS* 59(1–2). https://doi.org/10.1016/S1071-5819(03)00018-1
- Picard, R. W. (1997). *Affective Computing*. MIT Press.
- Demszky, D. và cộng sự (2020). GoEmotions. *ACL 2020*. https://arxiv.org/abs/2005.00547

LLM, cảm xúc, nhập vai
- (✓) Sabour, S. và cộng sự (2024). EmoBench. https://arxiv.org/abs/2402.12071
- Paech, S. J. (2023). EQ-Bench. https://arxiv.org/abs/2312.06281
- (✓) Huang, J. và cộng sự (2023). Emotionally Numb or Empathetic? EmotionBench. https://arxiv.org/abs/2308.03656
- Rashkin, H. và cộng sự (2019). EmpatheticDialogues. *ACL 2019*. https://arxiv.org/abs/1811.00207
- Liu, S. và cộng sự (2021). Towards Emotional Support Dialog Systems (ESConv). *ACL 2021*. https://arxiv.org/abs/2106.01144
- Li, C. và cộng sự (2023). EmotionPrompt. https://arxiv.org/abs/2307.11760
- Sharma, M. và cộng sự (2023). Towards understanding sycophancy in language models. https://arxiv.org/abs/2310.13548
- Shanahan, M., McDonell, K., Reynolds, L. (2023). Role play with large language models. *Nature* 623. https://doi.org/10.1038/s41586-023-06647-8
- (✓) Tu, Q. và cộng sự (2024). CharacterEval. *ACL 2024*. https://aclanthology.org/2024.acl-long.638
- Wang, X. và cộng sự (2024). InCharacter. https://arxiv.org/abs/2310.17976
- Park, J. S. và cộng sự (2023). Generative Agents. https://arxiv.org/abs/2304.03442

App bạn đồng hành, an toàn, pháp lý
- (✓) Laestadius, L. và cộng sự (2022). Too human and not human enough (Replika). *New Media & Society*. https://doi.org/10.1177/14614448221142007
- Skjuve, M. và cộng sự (2021). My chatbot companion. *IJHCS* 149. https://doi.org/10.1016/j.ijhcs.2021.102601
- (✓) Fang, C. M. và cộng sự (2025). How AI and human behaviors shape psychosocial effects of chatbot use (RCT). https://arxiv.org/abs/2503.17473 — v1 và v2 có kết quả khác nhau, cần trích đúng phiên bản
- (✓) Phang, J. và cộng sự (2025). Investigating affective use and emotional well-being on ChatGPT. https://arxiv.org/abs/2504.03888
- (✓) De Freitas, J. và cộng sự (2025). Emotional manipulation by AI companions (working paper). https://arxiv.org/abs/2508.19258
- Weidinger, L. và cộng sự (2021). Ethical and social risks of harm from language models. https://arxiv.org/abs/2112.04359
- Regulation (EU) 2024/1689 (AI Act), Điều 5 và Điều 50. https://eur-lex.europa.eu/eli/reg/2024/1689/oj
- (✓) California SB 243 (2025), Companion chatbots. https://legiscan.com/CA/text/SB243/2025
