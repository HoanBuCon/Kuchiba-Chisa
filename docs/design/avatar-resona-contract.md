# Hợp đồng giữa avatar 3D Chisa và lõi RESONA

| Thuộc tính | Giá trị |
|---|---|
| Trạng thái | Đang dựng (giao diện mới, PR #227 giai đoạn 1; backend đã có ở PR #230) |
| Ngày | 2026-12-26 |
| Yêu cầu liên quan | CH-001, EMO-001, EMO-009, MON-013; SRS v2.8.6 §8.2 |
| Đọc khi | sửa model hoặc animation của avatar, sửa giao diện hiển thị cảm xúc, **hoặc** sửa RESONA: chiều cảm xúc, ngưỡng tâm trạng, payload sự kiện |

Avatar 3D trên web chỉ **đọc** trạng thái cảm xúc mà RESONA đã tính, rồi chọn trang phục, tư thế và nét mặt. Avatar không tự suy diễn cảm xúc và không gửi gì ngược về lõi. Tài liệu này ghi mọi chỗ hai bên phụ thuộc nhau, để khi sửa một bên thì biết bên kia phải cập nhật gì.

## 1. Dữ liệu lõi gửi ra

Sự kiện SSE `turn.completed` (`app/application/turns/delivery.py`, SRS §8.2) có các trường liên quan sau:

| Trường | Kiểu | Ý nghĩa | Nguồn trong lõi |
|---|---|---|---|
| `emotions` | object 8 khoá, mỗi giá trị 0..1, hoặc `null` | đúng 8 chiều `EMOTION_DIMENSIONS`: joy, sadness, trust, attachment, irritation, shyness, curiosity, comfort | `EmotionState.values()` (`app/domain/entities/emotion.py`) |
| `emotion_caption` | string tiếng Việt hoặc `null` | câu mô tả cảm xúc, viết theo giọng Chisa | `StateManager.get_emotion_summary_caption` |
| `mood_valence` | float −1..1 hoặc `null` | tâm trạng tổng; không làm tròn | `EmotionState.mood_valence`, kẹp bằng `MOOD_MIN`/`MOOD_MAX` |

- Các trường bằng `null` khi không có trạng thái cá nhân: khách vãng lai, hoặc người dùng tắt trí nhớ.
- Cảm xúc chỉ đổi **một lần mỗi lượt**, lúc sự kiện `turn.completed` tới. Trong lúc stream `token`, avatar giữ nguyên trạng thái cũ.
- Hiệu năng: các trường này lấy lại từ trạng thái lõi đã nạp sẵn cho lượt. Mỗi lượt chỉ đọc cảm xúc một lần, có test ở `tests/unit/test_turn_mood_valence.py`. Không được thêm truy vấn riêng chỉ để phục vụ avatar.
- Quyền riêng tư (MON-013): không ghi các giá trị này vào log hoặc telemetry, kể cả phía frontend.

## 2. Hằng số lõi mà avatar dựa vào

| Hằng số | Giá trị (26/12) | File | Avatar dùng để |
|---|---|---|---|
| `EMOTION_DIMENSIONS` | 8 chiều như trên | `app/domain/entities/emotion.py` | tên clip animation và khoá dữ liệu |
| `MOOD_BASELINE` | 0,1 | `app/domain/services/resona/mood.py` | hiểu trạng thái "bình thường" của tâm trạng |
| Ngưỡng "tâm trạng âm" | `< 0` | `resona/relationship.py` (`in_conflict`), `resona/intimacy.py` | vào bộ đồ rách |
| `GUARDED_MOOD` | −0,3 | `app/domain/services/resona/posture.py` | (dự kiến) tư thế phòng thủ hoặc độ hư hại mạnh hơn |
| Bậc gắn bó | `get_attachment_tier` | `app/domain/services/state_manager.py` | đối chiếu ngưỡng đồ bơi |

## 3. Quy tắc phía avatar

Đặc tả chi tiết ở `docs/design/ui-redesign/spec.md` §10 và `tech.md` §2.15–2.16. Mã prototype ở `docs/design/ui-redesign/prototype/`: `outfit-policy.js` (hằng số `OUTFIT_POLICY`), `resona-adapter.js`, `emotion-blend.js`, `chisa-live.js`, `view-controls.js`, tất cả đều có test `node --test`.

- **Trang phục** (`selectOutfit`). Ưu tiên: rách > đồ bơi > mặc định.
  - **Rách:** vào khi `mood_valence < 0`, ra khi `≥ 0,05`. Valence trôi từng bước nhỏ mỗi lượt, nên cần dải trễ này để áo không đổi qua lại quanh 0; 0,05 là nửa đường về mốc nền 0,1. Nếu `mood_valence` là `null` hoặc thiếu thì dùng luật dự phòng theo nhóm chiều tiêu cực (sadness, irritation): vào khi ≥ 0,40, ra khi < 0,30.
  - **Đồ bơi:** vào khi `attachment ≥ 0,90` và giữ đủ 2 lượt, ra khi `< 0,85`.
  - **Mặc định:** mọi trường hợp còn lại, kể cả khi `emotions` là `null`.
  - Công tắc "Đổi trang phục theo cảm xúc" trong Tài khoản → Giao diện, mặc định bật. Prototype lưu ở `localStorage` khoá `chisa.outfitFollowsEmotion`. Khi tắt, avatar không bao giờ hiện đồ bơi; bộ rách vẫn theo cảm xúc.
- **Clip và nét mặt** (`resolveClip`).
  - Chiều trội quyết định clip `<chiều>` hoặc `<chiều>_low`. Clip hiện dần khi giá trị đi từ 0,15 lên 0,35 (smoothstep; dưới mức đó là `idle`). Sau đó chia giữa `_low` và bản đầy đủ theo h = clamp((v−0,5)/0,4): trọng số `_low` = 1−h, bản đầy đủ = h. Mỗi lần đổi, trọng số chuyển dần trong 0,6 giây (0,15 giây khi giảm chuyển động). Clip không bao giờ reset.
  - Clip riêng của từng trang phục (`<outfit>__<tên>`) được ưu tiên hơn clip chung.
  - Có 33 morph mặt dùng chung cho cả 3 trang phục.
  - **Đề xuất, chưa duyệt:** morph riêng của đồ bơi theo chiều trội: joy → star_eyes, attachment → heart_eyes, shyness → blush, sadness → tears, curiosity → question, irritation → sweat.
- **Chuyển tiếp.**
  - Đổi cảm xúc: crossfade tư thế 0,5–0,8 giây và nội suy morph mặt. Nhịp thở và chớp mắt không bị ngắt.
  - Clip chuyển tiếp, nếu có, được chọn theo thứ tự `[<outfit>__]trans__<từ>__<tới>`, rồi `[<outfit>__]trans__to_<tới>`; không có thì chỉ crossfade (`resolveTransition`).
  - Đổi trang phục: tư thế và thời điểm clip giữ nguyên, chỉ lưới và vật liệu đổi. Hiệu ứng dissolve 0,8 giây: từ mặc định sang rách thì vết rách lan ra từ 3 điểm, mép sáng đỏ; các cặp khác dissolve nhiễu. Chỉ vẽ hai lưới trong lúc chuyển.
  - Khi người dùng bật giảm chuyển động: chỉ mờ chuyển 150 ms.

## 4. Asset

- Model GLB cho 3 trang phục (`default`, `torn`, `swimsuit`), mỗi bộ có bản thường và bản `_hq`, với 18 clip chung, 33 morph và clip chuyển tiếp.
- **Asset không commit**, vì repo công khai và đây là tài sản trích từ game. Asset nằm ở `frontend/public/game-assets/` (đã gitignore) và bản gốc ở `chisa_game_assets/` ngoài repo, gồm script Blender, README và CREDITS.
- Khi triển khai, asset được chép riêng lên VPS (WP-UI-13).
- Không commit ảnh chụp bộ đồ bơi.

## 5. Khi sửa một bên, phải cập nhật gì

| Thay đổi | Phải làm |
|---|---|
| Thêm, bớt hoặc đổi tên một chiều trong `EMOTION_DIMENSIONS` | Agent Blender dựng thêm hoặc đổi tên clip `<chiều>`/`<chiều>_low` (và clip chuyển tiếp) cho **cả 3 trang phục**. Cập nhật `resolveClip`, bảng thử, test, spec §10 và tài liệu này. |
| Đổi ngưỡng tâm trạng âm, `MOOD_BASELINE` hoặc `GUARDED_MOOD` | Cập nhật ngưỡng vào/ra bộ rách trong `outfit-policy` và test, mục 2 và 3 ở trên, spec §10. |
| Đổi thang `attachment` hoặc bậc gắn bó | Cập nhật ngưỡng đồ bơi và test. |
| Đổi, đổi tên hoặc bỏ trường trong `turn.completed` | Cập nhật SRS §8.2 (cần chủ dự án duyệt), adapter frontend, test `test_turn_mood_valence.py`, mục 1 ở trên. |
| Thêm trường cảm xúc mới cho avatar | Chỉ thêm, không đổi trường cũ. Lấy từ trạng thái đã nạp, không thêm truy vấn. Không ghi vào telemetry. Cập nhật SRS §8.2. |
| Sửa câu chữ `emotion_caption` hoặc các chỉ thị trong `state_manager.py` | Đây là **nội dung persona**, phải hỏi chủ dự án trước. Avatar không phụ thuộc vào câu chữ. |
| Thêm trang phục hoặc clip mới | Tuân thủ tên clip ở mục 3. Ghi vào README asset và spec §10. Clip riêng của một trang phục được giữ, không ép dùng chung. |
| Thay renderer (three.js hoặc OGL) | Giữ nguyên `selectOutfit`/`resolveClip`, chỉ thay lớp hiển thị. |

## 6. Việc mở

- Frontend thật chưa đọc `mood_valence`. Sẽ nối ở giai đoạn 2 của giao diện mới, điểm nối là `EmotionPanel` trong `frontend/src/App.jsx`.
- Chưa có JSON Schema cho các sự kiện SSE (STD-API-008). SRS §8.2 có ghi trường `usage` nhưng sự kiện thực tế chưa gửi.
- Discord không dùng avatar. Chỉ web dùng.
