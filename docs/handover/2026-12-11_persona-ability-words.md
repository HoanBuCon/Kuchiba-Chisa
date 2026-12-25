# Mô tả năng lực phân tích mà không trích dẫn từ ngữ của nó

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/persona-ability-words` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | CON-001, STD-AI-003 |

## 1. Thay đổi

`_ABILITY_WORDS` trong `app/domain/services/persona_v2.py` không còn liệt kê "cấu trúc", "phân tích", "logic", "liên kết" mà mô tả năng lực phân tích là khi Senpai nhờ giải đáp, suy luận hay tra cứu; trò chuyện, hẹn hò, chia sẻ cảm xúc thì nói lời bình thường. Thêm một dòng chú thích lý do. Không đổi chữ nào khác của persona, `context_builder.py` hay `persona_loader.py`.

## 2. Quyết định

Sếp duyệt nguyên văn câu mới ngày 2026-12-11: việc trích các từ đó khiến mô hình dùng chúng trong chuyện thường ngày.

## 3. Kiểm tra

Không có test ghim chữ hay băm của `persona_v2.py` (chỉ hai file legacy bị ghim blob, không đổi). `tests/unit` và lint đạt.

## 4. Chưa kiểm tra

Chưa đo bằng lời gọi trả phí xem mô hình có bớt dùng từ phân tích trong hội thoại thường.
