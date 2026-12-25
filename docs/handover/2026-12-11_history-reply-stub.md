# Lịch sử hội thoại phát lại theo đúng dạng JSON của builder

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/resona-v2-eval-batch` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | EMO-002, ADV-013 (SRS 2.7.1), MON-013 |

## 1. Lỗi

Đo ngày 10/12: DeepSeek ở chế độ `json_object` trả nội dung chỉ có khoảng trắng từ lượt thứ hai trở đi khi các lượt assistant trước trong lịch sử không có dạng JSON của câu trả lời. `ContextBuilder._format_history_for_budget` bọc lượt cũ thành `{"response", "sentiment": {reaction, user_stance, intensity, variance}}` (schema cũ), trái với schema của builder v2.

## 2. Thay đổi

- `context_builder.py` (nội dung bảo vệ, Sếp đã duyệt sửa riêng cơ chế stub): thêm hook `ContextBuilder._history_reply(content)`; `_format_history_for_budget` gọi hook. Builder cũ giữ nguyên từng byte (có test ghim).
- `persona_v2.py`: `_UserActReply` trả `{"response", "sentiment": {"user_act": "chitchat", "strength": "low"}}`; `_ResponseOnlyReply` (builder tách bộ gán nhãn) trả `{"response"}`. Không đổi chữ nào của persona hay prompt.
- `evals/emotion/scenarios.py`: Suite B đi qua chính bộ định dạng lịch sử của builder engine (cùng hàm production), không còn truyền lịch sử thô.
- SRS 2.7.1: ADV-013 timeout web mặc định 3,5 giây, tìm kiếm kiên nhẫn, cache chuẩn hoá (Sếp duyệt nguyên văn).

## 3. Kiểm tra

- `tests/unit/test_history_reply_stub.py`: stub của cả 7 builder hợp lệ với `get_response_schema()` qua `validate_structured_output`; builder cũ khớp từng byte; stub user-act và response-only đúng dạng.
- `tests/unit/evals/test_emotion_scenarios.py`: lịch sử assistant trong prompt Suite B là JSON hợp lệ theo schema của engine `current` và `resona_v2`.
- `tests/unit tests/sim`: 3088 đạt; `mypy app evals` sạch; `make lint` và `make openapi-check` đạt; `labels --conditions L1@default --repeats 1 --dry-run` (321 câu) và `scenarios --engine resona_v2 --dry-run` (948 lời gọi) chạy được.

## 4. Còn lại

Chưa đo lại bằng lời gọi trả phí để xác nhận lượt thứ hai không còn rỗng; cần một lượt đo ngắn ở engine `resona_v2` trước khi kết luận nguyên nhân.
