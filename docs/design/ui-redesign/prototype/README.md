# Prototype vòng 3

HTML/CSS tĩnh để Sếp duyệt hướng thị giác. Không phải mã sản phẩm: không gọi API, dữ liệu là mẫu, chữ "(Nội dung mẫu.)"
đánh dấu nội dung giả.

| Tệp | Nội dung |
|---|---|
| `proto.css` | Token màu (spec 3.1), thang chữ, khoảng cách, hoa văn O1–O8 (spec 2.5), khung site (rail, gauge, mobile bar), nút |
| `home.html` | Trang chủ: hero dàn dựng + khung chỉ (canvas 2D đại diện cho 3D-1), "Chisa làm được gì", Discord và dữ liệu |
| `about.html` | Giới thiệu: mở đầu + mục lục, showcase "Trí nhớ" với cuộn chỉ WebGL2 procedural (3D-2) đổi theo 3 bước cuộn, fallback SVG |
| `chat.html` | Trò chuyện trong khung site: danh sách, sợi chỉ, câu trả lời có nguồn, lượt đang chạy, panel cảm xúc khối màu |
| `fonts/` | Be Vietnam Pro 400/600, Chakra Petch 600/700 (subset `latin`, `vietnamese`) từ `@fontsource` 6.0.0, kèm giấy phép OFL |
| `screens/` | 13 ảnh prototype (chụp lại ở vòng 3): 1440×900 hai chế độ màu cho mỗi trang, 375×812 một chế độ cho mỗi trang; 9 ảnh `avoid-*` của trang cần né hoanbucon.id.vn (spec 15.4, phân tích tham chiếu mục 13) |

Cách xem: chạy một máy chủ tĩnh trong thư mục này (ví dụ `python -m http.server 8765 --bind 127.0.0.1`) rồi mở
`http://127.0.0.1:8765/home.html`. Thêm `?theme=dark` hoặc `?theme=light` để ép chế độ màu. Không mở bằng `file://`
(font không nạp).

## Tự phê bình và đã sửa

| Nguồn | Phát hiện | Đã sửa |
|---|---|---|
| Tự kiểm ảnh | Sợi chỉ hero cắt ngang hai nút | Đưa sợi chỉ vào luồng, nằm giữa nút và lời chào |
| Tự kiểm ảnh | Nút "Đăng nhập" mất trên khối đen | Thêm biến thể `btn--on-block` |
| Tự kiểm ảnh | Nút thắt không cùng độ cao với sợi chỉ | Tính độ cao từ vị trí thật của sợi chỉ, vẽ lại sau khi font nạp |
| `ui-review` | Thẻ tính năng lẫn vào nền ở chế độ tối | Viền trong `--line-subtle` |
| `ui-review` | Gauge section nhảy sai khi section cao hơn khung nhìn | Observer dùng dải giữa khung nhìn |
| `ui-review` | Mobile: nút thắt đè `FactList` | Nút thắt dời lên 36 % chiều cao khối khi khối nằm trên chữ |
| `ui-review` | Mobile chat: gợi ý "Enter để gửi" vô nghĩa trên cảm ứng; nút icon 36 px | Ẩn hai gợi ý phím; nút 44 px |
| `ui-review` | Ô Discord trống nửa dưới, trông dở dang | Thêm danh sách ba điều sẽ có, mũi khâu rỗng |
| `ui-review` | Vòng cung cảm xúc đè tiêu đề khối | Dời xuống dưới tiêu đề |
| `design-critique` | Tiêu đề Giới thiệu gãy dòng xấu, đè đoạn dẫn | Giảm cỡ, `text-wrap: balance`, thêm khoảng dưới |
| `design-critique` | Cuộn chỉ méo phối cảnh, vành trên quá dẹt | Lùi camera, tăng góc nghiêng |
| `design-critique` | Mobile showcase: ba mục `FactList` xuống hai dòng | Mobile chỉ hiện hai mục |
| `design-critique` | Bước showcase đổi sai khi nhiều bước cùng nằm trong khung nhìn | Dải kích hoạt 55–75 % chiều cao |
| `frontend-design` | Chuỗi meta nối bằng `·` (mẫu chrome của thiết kế AI) | "Đã tra 4 nguồn trong 3,2 giây"; bỏ `·` ở nhãn nguồn |
| `frontend-design` | Dải nhãn "Bật mặc định / Giữ 365 ngày" trên tiêu đề thẻ đọc như eyebrow và lặp số hero | Bỏ |
| `accessibility-review` | Canvas hero thiếu `aria-hidden` | Thêm |
| `accessibility-review` | Chữ phụ xám hồng trên khối đỏ chỉ 2,69:1 | `--on-block-muted` ở chế độ tối dùng trắng ngà (5,57:1) |
| `ux-copy` | "Có 7 ngày để đổi ý" không nói đổi ý bằng cách nào | "Sau khi bấm xoá, bạn có 7 ngày để huỷ." |

## Vòng 3: đối chiếu cổng Né mẫu

| Nguồn | Phát hiện (so với hoanbucon.id.vn) | Đã sửa |
|---|---|---|
| Đo trang cần né | Ba thẻ tính năng có viền trong và vát hai góc (N1, N2, N4) | Một trường 7/5 chia bằng đường kẻ; trí nhớ là dải `--accent-tint` tràn tới rail, một vết cắt làm đường ráp; tiêu đề cỡ lớn; số khoá với tiêu đề bằng thước O4 |
| Đo trang cần né | Tiêu đề section + đường kẻ tới mép phải + mũi khâu (N6) | Bỏ `.sec-head`; section mở bằng đường kẻ tràn mép, tiêu đề rất lớn đặt trên nền |
| Đo trang cần né | Ô Discord viền đứt (hộp, N1) | Nền `--surface-1`, danh sách điều sẽ có treo trên sợi chỉ đứt nét; ngăn với dải dữ liệu bằng đường ráp chéo hết chiều cao |
| Đo trang cần né | Ba số ở hero xếp thành dải thống kê trong khối (N7, N9) | Số đặt tại ba vạch của thước dọc, có đường dẫn tới thước |
| Đo trang cần né | Nút phụ viền mảnh (N8) | "Xem Chisa làm được gì" và "Đăng nhập" thành chữ đậm có vạch 2 px, cao 44 px |
| Đo trang cần né | Câu trả lời của Chisa là hộp vát nền `--surface-1`; câu người dùng là hộp xám (N1, N2) | Không hộp: nhãn dữ liệu trên đường kẻ chạy hết cột, chữ trên nền; câu người dùng đậm, căn phải, treo trên vạch mực |
| Đo trang cần né | Sân khấu Giới thiệu là hộp vát hai góc có lề (N2, N5) | Tràn rail và hai mép khung nhìn; cạnh phải là đường ráp chéo; nhãn tính năng cỡ lớn |
| `ui-review` | Lượt đầu ở chat có đường kẻ không nhãn | Thêm nhãn "Lời chào" |
| `ui-review` | Mục đang mở ở danh sách còn nền hộp | Chỉ còn sợi chỉ và chữ đậm |
| `ui-review` | Mobile: hình cuộn chỉ đè tiêu đề "Nhớ những gì…" | Hình vào dòng chảy ở mobile |
| `ui-polish` | Nhãn số trên thước hero gãy dòng | `white-space: nowrap` |
| `design-critique` | Nút số nguồn 24 px nhỏ hơn 44 px trên mobile | Ghi vào Q22; khi dựng thật mở rộng vùng chạm bằng `::after` |

## Giới hạn đã biết

- Khung chỉ ở hero là canvas 2D tĩnh, đại diện cho cảnh OGL thật (3D-1). Chỉ cuộn chỉ ở Giới thiệu là WebGL2 thật.
- Ảnh `chat-dark-375` chụp trước khi thêm nhãn "Lời chào".
- Avatar là dấu O8 (nút thắt) trong ô vuông 40 px, chờ Sếp gửi ảnh (spec mục 14).
- Prototype không có trang Tài khoản, Discord, Admin; bố cục của chúng nằm ở spec 6.5, 6.10, 6.11.
