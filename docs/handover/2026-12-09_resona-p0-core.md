# RESONA v2 P0: đồng hồ tiêm được, property test, hồi quy quỹ đạo, decay khi đọc

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-p0-core` (từ `HBC` `43cab99`), chưa có PR, chưa push |
| Yêu cầu | EMO-001, EMO-009 (đề xuất), STD-DOC-007; thiết kế `docs/research/resona-v2-design.md` mục 6 (P0.1, P0.2, P0.3, P1.1) |

## 1. Thay đổi

- **P0.1 đồng hồ tiêm được.** `EmotionEngine.update(..., now_ms=None)`; không truyền thì dùng `time.time()` như cũ. `StateManager.get_circadian_context`, `get_unified_directive` và `format_state` nhận `now: datetime | None`. Không đổi câu chữ chỉ thị.
- **Tách hàm trong engine:** `HALF_LIVES_SEC`, `_decay_factors`, `_elapsed_sec` dùng chung cho `update` và hàm mới `EmotionEngine.decayed(state, now_ms)` (thuần, trả bản sao, giữ nguyên `updated_at`).
- **P1.1 decay khi đọc**, sau cờ `RESONA_V3_DECAY_ON_READ` (mặc định `false`; `settings.py`, `.env.example`). `PostgresPersonalContext(decay_on_read=...)` áp `decayed` cho `load()` (prompt) và `current_emotion()` (caption, dùng ở `chat_turns.py` `_completed`). `apply_sentiment` vẫn đọc giá trị lưu nên DB không đổi. `updated_at` được giữ để dòng "vắng bao lâu" ở `context_builder` vẫn tính đúng.
- **P0.2** thêm `hypothesis==6.170.35` (và `sortedcontainers`) vào `requirements-dev.txt`; `tests/unit/test_resona_properties.py`: biên [0,1], decay về nền không vượt qua, input hostile không tăng trust, cùng đầu vào cùng đầu ra, NaN (xfail "P1.3 validator").
- **P0.3** `tests/sim/resona_sim.py` (bộ mô phỏng) và `tests/sim/test_resona_trajectories.py`: bảng 3.1 (7 kịch bản, ngày đạt T4/T5/A3/A4/A5, trung vị 5 seed) và 3.2 (vắng mặt, một lượt hostile và số lượt hồi phục, nhiễu nhãn làm đổi chỉ thị). Số đo khớp bảng thiết kế. `make test` thu thập thư mục này vì `testpaths = ["tests"]`.
- `tests/unit/test_resona_clock_and_decay.py`: đồng hồ cố định, circadian theo `now`, `decayed` thuần, cờ bật/tắt, mặc định cờ.

## 2. Quyết định

- Decay khi đọc nằm ở `PostgresPersonalContext` (một chỗ cho cả prompt và caption), không sửa `chat_turns.py`: `_completed` đã gọi `current_emotion`.
- `update` vẫn trả delta có chứa decay như cũ (v1 và `turn_commit` phụ thuộc vào đó); tách delta kích thích khỏi decay thuộc P1.2/P3.2.
- Test NaN xfail không strict vì bản sửa P1.3 nằm ở validator schema, engine vẫn kẹp NaN thành 1,0.
- Test hostile cố định `now_ms = updated_at`: khi trust < 0,5, decay tự kéo trust lên về 0,5 nên so sánh phải loại phần đó.

## 3. Sự cố

- Công cụ chạy lệnh không cho heredoc và làm mất `\` trong `sed`; script vá được ghi bằng file và chạy lại.

## 4. Kiểm tra

- Test mới: 15 test trajectories, 11 test properties/clock/decay (1 xfail), đều qua. Ruff (file mới sạch), mypy ba file nguồn sạch; xem mục lệnh đầy đủ trong báo cáo cuối phiên.

## 5. Chưa kiểm tra

- Chưa chạy `make test-isolated` và tích hợp với Postgres thật; cờ chưa bật trên dev.
- Chưa đo ảnh hưởng của decay khi đọc lên chất lượng câu trả lời (chờ Bộ B).

## 6. Việc còn lại

- P0.4 counter nhãn; P1.2 ambient; P1.3 validator NaN (agent khác).
- Bật `RESONA_V3_DECAY_ON_READ` trên dev rồi xoá cờ cùng đợt gỡ v1 (R6-12).
