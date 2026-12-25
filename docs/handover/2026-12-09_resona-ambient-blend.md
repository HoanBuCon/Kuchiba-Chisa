# RESONA v2: sửa ambient guild và pha trộn cộng lệch

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Sonnet 5.5) |
| Nhánh / PR | `feat/resona-ambient-blend` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | EMO-006, P1.2 và P1.4 của [thiết kế RESONA v2](../research/resona-v2-design.md) |

## 1. Thay đổi

- **Delta chỉ có kích thích (lỗi 1):** `AmbientMoodManager.stimulus_delta` chạy engine với đồng hồ không trôi (không decay cá nhân) rồi kẹp |Δ| ≤ 0,30 mỗi kênh. `chat_turns._record_community` gọi nó thay vì dùng thẳng delta của `EmotionEngine.update`.
- **Một mức nền chung (lỗi 2):** `KUUDERE_BASELINE` lấy từ `EmotionEngine.BASELINES` (joy 0,15, sadness 0, irritation 0, shyness 0, curiosity 0,10, comfort 0,50). Store Redis truyền mức nền và half-life (1800 giây) cho Lua qua `ARGV[9]`, `ARGV[10]`.
- **Lua (lỗi 3, 4):** decay giá trị đã lưu tới `TIME` của Redis trước khi cộng, kẹp vào [0,1], bỏ `raw_*` (khoá cũ còn `raw_*` bị xoá khỏi giá trị ghi lại; dữ liệu chỉ sống 2 giờ nên không cần migration). Decay giữa hai lần ghi không còn mất.
- **Pha trộn (P1.4):** `blend_ambient_into_emotion`: kênh = nền + lệch cá nhân + w × lệch phòng, kẹp [0,1]; trust và attachment không đổi. Cờ `RESONA_V3_AMBIENT_BLEND` (mặc định `false`) và sáu trọng số `RESONA_AMBIENT_WEIGHT_*` (joy 0,5, sadness 0,4, irritation 0,3, shyness 0,2, curiosity 0,5, comfort 0,5) trong `settings.py` và `.env.example`. Cờ tắt giữ hành vi ghi đè (đã sửa lỗi 1–4).
- **SRS:** EMO-006 theo mục 4.6, phiên bản 2.6.1.

## 2. Quyết định

- Trọng số chuyển vào `AdvancedTurnService` qua tham số `ambient_blend_weights` (None = tắt), dựng ở composition root, để `application` không đọc settings.
- Mức nền ambient đổi (joy 0,40 → 0,15, sadness 0,10 → 0, irritation 0,10 → 0, curiosity 0,20 → 0,10), nên test decay cũ được sửa theo.
- Giữ half-life ambient 30 phút cho mọi kênh (thiết kế chỉ yêu cầu truyền chung).

## 3. Kiểm tra

- Unit: `tests/unit/test_resona_ambient_blend.py` (delta không chứa decay, kẹp biên, chung mức nền, 3 tình huống mục 4.6), `tests/unit/test_community_v2.py` (delta ghi cho phòng, cờ tắt ghi đè và cờ bật pha trộn), `tests/unit/test_ambient_emotion_dynamics.py` (mức nền mới).
- Integration trên Redis 7 dùng một lần (cổng 56379): decay giữa hai lần ghi, kẹp biên và bỏ `raw_*`, phòng mới theo mức nền chung. Hai test decay và kẹp biên đỏ với Lua cũ, xanh với Lua mới.

## 4. Chưa kiểm tra

- `make test-isolated` đầy đủ (chỉ chạy test Redis liên quan).
- Chạy thật với guild Discord; chưa bật cờ trên dev.

## 5. Việc còn lại

- Bật `RESONA_V3_AMBIENT_BLEND` trên dev sau Bộ B (E2), rồi xoá nhánh ghi đè cùng đợt gỡ v1 (R6-12).
- P1.1 (decay khi đọc trạng thái cá nhân) thuộc việc khác; khi có, `before` ở `_record_community` nên dùng trạng thái đã decay.
