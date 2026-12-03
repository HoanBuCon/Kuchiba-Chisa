# Cài đặt trí nhớ dài hạn trên web

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-web-memory-settings` (từ `feat/r5-memory-api`), chưa có PR |
| Yêu cầu | MEM-008 |

## Thay đổi

- Mục "Trí nhớ dài hạn" trong khung tài khoản (chỉ thành viên) mở một hộp thoại gồm: công tắc "Cho Chisa ghi nhớ lâu dài", danh sách trí nhớ chỉ đọc kèm nút xoá từng mục, và nút "Xoá trí nhớ".
- Công tắc đọc/ghi `GET/PUT /api/v1/chat/me/memory-consent`; bật gửi `retention_days: 365`. Tắt và "Xoá trí nhớ" đều hỏi xác nhận vì sẽ xoá trí nhớ.
- "Xoá trí nhớ" gọi `DELETE /api/v2/me/memory/items`; danh sách và xoá từng mục dùng `GET/DELETE /api/v2/me/memory/items[/{id}]`.
- Khách không thấy mục này, chỉ thấy một dòng "Đăng nhập để Chisa ghi nhớ lâu dài."
- Mã mới: `frontend/src/memoryApi.js` (client + logic xác nhận), `frontend/src/MemorySettings.jsx`; sửa nhỏ `App.jsx`, `AuthPanel.jsx`, `index.css`. Không đổi backend, không thêm thư viện.

## Kiểm thử

`frontend/test/memoryApi.test.js`: client (đường dẫn, token, body bật/tắt), luồng xác nhận khi tắt và khi xoá. Chưa chạy thử trên trình duyệt.
