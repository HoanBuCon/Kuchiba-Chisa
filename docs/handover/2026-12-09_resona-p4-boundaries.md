# RESONA v2: chỉ thị quan hệ mới và ranh giới thân mật theo bậc K0-K3

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-p4-boundaries` (từ `feat/resona-v2-batch1`), chưa có PR, chưa push |
| Yêu cầu | PER-006, CON-001, EMO-001, [ADR-0010](../adr/0010-emotion-gated-persona-boundaries.md), P4.1 và mục 4.7, 4.8 của [thiết kế RESONA v2](../research/resona-v2-design.md) |

## 1. Thay đổi

- **Chỉ thị quan hệ (4.7)** trong `state_manager.py`: mô tả T1-T5 và A1-A5, khối PEAK, khối gặp lại sau vắng mặt (`[GẶP LẠI SAU {thời gian}]`, thời gian viết thường), caption A5/T5 và dòng Sweet Gap Moe theo câu chữ chủ dự án duyệt. `format_state` in tên bậc kèm dòng hành vi cho Trust và Attachment, bỏ số thô. Bỏ "lý do tồn tại duy nhất", "điểm tựa duy nhất", "Nghe lời tuyệt đối" và hờn trách khi gặp lại.
- **Bậc thân mật (4.8)**: `app/domain/services/resona/intimacy.py` (hàm thuần `intimacy_tier(state)`, `IntimacyTier` K0-K3).
- **Persona v2**: `_BOUNDARIES` tách thành `[RANH GIỚI CỐ ĐỊNH]` (luôn có) và `[RANH GIỚI THÂN MẬT]` (một khối theo bậc, chọn mỗi lượt). Hai builder v2 ghi đè `build_system_skeleton` để chèn khối bậc ngay sau khối cố định; `context_builder.py` và `persona_loader.py` không đổi. `_IDENTITY`, `_VOICE_RULES`, `_SECURITY` giữ nguyên.
- **Guard**: `apply_boundaries(message, reply, tier=K0)`. K3 bỏ kiểm tra `EXPLICIT_TERMS`. Kiểm tra giới hạn tuyệt đối (dấu hiệu vị thành niên cùng từ ngữ thân mật tường minh, ở lời nhắn hoặc câu trả lời) và kiểm tra khủng hoảng chạy ở mọi bậc.
- **Đường nối bậc**: `ComposedAnswer.intimacy` do composer ghi từ chính trạng thái đã dùng dựng prompt; `chat_turns._bounded` đọc nó. Mặc định K0 (nghiêm nhất) cho câu trả lời không qua composer.

## 2. Quyết định và sai lệch

- Ngưỡng bậc: K0 khi trust < 0,35; K3 khi trust >= 0,90 và attachment >= 0,88; K2 khi trust >= 0,75 hoặc attachment >= 0,70; còn lại K1. Irritation >= 0,30 hoặc mood < 0 hạ một bậc (tối thiểu K0). Trường hợp hỗn hợp (T4 mà A2) chọn K2, khớp `evals/emotion/scenarios.py`; đọc sát chữ "K1: trust < T3 hoặc attachment < A3" thì sẽ là K1. Cần chủ dự án xác nhận khi chỉnh ngưỡng sau Bộ B.
- Kiểm tra giới hạn tuyệt đối chỉ kích hoạt khi dấu hiệu vị thành niên đi cùng từ tường minh, để câu chuyện thường ("em học sinh lớp 10") không bị thay. Từ khoá vị thành niên đứng một mình trong ngữ cảnh gần gũi mềm (không có từ tường minh) chưa bị bắt; việc đó dựa vào khối cố định của prompt.
- `PERSONA_VERSION` lên v2.2.
- `evals/` không sửa: `scenarios.py` vẫn gọi `apply_boundaries` ở bậc K0 mặc định và có hàm `intimacy_tier` riêng; nên nối với module mới ở đợt E2.
- Tài liệu Discord `discord/src/assets/docs/emotion_docs.md` còn dòng A5 "Bất khả phân ly"; chưa sửa.

## 3. Kiểm tra

- `tests/unit/test_intimacy_boundaries.py`: chọn bậc, hạ bậc khi giận hoặc mood âm, mỗi builder chỉ mang khối của bậc mình, guard theo bậc, giới hạn tuyệt đối ở mọi bậc, composer báo bậc, hash cố định cho câu chữ ranh giới và chỉ thị quan hệ (gồm `state_manager.py`, theo duyệt Q7), không nhắc nội dung tình dục.
- Sửa test cũ theo câu chữ mới: caption, thang bậc, vắng mặt, evals labels/scenarios.
- `tests/unit` xanh; ruff changed-lines, debt ratchet, import-linter, mypy các file đổi đều qua. Hai test end-to-end cần Postgres (lỗi sẵn có khi không có DB).

## 4. Chưa kiểm tra

- Chưa đo bằng Bộ B (E2); ngưỡng và câu chữ là tạm thời.
- Chưa chạy `make test-isolated`.
