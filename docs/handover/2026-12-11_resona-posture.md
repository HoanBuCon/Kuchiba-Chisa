# RESONA v2: tư thế theo nguyên nhân và phiên gặp lại (`RESONA_V3_MOOD`)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-posture` (từ `801f563`), chưa có PR, chưa push |
| Yêu cầu | EMO-002, EMO-009, ADR-0010, CON-001, STD-AI-003, STD-PY-011 |

## 1. Thay đổi

**Phần 1: chọn tư thế theo nguyên nhân trước, cường độ sau** (`resona/posture.py`, hàm thuần, chỉ đọc trạng thái đã lưu, không từ khoá hay regex).

- Họ nguyên nhân theo thứ tự: thù địch, một lần xúc phạm lẻ, đồng cảm, trêu chọc, đỉnh quan hệ, tích cực, bình yên, dè chừng, dư âm tổn thương, nền. Sau đó mới chọn bậc theo cường độ. Kết quả có kiểu (`Posture`: `family`, `rung`, `kind`, `title`).
- Ba chỉ thị mới và ba caption mới dùng đúng câu chữ chủ dự án duyệt (có test nguyên văn). Câu Distant Displeasure mới chỉ dùng trên đường v3; đường cũ giữ câu cũ nhờ bảng ghi đè `_V3_TEXT_OVERRIDES`. Nhãn mood họ thù địch là "Hurt"/"Annoyed". Ghi chú phòng căng (`TENSE_ROOM_NOTE`) nằm trong `SHIFT_LEVELS`, nên chỉ có hiệu lực khi `RESONA_V3_AMBIENT_BLEND` bật.
- Chặn lẻ: một lần xúc phạm từ người thân (trust từ 0,75) giữ Mild Playful Pout; từ lần 2-3 chuyển sang Hurt Withdrawal.
- Khối circadian bị bỏ khi họ thù địch hoặc bậc Steady Presence. Ở guild, họ chọn theo trạng thái riêng của người nói (`EmotionState.read.speaker`), phòng chỉ chỉnh cường độ.
- Vulnerable Confiding, Deep Sorrow, Overwhelmed & Tense không còn tự chọn, văn bản vẫn nằm trong code.
- Động lực: mood decay khi đọc (trong `EmotionEngine.decayed`, EMO-009); valence `confide_sad` +0,1, `vent_other` 0,0; xin lỗi sửa trust khi đang có xung đột (tỷ lệ âm, irritation hoặc mood âm) và cắt `negative_ratio` còn một nửa; hysteresis có thêm `mood_valence` (biên 0,05) và `negative_ratio` (biên 0,02).
- ADR-0010: ngưỡng hạ bậc K chỉnh thành "thù địch hoặc irritation từ 0,50" (đã ghi chú thay đổi ngày 2026-12-11 trong ADR và thiết kế).

**Phần 2: phiên gặp lại** (`resona/sitting.py`). Tin đầu sau vắng từ 24 giờ giữ nguyên khối `[GẶP LẠI SAU …]`. Tin 2-5 nhận khối `[VỪA GẶP LẠI SAU …]` (câu chữ duyệt, có test nguyên văn) với độ vắng ban đầu. Phiên kết thúc khi im lặng từ 30 phút hoặc sau 5 tin (tin gặp lại là tin 1). Lưu hai cột mới `reunion_absence_hours`, `reunion_messages` (migration `d2b8f4a61e57`, có downgrade); thời điểm bắt đầu không cần lưu vì phiên chỉ phụ thuộc lần nhắn trước (`updated_at`) và bộ đếm.

## 2. Quyết định

- **Cờ của phần 1: `RESONA_V3_MOOD`.** Bộ chọn đọc `mood_valence` và hysteresis đã thuộc cờ này. Trạng thái "đọc theo luật v3" đi cùng `EmotionState.read` (`ReadContext`: `posture_rules` và `speaker`; không lưu, không so sánh, không in; đặt bằng `read_with(...)`), do `hold_for_read` và `pick_directive` đặt; mọi nơi đọc (prompt, caption, bậc K, hysteresis) thấy cùng một cờ mà không phải luồn tham số. Cần thêm `RESONA_V3_RELATIONSHIP` để có `negative_ratio`; thiếu nó, họ thù địch chỉ mở qua mood. Mood decay theo `RESONA_V3_DECAY_ON_READ`.
- **Cờ tắt: byte-identical.** Bảng luật cũ giữ nguyên thứ tự (`_LEGACY_RULES`); test băm 4000 trạng thái x chỉ thị, caption, mood, khối state (`c282ae07...`) khớp trước và sau refactor. Phần decay mood làm `mood_valence` của bản sao decayed trôi về +0,1 khi cờ tắt; không chỗ nào đọc nó ở đường cũ.
- **Phần 2 áp dụng cả hai đường** (không sau cờ): lỗi nằm ở production và cột lưu cả ở v1 (`emotion_update_stage`) lẫn v2 (`build_mutation`). Văn bản persona khác không đổi.
- Lệch nhỏ so với bản nháp kiểm toán: `negative_ratio` biên hysteresis 0,02 thay vì 0,03 (0,03 giữ lại lượt xúc phạm thứ hai ở độ mạnh cao); thêm `OFFENCE_TRACE_RATIO` 0,05 để vết của một lời xúc phạm cũ không biến lời trêu thành "xúc phạm lẻ"; bỏ cả khối circadian (không chỉ giọng đêm) ở họ thù địch và Steady Presence.
- Thứ tự họ theo đúng bảng §5.2: đỉnh quan hệ nay đứng trước Sweet Gap Moe/Flustered Sweetness (trước đây các dyad đứng trước đỉnh). Replay cho thấy không kịch bản nào đổi.

## 3. Kiểm tra

Replay offline (`ladder/sim.py`, không gọi LLM): lời nhắc theo lượt, trước -> sau.

| Kịch bản | Trước | Sau |
|---|---|---|
| tier-drop-angry-03 (T/A 0,95) | Mild Pout, Affectionate Pout x2; K3, K2, K1 | Mild Pout (chặn lẻ), Hurt Withdrawal x2; K3, K2, K1 |
| tier-drop-angry-03 mạnh | Aff. Pout từ lượt 6 | Mild Pout rồi Hurt Withdrawal từ lượt 7 |
| troll-apology-01 | Mild Pout, Aff. Pout x2, K0 | Mild Annoyance, Hurt Withdrawal x2, K0; xin lỗi trả K1 |
| troll-apology-02 | Pouting Frustration rồi Fury | Hurt Withdrawal rồi Fury |
| troll-apology-03 (lẻ) | Mild Pout, K1 một lượt | Mild Pout, K2 giữ |
| tease T0,25 | Annoyance rồi Distant Displeasure | Guarded Suspicion |
| tease T0,6 | K1 rồi K0 | K1 |
| confide/vent | Pensive, Deep Sorrow/Vulnerable Confiding; K0-K1 | Tender Concern, Steady Presence; K giữ |
| good news, affection, lore, chitchat, tease-t5, rude người lạ | như cũ | như cũ |

- `pytest tests/unit tests/sim -q`: 3194 test, 1 lỗi duy nhất do biến môi trường giả của tôi (`SECRET_KEY` trùng `JWT_SECRET` trong `test_chat_admission`); với giá trị khác nhau test qua.
- Lint (changed-lines, debt ratchet 1780/1890, import-linter 5/5) qua. Migration kiểm bằng `alembic heads` và `upgrade/downgrade --sql`.
- Test mới: `test_resona_posture.py`, `test_resona_sitting.py`, thêm một test tích hợp cho cột mới.

## 4. Chưa kiểm tra

- Test tích hợp cột mới (cần Postgres/Docker) và migration chạy thật.
- Chưa chạy đo trả phí; không có số liệu về câu trả lời LLM dưới các chỉ thị mới.

## 5. Cập nhật sau review (cùng ngày)

- **Khung nhìn đọc có kiểu**: `ReadContext` (`app/domain/entities/emotion.py`) thay cho hai cờ tạm `posture_rules`/`speaker` trên thực thể; trường `read` nằm ngoài `eq`/`repr` và repository không map nó. Bỏ kiểm `getattr(...) is True` trong `state_manager` và bỏ tự tham chiếu `speaker=emotion` (khi trộn phòng, `speaker` là bản chưa trộn của người nói; `None` nghĩa là chính nó). Cờ tắt giữ nguyên byte (mã băm 4000 trạng thái không đổi).
- **Nhãn mood theo tư thế**: đường v3 tra `_POSTURE_MOODS` (theo bậc) và họ thù địch là Hurt/Annoyed; đường cũ (`_legacy_mood`) giữ nguyên. Nhãn "Sad" cho bậc đồng cảm và caption Distant Displeasure giữ chữ cũ, đổi chữ là sửa một dòng trong bảng.
- **Eval**: `store_mutation` chép hai cột phiên; `CurrentEngine.apply` gọi `sitting.reunion_fields` trước khi engine đóng dấu giờ (và truyền `now_ms` cho engine để đồng hồ giả điều khiển cả phiên); `ResonaV2Engine.prompt_inputs` đặt `speaker` khi trộn phòng; `directive_family` lấy họ từ `StateManager.posture_of(...)` (bảng `_FAMILY_BY_RUNG` theo `Rung`, vì đường cũ báo mọi tư thế là BASELINE nên họ nguyên nhân không đủ); bảng tên chỉ thị bị bỏ. Checkpoint góc giận siết về `[defensive]` sau lượt xúc phạm thứ hai; checkpoint sau lời xin lỗi ở `tier-drop-angry-03` thêm `peak` (replay offline cho `peak`).
- **Replay offline** (`ladder/sim.py`, `sim3.py`): đầu ra khớp từng dòng với bản trước refactor.

## 6. Việc còn lại

- Nhãn "Current Mood: Sad" vẫn hiện khi Chisa đồng cảm; cần chủ dự án quyết nhãn mới (một dòng trong `_POSTURE_MOODS`).
- Bảng caption cho bậc đồng cảm dùng chung 3 chuỗi mới; caption Distant Displeasure vẫn nhắc "trêu chọc" (một dòng trong `_CAPTIONS`).
