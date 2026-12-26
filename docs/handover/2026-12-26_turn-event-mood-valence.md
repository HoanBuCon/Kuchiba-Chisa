# Sự kiện hoàn tất lượt mang `mood_valence` (CH-001, EMO-001)

| Ngày | 2026-12-26 |
|---|---|
| Người thực hiện | Claude (agent), Sếp duyệt ngày 26/12 |
| Nhánh | `feat/turn-event-mood-valence` (từ `origin/HBC`) |
| PR | Chưa mở, chưa push |

## Thay đổi

`turn.completed` của chat v2 có thêm `mood_valence` (số thực -1..1, `null` khi không đọc được trạng thái
cảm xúc). Các khoá cũ và `EmotionState.values()` (đúng 8 chiều) giữ nguyên.

## Quyết định

- Không làm tròn: core coi mọi giá trị dưới 0 là tâm trạng tiêu cực; làm tròn sẽ biến `-0.0001` thành
  `-0.0` và lệch với core.
- Kẹp về `[MOOD_MIN, MOOD_MAX]` tại biên để giữ đúng hợp đồng với client.
- Mức nền của mood là `0.1`, không phải `0`.
- Hiệu năng: dùng lại đối tượng `emotion` đã tải, không thêm truy vấn, lời gọi LLM hay I/O.
- Riêng tư: giá trị chỉ đi trong payload gửi client, không ghi log hay telemetry (MON-013).

## Kiểm tra

- `make test` trên các file liên quan lượt chat: 246 passed.
- `make lint`, `make openapi-check`: PASS (OpenAPI không mô tả payload SSE nên không đổi).

## Chưa kiểm tra

Chưa chạy bộ integration và chưa chạy lượt thật trên stack local.

## Việc còn lại

- Bảng mục 8.2 của SRS liệt kê trường của `turn.completed` nhưng chưa có `mood_valence`; chờ Sếp duyệt
  sửa SRS.
- Web client chưa đọc trường này.
