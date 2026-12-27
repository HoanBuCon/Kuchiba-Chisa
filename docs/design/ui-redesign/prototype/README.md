# Prototype vòng 4

HTML/CSS tĩnh để Sếp duyệt hướng thị giác. Không phải mã sản phẩm: không gọi API, dữ liệu là mẫu, chữ "(Nội dung mẫu.)"
đánh dấu nội dung giả.

| Tệp | Nội dung |
|---|---|
| `proto.css` | Token màu (spec 3.1), thang chữ, khoảng cách, hoa văn O1–O8 (spec 2.5), khung site (rail, gauge, mobile bar), nút |
| `home.html` | Trang chủ: hero dàn dựng + khung chỉ (canvas 2D đại diện cho 3D-1), "Chisa làm được gì", Discord và dữ liệu |
| `about.html` | Giới thiệu: mở đầu + mục lục, showcase "Trí nhớ" với cuộn chỉ WebGL2 procedural (3D-2) đổi theo 3 bước cuộn, fallback SVG |
| `chat.html` | Trò chuyện trong khung site: danh sách, sợi chỉ, câu trả lời có nguồn, lượt đang chạy, panel cảm xúc khối màu |
| `proto-assets.js` | Thay icon SVG của rail bằng icon game (mask tô `currentColor`) khi có `frontend/public/game-assets/icons/` (không commit); không có thì giữ SVG |
| `fonts/` | Be Vietnam Pro 400/600, Chakra Petch 600/700 (subset `latin`, `vietnamese`) từ `@fontsource` 6.0.0, kèm giấy phép OFL |
| `screens/` | 14 ảnh: 13 ảnh vòng 3 (hero và "Chisa làm được gì" sáng chụp lại ở vòng 4) + `about-light-drag-1440` (giữa lúc kéo cuộn chỉ) |

Tương tác (vòng 4), đã kiểm trong trình duyệt tích hợp:

| Kiểm | Kết quả |
|---|---|
| Kéo cuộn chỉ, thả có quán tính, tự về | Đạt: kéo 180 px → `yaw` 1,44 rad, con trỏ `grabbing`; 400 ms sau khi thả còn trôi tới 2,39 rad (quán tính); 4,4 s sau về 0,13 rad và tiếp tục về 0 |
| Rê | Đạt: nút thắt hero lệch (20,7; 19,2) px khi con trỏ ở góc dưới phải, về (1,2; 1,1) sau khi rời; cuộn cộng hưởng ở chat hiện "Bình yên 0,74" khi rê lên dải |
| Bàn phím | Đạt: Tab tới lớp bắt kéo (có viền focus), → hai lần = 0,52 rad, trang không cuộn |
| 375 px, cuộn trang | Đạt: lớp bắt kéo chỉ phủ vùng model, `touch-action: pan-y`; lăn chuột ở mép sân khấu và trên model đều cuộn trang 300 px. Cử chỉ chạm thật không giả lập được, chỉ kiểm qua style tính toán |
| Giảm chuyển động (`?reduced`) | Đạt: kéo vẫn xoay; thả không trôi (`yaw` đứng ở 1,2); về 0 tức thì sau 2,5 s; nút thắt hero không lệch |

Cách xem: chạy một máy chủ tĩnh trong thư mục này (ví dụ `python -m http.server 8765 --bind 127.0.0.1`) rồi mở
`http://127.0.0.1:8765/home.html`; muốn thấy icon game thì chạy máy chủ ở gốc repo và mở `/docs/design/ui-redesign/prototype/home.html`. Thêm `?theme=dark` hoặc `?theme=light` để ép chế độ màu. Không mở bằng `file://`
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

## Vòng 5: sân khấu hạt và rail mở rộng

Mở `about.html` qua máy chủ tĩnh ở **gốc repo** (để đọc được `frontend/public/game-assets/points/*.bin` nếu có). Tham số:
`?theme=light|dark`, `?reduced` (giả lập giảm chuyển động), `?tier=high|mid|low`. Trong console: `__show.state()`,
`__show.freezeAt(0.42)` (đóng băng giữa lúc đổi model, chỉ để chụp ảnh).

Đã kiểm trong trình duyệt có sẵn (1440 × 900 và 375 × 812):

| Kiểm | Kết quả |
|---|---|
| Đổi model cuộn chỉ → Kumokiri → Tacet Mark bằng nút trước/sau | Đạt; 3 khung ở 0,14 / 0,42 / 0,72 (`about-swap-*`) |
| Kumokiri, Tacet Mark từ tệp điểm nướng bằng Blender | Đạt (`baked: kumokiri, tacet_mark`); thiếu tệp thì hình procedural |
| Kéo: con trỏ `grabbing`, góc bám tay; thả: quán tính; rảnh 1,2 s: lò xo về góc nghỉ | Đạt; vận tốc còn lại chuyển cho lò xo |
| ↑/↓ mở và khép lưỡi Kumokiri; nhãn nêu cách dùng | Đạt (0,30 → 0,41 sau hai lần ↑) |
| 375 px: cấp vừa 8 000 điểm; vuốt dọc ngoài model cuộn trang; bộ chọn không đè model | Đạt |
| `?reduced`: đổi model tức thì | Đạt (`progress` = 1 ngay sau khi bấm) |
| Rail: rê mở 72 → 240 px phủ lên trang, nội dung không dịch (`main` vẫn ở x = 72) | Đạt |
| Rail: Tab vào link mở rail (`:focus-within`), Esc thu lại, rời chuột thì đóng | Đạt |
| Rail với `?reduced`: không transition bề rộng, nhãn không trượt | Đạt |

| Nguồn | Phát hiện | Đã sửa |
|---|---|---|
| `ui-review` | Ở 0,42 vệt hạt chồng thành mảng hồng | Vệt chỉ 1/5 điểm, độ mờ 0,22, nhuộm đỏ × 0,55, độ cao rơi 2,4 → 1,3 |
| `ui-review` | Kumokiri nhỏ, nằm cạnh; Tacet Mark đứng sai trục | Tỉ lệ, góc nghiêng, lệch tâm theo model; đổi trục Z-up → Y-up khi nướng |
| `ui-review` | Model mảnh cháy trắng do cộng dồn | `gain` theo model, nội suy khi đổi |
| `ui-review` | Chế độ tối: sân khấu đen trùng nền trang | Sân khấu tối #0F0A0B |
| `ui-review` | 375 px: bộ chọn đè lên model | Dời bộ chọn dưới tiêu đề, bỏ hint, thu vùng kéo |


- Khung chỉ ở hero là canvas 2D tĩnh, đại diện cho cảnh OGL thật (3D-1). Chỉ sân khấu hạt ở Giới thiệu là WebGL2 thật.
- Hạ cấp tự động khi giật chỉ ghi log trong prototype; thời gian đo trong pane ẩn bị trình duyệt hãm nên ảnh giữa lúc đổi model chụp bằng `freezeAt`.
- Ảnh `chat-dark-375` chụp trước khi thêm nhãn "Lời chào".
- Avatar là dấu O8 (nút thắt) trong ô vuông 40 px, chờ Sếp gửi ảnh (spec mục 14).
- Prototype không có trang Tài khoản, Discord, Admin; bố cục của chúng nằm ở spec 6.5, 6.10, 6.11.

## Vòng 6

Tệp mới: `clear.html`, `hero-video.js`, `scroll-state.js` (+ test), `outfit-policy.js` (+ test), `model-stills.js`.
Asset game nằm ở `frontend/public/game-assets/` (gitignore): video, icon kỹ năng, điểm hạt, GLB, ảnh tĩnh Blender.
Ảnh chụp trang phục đồ bơi không bao giờ commit (repo công khai).

Kiểm tra đã chạy:
- `node --test docs/design/ui-redesign/prototype/`: 14/14.
- Video nền: khung trùng trên/dưới với hero, cắt 0 % ở 1861×1349, 1920, 1440, 1366, 375 (spec 6.12); âm thanh chặn/bật/tắt/lưu/bàn phím.
- Thước vị trí: Home và Giới thiệu ở 1440, 768, 375; đáy trang là mục cuối; cuộn ngược, cuộn nhanh, End/Home, bấm chấm.
- Cắt không gian: tiến độ chạm 1,0 ở đáy trang; màu lớp sớm/giữa/sâu, khung tĩnh giảm chuyển động.
- Sân khấu hạt: 5 lần đổi liên tiếp không có khung vận tốc 0; kéo rồi thả giữ góc; giảm chuyển động đứng yên.
- Trang phục: bảng thử ở Giới thiệu và `chat.html?debug`; hysteresis (đồ bơi chờ 2 lượt).
