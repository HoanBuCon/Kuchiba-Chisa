# Prototype màn chat (giai đoạn 1)

Tệp dùng một lần để kiểm hướng thị giác của [spec.md](../spec.md), không phải code sản phẩm. Mở `chat.html` trực tiếp
trong trình duyệt. Nút "Đổi sáng/tối" ở góc phải dưới chỉ có trong prototype.

Ảnh (1440 × 900, chụp bằng trình duyệt tích hợp): `screens/chat-light-1440.jpg`, `screens/chat-dark-1440.jpg`.
Môi trường chụp không có mạng nên hai font OFL không tải được; ảnh hiện font hệ thống. Phải kiểm lại chữ hiển thị
Chakra Petch khi font tự host ở WP-UI-1.

Nội dung: lời chào là `GREETING` nguyên chữ; câu tâm trạng là một câu của `getEmotionStatusSummary`, nguyên chữ, bỏ emoji
đầu câu theo đề xuất Q4; câu trả lời của Chisa là nội dung mẫu, có ghi "(Nội dung mẫu)".

## Phê bình (design-critique + ui-review)

Ấn tượng đầu: mắt vào sợi chỉ đỏ và mũi khâu trước, rồi tới câu trả lời. Đúng thứ tự mong muốn. Giao diện đọc như một
bảng đo yên tĩnh, không giống trang tham chiếu (không vàng, không chữ nền khổng lồ, không ngoặc trang trí).

| Mức | Phát hiện | Xử lý |
|---|---|---|
| Phải sửa (đã sửa) | Tin của người dùng hiện số "1." "2." do `<ol>` giữ kiểu danh sách mặc định: đúng kiểu đánh số trang trí F4 | Reset `ol` trong prototype; spec yêu cầu `ChatLog` không hiện số |
| Phải sửa (ghi vào spec) | Prototype chỉ có bố cục desktop; ở 375 px sẽ cuộn ngang | Bố cục mobile ở spec 6.2, AC-CHAT 6; không làm trong prototype |
| Nên sửa | Góc vát 8 px của câu trả lời khó thấy ở tỉ lệ thu nhỏ; nhìn gần như bo góc | WP-UI-1 thử 8 và 12 px trên màn thật, chọn mức thấy được mà không thô; nếu đổi thì cập nhật token `--chamfer-sm` |
| Nên sửa | Nút "Tài khoản" viền đầy bề rộng ở chân danh sách nặng hơn nút "Cuộc trò chuyện mới" | Dùng hàng tài khoản dạng `ghost` (avatar + tên), giữ "Cuộc trò chuyện mới" là nút duy nhất có viền |
| Nên sửa | Câu trả lời đang stream: chỉ có mũi khâu rỗng, đầu sợi chỉ kéo dài chưa thấy rõ vì sợi chỉ chạy suốt chiều cao | Sợi chỉ dừng ở mũi khâu cuối cùng đã xong; đoạn đang chạy vẽ riêng, dài theo nội dung |
| Nên sửa | Dấu `·` trong dòng gợi ý và tóm tắt bước dễ thành chuỗi meta kiểu mẫu | Giữ ở "Đã tra 4 nguồn · 3,2 s" (chuỗi hiện có của `steps.js`); dòng gợi ý dùng khoảng cách thay vì `·` khi làm thật |
| Đẹp hơn | Avatar trống | Chờ Q8 |
| Đẹp hơn | Bản 2D cảnh cộng hưởng: 8 cung đọc được nhưng không có nhãn | Đúng chủ ý (thông tin nằm ở `EmotionMeter`), giữ `aria-hidden` |

Điều đã ổn:

- Tương phản: chữ phụ, nhãn bậc nguồn cảnh báo, số % đều trên 4,5:1 ở cả hai chủ đề (bảng ở spec 3.1); focus ring thấy rõ
  trên ô nhập ở chủ đề tối.
- Biểu đồ cảm xúc một sắc, vạch đỏ ở giá trị cũ cho thấy chiều thay đổi mà không cần màu cầu vồng.
- Nguồn dạng hàng dày, bậc "không phải tư liệu gốc" có icon + chữ, không chỉ màu.
- Mọi nút chỉ có icon có `aria-label`; log có `role="log"`; có link bỏ qua.
