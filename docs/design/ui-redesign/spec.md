# Đặc tả thiết kế: giao diện web Chisa, bản làm lại

Ngày: 2026-12-26. Trạng thái: **vòng 3 đã được Sếp duyệt ngày 2026-12-26**; giai đoạn 2 (dựng) bắt đầu theo `tech.md` mục 8 (giai đoạn 1). Chưa sửa `frontend/src`.
Vòng 4 (tương tác 3D, asset game, icon game, Q24–Q27) được Sếp duyệt ngày 2026-12-26.
Vòng 5 (chờ duyệt): showcase hạt đổi model như Endfield (mục 10.8), rail mở rộng khi rê hoặc focus (6.7), Q28–Q30 (mục 14).
Phạm vi: toàn bộ web (`frontend/`). Đây là một **website nhiều trang** cuộn theo section, theo hướng trang Arknights:
Endfield, không phải một khung chat kiểu ChatGPT. Gồm Trang chủ, Giới thiệu, Trò chuyện, Discord (giữ chỗ), Tài khoản,
Admin Console, và gói **WP-6** của [thiết kế xoá tài khoản và xuất dữ liệu](../2026-12-26_account-deletion-and-data-export.md).
Tài liệu đi kèm: [phân tích tham chiếu](reference-analysis.md) (mục 12 là nghiên cứu hoa văn, màu khối, bố cục),
[công nghệ](tech.md), [hướng dẫn chống AI slop](ai-slop-guide.md).

Sếp đã duyệt ở vòng 1: hệ token, quy tắc chống slop, motif sợi chỉ đỏ và cái kéo, Q3 tới Q13 theo đề xuất. Vòng 2 đổi:
hình dạng sản phẩm (mục 6.6 trở đi), màu (mục 3.1), hệ hoa văn (mục 2.5), độ "ngầu" (mục 7.4, 10), kiến trúc module
(`tech.md` mục 4).

Vòng 3 (Sếp nhận xét vòng 2 "nhìn phát biết AI slop", vì container và thẻ giống trang hoanbucon.id.vn): đã đo trang đó và
lập danh sách đặc trưng cần né ([phân tích tham chiếu](reference-analysis.md) mục 13), thêm cổng **Né mẫu** (mục 15.4),
bỏ ngôn ngữ thẻ hộp ở Trang chủ, Giới thiệu, Trò chuyện (mục 2.3, 5, 6.1, 6.8, 6.9). Ghi nhận Q14 tới Q21 đã duyệt, Q16
đổi thành không xoá ảnh (mục 14).

Ràng buộc không đổi: mọi API contract, luồng xác thực và quyền giữ nguyên (`docs/api/openapi.json` không trôi). Lời
thoại persona của Chisa (lời chào, câu tóm tắt tâm trạng, lời Chisa khi lỗi) giữ nguyên chữ (CON-001, W6). Không dùng
logo, hình, model, font, âm thanh hay mã của Gryphline/Hypergryph; không làm giống bản sao.

---

## 1. Nguyên tắc thiết kế

1. **Một website có nhiều nơi để đến.** Chisa có trang chủ, trang giới thiệu, trang trò chuyện, trang Discord, trang
   tài khoản. Trang chủ và trang giới thiệu là trang cuộn kể chuyện theo section; trang trò chuyện là công cụ làm việc,
   yên và dày thông tin. Khách vẫn bấm một lần là vào trò chuyện (giữ luồng phiên vãng lai).
2. **Mỗi trang ghép từ module.** Thêm một trang là thêm một module và một dòng trong registry (`tech.md` mục 4). Trang
   cuộn ghép từ các section dùng lại được. Module không import lẫn nhau.
3. **Hoa văn phải mang nghĩa.** Mỗi hoa văn trong bộ O1 tới O8 (mục 2.5) có một nghĩa cố định và chỗ dùng cố định. Không
   có nghĩa thì không vẽ. Không trang trí ngẫu nhiên.
4. **Màu đen đỏ là bản sắc, khối màu là điểm nhấn.** Đỏ của Chisa là màu bản sắc. Mỗi khung nhìn có tối đa một khối màu
   lớn (đen ở chế độ sáng, đỏ ở chế độ tối), và khối đó mang thứ quan trọng nhất của khung nhìn.
5. **Táo bạo ở trang kể chuyện, kỷ luật ở trang công cụ.** Hero dàn dựng và cảnh 3D theo cuộn chỉ ở Trang chủ và Giới
   thiệu. Trang trò chuyện, Tài khoản, Admin không có hiệu ứng ngoài phản hồi hành động.
6. **Chuyển động trả lời hành động hoặc vị trí cuộn.** Không có gì tự chuyển động khi rảnh. Mỗi trang kể chuyện có đúng
   một khoảnh khắc dàn dựng.
7. **Tiếng Việt trước tiên.** Font, dòng, thang chữ chọn vì dấu chồng tiếng Việt; câu chữ viết thẳng bằng tiếng Việt.
8. **Máy yếu vẫn dùng tốt.** 3D nạp lười theo từng cảnh, có phương án 2D cùng thông tin. Không WebGL, bật giảm chuyển
   động hay máy yếu thì không mất thông tin nào.
9. **Phá huỷ thì phải rõ.** Mọi thao tác xoá dùng hộp thoại riêng nói rõ cái gì mất, cái gì còn, có hoàn tác được không,
   với nút đúng tên hành động.

## 2. Bản sắc thị giác

### 2.1 Chủ đề

Chisa (Kuchiba Chisa, Wuthering Waves) trong dự án này là bạn trò chuyện kiểu kuudere: điềm tĩnh, ít lời, quan sát kỹ,
và có trí nhớ. Chủ đề thiết kế: **"bàn đo tín hiệu, sợi chỉ đỏ"**. Một mặt bàn kỹ thuật sạch, đen tuyền hoặc trắng
tinh; trên đó có thước đo, mũi khâu, và một sợi chỉ đỏ liên tục nối mọi thứ Chisa nhớ.

- **Học từ Endfield (cấu trúc):** mỗi section có một khối màu lớn cắt chéo; tiêu đề section kèm một đường kẻ dài và một
  dấu vị trí; thước vạch làm chỉ báo tiến độ; chỉ báo vị trí trang ở rail; cảnh 3D dính khi cuộn qua các bước; ranh giới
  section là đường cắt chéo. Chi tiết ở `reference-analysis.md` mục 12.
- **Không lấy:** màu vàng, logo, font, hình, model của Gryphline; chữ `// TÊN` khổng lồ; ngoặc `[ ]`; dải màu ba sắc
  hồng vàng xanh; băng sọc vàng đen; mưa sao; nhãn tiếng Anh nhỏ trên mọi tiêu đề.

### 2.2 Motif chính: sợi chỉ

Sợi chỉ là hình ảnh của **mạch nhớ liên tục**; cắt chỉ là hình ảnh trung thực của việc xoá ký ức (`/clear`). Sếp đã
duyệt motif ở vòng 1. Vòng 2 đưa sợi chỉ ra khỏi trang trò chuyện để nối cả website:

| Chỗ | Sợi chỉ làm gì | Dữ liệu nó mang |
|---|---|---|
| Hero Trang chủ | Một sợi chỉ chạy ngang từ cột chữ vào khối màu, kết thúc ở nút thắt nơi mọi sợi gặp nhau | Ý nghĩa: mọi cuộc trò chuyện nối về Chisa |
| Tiêu đề section | Một đường kẻ dài từ tiêu đề tới mép phải, kết thúc bằng mũi khâu | Ranh giới nội dung |
| Rail điều hướng | Đoạn chỉ dọc cạnh trang đang mở | `aria-current="page"` |
| Showcase 3D ở Giới thiệu | Sợi chỉ quấn dần vào cuộn khi cuộn qua các bước | Vị trí cuộn thật |
| Mỗi câu trả lời của Chisa | Một **mũi khâu** gắn câu trả lời vào sợi chỉ dọc cột hội thoại; cạnh nút là thời gian trả lời và số nguồn | `elapsedMs`, số citation |
| Khi Chisa đang trả lời | Đầu sợi chỉ là nét đứt kéo dài theo luồng token thật | Tiến trình stream thật |
| `/clear`, xoá cuộc trò chuyện | Sợi chỉ bị **cắt** (hoa văn O3) | Sự kiện xoá thành công |
| Câu trả lời lỗi | Mũi khâu rỗng và nét đứt | `turn.failed` |

### 2.3 Hình khối

- **Không có thẻ hộp cho nội dung** (vòng 3, cổng Né mẫu). Nội dung đặt thẳng lên nền, vùng được chia bằng đường kẻ
  ngang dọc chạy hết bề rộng (`--line`) và bằng khối màu tràn mép. Không viền bốn cạnh, không nền mờ, không lưới thẻ
  giống hệt nhau.
- **Góc cắt là cấu trúc, không phải trang trí của một hộp.** Vết cắt 64 px (`--cut`) chỉ đặt ở khối màu tràn mép và ở
  đường ráp giữa hai vùng (một cạnh chéo chạy hết chiều cao), tối đa một vết cắt mỗi khối. `--chamfer-sm/lg` chỉ còn
  cho hộp thoại và sheet (vật thể nổi thật), mũi khâu O2.
- **Góc vuông 0** cho khung cấu trúc (rail, panel, header).
- **Bo 2 px** cho control (ô nhập, nút, công tắc).
- **Avatar** dùng dấu O8 (nút thắt) trong ô vuông 40 px cho tới khi Sếp gửi ảnh (mục 14); không tròn, không nền xám.
- **Sọc chéo** chỉ cho phá huỷ (O6).

### 2.4 Hai chế độ màu

| Chế độ | Nền | Khối màu (O7) | Điểm nhấn |
|---|---|---|---|
| **Tối "đen đỏ"** | Đen tuyền `#000000`, bề mặt phụ đen ánh đỏ | Đỏ Chisa `#C0122C`, chữ trên khối là trắng ngà | Đỏ sáng `#FF3B53` cho hành động, sợi chỉ, trạng thái |
| **Sáng "trắng đen đỏ"** | Trắng `#FFFFFF`, bề mặt phụ xám ấm rất nhạt | Đen `#0B0B0C`, chữ trên khối trắng, chỉ trên khối đỏ | Đỏ `#C0122C` cho hành động, sợi chỉ, trạng thái |

Theo hệ thống, có công tắc ở rail và ở Tài khoản (Q3 đã duyệt), lưu ở `localStorage`. Admin Console theo cùng chế độ.

Vì sao không còn xám than: Sếp nhận xét chế độ tối vòng 1 (xanh than `#1B2026`) "rất AI slop". Đen tuyền đi với đỏ
Chisa có bản sắc rõ hơn. Rủi ro "nền gần đen + một màu chói" (mẫu 2 của hướng dẫn chống slop) được xử lý ở mục 15.3.

### 2.5 Hệ hoa văn

Tám hoa văn có tên, nguyên bản cho Chisa, mỗi cái là một lớp CSS (`.o-*`) hoặc một component SVG dùng token. Học cách
Endfield **dùng** hoa văn (ít loại, lặp nhất quán, gắn vai trò), không học **hình** của nó.

| Mã | Tên | Hình | Nghĩa (cố định) | Chỗ dùng | Không dùng ở |
|---|---|---|---|---|---|
| **O1** | Sợi chỉ | Đường 2 px (`--orn-thread`), màu `--accent` (trên khối màu: `--block-thread`) | Liên tục, ký ức, "đang ở đây" | Rail trang đang mở; hero; cột hội thoại; cuộn chỉ 3D | Viền thẻ, gạch chân trang trí |
| **O2** | Mũi khâu | Hình vuông 12 px vát hai góc. Đặc = xong / vị trí hiện tại. Rỗng xoay 45° = chưa xong, đang chạy, "chưa mở" | Một điểm đã khâu vào chỉ | Mép khối màu nơi sợi chỉ đi vào; gauge vị trí trang; câu trả lời xong; bước của showcase; đầu dòng danh sách có ý nghĩa (liên kết quyền riêng tư) | Đầu dòng trang trí, bullet chung |
| **O3** | Vết cắt | Cạnh chéo bằng `clip-path` (`--cut` 64 px); góc vát lớn của khối màu; khe hở trên sợi chỉ | Ranh giới, chuyển đoạn, xoá | Khối màu tràn mép (một vết mỗi khối); đường ráp chéo chạy hết chiều cao giữa hai vùng; hiệu ứng `/clear` | Thẻ, hộp nội dung, nút, góc trang trí của hộp |
| **O4** | Thước vạch | Vạch nhỏ 8 px, vạch lớn 16 px, lặp bằng `repeating-linear-gradient` | Đo: tiến độ, vị trí, số lượng | Thanh tiến độ cảnh 3D; thước dọc trong khối màu (một vạch lớn mỗi bước); chân hero (độ dài trang); `DatumLock` (thước khoá tiêu đề với số thật); vạch lượt trong cột hội thoại | Nền trang, viền khung |
| **O5** | Sóng cộng hưởng | Đường sin biên độ theo dữ liệu | Cảm xúc, tín hiệu sống | Mục "cảm xúc" ở Trang chủ; panel cảm xúc khi có lượt đang chạy | Mọi chỗ không nói về cảm xúc |
| **O6** | Sọc chéo | Sọc −45°, nét 2 px, chu kỳ 8 px (`--orn-hatch`), màu `--accent` | Nguy hiểm, phá huỷ | Nút và vùng xoá tài khoản, xoá ký ức | Mọi chỗ khác (không dùng làm "băng cảnh báo" trang trí) |
| **O7** | Khối màu | Mảng đen (sáng) hoặc đỏ (tối), có vết cắt O3 | Thứ quan trọng nhất của khung nhìn | Hero; sân khấu showcase; dải quyền riêng tư; panel cảm xúc; màn "Đã lên lịch xoá" | Tối đa **một khối mỗi khung nhìn** |
| **O8** | Nút thắt | Dấu hiệu thương hiệu: một vòng chỉ, một mũi khâu, đuôi chỉ (SVG) | Chisa | Rail, thanh trên mobile, favicon, chỗ avatar của Chisa (tới khi có ảnh) | Nội dung |

Quy tắc chung:

- **Đánh số chỉ cho vị trí thật.** Gauge "2/3" là section đang xem trên tổng số section; mục lục Giới thiệu dùng số vị
  trí của section trong trang (02 tới 05, vì 01 là phần mở đầu); "Bước 1/3" là bước thật của showcase. Không đánh số
  thẻ tính năng.
- **Không nhãn eyebrow.** Không có chữ nhỏ viết hoa trên tiêu đề. Tiêu đề section là chữ rất lớn đặt trên nền, section mở bằng đường kẻ tràn mép.
- **Không ký hiệu mượn:** không `//`, không ngoặc vuông, không vàng, không mã giả kiểu `SEC-02`.
- **Mật độ:** mỗi section tối đa ba loại hoa văn, trong đó O1 và O2 gần như luôn có; O4 chỉ khi có số đo; O5, O6 chỉ
  khi đúng nghĩa.
- **Token:** `--orn-thread`, `--orn-stitch` (12 px), `--orn-tick-minor` (8 px), `--orn-tick-major` (16 px),
  `--orn-hatch` (8 px), `--cut` (64 px). Màu lấy từ token màu, không có màu riêng cho hoa văn.

## 3. Design tokens

Nguồn duy nhất: `src/styles/tokens.css` (CSS custom properties). Mọi màu, cỡ chữ, khoảng cách, bán kính, bóng, thời
lượng, easing, z-index trong CSS/JSX đều là `var(--…)`. Lint chặn literal ngoài file này (`tech.md` mục 7).

### 3.1 Màu

Đặt tên theo chức năng, không theo sắc. Tương phản tính theo công thức WCAG 2.x (script kiểm ở PR; số dưới đây là kết
quả). Ngưỡng: chữ ≥ 4,5:1, viền control và đồ hoạ mang nghĩa ≥ 3:1.

**Sáng (trắng, đen điểm nhấn, đỏ điểm nhấn)**

| Token | Hex | Dùng cho | Tương phản trên `surface-0` / `-1` / `-2` |
|---|---|---|---|
| `--surface-0` | `#FFFFFF` | Nền trang (Endfield: nền trang `#FFFFFF`) | |
| `--surface-1` | `#FAFAFA` | Lớp gần trắng thứ hai: cột danh sách chat, vùng giữ chỗ Discord (Endfield: khung modal `#FAFAFA`) | |
| `--surface-2` | `#F0F0F0` | Lớp thứ ba, chỉ cho chi tiết nhỏ: rãnh hover, menu thả (Endfield: `#F0F0F0`/`#EDEDED`). Không tô vùng lớn, không làm nền ô nhập | |
| `--ink` | `#191919` | Chữ chính, icon (Endfield: chữ chính `#191919`) | 17,58 / 16,84 / 15,43 |
| `--ink-muted` | `#5C5C5C` | Chữ phụ, placeholder, nhãn. Endfield dùng `#808080`/`#999999` (3,95 và 2,85:1, không đạt AA), nên lấy cùng sắc trung tính nhưng đậm hơn | 6,69 / 6,41 / 5,87 |
| `--line` | `#8F8F8F` | Viền control, đường kẻ mang nghĩa (Endfield: đường kẻ mảnh `#8F8F8F`). Chỉ đặt trên `surface-0`/`-1` | 3,23 / 3,10 / 2,84 |
| `--line-subtle` | `#D9D9D9` | Đường kẻ trong nội dung (hàng nguồn, mục lục, vạch rãnh), thanh cuộn (Endfield: `#D9D9D9`, đường trang trí `#F2F2F2`) | trang trí, miễn 1.4.11 |
| `--rule` | `#191919` | Đường kẻ chia vùng: rail, thanh trên, cột danh sách, header, composer, panel cảm xúc, chân trang, ranh section | 17,58 |
| `--ghost` | `#EDEDED` | Chữ nền cỡ cực lớn tạo chiều sâu, `aria-hidden` (Endfield: chữ "ENDFIELD" 213–325 px, sọc đen độ mờ 0,6 trên trắng) | trang trí; chữ `--ink-muted` đè lên vẫn 5,71 |
| `--accent` | `#C0122C` | Đỏ Chisa: sợi chỉ, mũi khâu, hành động chính, link đang mở, trạng thái chạy, phá huỷ (thay vai trò vàng `#FFFA00` của Endfield) | 6,24 / 5,98 / 5,48 |
| `--on-accent` | `#FFFFFF` | Chữ trên nền `--accent` | 6,24 |
| `--accent-tint` | `#F8E1E4` | Nền vùng chọn, vùng phá huỷ (không còn dùng cho dải "Trí nhớ", xem `--lead-fill`) | `--ink` 14,13; `--ink-muted` 5,38; `--accent` 5,02 |
| `--block` | `#101010` | Khối màu O7 (Endfield: khối đen `#101010`, `#000000`) | |
| `--on-block` | `#FFFFFF` | Chữ trên khối | 19,03 |
| `--on-block-muted` | `#BDBDBD` | Chữ phụ trên khối, xám trung tính | 10,13 |
| `--block-thread` | `#C0122C` | Sợi chỉ, mũi khâu, thanh tiến độ trên khối | 3,05 (đồ hoạ, không dùng cho chữ) |
| `--ok` | `#17694D` | Thành công (luôn kèm icon) | 6,64 / 6,36 / 5,82 |
| `--warn` | `#7A5000` | Cảnh báo (luôn kèm icon) | 7,06 / 6,76 / 6,19 |
| `--focus` | `#191919` | Vòng focus 2 px + khe 2 px | 17,58 |

Hệ trắng lấy từ trang Endfield (đo 2026-12-26, [phân tích tham chiếu](reference-analysis.md) mục 14): mọi màu trung tính
có R = G = B, không ánh xanh, không ánh hồng; chiều sâu đến từ đường kẻ, chữ nền nhạt và khối đen, không từ nền tô màu.
Sếp từng chê nền xám ánh lạnh ở vòng 3 ("màu trắng xanh này tệ quá"); vì vậy ô nhập, nút gửi, rãnh thanh cảm xúc không
tô nền, cột danh sách chỉ dùng `#FAFAFA`.

**Tối (đen, đỏ bản sắc)**

| Token | Hex | Dùng cho | Tương phản trên `surface-0` / `-1` / `-2` |
|---|---|---|---|
| `--surface-0` | `#000000` | Nền trang | |
| `--surface-1` | `#0F0A0B` | Section phụ, câu trả lời của Chisa | |
| `--surface-2` | `#1C1114` | Vùng lõm | |
| `--ink` | `#F5F1F1` | Chữ chính | 18,73 / 17,53 / 16,44 |
| `--ink-muted` | `#B4A7A9` | Chữ phụ | 9,04 / 8,46 / 7,93 |
| `--line` | `#7E6468` | Viền control | 3,91 / 3,66 / 3,43 |
| `--line-subtle` | `#2A1C1F` | Đường kẻ trong nội dung | trang trí |
| `--rule` | `#2A1C1F` | Đường kẻ chia vùng (ở chế độ tối giữ như vòng 2; nền vẫn là đen tuyền `#000000`, không đen ánh xanh) | trang trí |
| `--accent` | `#FF3B53` | Đỏ sáng: sợi chỉ, hành động chính, trạng thái | 6,00 / 5,62 / 5,27 |
| `--on-accent` | `#000000` | Chữ trên `--accent` | 6,00 |
| `--accent-tint` | `#2A0C12` | Nền vùng chọn, phá huỷ | `--ink` 16,15; `--ink-muted` 7,80; `--accent` 5,18 |
| `--lead-fill` | sáng `#FFFFFF`, tối `#2A0C12` | Nền mục dẫn của trường "Chisa làm được gì". Sáng: trắng, tách bằng đường kẻ `--rule` dọc (hệ trắng Endfield không có nền hồng); tối: giữ đỏ sẫm | như `--surface-0` / `--accent-tint` |
| `--block` | `#C0122C` | Khối màu O7: đỏ Chisa | |
| `--on-block` | `#F5F1F1` | Chữ trên khối | 5,57 |
| `--on-block-muted` | `#F5F1F1` | Chữ phụ trên khối (cùng màu; phân cấp bằng cỡ và độ đậm) | 5,57 |
| `--block-thread` | `#000000` | Sợi chỉ, mũi khâu trên khối | 3,36 (đồ hoạ) |
| `--ok` | `#4FD1A1` | Thành công | 10,97 / 10,26 / 9,62 |
| `--warn` | `#F0B44C` | Cảnh báo | 11,34 / 10,61 / 9,95 |
| `--focus` | `#F5F1F1` | Vòng focus | 18,73 |

Ghi chú:

- Hai đỏ, hai vai trò. `--block` (`#C0122C`) là **mảng** bản sắc; `--accent` (`#FF3B53` ở tối) là **tín hiệu** (nút,
  chỉ, trạng thái). Ở chế độ tối, nút chính không bao giờ đặt trên khối đỏ; trên khối chỉ có chữ trắng ngà, chỉ đen và
  nút viền (`btn--on-block`).
- Chữ phụ trên khối đỏ: xám hồng `#B4A7A9` chỉ đạt 2,69:1 nên **không dùng**; chữ phụ trên khối dùng trắng ngà, phân cấp
  bằng cỡ chữ và độ đậm.
- Đỏ trùng màu phá huỷ là chủ ý (Q12 đã duyệt): nút phá huỷ luôn có sọc O6, icon kéo và động từ "Xoá"; nút chính không
  bao giờ có sọc.
- Không gradient trang trí, không tím, không glow, không `backdrop-filter`. Gradient chỉ dùng để vẽ thước vạch O4 và sọc
  O6 (hard stop, không chuyển sắc).
- Biểu đồ cảm xúc dùng một sắc (`--ink` cho thanh, `--accent` cho vạch giá trị cũ), không 8 màu cầu vồng.

### 3.2 Chữ

| Vai trò | Font | Độ đậm | Lý do |
|---|---|---|---|
| Hiển thị: tiêu đề, tên chế độ, số lớn | **Chakra Petch** (OFL-1.1) | 600; 700 chỉ cho hero | Góc vát của chữ khớp hình khối vát; có subset tiếng Việt |
| Thân và UI | **Be Vietnam Pro** (OFL-1.1) | 400, 600 | Thiết kế cho tiếng Việt, dấu chồng rõ; có số dạng bảng (`tnum`) cho dữ liệu |

- Tối đa 2 họ chữ (F1). Không dùng font mono; dữ liệu máy (ID, thời gian, %) dùng Be Vietnam Pro với
  `font-variant-numeric: tabular-nums`.
- Chênh độ đậm lớn: 400 và 600 (không 400/500).
- Tự host (WOFF2, subset `latin` + `latin-ext` + `vietnamese`), `font-display: swap`, preload đúng 2 tệp dùng ở màn đầu.
  Bỏ `@import` Google Fonts (lợi cả riêng tư và CSP).
- Phép thử F2: chuỗi "Ấp ậm, ỗ ổ, Thượng Đức ữ — Kuchiba Chisa" phải hiện không fallback, không đè dòng, ở mọi cỡ.

**Thang chữ (7 bậc + 1 bậc hero, F3):**

| Token | Cỡ / dòng | Font | Dùng cho |
|---|---|---|---|
| `--text-xs` | 12 / 16 px | Be Vietnam Pro 600 | Nhãn dữ liệu nhỏ (thời gian, số nguồn), chú thích ảnh |
| `--text-sm` | 14 / 22 px | Be Vietnam Pro 400 | Chữ phụ, danh sách, admin |
| `--text-md` | 16 / 26 px | Be Vietnam Pro 400 | Thân, tin nhắn (dòng 1,625) |
| `--text-lg` | 20 / 30 px | Chakra Petch 600 | Tiêu đề hộp thoại, tiêu đề cuộc trò chuyện |
| `--text-xl` | 28 / 36 px | Chakra Petch 600 | Tiêu đề màn (Tài khoản, Admin) |
| `--text-2xl` | 40 / 48 px | Chakra Petch 600 | Số lớn (ngày xoá trên màn "Đã lên lịch xoá") |
| `--text-3xl` | 56 / 60 px | Chakra Petch 600 | h1 của trang kể chuyện (Giới thiệu, Discord), panel đăng nhập desktop |
| `--text-hero` | `clamp(72px, 11vw, 160px)` / 0,9 | Chakra Petch 700 | Chỉ chữ "Chisa" ở hero Trang chủ (một chỗ duy nhất) |

Dòng tin nhắn tối đa **68 ký tự** (`max-inline-size: 68ch`), thấp hơn 80 vì dấu chồng làm chữ dày hơn.
Không viết hoa toàn bộ cho nhãn; viết hoa chỉ cho mã ngắn có nghĩa (ví dụ `TOTP`).

### 3.3 Khoảng cách

`--space-1` 4 · `--space-2` 8 · `--space-3` 12 · `--space-4` 16 · `--space-5` 24 · `--space-6` 32 · `--space-7` 48 ·
`--space-8` 64 (px, viết bằng rem theo gốc 16 px để zoom hoạt động).

Quy tắc: gần trong nhóm (4–8), xa giữa nhóm (24–32). Khoảng giữa hai lượt hỏi–đáp 32, trong một lượt 12.

### 3.4 Mật độ

| Mật độ | Màn | Cách thể hiện |
|---|---|---|
| **Thoáng** | Luồng chat, màn trống, hộp thoại đăng nhập | `--text-md`, khoảng giữa nhóm 32 |
| **Dày** | Panel cảm xúc, danh sách nguồn, Tài khoản, Admin, bảng audit | `--text-sm`, hàng 36–40 px, khoảng 8–12 |

### 3.5 Lưới và vùng

Hai loại bố cục, cùng một khung site (`SiteShell`, mục 6.7).

**Trang kể chuyện (Trang chủ, Giới thiệu, Discord):** rail 72 px bên trái + vùng nội dung. Trong vùng nội dung, section
dùng lưới 12 cột, lề ngoài `--space-7` (48 px) desktop, `--space-5` (24 px) mobile; bề rộng chữ tối đa 60ch.

| Bề rộng | Khung | Section |
|---|---|---|
| ≥ 1280 px | `rail 72` · `main 1fr` | Bố cục chia đôi (46/54), khối màu tràn mép phải |
| 1024–1279 | như trên | Chia đôi 50/50 |
| 768–1023 | như trên | Một cột; khối màu tràn hai mép |
| < 768 | `mobilebar 56` trên, `main` | Một cột; rail thành ngăn kéo từ trái mở bằng nút menu; khối màu lên trên chữ |
| 320 | như trên | Không cuộn ngang (X6) |

**Trang công cụ (Trò chuyện, Tài khoản, Admin):** rail 72 px + vùng có tên (CSS grid areas).

| Bề rộng | Trò chuyện | Tài khoản |
|---|---|---|
| ≥ 1280 | `rail 72` · `list 280` · `chat 1fr` · `context 320` | `rail 72` · `nav 240` · `content 1fr` (tối đa 760) |
| 1024–1279 | `rail 72` · `chat 1fr` · `context 320`; danh sách là ngăn kéo | như trên |
| 768–1023 | `rail 72` · `chat 1fr`; cảm xúc là ngăn trượt phải | `rail 72` · `content`; mục là danh sách trên cùng |
| < 768 | `top 56` · `chat` · `composer`; danh sách và cảm xúc là sheet | `top 56` · `content`; mục là trang con |

- Căn trái mọi nội dung đọc. Căn giữa chỉ cho màn trống và màn "Đã lên lịch xoá".
- Lưới 8 px chỉ hiện qua thước vạch O4, không phủ cả trang.

#### 3.5.1 Hệ bố cục chung (vòng 8, thay lề 48 px và các tỉ lệ 46/54, 7/5, 50/50 ở trên)

Sếp nhận xét bố cục loạn vì vùng to vùng nhỏ không theo luật. Đo ở 1440×900 và 1920×1080 trước khi sửa:

| Chỗ lệch (trước vòng 8) | 1440 | 1920 |
|---|---|---|
| Lề trái của tiêu đề section | 136 px ở hầu hết section, 120 px ở Cảm xúc (lề 48 thay vì 64) | 136 / 120 px, không lớn theo màn |
| Cột phải bắt đầu ở | 693 (hero 46/54), 749 (Giới thiệu 7/5), 787 (Dấu ấn), 748 (band 50/50) | 913 / 1029 / 1067 / 987 |
| Cỡ tiêu đề section | 86 px (Trí nhớ, Dấu ấn), 72 px (h1 Giới thiệu), 40 px (band), **24 px (Cảm xúc)** | 88 / 72 / 40 / 24 |
| Chiều cao vùng 3D | 100dvh (hero, Trí nhớ), 86dvh = 772 px (Dấu ấn), **80dvh = 718 px, canvas 789 px rộng (Cảm xúc)** | 1076 / 926 / 862 |
| Lề trên của section | 96 (mở đầu Giới thiệu), 64 (khả năng), 48 (Cảm xúc), 0 (sân khấu) | như trên |

Một hệ duy nhất cho mọi trang:

- **Lưới 12 cột** trong vùng nội dung (sau rail 72 px): lề trang `--page-margin = clamp(16px, 4.444vw, 96px)` (64 px ở
  1440, 85 px ở 1920, 17 px ở 375), khe cột `--grid-gap = clamp(16px, 1.667vw, 32px)` (24 ở 1440, 32 ở 1920). Mobile
  dưới 768 px còn 4 cột. Class `.l-grid`.
- **Hai cột cố định cho mọi section kể chuyện:** cột đọc 1–7 (tiêu đề, đoạn dẫn) và cột thông tin 9–12 (mục lục, bước,
  đoạn dẫn phụ, cột thông tin của sân khấu). Cột 8 để trống làm khoảng thở. Vùng tràn mép (sân khấu, khối màu) chiếm
  cột 1–8 và bù lề âm để chạm rail; nhãn bên trong vẫn đứng ở lề trang. Sau vòng 8, mọi tiêu đề bắt đầu ở x = 136 (1440)
  và 157 (1920), mọi cột phải ở x = 966 và 1284.
- **Sân khấu** (`.l-stage`): cao tối thiểu `100svh`, nền tối, chữ `--stage-ink`; tiêu đề nhỏ-trên-lớn ở góc trên trái
  (`StageHead`, cột 1–6, cách mép trên 64 px), cột thông tin bên phải (`StageInfo`, cột 9–12, căn giữa dọc). Hero,
  Trí nhớ, Dấu ấn, Cảm xúc đều cao đúng một khung nhìn (896–900 px ở 1440, 1076–1080 ở 1920).
- **Thang chữ tiêu đề:** `--text-section = clamp(48px, 6vw, 88px)` cho mọi h1/h2 section kể chuyện (kể cả h1 Giới
  thiệu); `--text-3xl` 56 px cho tên lớn trong cột thông tin; `--text-2xl` 40 px cho tiêu đề phụ (band); hero giữ
  `--text-hero`.
- **Nhịp dọc:** section bắt đầu cách 64 px (`--space-8`), mở đầu trang 96 px; khoảng giữa nhóm 24–32 như mục 3.3.
- **Trang công cụ** (Trò chuyện, Tài khoản) giữ vùng có tên ở bảng trên; Tài khoản dùng lề trang và nhịp 64 px như sân
  khấu; khung Chisa trong panel ngữ cảnh dùng nền sân khấu chung.

#### 3.5.2 Nền sân khấu (vòng 8, Sếp 26/12, ngoại lệ của NM12)

Sếp muốn nền sân khấu có gradient đỏ nhẹ ở góc, theo cách Endfield đặt model trên sân khấu tối có ánh sáng màu. Một token
`--stage-bg` dùng cho mọi sân khấu 3D (Cảm xúc, Dấu ấn, Trí nhớ, khung Chisa ở trang Trò chuyện):

- Đáy là `--stage-0`.
- Đỏ Chisa từ **góc dưới trái**: `radial-gradient(115% 95% at 0% 100%)`, `oklch(65.5% .225 18 / .16)` (đúng tông
  `--stage-thread` #FF3B53), tắt ở 64 %. Chọn góc dưới trái vì nó đối diện cả tiêu đề (trên trái, ở xa theo chiều dọc)
  lẫn cột thông tin (phải): ánh đỏ rọi lên thân Chisa như đèn sàn mà không nằm sau chữ đọc, nên tương phản chữ không đổi.
- Lạnh rất nhẹ từ góc trên phải: `oklch(55% .17 277 / .07)` (tông tím của lõi cắt không gian), tắt ở 60 %, để góc đối
  diện không phẳng. **Bỏ từ 27/12** (Sếp: "spam gradient"): mặc định `--stage-cool` trong suốt, chỉ còn một góc đỏ;
  `?bg=b` giữ lớp lạnh để so sánh (mục 3.5.3).
- Nhiễu `feTurbulence` 160 px, alpha 6 %, phủ trên cùng để dải 8-bit không thành vân.
- Cắt không gian ở Giới thiệu vẽ trên canvas trong suốt (`transparent: true`), nét cộng sáng cộng lên nền này; ở `/clear`
  và thẻ khả năng vẫn nền đặc.
- Tương phản: chữ phụ `--stage-ink-muted` trên điểm đỏ nhất (≈ rgb 60 25 29) là 6,7:1; chữ chính trên mọi điểm của nền
  trên 14:1. Chữ không bao giờ nằm trên model; nút đặt lại góc nhìn nằm trên model nên có nền `--stage-0`.

#### 3.5.3 Nền trang và tách vùng (Sếp 27/12)

Sếp báo hai việc: trang Giới thiệu chế độ sáng không nhận ra là sáng (đo được: ba sân khấu đen tràn mép chiếm khoảng 92 %
chiều cao trang, phần giấy trắng chỉ còn đoạn mở đầu), và giao diện thừa rất nhiều đường kẻ giữa các vùng. Hệ nền mới:

- **Phương án A (mặc định): giấy và khối media.** Trang là giấy (`--surface-0` #FFF ở sáng, #000 ở tối). Mỗi sân khấu 3D là
  một khối media đặt trong lưới, cách lề trang, như khối ảnh/video lớn của Endfield; chữ của section nằm trên giấy cạnh khối,
  không đè lên sân khấu. Trí nhớ: khối cột 1-8 dính khi cuộn (cách mép trên/dưới `--space-5`), bước ở cột 9-12. Dấu ấn: khối
  cột 1-8, tiêu đề, bộ chuyển, đoạn chữ, công tắc ở cột 9-12. Cảm xúc: thông tin cột 1-4, khối cột 5-12. Điện thoại: khối
  tràn mép như cũ, chữ ở dưới trên giấy.
- Khối nổi bằng `--elev-2` ở sáng; ở tối bóng đen không thấy trên nền đen nên khối nổi bằng bậc tông (`--stage-0` #0F0A0B
  trên #000). Khối là hình chữ nhật thẳng, không `clip-path` (cắt sẽ mất bóng).
- Gradient duy nhất là góc đỏ của sân khấu (NM12); bỏ lớp lạnh ở góc đối diện; trang và vùng chữ không có gradient.
- Các section cách nhau bằng khoảng trắng (`--space-8`), không đường kẻ.
- **Phương án B (`?bg=b`):** giữ sân khấu tràn mép của vòng 9 (chữ đè trên sân khấu, có lớp mờ), chỉ bỏ đường kẻ. Đã cân
  nhắc thêm phương án "sân khấu sáng" (nền sân khấu màu giấy) nhưng loại: hạt và cắt không gian vẽ bằng blend cộng sáng,
  chỉ đọc được trên nền đen; đổi sang blend thường phải viết lại hai shader và mất chất "ánh sáng" của vật liệu.

Tách vùng ở mọi trang (Trang chủ, Giới thiệu, Trò chuyện, Tài khoản), học từ Endfield (gần như không có đường kẻ; tách
bằng khoảng trắng, bậc tông và khối media lớn):

- Bỏ mọi đường kẻ chỉ để ngăn vùng: viền rail, viền thanh trên điện thoại, viền giữa các section, viền giữa ba cột chat,
  viền đầu cột chat và trên ô nhập, đường kẻ dưới nhãn lượt chat và trên "Tư liệu gốc", viền giữa các thẻ khả năng, viền cột
  menu Tài khoản và dòng cài đặt, đường kẻ trong khối Quyền riêng tư. Token `--rule` bị xoá.
- Thay bằng: khoảng trắng; bậc tông `--surface-1` (sáng #F5F5F5, tối #0F0A0B) cho cột phụ (danh sách chat, panel ngữ cảnh,
  menu Tài khoản, dải Discord, chân trang, thẻ dẫn đầu); `--surface-raised` + `--elev-1` cho rail và thanh trên điện thoại;
  `--elev-2` cho khối media.
- Đường kẻ còn giữ vì mang nghĩa: vòng focus, viền ô nhập và nút (≥ 3:1, ô nhập vẫn đọc là ô nhập), sợi chỉ đỏ của dòng thời
  gian chat và thanh tiến độ bước, vạch mực câu người dùng, thanh số liệu, viền viên thuốc của bộ chuyển (control), đường
  chỉ của mục lục ở phần mở đầu (đó là màn mở đầu "căng chỉ", mục 10.12), thước và dòng số liệu bên trong sân khấu Trí nhớ.

### 3.6 Bán kính, viền, cao độ

| Token | Giá trị | Vai trò |
|---|---|---|
| `--radius-0` | 0 | Khung cấu trúc |
| `--radius-control` | 2 px | Ô nhập, nút, công tắc |
| `--chamfer-sm` | 10 px | Mũi khâu, nút nhỏ trong hộp thoại |
| `--chamfer-lg` | 16 px | Hộp thoại, sheet |
| `--cut` | 64 px | Khối màu O7 tràn mép, đường ráp chéo giữa hai vùng (O3) |
| `--rail` | 72 px | Bề rộng rail |
| `--radius-round` | 50 % | Không dùng ở vòng 3 (avatar là dấu O8 trong ô vuông) |
| `--border-1` | 1 px | Đường kẻ |
| `--border-control` | 1 px `--line` | Viền control (≥ 3:1) |
| `--elev-0` | không bóng, không viền | Panel phẳng, tách bằng bậc tông |
| `--surface-raised` | sáng #FFFFFF; tối #0F0A0B | Bề mặt nổi trên trang (rail, thanh trên điện thoại) |
| `--elev-1` | sáng `0 1px 3px rgb(25 25 25 / .06), 0 4px 18px rgb(25 25 25 / .06)`; tối `none` (bậc tông) | Rail, thanh trên, panel nổi (27/12) |
| `--elev-2` | sáng `0 2px 6px rgb(25 25 25 / .06), 0 28px 60px -24px rgb(25 25 25 / .32)`; tối `none` (bậc tông) | Khối media sân khấu 3D, hộp thoại, sheet (27/12) |

Góc vát làm bằng `clip-path: polygon(…)` qua một lớp tiện ích `.u-chamfer-sm` / `.u-chamfer-lg`; viền của vật thể vát
vẽ bằng `::before` để không bị cắt.

### 3.7 Chuyển động

| Token | Giá trị | Dùng cho |
|---|---|---|
| `--dur-1` | 100 ms | Phản hồi nhỏ: nhấn nút, đổi màu hover |
| `--dur-2` | 200 ms | Đổi trạng thái: mở rộng bước, hiện tooltip, toast vào |
| `--dur-3` | 320 ms | Vào của panel, hộp thoại, sheet, cắt chỉ |
| `--dur-exit` | 0,75 × thời lượng vào | Ra luôn ngắn hơn vào |
| `--ease-out` | `cubic-bezier(0.2, 0.8, 0.2, 1)` | Vào |
| `--ease-in` | `cubic-bezier(0.5, 0, 0.75, 0)` | Ra |
| `--ease-cut` | `cubic-bezier(0.9, 0, 0.3, 1)` | Cắt chỉ, quét khối (nén rồi bung) |

Mọi chuyển tiếp UI ≤ 400 ms (A2). Không dùng `linear` cho chuyển động không gian. Chi tiết ở mục 7.

### 3.8 Z-index

`--z-base` 0 · `--z-sticky` 10 (header, composer) · `--z-drawer` 20 · `--z-dialog` 30 · `--z-toast` 40.

## 4. Thuật ngữ và quy tắc chữ

Một khái niệm một tên (W3). Đặt dấu kiểu "oá, oè, uỳ" (ví dụ **xoá**, **hoà**) cho toàn bộ chrome, khớp tài liệu dự án.

| Dùng | Không dùng | Nghĩa |
|---|---|---|
| cuộc trò chuyện | đoạn hội thoại, thread, session | Một chuỗi lượt hỏi–đáp |
| ký ức | bộ nhớ, memory | Những gì `/clear` xoá: ký ức, cuộc trò chuyện, cảm xúc (P-5) |
| trí nhớ dài hạn | long-term memory | Tính năng ghi nhớ lâu dài có công tắc |
| nguồn | citation, trích dẫn | Tài liệu Chisa đã tra; số trong ngoặc là "nguồn 3" |
| bậc nguồn | tier | Tư liệu gốc, Dữ liệu game, … (giữ nhãn `TIER_LABELS`) |
| phiên vãng lai | guest, anonymous | Dùng khi chưa đăng nhập |
| tài khoản | account | |
| phương thức đăng nhập | login methods | |
| tải dữ liệu | export, xuất dữ liệu (ở chrome) | P-2. Trong tài liệu kỹ thuật vẫn gọi "xuất dữ liệu" |
| xoá tài khoản | delete account | P-1 |
| huỷ xoá | cancel deletion | |
| xác thực lại | reauth, step-up | |

Quy tắc chữ (chi tiết ở mục 11):

- Chrome UI không có "!" (W2), không có emoji (W1), không trộn tiếng Anh (W4) trừ tên riêng: Google, Discord, Chisa,
  TOTP, CSV, JSONL, ZIP.
- Lời Chisa (persona) giữ nguyên chữ (W6).
- Hành động giữ tên suốt luồng: nút "Xoá cuộc trò chuyện" → thông báo "Đã xoá cuộc trò chuyện".

## 5. Danh mục component

Mọi component đi qua token, không dùng class Bootstrap (bỏ Bootstrap, `tech.md` mục 2.2). Mỗi component tự lo đủ trạng
thái mặc định, hover (chỉ khi `any-hover`), focus, đang chạy, vô hiệu, lỗi.

### 5.1 Nền tảng

| Component | Biến thể / trạng thái | Truy cập |
|---|---|---|
| `Button` | `primary` (nền `--thread`), `secondary` (viền `--line`), `ghost`, `danger` (viền `--thread` + sọc chéo + icon kéo); cỡ `md` 40 px, `sm` 32 px; `busy` giữ nguyên bề rộng, chữ "Đang …" | `<button>`; `aria-busy` khi chạy |
| `IconButton` | 40 × 40 (mobile 44 × 44) | `aria-label` bắt buộc (S5) |
| `TextField`, `PasswordField` | nhãn trên, gợi ý dưới, lỗi dưới (icon + chữ) | `<label for>`, `aria-describedby`, `aria-invalid` |
| `Checkbox`, `Switch` | | `<input type=checkbox>`, `role="switch"` cho Switch |
| `Select` | native `<select>` có style | |
| `Dialog` | `md` 480, `lg` 720, `split` 960 (đăng nhập desktop) | `<dialog>` native: bẫy focus, Esc, trả focus |
| `ConfirmDialog` | thường / phá huỷ | Nút huỷ được focus mặc định ở hộp phá huỷ |
| `Sheet` | bottom sheet mobile, kéo được, có nút đóng | `<dialog>`; kéo chỉ là phụ, nút đóng là chính |
| `Drawer` | trái (danh sách), phải (cảm xúc) | `<dialog>` khi là overlay; `<aside>` khi cố định |
| `StatusRegion` | toast góc dưới (desktop), dưới header (mobile) | `role="status"` hoặc `role="alert"` (X5) |
| `InlineAlert` | info / ok / warn / danger | icon + chữ, không chỉ màu |
| `Tooltip` | chỉ cho icon và mã; hiện khi hover lẫn focus | `aria-describedby` |
| `Skeleton` | chỉ dạng "dòng log" khớp bố cục thật | `aria-hidden`, kèm chữ ẩn "Đang tải" |
| `ProgressBar` | xác định (có %) và không xác định | `role="progressbar"` |
| `ChisaMark` | Chỗ avatar 32 / 40 px: dấu O8 SVG trong ô vuông; khi Sếp gửi ảnh thì đổi thành WebP tĩnh, cùng cỡ | `aria-hidden` khi tên "Chisa" có ở chữ cạnh bên; nếu đứng một mình `role="img"` + "Chisa" |
| `KeyValueList` | dày | `<dl>` |
| `Table` | dày, sticky header, cuộn ngang trong khung trên mobile | `<table>` có `<caption>` |
| `Pagination` | Trang trước / sau + "Trang 2" | |
| `EmptyState` | icon nét, câu giải thích, một nút hành động | |
| `ErrorState` | điều gì hỏng + nút "Thử lại" | `role="alert"` |

### 5.2 Chat

| Component | Mô tả |
|---|---|
| `AppShell` | Grid vùng (3.5), link "Bỏ qua tới ô nhắn" đầu trang, landmark `header`/`nav`/`main`/`aside` |
| `ConversationList` | Nút "Cuộc trò chuyện mới", danh sách `<ul>`; mỗi mục là `<button>` (mở) + `IconButton` "Xoá cuộc trò chuyện"; đủ 4 trạng thái (mục 9) |
| `Rail` | Bản thu gọn của danh sách: icon mới, icon danh sách, icon tài khoản; mở rộng thành ngăn kéo khi bấm, khi focus bàn phím, và khi rê chuột (chỉ `any-hover`) |
| `ThreadGutter` | Cột 32 px vẽ sợi chỉ, mũi khâu, vạch đo; SVG, `aria-hidden` |
| `ChatLog` | `role="log"`, `aria-live="polite"` chỉ cho câu trả lời đã xong (tránh đọc từng token) |
| `MessageUser` | Chữ căn phải, đậm 600, treo trên một vạch mực 2 px ở mép phải; không nền, không bong bóng |
| `MessageChisa` | Không hộp: chữ đặt thẳng trên nền, mở đầu bằng đường kẻ `--line` chạy hết cột và nhãn dữ liệu đặt trên đường kẻ; gồm: `StepTimeline` gập, nội dung markdown có `CitationPill`, caption tâm trạng, `EntityImage`, `SourceList`; nhãn dữ liệu trên sợi chỉ: thời gian, số nguồn |
| `StreamingMessage` | Như trên khi đang chạy; nội dung lớn dần; đầu sợi chỉ kéo dài; không có dấu nháy nhấp nháy |
| `StepTimeline` | Đang chạy: danh sách bước mở; xong: một dòng "Đã tra 5 nguồn trong 3,2 giây" bấm để mở. Giữ logic `steps.js` |
| `CitationPill` | Số nguồn trong câu, `<button>` 24 × 24 tối thiểu; xem trước khi hover/focus; mở `CitationDialog` khi bấm |
| `CitationDialog` | `Dialog md`: tiêu đề, mục, bậc nguồn, trích đoạn, ảnh, link nguồn |
| `SourceList` | Nhóm theo bậc nguồn; mỗi nguồn là một hàng dày (số, tiêu đề, mục, tên miền), không phải lưới thẻ |
| `TierBadge` | Nhãn chữ có viền, không màu cầu vồng; bậc "không phải tư liệu gốc" thêm icon cảnh báo |
| `EntityImage` | Khung tỉ lệ cố định (không xô bố cục), chú thích nguồn |
| `SystemLine` | Dòng hệ thống trong log (thông báo đổi chế độ, kết quả `/clear`), chữ `--ink-muted`, icon thông tin |
| `Composer` | Ô nhập nhiều dòng (tối đa 8 dòng), nút gửi `IconButton` "Gửi tin nhắn", gợi ý dưới; `Enter` gửi, `Shift+Enter` xuống dòng; khi đang trả lời: nút thành "Đang trả lời" vô hiệu (API chưa có huỷ lượt) |
| `TurnstileSlot` | Chỗ cho widget Cloudflare khi cần xác minh người thật; có chữ giải thích |

### 5.3 Ngữ cảnh và tài khoản

| Component | Mô tả |
|---|---|
| `ContextPanel` | Panel phải: `ResonanceScene` (3D) trên cùng, `MoodCaption`, `EmotionMeter` |
| `EmotionMeter` | 8 hàng: icon nét, nhãn, thanh ngang một sắc, số % dạng bảng; thanh vừa đổi có vạch `--thread` ở giá trị cũ để thấy hướng thay đổi |
| `MoodCaption` | Câu tâm trạng của Chisa (persona, giữ nguyên chữ), khung trích dẫn có vạch chỉ |
| `AccountPage` | Trang `/tai-khoan` có 5 mục con: Hồ sơ, Phương thức đăng nhập, Trí nhớ dài hạn, Quyền riêng tư, Giao diện (mục 6.11). Thay cho 4 modal rời hiện nay |
| `AuthDialog` | `split` trên desktop (panel tối 3D trái, form phải), `md` trên tablet, toàn màn trên mobile; mọi chế độ của `AuthModal` hiện tại |
| `ProviderButton` | Google theo màu trung tính, Discord theo màu thương hiệu (giữ quy tắc brand hiện tại) |
| `ExportPanel` | Trạng thái tải dữ liệu (mục 8.4) |
| `DeleteAccountDialog` | Luồng xoá tài khoản (mục 8.5) |
| `PendingDeletionDialog` | Khi đăng nhập nhận 409 (mục 8.6) |
| `ScheduledDeletionPage` | Màn sau khi gửi yêu cầu xoá (mục 8.5) |

### 5.4 Admin

`AdminShell` (header + nội dung 960 px), `AdminLoginForm`, `MfaEnrollment` (có mã QR, câu hỏi Q9), `RecoveryCodes`,
`StepUpDialog` (thay form chèn đầu trang bằng `Dialog`), `RoleManager`, `AuditTable`, `AuditFilters`,
`AuditExportForm`, `AuditActivityStrip` (tuỳ chọn, mục 6.5).

### 5.5 3D

| Component | Mô tả |
|---|---|
| `SceneSlot` | Bọc mọi cảnh 3D: giữ chỗ đúng kích thước, hiện phương án 2D ngay, nạp lười chunk của cảnh khi vùng sắp vào khung nhìn, thay 2D bằng canvas khi cảnh sẵn sàng và đủ điều kiện (mục 10.4) |
| `SceneHost` | Một renderer WebGL2 và **một** canvas dùng chung cho cả app; cảnh mới mượn canvas, cảnh cũ nhả (`tech.md` mục 2.6) |
| `ScrollScene` | Cảnh 3D điều khiển bằng vị trí cuộn: nhận `progress ∈ [0,1]` và `step` từ `ScrollSteps`, chỉ vẽ lại khi giá trị đổi |

### 5.6 Khung site, section và hoa văn

| Component | Mô tả | Truy cập |
|---|---|---|
| `SiteShell` | Rail + vùng nội dung + `StatusRegion`; đọc registry để vẽ điều hướng | landmark `nav`, `main`; link "Bỏ qua tới nội dung" |
| `Rail` | Dấu O8 trên cùng; một `RailLink` cho mỗi trang có `nav: true` trong registry; `SectionGauge` của trang hiện tại; nút đổi chế độ màu dưới cùng | `nav aria-label="Các trang"` |
| `RailLink` | Icon 22 px trong ô 48 px; nhãn hiện khi hover và focus; trang đang mở có sợi chỉ O1 dọc mép trái | `aria-current="page"`; tên truy cập là nhãn trang |
| `MobileBar` | 56 px: nút menu, dấu O8 + tên trang, thanh tiến độ cuộn 2 px (O1) ở mép dưới | nút menu `aria-expanded` |
| `SectionGauge` | Cột mũi khâu O2, mỗi section một mũi; section đang xem là mũi đặc; dưới là "2/3" | `aria-label="Vị trí trong trang"`; chữ "Phần 2 trên 3" ẩn trực quan |
| `ScrollPage` | Trang cuộn ghép từ danh sách `SectionModule` (mục 6.6); theo dõi section đang xem bằng IntersectionObserver (dải giữa khung nhìn) | mỗi section là `section aria-labelledby` |
| `SectionHead` | Tiêu đề h2 cỡ lớn (`clamp(3rem, 6vw, 5.5rem)`) đặt trên nền, đoạn dẫn căn đáy ở cột phải; section bắt đầu bằng đường kẻ `--line` tràn mép (vòng 3 bỏ kiểu "tiêu đề + đường kẻ tới mép phải") | tiêu đề thật, không eyebrow |
| `DatumLock` | Khoá tiêu đề với một số thật bằng thước O4: thước chạy từ lề tới số, số ở cỡ `--text-xl` font hiển thị (ví dụ "365 ngày") | thước `aria-hidden`; số có trong đoạn chữ hoặc `FactList` |
| `ColourBlock` | Khối màu O7 có vết cắt O3; nhận `cut="tl|tr|bl|br"` | chữ trong khối dùng `--on-block` |
| `CutEdge` | Mép trên chéo của section (O3) | `aria-hidden` |
| `Ruler` | Thước vạch O4 ngang/dọc; `value` tô phần đã qua bằng `--block-thread` hoặc `--accent` | `aria-hidden`; số liệu đọc ở chỗ khác |
| `Stitch` | Mũi khâu O2 `filled | open` | `aria-hidden` |
| `ResonanceWave` | Sóng O5 vẽ từ dữ liệu | `aria-hidden` |
| `KnotMark` | Dấu O8 | `role="img"` + "Chisa" khi đứng một mình |
| `FactList` | Khoá–giá trị trên khối màu, mỗi mục đặt tại một vạch của thước O4 (có đường dẫn ngắn tới thước) hoặc nằm dưới một đường kẻ ngang; không thành ô thống kê | `<dl>` |
| `ScrollSteps` | Danh sách bước của showcase; mỗi bước có "Bước n/N", tiêu đề, đoạn chữ; bước đang xem có mũi khâu đặc | `aria-current="step"` |
| `StageSection` | Section cao tối thiểu `100svh`, nền `--stage-bg` (mục 3.5.2), lưới 12 cột; canvas 3D phủ kín cả section phía sau chữ | `section aria-labelledby` |
| `StageHead` | Tiêu đề nhỏ-trên-lớn ở cột 1–6, cách mép trên 64 px: dòng nhỏ `--text-sm` màu phụ, h2 `--text-section` | h2 thật; dòng nhỏ là chữ thường, không chip |
| `StageInfo` | Cột thông tin 9–12 căn giữa dọc: nhãn nhỏ, tên lớn `--text-3xl`, dòng phụ, `StagePager`, hàng gạch tiến độ, đoạn mô tả dưới một đường kẻ | tên lớn `aria-live="polite"` |
| `StagePager` | Viên thuốc viền mảnh 44 px cao: nút trước, "n/N", nút sau (control duy nhất có khung trên sân khấu, Q22); hàng gạch 32×2 px bên dưới, gạch hiện tại `--stage-thread` | `role="group"`, nút có tên "Bước trước"/"Bước sau"; hàng gạch `aria-hidden` |
| `ResonanceRing` | Vòng cộng hưởng quanh model (thay thước O4 uốn tròn mà Sếp không duyệt): sợi chỉ đỏ `--stage-thread` 1,25 px thành một sóng tần số khép kín, trên một vòng tròn mờ `--stage-ink` 12 %. Mỗi chiều cảm xúc trội có một tần số riêng (buồn 4 sóng, dễ chịu 5, tin tưởng 6, gắn bó 7, ngại 8, vui 9, tò mò 11, bực 15; bình thản 3), biên độ theo cường độ chiều đó (tối đa 5 % bán kính). Đứng yên khi tâm trạng không đổi (NM14); khi đổi, sóng cũ chuyển sang sóng mới trong 1,6 s và một gợn chạy một lần quanh vòng từ đỉnh. Giảm chuyển động: đổi tức thì. Không chạm cột thông tin, không đóng khung chữ | `aria-hidden`; `wave-ring.js` (5 test) |
| `ComingSoonSlot` | Vùng giữ chỗ cho module chưa mở trên nền `--surface-1` (không viền đứt): "Chưa mở" có mũi khâu rỗng, danh sách điều sẽ có treo trên một sợi chỉ đứt nét dọc | không có nút giả |

### 5.7 Bộ bước (Sếp 27/12)

Một component cho mọi chuỗi "‹ n/N ›": chuỗi mẫu ở Cảm xúc và bộ chuyển model ở Dấu ấn (trước đó Dấu ấn dùng hai nút vuông
và tên to, khác hẳn). Cấu trúc: viên thuốc viền mảnh (control khung duy nhất) chứa nút trước, vị trí `n/N` (n đậm, /N mờ),
nút sau; dưới là một gạch 2 px cho mỗi bước (đang xem màu nhấn, đã qua màu mờ, chưa tới 30 %); dưới cùng là nhãn nhỏ
(`--text-xs`, đậm, màu mờ) cho tên bước hoặc tên model. Màu lấy từ `--stepper-*`: mực trang mặc định, mực sân khấu khi nằm
trên sân khấu. CSS `.stepper` ở `proto.css`, logic `stepper.js` (`stepperView` thuần, 3 test).

## 6. Kiến trúc thông tin, trang và trạng thái

Đọc theo thứ tự: sitemap và registry (6.6), khung site (6.7), rồi từng trang: Trang chủ (6.8), Giới thiệu (6.9),
Trò chuyện (6.1 tới 6.4), Discord (6.10), Tài khoản (6.11), Admin (6.5). Các mục 6.1 tới 6.5 giữ số cũ để tham chiếu
từ vòng 1 không gãy.

Ký hiệu trong khung ASCII: `│` sợi chỉ, `◆` mũi khâu, `◇` mũi khâu rỗng, `▓` khối màu.

### 6.1 Trò chuyện (desktop ≥ 1280)

Route `/tro-chuyen` và `/tro-chuyen/:conversationId`. Trang công cụ: không hero, không cảnh cuộn. Bản sắc đến từ sợi
chỉ, mũi khâu và khối màu duy nhất là panel cảm xúc.

```
┌────┬──────────────┬─────────────────────────────────────────┬────────────────────┐
│ O8 │ Trò chuyện   │ Hỏi về Rover                     3 lượt │▓ Cảm xúc của Chisa▓│
│    │[+ Cuộc trò   │─────────────────────────────────────────│▓  (cuộn chỉ 3D /  ▓│
│ ⌂  │  chuyện mới] │ │                    Câu hỏi người dùng │▓   vòng cung 2D)  ▓│
│ ⬡  │ Gần đây      │ ◆ 3,2 s  4 nguồn                        │▓        Sau lượt 3▓│
│▌✉  │▌Hỏi về Rover✂│ │ ┌◸ Câu trả lời, có [1] [2] ─────────┐ │╲───────────────────│
│ ▭  │ Trà chiều  ✂ │ │ │ › Đã tra 4 nguồn trong 3,2 giây    │ │ │ Câu tâm trạng    │
│ ◯  │ …            │ │ │ Tư liệu gốc: 1, 2. Wiki: 3, 4      │ │ Tin tưởng ▬▬▬  62 │
│    │              │ │ └─────────────────────────────────◿─┘ │ Gắn bó    ▬▬   41 │
│ ◆  │              │ ◇ Chisa đang trả lời                    │ …                 │
│2/5 │              │ ┆ (nét đứt kéo dài theo token)          │                   │
│ ◐  │              │ [ Nhắn cho Chisa…                 ] [➤] │                   │
│    │              │ Enter để gửi  Shift+Enter xuống dòng    │                   │
└────┴──────────────┴─────────────────────────────────────────┴────────────────────┘
```

- Rail của site vẫn ở trái (đi trang khác không cần rời chat). Gauge ở rail không hiện trên trang công cụ.
- Danh sách: tiêu đề trang "Trò chuyện" (h1), nút chính "Cuộc trò chuyện mới", nhóm "Gần đây"; mục đang mở có sợi chỉ ở
  mép trái; mỗi mục có nút kéo (icon `scissors`) "Xoá cuộc trò chuyện …".
- Header cột chat: tên cuộc trò chuyện (h2), số lượt (dữ liệu thật).
- Panel cảm xúc: khối màu O7 cắt góc dưới trái, chứa `ResonanceScene` và nhãn "Sau lượt n"; dưới khối là câu tâm trạng
  (giữ nguyên chữ, bỏ emoji đầu câu theo Q4) và `EmotionMeter`.
- Gợi ý dưới ô nhập là phím tắt thật và link "Quyền riêng tư"; các mục cách nhau bằng khoảng trắng, không dùng `·`.
- Vòng 3: câu trả lời không còn khung vát nền `--surface-1` như sơ đồ trên. Mỗi lượt của Chisa bắt đầu bằng nhãn dữ liệu
  ("Lời chào", "3,2 s  4 nguồn", "Chisa đang trả lời") trên một đường kẻ chạy hết cột, chữ nằm thẳng trên nền; câu của
  người dùng căn phải, đậm, treo trên vạch mực 2 px. Mục đang mở ở danh sách chỉ có sợi chỉ và chữ đậm, không nền.
- 27/12 (Sếp): cột tin nhắn (tối đa 760 px, gồm sợi chỉ) **căn giữa** cột giữa, giữa danh sách và panel Chisa; ô nhập, gợi
  ý phím và tiêu đề cuộc trò chuyện dùng đúng mép cột đó (`--chat-col`). Độ dài dòng giữ 68ch cho câu trả lời, 60ch cho câu
  người dùng. Điện thoại không đổi (cột chiếm hết bề rộng). Nhãn lượt không còn đường kẻ bên dưới, ba cột không còn viền
  ngăn (mục 3.5.3).

### 6.2 Trò chuyện (mobile < 768)

```
┌──────────────────────────────┐
│ ☰      O8 Chisa           ∿  │  top 56: danh sách (sheet trái) / cảm xúc (sheet dưới)
├──────────────────────────────┤
│ Hỏi về Rover          3 lượt │
│ │          Câu hỏi người dùng│
│ ◆ 3,2 s  4 nguồn             │
│ │┌◸ Câu trả lời ──────────┐  │
│ ││ …                       │  │
│ │└──────────────────────◿─┘  │
├──────────────────────────────┤
│ [ Nhắn cho Chisa…      ] [➤] │  composer dính đáy, tôn trọng safe-area
│ /clear để xoá ký ức  Quyền…  │  ẩn gợi ý Enter trên thiết bị cảm ứng
└──────────────────────────────┘
```

- Sợi chỉ thu còn cột 28 px. Bàn phím ảo mở thì composer nằm trên bàn phím (`interactive-widget=resizes-content`).
- Nút icon 44 × 44. Rail site nằm trong ngăn kéo của nút ☰ (phần trên là các trang, phần dưới là danh sách cuộc trò
  chuyện).
- Không có 3D trong luồng chat mobile; sheet cảm xúc có 3D nếu đủ điều kiện (10.4), không thì 2D.

### 6.3 Trạng thái của chat

| Trạng thái | Hiển thị | Ghi chú |
|---|---|---|
| Đang tải lịch sử (< 1 s) | Không hiện gì (S2) | |
| Đang tải lịch sử (≥ 1 s) | Skeleton 3 "dòng log" khớp bố cục lượt hỏi–đáp; sợi chỉ vẽ nét đứt | `aria-busy` trên `ChatLog` |
| Lỗi tải lịch sử | `ErrorState`: "Không tải được cuộc trò chuyện này. Kiểm tra kết nối rồi thử lại." + "Thử lại" | Không hiện lời chào giả như hiện nay |
| Cuộc trò chuyện mới (trống) | Màn trống: `ResonanceScene` lớn (desktop/tablet), lời chào của Chisa (giữ nguyên chữ `GREETING`), 0 gợi ý giả | Lời chào là tin nhắn của Chisa, nằm trên sợi chỉ |
| Chưa có phiên (đang lập phiên) | Composer vô hiệu, gợi ý "Đang kết nối…" | Hiện chỉ khi > 1 s |
| Đang chạy bước truy xuất | `StepTimeline` mở, mũi khâu phụ hiện theo `agent.step` | `aria-live="polite"` chỉ đọc bước mới |
| Đang nhận token | `StreamingMessage`, đầu sợi chỉ kéo dài | Không đọc từng token |
| Xong | Mũi khâu đặc, nhãn thời gian và số nguồn; `StepTimeline` gập | Đọc một lần câu trả lời đầy đủ |
| Đổi chế độ (`turn.started.notice`) | `SystemLine` với câu của server | |
| Lượt lỗi (`turn.failed`) | Mũi khâu rỗng, nội dung là câu server trả về (giọng Chisa) | |
| Lỗi mạng khi gửi | Mũi khâu rỗng, `InlineAlert` dưới tin của người dùng: "Chưa gửi được. Kiểm tra kết nối rồi bấm Gửi lại." + "Gửi lại" | Câu Chisa hiện nay "(Lỗi kết nối) Xin lỗi Senpai…" là persona; giữ hay thay: Q5 |
| Cần xác minh người thật | `TurnstileSlot` trong composer, giải thích ngắn; tin chưa gửi được giữ trong ô | Giữ `CHAT_HUMAN_CHECK_MESSAGE` |
| Phiên đăng nhập hết hạn | `StatusRegion` cảnh báo: "Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục với tài khoản." + "Đăng nhập" | |
| Mất mạng (`offline`) | Dải cảnh báo dưới header: "Mất kết nối mạng. Tin nhắn sẽ gửi được khi có mạng lại." | Gắn với sự kiện `online/offline` thật |
| `/clear` | Hộp xác nhận phá huỷ (8.3) → cắt chỉ → `SystemLine` kết quả | |

### 6.4 Panel cảm xúc

- `EmotionMeter` là nguồn sự thật: 8 hàng thanh ngang, cùng một sắc, sắp theo thứ tự cố định hiện có (Tin tưởng, Gắn bó,
  Ngại ngùng, Hiếu kỳ, Bình yên, Vui vẻ, Buồn bã, Khó chịu). Không sắp theo giá trị (giữ vị trí để mắt quen).
- Hình thức chọn theo skill `dataviz`: 8 độ lớn độc lập trên cùng thang 0–100 % là **thanh ngang có nhãn trực tiếp**,
  không phải radar (radar khó so độ dài và đổi hình khi đổi thứ tự trục). Không cần chú giải vì mỗi hàng có tên.
- Màu: thanh `--ink`, rãnh không tô (viền `--line` 1 px + vạch `--line-subtle`), vạch giá trị trước đó `--thread` 2 px (chỉ hiện 1,5 s sau khi đổi, rồi giữ
  tĩnh tới lượt sau; không nhấp nháy). Số luôn hiện, chữ dùng màu chữ, không dùng màu thanh.
- Có bảng tương đương cho trình đọc màn hình: mỗi hàng là `<meter>` có nhãn "Tin tưởng 62 %".
- `MoodCaption` hiện câu `emotion_caption` của server hoặc câu dự phòng ở `getEmotionStatusSummary` (giữ nguyên chữ).
  Emoji đầu câu: xem Q4.
- Trạng thái: chưa có dữ liệu (khách mới) → thanh rỗng và câu "Chisa chưa có số liệu cảm xúc cho phiên này."; lỗi tải →
  "Không tải được trạng thái cảm xúc." + "Thử lại".

### 6.5 Admin Console

Bề mặt sáng, mật độ dày, không 3D, không sợi chỉ (đây là màn vận hành, không phải giọng Chisa).

```
┌──────────────────────────────────────────────────────────┐
│ Admin Console                             [Đăng xuất]    │
├──────────────────────────────────────────────────────────┤
│ Vai trò Chía-con                                         │
│ [ ID tài khoản (UUID)            ] [Tra cứu]             │
│ Email  a***@…   Trạng thái  active   Liên kết  google    │
│ Lý do (bắt buộc) [                           ]           │
│ [Cấp Chía-con] [Thu hồi Chía-con ▨]                      │
├──────────────────────────────────────────────────────────┤
│ Audit                                                    │
│ action [   ] actor [   ] target [   ] từ [  ] đến [  ]   │
│ [Tìm] [Kiểm tra chuỗi băm]                               │
│ ▁▂▅▁▁▃▇▂  (hoạt động theo giờ của trang đang xem, tuỳ chọn)│
│ Seq │ Thời gian │ Actor │ Hành động │ Đối tượng │ Lý do  │
│ …                                                        │
│ [Trang trước] Trang 2 [Trang sau]                        │
│ Xuất audit (cần xác thực lại) …                          │
└──────────────────────────────────────────────────────────┘
```

| Màn / trạng thái | Yêu cầu |
|---|---|
| Đăng nhập Admin | Email, mật khẩu, mã TOTP / mã khôi phục; giữ câu hướng dẫn tài khoản mới |
| Đăng ký TOTP | Hiện **mã QR** của `provisioning_uri` cạnh URI (đang là nợ R3, Q9), ô 6 chữ số `inputmode=numeric` |
| Mã khôi phục | Danh sách số dạng bảng, nút "Sao chép tất cả", cảnh báo chỉ hiện một lần; nút "Tôi đã lưu các mã này" |
| Step-up | `StepUpDialog` modal (thay form chèn đầu trang), focus vào ô mã, Esc = huỷ |
| Tra cứu tài khoản: không thấy / lỗi | `InlineAlert` nêu mã lỗi server dễ hiểu |
| Audit: chưa tìm | Câu "Chọn bộ lọc rồi bấm Tìm." (không hiện bảng rỗng) |
| Audit: rỗng | "Không có dòng audit nào khớp bộ lọc." + "Xoá bộ lọc" |
| Audit: lỗi | `ErrorState` + "Thử lại" |
| Kiểm chuỗi băm | Kết quả ở `InlineAlert` ok/danger kèm số dòng đã kiểm |
| Xuất audit | Form; xong thì `StatusRegion` "Đã xuất audit." + trạng thái chuỗi băm |

`AuditActivityStrip` (tuỳ chọn, có thể bỏ ở PR đầu): biểu đồ cột một sắc đếm số dòng **của trang đang xem** theo giờ,
24 cột, có tooltip khi hover/focus và chú thích "50 dòng đang xem, không phải toàn bộ". Không có API thống kê, nên không
vẽ số liệu toàn cục. Nếu Sếp thấy không cần: bỏ (Q10).

### 6.6 Sitemap và registry trang

```
/                         Trang chủ            (trang kể chuyện)
├── /gioi-thieu           Giới thiệu           (trang kể chuyện, showcase 3D)
│     #tri-nho  #dan-nguon  #cam-xuc  #discord  (section, có trong mục lục)
├── /tro-chuyen           Trò chuyện           (trang công cụ; khách vào được)
│     /tro-chuyen/:conversationId
├── /discord              Discord              (module giữ chỗ, chưa có API)
├── /tai-khoan            Tài khoản            (cần đăng nhập; khách thấy lời mời đăng nhập)
│     /tai-khoan/ho-so
│     /tai-khoan/dang-nhap        Phương thức đăng nhập
│     /tai-khoan/tri-nho          Trí nhớ dài hạn
│     /tai-khoan/quyen-rieng-tu   Tải dữ liệu, xoá tài khoản
│     /tai-khoan/giao-dien        Chế độ màu, hiệu ứng 3D
├── /admin                Admin Console        (khu riêng, cùng hệ thiết kế, không có rail site)
├── /privacy.html         Thông báo quyền riêng tư (tệp tĩnh có sẵn, giữ nguyên)
└── *                     Không tìm thấy trang
```

- Slug tiếng Việt không dấu: dễ đọc, khớp ngôn ngữ giao diện. `/admin` giữ nguyên đường dẫn hiện tại.
- Caddy đã có `try_files {path} /index.html` cho mọi đường không phải `/api/*`, nên route phía client chạy được mà không
  sửa máy chủ. Vite dev server cũng trả `index.html` cho mọi đường.
- **Đích của luồng xác thực.** Máy chủ luôn đưa người dùng về gốc `/`: OAuth về `/?auth=…` hoặc `/?auth_error=…`
  (query), email về `/#verify-email=…` và `/#reset-password=…` (fragment), xoá tài khoản về
  `/#auth_error=account_pending_deletion&cancel_token=…&erase_after=…` (fragment). Vì vậy app đọc và xoá các tham số
  này **trước khi** router chạy (module `auth-landing`, `tech.md` mục 4.4), bất kể trang nào. Trước khi chuyển sang
  OAuth, app lưu route đang đứng vào `sessionStorage` (`chisa.returnTo`, chỉ đường dẫn nội bộ bắt đầu bằng `/`), rồi đưa
  người dùng về đó sau khi đọc xong kết quả. Không đổi API.
- **Registry.** Mỗi trang là một module khai báo một mục:

| Trường | Ý nghĩa | Ví dụ (Discord) |
|---|---|---|
| `id` | Khoá duy nhất | `discord` |
| `path` | Mẫu đường dẫn | `/discord` |
| `label` | Nhãn tiếng Việt trên rail và tiêu đề tab | `Discord` |
| `icon` | Khoá icon: PNG game nếu có trong manifest (10.7), không thì SVG của dự án | `discord` |
| `nav` | Có hiện trên rail không, thứ tự | `{ order: 40 }` |
| `layout` | `story` hoặc `tool` | `story` |
| `access` | `public`, `account`, `admin` | `public` |
| `feature` | Cờ bật/tắt (từ capability hoặc build) | `discordConsole` |
| `load` | `() => import('./DiscordPage')` (lazy) | |
| `sections` | Với trang `story`: danh sách section để vẽ gauge và mục lục | `[intro, planned]` |

Thêm một trang mới = thêm thư mục module + một dòng `registry.ts`. Rail, gauge, tiêu đề tab, trang 404 và bảo vệ quyền
tự đọc registry, không sửa file nào khác.

### 6.7 Khung site

- **Rail** (desktop/tablet): 72 px, dính trái, nền `--surface-0`, viền phải `--rule`. Từ trên xuống: dấu O8 (về
  Trang chủ); các `RailLink` theo `nav.order` (Trang chủ, Giới thiệu, Trò chuyện, Discord, Tài khoản); khoảng trống;
  `SectionGauge` của trang kể chuyện; nút đổi chế độ màu.
- **Rail mở rộng** (học từ Endfield 1:53, số đo ở `reference-analysis.md` 16.3). Cột lưới giữ 72 px; chính rail rộng ra
  **240 px phủ lên trang** (không đẩy nội dung, không reflow), mỗi `RailLink` rộng 48 → 216 px và hiện tên trang.
  - Mở khi: rê chuột vào rail (chỉ `any-hover: hover`), **focus bàn phím vào bất kỳ link nào trong rail**
    (`:focus-within`), hoặc `data-open` (dành cho nút ghim sau này). Đóng khi chuột rời và focus rời; **Esc** thu lại
    ngay cả khi focus còn trong rail (cờ `data-dismissed`, xoá khi focus rời rail).
  - Thời gian: bề rộng 300 ms `ease` (đúng giá trị Endfield); nhãn hiện bằng opacity 200 ms và trượt `translateX(-11px → 0)`
    300 ms, **không so le**. Mở không trễ; đóng trễ 150 ms để lướt chuột qua mép không làm rail đóng mở liên tục
    (Endfield không có, chúng ta thêm vì rail của mình nằm sát nội dung chat).
  - Mục hiện tại giữ vạch đỏ 2 px ở mép trái (không thêm nền xám #E6E6E6 như Endfield, để giữ luật không khối nền NM1).
    Rê lên một mục: viền mỏng `--line` như control (Q22).
  - Chạm: không có rê; tablet chạm dùng rail thu gọn, tên trang đọc qua `aria-label`; mobile dùng `MobileBar` + ngăn kéo.
  - Giảm chuyển động: bề rộng đổi tức thì, nhãn chỉ đổi opacity 100 ms tuyến tính, không trượt.
  - Không còn tooltip riêng cho `RailLink` (tên trang đã nằm trong nhãn mở rộng); nhãn luôn có trong DOM nên trình đọc
    màn hình đọc được kể cả khi rail thu gọn.
- **Nút đăng nhập** ở góc trên phải của trang kể chuyện (nút viền, trên khối màu là `btn--on-block`); ở trang công cụ
  nằm trong rail mục Tài khoản. Đã đăng nhập: chữ cái đầu tên hiển thị trong ô vuông vát.
- **Mobile:** `MobileBar` 56 px dính trên: nút menu (mở ngăn kéo chứa các trang), dấu O8 + tên trang, và thanh tiến độ
  cuộn 2 px màu `--accent` ở mép dưới (chỉ trang kể chuyện).
- **Chuyển trang:** route mới nạp lười; trong lúc nạp > 300 ms, một vạch đỏ chạy ở mép trên (O1, tiến độ thật của
  chunk). Không có màn chờ toàn trang.
- **Trang 404:** tiêu đề "Không có trang này", đoạn "Đường dẫn có thể đã đổi.", hai nút "Về Trang chủ", "Trò chuyện với
  Chisa". Sợi chỉ bị cắt (O3) làm hình minh hoạ.

### 6.8 Trang chủ `/`

Mục tiêu: trong 3 giây người xem biết đây là Chisa, Chisa làm gì, và bấm được vào trò chuyện. Ba section.

**Section 1: Hero (khoảnh khắc dàn dựng của trang)**

```
┌────┬──────────────────────────────┬──────────────────────────────────┐
│ O8 │                              ╱▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓[Đăng nhập]│
│ ⌂▌ │  Chisa                      ╱▓▓  ╲  │  ╱  sợi chỉ hội tụ   ▓▓▓│
│ ⬡  │  (chữ hiển thị rất lớn)    │▓▓▓▓▓╲ │ ╱     về nút thắt   ▓▓║│
│ ✉  │                            │▓▓▓▓▓▓╲│╱                    ▓▓║│
│ ▭  │  Trò chuyện với Kuchiba    │▓▓▓▓▓▓▓◆▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓║│ ← thước dọc O4
│ ◯  │  Chisa. Chisa nhớ…         │▓▓▓▓▓╱ │ ╲                   ▓▓║│
│    │  [Trò chuyện với Chisa]    │▓▓▓▓╱  │  ╲                  ▓▓▓│
│    │  [Xem Chisa làm được gì]   │▓▓▓                              ▓│
│ ◆  │ ───────────────────────────◆▓▓ (sợi chỉ O1 chạy vào khối)    ▓│
│ ◇  │  O8 Chisa: lời chào (GREETING)│▓          số đặt tại vạch thước ─║│
│1/3 │  ╷╷╷╷╷╷╷╷╷╷ (thước O4)       │▓          (365 ngày, 7, /clear) ║│
└────┴──────────────────────────────┴──────────────────────────────────┘
```

- Trái: h1 "Chisa" (`--text-hero`, Chakra Petch 700); đoạn dẫn "Trò chuyện với Kuchiba Chisa. Chisa nhớ những gì hai
  người đã kể và dẫn nguồn khi nói về lore Wuthering Waves."; nút chính "Trò chuyện với Chisa" (`/tro-chuyen`), nút phụ
  "Xem Chisa làm được gì" (`/gioi-thieu`) là chữ đậm có vạch 2 px bên dưới, cao 44 px, không phải nút viền; sợi chỉ O1
  chạy ngang từ lề trái vào khối màu, có mũi khâu ở mép khối; dưới sợi chỉ là lời chào của Chisa (dấu O8 thay avatar cho
  tới khi Sếp gửi ảnh + `GREETING` giữ nguyên chữ). "Đăng nhập" trên khối màu cũng là chữ có vạch, không hộp viền.
- Phải: khối màu O7 tràn tới mép phải và mép trên, mép trái cắt chéo O3. Trong khối là cảnh **khung chỉ** (3D-1, mục
  10): khoảng 64 sợi chỉ căng từ mép khối hội tụ về một nút thắt nằm **đúng độ cao của sợi chỉ bên trái**, nên sợi chỉ
  ở cột chữ như đi tiếp vào trong khối. Mép phải có thước dọc O4; ba số thật ("Trí nhớ mặc định 365 ngày", "Bậc nguồn
  7", "Xoá ký ức /clear") đặt tại ba vạch của thước (14 %, 46 %, 78 % chiều cao), mỗi số có đường dẫn ngắn tới thước. Không
  có ô thống kê, không có "số lớn + nhãn nhỏ" trong hộp.
- **Dàn dựng** (một lần mỗi lần tải trang, không lặp khi quay lại bằng router): khối màu quét vào từ phải theo đường cắt
  chéo (480 ms, `--ease-cut`); sợi chỉ kéo từ trái sang (420 ms, trễ 200 ms); chữ "Chisa" lộ ra bằng `clip-path` từ dưới
  lên (trễ 320 ms); phần còn lại hiện bằng opacity (trễ 560 ms). Tổng < 1,1 s, không chặn bấm. Các sợi trong khối căng ra
  từ nút thắt (3D) cùng lúc với khối quét vào. Giảm chuyển động: hiện ngay trạng thái cuối.
- Mobile: khối màu lên trên (cao 56 % khung nhìn), cắt chéo ở mép dưới; nút thắt đặt ở 36 % chiều cao khối để không đè
  số đo; chỉ giữ hai số đầu trên thước; chữ bên dưới; nút chính và link phụ xếp dọc, tối thiểu 44 px.

**Section 2: "Chisa làm được gì"** (`#tinh-nang`)

```
├──────────────────────────────────────────────────────────────── (kẻ --line tràn mép)
│  Chisa làm                                 Ba thứ Chisa làm khác một
│  được gì   (h2 rất lớn)                    khung chat thường…
├───────────────────────────────────────┬──────────────────────── (kẻ --line tràn mép)
│░░░ cuộn chỉ SVG tràn ra mép trái ░░░░░│ Nói về lore có dẫn nguồn
│░░ (dải --lead-fill tràn tới rail) ░░░│ đoạn chữ
│░░                                    ░│ ╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷  7 bậc nguồn
│░░ Nhớ những gì hai người đã kể (2xl) ░├────────────────────────
│░░ đoạn chữ                           ░│ Có cảm xúc thật sự thay đổi
│░░ ╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷╷  365 ngày   ░│ đoạn chữ, sóng O5
│░░ Trí nhớ hoạt động thế nào         ╱ │ Tám chiều cảm xúc
└───────────────────────────────────────┴──────────────────────── 
```

- Nền `--surface-0`, mở bằng đường kẻ `--line` tràn mép. `SectionHead`: h2 "Chisa làm được gì" cỡ lớn bên trái, đoạn dẫn
  "Ba thứ Chisa làm khác một khung chat thường. Mỗi thứ có trang giải thích riêng." căn đáy ở cột phải.
- Một **trường** chia 7/5 bằng đường kẻ, không phải ba thẻ. Bên trái là dải `--lead-fill` tràn tới rail (sáng: trắng, ngăn với cột phải bằng đường kẻ
  `--rule` dọc; tối: đỏ sẫm), cao hết hai hàng, cắt một góc dưới phải 64 px làm đường ráp; hình cuộn chỉ SVG tràn ra khỏi mép trái, đầu chỉ chạy từ rail
  vào. Bên phải là hai mục đặt thẳng trên nền, ngăn nhau bằng một đường kẻ `--line` chạy hết cột. Không viền, không
  icon trang trí, không đánh số.
  - Trí nhớ (dải màu): tiêu đề `--text-2xl` "Nhớ những gì hai người đã kể", đoạn "Mỗi cuộc trò chuyện được khâu vào trí
    nhớ của Chisa. Bạn xem, xoá từng mục, hoặc cắt hết bằng /clear.", `DatumLock` "365 ngày", link "Trí nhớ hoạt động
    thế nào" (`/gioi-thieu#tri-nho`).
  - Dẫn nguồn: "Nói về lore có dẫn nguồn", "Câu trả lời đánh số nguồn ngay trong câu. Nguồn không phải tư liệu gốc được
    ghi rõ.", `DatumLock` "7 bậc nguồn", link "Xem cách dẫn nguồn".
  - Cảm xúc: "Có cảm xúc thật sự thay đổi", "Tám chiều cảm xúc của Chisa đổi theo từng lượt trò chuyện, và bạn luôn xem
    được con số.", sóng O5 (chính là dữ liệu của mục này), link "Tám chiều cảm xúc".
- Mobile: một cột; dải màu trước, hình cuộn chỉ nằm trong dòng chảy (không đè tiêu đề); mỗi mục ngăn bằng đường kẻ.

**Section 3: Discord và dữ liệu** (`#du-lieu`)

- Hai nửa, ngăn bằng **một đường ráp chéo chạy hết chiều cao** (khối màu lấn sang trái 96 px ở mép trên, 0 ở mép dưới),
  không có hộp nào. Trái: `ComingSoonSlot` "Chisa trên Discord" trên nền `--surface-1` (mục 6.10 tóm tắt), link sang
  `/discord`. Phải: khối màu O7 tràn tới mép phải, "Dữ liệu là của bạn", "Tải toàn bộ dữ liệu về máy, hoặc xoá tài khoản. Sau khi bấm xoá, bạn có 7 ngày
  để huỷ.", danh sách ba link là các hàng cao 52 px ngăn bằng đường kẻ, mỗi hàng có mũi khâu đặc: "Tải dữ liệu của bạn", "Xoá tài khoản" (cả hai tới
  `/tai-khoan/quyen-rieng-tu`), "Đọc thông báo quyền riêng tư" (`/privacy.html`).
- Chân trang (trong section): câu ghi công Kuro Games ở mục 10.6 + link quyền riêng tư.
- Mobile: xếp dọc, khối màu sau ô Discord.

Trạng thái của Trang chủ: trang tĩnh, không gọi API ngoài `capabilities` (để biết có nút đăng nhập Google/Discord). Lỗi
capabilities: vẫn hiện trang, nút "Đăng nhập" mở hộp với phương thức mật khẩu. Không có WebGL: khung chỉ vẽ bằng
canvas 2D tĩnh (cùng hình, không chuyển động), không có canvas 2D thì SVG tĩnh.

### 6.9 Giới thiệu `/gioi-thieu`

Mục tiêu: nơi "khoe" 3D. Mỗi tính năng là một **showcase**: sân khấu 3D dính ở nửa trái, các bước cuộn qua ở nửa phải,
cảnh đổi theo bước. Năm section.

**Section 1: Mở đầu**

- h1 "Chisa làm được gì" (cân dòng bằng `text-wrap: balance`), đoạn "Bốn khả năng, mỗi khả năng một phần bên dưới. Cuộn
  để xem từng khả năng vận hành."
- Mục lục bên phải: bốn hàng "02 Trí nhớ", "03 Dẫn nguồn", "04 Cảm xúc", "05 Discord" (số là vị trí section trong trang),
  hàng của section đang xem có chữ `--accent` và mũi khâu đặc. Mỗi hàng là link tới anchor.

**Section 2 tới 5: Showcase** (cùng một `ShowcaseSection`, khác dữ liệu)

```
┌────┬──────────────────────────────────┬──────────────────────────────┐
│    │▓ Trí nhớ                       ╲ │ │                            │
│    │▓                                ║│ │                            │
│    │▓      (cảnh 3D dính, cao 100vh  ║│ ◆ Bước 2/3                   │
│    │▓       trừ lề; đổi theo bước)   ║│ │ Kéo ra khi cần             │
│    │▓                                ║│ │ Đoạn mô tả 2–3 câu         │
│    │▓ Mặc định     Thời hạn  Phiên…  ║│ │                            │
│    │╲▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓│ ◇ Bước 3/3 (chưa tới)        │
└────┴──────────────────────────────────┴──────────────────────────────┘
```

- Sân khấu (vòng 3): khối màu O7 **tràn tới rail, mép trên và mép dưới khung nhìn**, không lề, không khung vát hai góc.
  Cạnh phải là một đường ráp chéo chạy hết chiều cao (rộng 64 px ở đáy) ngăn sân khấu với cột bước. Nhãn tính năng (h2)
  ở cỡ `clamp(3rem, 6vw, 5.5rem)` góc trên trái, khoá với cảnh; thước dọc O4 sát đường ráp, phần đã cuộn qua tô
  `--block-thread`; `FactList` ở chân, nằm dưới một đường kẻ `--on-block` chạy tới thước.
- Bước: mỗi bước cao tối thiểu 80vh; "Bước n/N" (chữ nhỏ, không viết hoa), tiêu đề h3, đoạn chữ; sợi chỉ dọc nối các
  bước, mũi khâu đặc ở bước đang xem.
- Bước đổi khi bước đó đi qua dải 55–75 % chiều cao khung nhìn (IntersectionObserver), không phụ thuộc tốc độ cuộn.

| Section | Cảnh (mục 10) | Bước 1 | Bước 2 | Bước 3 | `FactList` |
|---|---|---|---|---|---|
| 02 Trí nhớ `#tri-nho` | 3D-2 cuộn chỉ | "Khâu vào trí nhớ": chỉ quấn tới 1/3 | "Kéo ra khi cần": quấn 2/3, một vòng sáng lên | "Cắt bằng /clear": kéo khép, chỉ rời cuộn | Mặc định: Bật cho tài khoản; Thời hạn: 365 ngày; Phiên vãng lai: Không ghi nhớ |
| 03 Dẫn nguồn `#dan-nguon` | 3D-4 sách mở | "Tra tư liệu": trang sách lật, điểm sáng ở trang có câu trả lời | "Đánh số trong câu": các sợi chỉ nối trang tới số nguồn | "Ghi rõ nguồn ngoài": một sợi nét đứt tới trang wiki | Số bậc nguồn: 7; Nguồn ngoài: ghi rõ |
| 04 Cảm xúc `#cam-xuc` | 3D-5 âm thoa và sóng | "Tám chiều": 8 dải sóng quanh âm thoa | "Đổi theo lượt": một dải đổi biên độ | "Luôn xem được số": sóng dừng, hiện thang | Số chiều: 8; Cập nhật: mỗi lượt |
| 05 Discord `#discord` | 3D-6 mạng chỉ | "Một Chisa, nhiều máy chủ" | "Ký ức riêng mỗi máy chủ" | "Sắp có trang quản lý" + link `/discord` | Trạng thái: Chưa mở |

- Câu chữ của section 03 tới 05 viết ở giai đoạn 2 theo cùng mẫu; số trong `FactList` lấy từ cấu hình thật hoặc capability,
  không gõ cứng con số chưa kiểm chứng.
- Mobile: sân khấu dính ở trên (cao 56vh), các bước cuộn dưới; `FactList` chỉ hiện hai mục đầu; chữ bước `--text-md`.
- Không WebGL hoặc giảm chuyển động: sân khấu hiện SVG tĩnh của trạng thái mỗi bước (đổi tức thì theo bước), thước và
  mũi khâu vẫn chạy.
- Ranh giới giữa hai showcase: mép trên chéo O3 và đổi nền `--surface-0`/`--surface-1` xen kẽ; sân khấu đổi bên (trái,
  phải, trái…) để nhịp không đơn điệu.

**Section Cảm xúc dạng sân khấu (vòng 8, thay khung 7/5 với tượng bán thân 80dvh)**

```
┌────┬──────────────────────────────────────────────────────────────────────┐
│    │ Giới thiệu                    ╭──·─·─·─╮                              │
│    │ Cảm xúc (h2 lớn)           ·╱    ◜◝     ╲·        Tâm trạng             │
│    │                           ·│   (Chisa,   │·       Vui (56 px)          │
│    │                           ·│  đầu tới    │·       Trang phục Thường ngày│
│    │                            ·╲  hông)    ╱·        ( ‹  1/5  › )         │
│    │                              ╰──·─·─·─╯           ▬ ─ ─ ─ ─             │
│    │ ▒ đỏ nhẹ từ góc                                  Mô tả …               │
│    │ [−] [+] [Đặt lại góc nhìn]                  Bảng thử (ngăn kéo, đóng) │
└────┴──────────────────────────────────────────────────────────────────────┘
```

- Canvas phủ kín section (tràn mép rail tới mép phải), mép canvas mờ dần như cũ. Tâm model đặt ở 37 % bề rộng
  (`--emo-anchor`, camera dịch bằng `setViewOffset`, không cắt canvas) để model nằm giữa cột 1–8.
- Khung mặc định (zoom 1) là cận từ đỉnh đầu tới hông, mặt ở khoảng 1/3 trên (`home: { view: 0.48, look: 0.81 }`):
  model rộng khoảng 49 % bề rộng sân khấu, vùng của model (cột 1–8) chiếm 62 %. Zoom 0 vẫn là toàn thân, 1,5 cận mặt.
- Cột thông tin: "Tâm trạng" (Sếp chọn 26/12), tên cảm xúc trội (Vui, Buồn, Tin tưởng, Gắn bó, Bực bội, Ngại ngùng, Tò mò, Dễ chịu; không có
  cảm xúc trội là "Bình thản"), "Trang phục" + tên (Thường ngày, Áo khoác sờn rách, Đồ bơi), `StagePager` đi tới lui
  trong chuỗi mẫu 5 bước, tên bước, đoạn mô tả giữ nguyên chữ, dòng gợi ý "Kéo để xoay, Ctrl + cuộn để phóng to" (⌘ trên Mac).
- Bảng thanh trượt chỉ có trong bản dựng thử: ngăn kéo `<details>` đóng sẵn ở góc dưới phải, mở ra đè lên sân khấu.
- Section luôn hiện và giữ đúng 100svh từ đầu: nạp model không làm xê dịch bố cục (đo CLS = 0).
- Mobile: sân khấu xếp chồng, model chiếm 62svh đầu (vẫn cận đầu tới hông, tâm 50 %), tiêu đề đè lên phần trên của
  canvas, cột thông tin xuống dưới, ngăn kéo cuối cùng.

**Bố cục ghép của Sếp (vòng 9, mặc định, thay bố cục vòng 8)**

Sếp chọn ghép ba phương án của `reference-analysis.md` §19. Không cần tham số; `?layout=A|B|C` vẫn giữ để so, `?layout=R8`
trả về bố cục vòng 8.

| Section | Phương án | Bố cục |
|---|---|---|
| Mở đầu | C | Tiêu đề rộng, mục lục 4 cột ngang |
| Trí nhớ | B | Sân khấu tràn mép, hình cắt không gian ở giữa, các bước đè lên cột 10–12 bên phải; thước vạch dọc nằm ở rãnh lề trái (giữa `--page-margin`), cạnh tiêu đề và danh sách Mặc định / Thời hạn / Phiên vãng lai, không cắt qua hình (Sếp 26/12); mobile giữ thước ở mép phải. Tâm cắt không gian là token `--cut-x` của bố cục: 0,5 ở 768–1279, 0,42 ở 1280–1439 và 0,40 từ 1440 trở lên (Sếp: lệch trái thêm) để lõi xoắn tránh cột chữ bước bên phải; góc đỏ `--glow-at` đi theo `--cut-x`. Đường kẻ trên danh sách Mặc định / Thời hạn / Phiên vãng lai chỉ dài bằng chữ (không có độ dài tối thiểu, để cả tablet 900 px cũng không bị cắt) để vòng xoắn đi cạnh, không cắt qua |
| Dấu ấn | A | Chữ trái, sân khấu hạt phải, mép chéo |
| Cảm xúc | C | Chisa phải (`--emo-anchor` 0,62), thông tin trái |

- Nhịp: Trí nhớ (giữa) → Dấu ấn (phải) → Cảm xúc (phải) có hai section liền nhau cùng đặt chủ thể bên phải. Không đổi
  phương án; tách bằng tiêu đề và dáng chủ thể: tiêu đề Dấu ấn nằm trên sân khấu còn tiêu đề Cảm xúc ở đầu trang, và Kumokiri
  nằm chéo trong khi Chisa đứng thẳng, hơi lệch trái hơn, nên mắt đi theo đường chéo xuống.
- Dấu ấn cân trái phải (Sếp góp ý nửa trái trống): câu giới thiệu, công tắc "Hạt | Kim loại" và dòng sự kiện nằm ở cột
  chữ bên trái, căn giữa theo chiều dọc của sân khấu. Chọn cách này thay vì nới sân khấu sang trái vì giữ được cột chữ
  có việc, nút điều khiển nằm cạnh chữ giải thích, và chủ thể không phải đổi tư thế.
- Góc gradient đi theo chủ thể: mỗi `.stage-light` đặt `--glow-at` / `--cool-at` (Cảm xúc: đỏ ở `62% 100%`, lạnh ở
  `0% 0%`), vòng `ResonanceRing` lấy tâm theo `--emo-anchor`; tâm cắt không gian chọn theo bố cục (ghép 0,42 ở 1280, 0,40 từ 1440, 0,5 ở tablet; B 0,5; C 0,66).
- Trí nhớ: lớp mờ chỉ sau cột chữ bước (gradient tuyến tính `--stage-0` từ trong suốt tới 88 % ở 34 % rồi 94 %, mép mềm,
  không phải hộp). Đo ở khung sáng nhất (bước 2 "Đi qua các lớp" và bước 3 "Vỡ lớp", 1440 và 1280): độ sáng nền lớn nhất
  ở vùng không có chữ là 0,016, chữ phụ `#B4A7A9` đạt 6,8:1, chữ chính 14:1, qua AA.
- Mobile 375: một cột theo thứ tự đọc (tiêu đề, sân khấu, chữ), như vòng 8.

**Dấu ấn: bố cục Tủ kính (Sếp chọn phương án 2, 27/12)**

- Mặc định là phương án 2 Tủ kính: hạt chiếm 8 cột trái, cột 9–12 xếp tên, mũi tên đổi vật, câu giới thiệu và nút Hạt /
  Kim loại thành một khối liền. Để so sánh vẫn mở được `about.html?marks=1` (Phòng trưng bày), `?marks=3` (Áp phích tên)
  và `?marks=0` (bản vòng 9). Lý do và ảnh chụp ở reference-analysis mục 20; ảnh bản mặc định là
  `screens/about-marks-default-{1440,2000,375}.jpg`.
- **Kumokiri lấy từ mesh game (Sếp duyệt 27/12).** Nguồn là object `Scissor` (game `EQianXiaJiandaoMd10011`) trong bản
  Norinde Chisa 4.4; Sếp đã xem điều khoản, asset vẫn gitignore, không có gì từ game vào git. Bản dựng procedural cũ
  (`kumokiri.glb`) giữ làm dự phòng, xem lại bằng `?kumo=procedural`.
- Hạt lấy màu từ texture màu nền theo UV của từng điểm (mesh game không có màu vật liệu riêng), vẫn rải theo diện tích và
  giữ 48k / 24k / 8k điểm. Tam giác nằm khuất bên trong (không tia nào từ ngoài chạm tới, ở cả tư thế khép và mở) bị bỏ
  ngay lúc dựng asset, nên không còn lớp vỏ trong nào bị rải điểm. Màn gom bụi và nút Hạt | Kim loại giữ nguyên; chế độ
  Kim loại dùng texture thật.
- Cỡ: Tủ kính `--marks-scale` 2,2 (điện thoại 1,95); Kumokiri `scale` 1,665, nghiêng 29°, nâng 0,47 để lưỡi xoay về phía
  camera vẫn trong khung. Móc duyệt `__show.extent()` tính khung NDC cả vòng tự xoay: Kumokiri ±0,91 ở 1440, ±0,90 ở
  375; Tacet Mark ±0,87. Khi kéo nghiêng hết ±0,35 rad, lưỡi có thể ra mép trong lúc kéo rồi về khi thả.
  Ảnh: `screens/about-marks-norinde-{1440,2000,375}.jpg`, `about-marks-norinde-metal-1440.jpg`,
  `about-intro-marks-norinde-{dust,gather}-1440.jpg`, `about-intro-marks-norinde-gather-375.jpg`.
- **Sửa sau review 27/12.** (1) Tua và dải tay gạt không rời ra: hình học game vẫn liền (dây tua nối vào móc cuối vòng
  cầm, tay gạt màu be tựa lên chốt đen), nhưng dây chỉ rộng khoảng 0,1% chiều dài nên rải theo diện tích gần như không có
  điểm, nhìn như tua lơ lửng. Nay mỗi tam giác được tính ít nhất bằng một dải rộng 0,3% chiều dài (`sampleWeight`), dây
  và chốt có điểm ở cùng mật độ đám mây. Tua thuộc phần lưỡi chính nên xoay theo vòng cầm ở mọi độ mở (`partAngle`).
  (2) Hạt và Kim loại cùng một tư thế: cùng tâm xoay là gốc node `pivot` (đầu xương Bone_Prop002), cả hai lưỡi mở đối
  xứng ±½ độ mở như shader, độ mở tính bằng radian, tối đa 37°, phím lên/xuống bước 0,17. Khi chuyển, góc xoay và độ mở
  được trao ngay cả hai chiều, không có đoạn chuyển động. Máy quay Kim loại đặt cùng khoảng cách mắt 3,6 đơn vị sân
  khấu nên phối cảnh mũi kéo khớp với đám mây. Mở lưỡi không tự chạy: chỉ đổi khi người dùng bấm phím, trang đặt 0,3 rad
  lúc vào. (3) Lưỡi đen: kim loại xám trung tính được tính độ sáng nhân (1 − metalness), dưới ngưỡng đen điểm về sàn đỏ
  xám tối (0,30; 0,20; 0,22) thay cho xám 0,45; đỏ sơn mài sáng theo kênh mạnh nhất nên vẫn đỏ. Ảnh trước/sau cùng góc
  0,6 rad, mở 0,3: `about-marks-norinde-before-{points,metal}-1440.jpg`, `about-marks-norinde-fix-{points,metal}-1440.jpg`.
- Cả ba dùng một nền sân khấu liền cho cả section, bỏ mép chéo. Sân khấu là lưới 12 cột, câu giới thiệu đi vào lưới đó
  (`display: contents`), nên mọi chữ chung mép cột.
- Chấm đỏ lạc là mũi lưỡi Kumokiri bị mép sân khấu cắt khi tự xoay. Cỡ hạt giờ là token `--marks-scale` trên `#particles`:
  bản hiện tại 1,55 (trước 1,9), phương án 1 và 3 là 1,65, phương án 2 là 1,62. Ở mọi cỡ này cả vòng xoay nằm trong khung.
  Kumokiri kim loại đọc cùng cỡ qua `poseOf`.

**Dấu ấn: hạt là chủ thể, kim loại là chế độ xem (vòng 9)**

- Sếp 26/12: hai đám mây hạt (Kumokiri, Tacet Mark) là nhân vật chính như Endfield. Hạt lấy mẫu trực tiếp từ GLB theo
  diện tích tam giác (48 000 điểm ở bậc cao, 24 000 bậc giữa, 8 000 bậc thấp; ảnh nướng sẵn 16 000 điểm là dự phòng),
  mỗi điểm mang pháp tuyến và màu vật liệu thật, nên lưỡi đỏ ánh đỏ, chốt và tua trắng. Viền sáng theo pháp tuyến cho
  khối có thể tích; độ sáng bù theo số hạt để ba bậc trông như nhau.
- Kumokiri đặt chéo tự tin giữa sân khấu, dài khoảng 0,84 cạnh ngắn của sân khấu; Tacet Mark nằm gần ngang, sáng dịu hơn.
- Kim loại không còn là hình nhỏ trong hộp trống. Công tắc "Hạt | Kim loại" (ở cột chữ) đổi ngay trong sân khấu: model đặc dùng cùng
  tư thế, cỡ và góc xoay của đám hạt (`poseOf`), xoay đồng bộ hai chiều. Lý do: mỗi khung nhìn chỉ một tiêu điểm, đổi
  chế độ không làm nhảy bố cục, không có ô trống. Chỉ Kumokiri có chế độ kim loại; Tacet Mark luôn là hạt.
- Cột chữ: Tacet Mark có một dòng sự kiện canon "Vị trí: Bắp tay phải" (Chisa/Backstory). Kumokiri chưa có dòng nào vì
  corpus chưa nói rõ chi tiết nào thuộc Kumokiri; không bịa.
- Hiệu năng: sân khấu hạt và three.js nạp lười khi gần màn, dừng khi ra khỏi màn; bậc thấp dùng ảnh tĩnh cho kim loại.

#### 6.9.6 Thanh tiến độ bước ở Trí nhớ (Sếp 27/12)

Lỗi Sếp báo: vạch đỏ bên trái cột bước dừng giữa chừng rồi một vạch xám chạy tiếp, và ở ranh giới với Dấu ấn vạch đỏ cụt
ngang. **Nguyên nhân gốc:** không có thanh tiến độ nào cả; "vạch" là `border-inline-start` riêng của từng bước, bước đang
xem đổi viền sang đỏ 2 px. Vì thế vạch đỏ luôn dài đúng một bước, nhảy cả khối khi đổi bước, dừng ở mép bước (bước sau vẫn
viền xám) và cụt ở đáy section; chỗ đổi bước còn lấy từ tiến độ cuộn của cả section (`floor(p * 3)`) nên lệch với vị trí
chữ trên màn. Không phải lỗi `sticky`, `overflow` hay transform của màn mở đầu.

Sửa: một thanh duy nhất cho cả cột bước. `.steps::before` là rãnh 1 px `--line-subtle` chạy hết cột, `.steps::after` là
phần đỏ 2 px `scaleY(--rail-fill)`; đầu phần đỏ luôn nằm ở **đường đọc** (giữa màn hình), nên mỗi pixel cuộn kéo nó đi
một pixel, không nhảy. Mốc của bước (mũi khâu) đỏ khi phần đỏ đã đi qua nó; bước hiện tại là mốc cuối cùng đã qua. Công
thức thuần `ScrollState.railProgress` (`scroll-state.js`). Thanh hết đúng ở đáy cột bước, tức đáy section.
Trên điện thoại sân khấu ghim che nửa trên màn hình, nên đường đọc là giữa phần còn thấy dưới sân khấu
(`ScrollState.readingLine(viewH, coverTop)`), không thì đầu phần đỏ nằm dưới sân khấu và trông vẫn như bị cắt. 3 test mới
trong `scroll-state.test.mjs`.

### 6.10 Discord `/discord` (module giữ chỗ)

Chưa có API. Trang và slot module có sẵn để sau này cắm module thật vào mà không sửa module khác (`tech.md` mục 4.5).

- Section 1: h1 "Chisa trên Discord", đoạn "Trang quản lý bot Discord đang được chuẩn bị. Khi mở, bạn sẽ thêm Chisa vào
  máy chủ và chỉnh cách Chisa trả lời từ đây."; trạng thái "Chưa mở" (mũi khâu rỗng).
- Section 2: `ComingSoonSlot` liệt kê điều sẽ có, mỗi dòng mũi khâu rỗng: "Máy chủ đang có Chisa", "Hạn mức tin nhắn mỗi
  ngày", "Liên kết với tài khoản web". Không có nút giả, không ô nhập giả.
- Nếu tài khoản đã liên kết Discord: thêm dòng "Tài khoản của bạn đã liên kết Discord." và link
  `/tai-khoan/dang-nhap`.
- Khi module thật bật (cờ `discordConsole`), registry trỏ `load` sang module thật; trạng thái của module thật: đang tải
  danh sách máy chủ, trống ("Chưa có máy chủ nào có Chisa."), lỗi, chưa đăng nhập (mời đăng nhập), chưa liên kết Discord
  (mời liên kết). Thiết kế chi tiết làm khi có API.

### 6.11 Tài khoản `/tai-khoan`

Thay hộp thoại `AccountSheet` của vòng 1 bằng một **trang** có mục con (đường dẫn riêng, chia sẻ được, nút back hoạt
động). Trang công cụ: không hero, mật độ dày.

```
┌────┬──────────────────┬──────────────────────────────────────────────┐
│ O8 │ Tài khoản        │ Quyền riêng tư                               │
│    │ ▌Hồ sơ           │ ───────────────────────────────────────────◆ │
│    │  Đăng nhập       │ Tải dữ liệu của bạn                          │
│    │  Trí nhớ dài hạn │ Tệp ZIP gồm … Tệp được giữ 48 giờ…           │
│    │ ▌Quyền riêng tư  │ [Tạo tệp dữ liệu]                            │
│    │  Giao diện       │                                              │
│    │                  │ ▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨▨ │
│    │                  │ Xoá tài khoản                                │
│    │                  │ Sau khi bấm xoá, bạn có 7 ngày để huỷ…       │
│    │                  │ [✂ Xoá tài khoản… ▨]                         │
└────┴──────────────────┴──────────────────────────────────────────────┘
```

| Mục | Nội dung | Luồng |
|---|---|---|
| Hồ sơ `/tai-khoan/ho-so` | Tên hiển thị, email (nếu có), ngày tạo; nút "Đăng xuất" | Giữ API hiện có |
| Đăng nhập `/tai-khoan/dang-nhap` | Phương thức đăng nhập (Google, Discord, Mật khẩu), đổi mật khẩu | 8.2 |
| Trí nhớ dài hạn `/tai-khoan/tri-nho` | Công tắc, danh sách mục, xoá từng mục, xoá hết | 8.3 |
| Quyền riêng tư `/tai-khoan/quyen-rieng-tu` | Tải dữ liệu, xoá tài khoản, link thông báo quyền riêng tư | 8.4, 8.5 |
| Giao diện `/tai-khoan/giao-dien` | Chế độ màu (Hệ thống / Sáng / Tối), "Hiệu ứng 3D" (bật/tắt), "Đổi trang phục theo cảm xúc" (bật/tắt, mặc định bật; Q33) | lưu `localStorage` (`chisa.outfitFollowsEmotion` = `off` khi tắt) |

- Khách (phiên vãng lai) vào `/tai-khoan`: trang hiện "Đăng nhập để có tài khoản" + đoạn giải thích (giữ ký ức lâu dài,
  tải dữ liệu) + nút "Đăng nhập" / "Tạo tài khoản". Mục Giao diện vẫn dùng được cho khách.
- Vùng phá huỷ: ngăn cách bằng dải sọc O6 mảnh phía trên, tiêu đề "Xoá tài khoản", nút `danger` có icon kéo.
- Mobile: danh sách mục là trang `/tai-khoan`; bấm một mục mở trang con có nút quay lại.
- Trạng thái chung mỗi mục: đang tải (skeleton dạng hàng), lỗi (`ErrorState` + "Thử lại"), phiên hết hạn (mời đăng
  nhập lại, giữ route để quay về).

### 6.12 Trang chủ: video giới thiệu nền (vòng 6, bổ sung 6.8)

**Nguồn.** `chisa_story.mp4` (Kuro Games, không commit), giữ đủ 35,37 s kể cả phụ đề cháy sẵn (0,8–11,75 s), 0,8 s đầu
hoà dưới 0,8 s cuối để lặp không giật (bản ra 34,57 s). Poster lấy ở 22,6 s (cận mặt, không phụ đề). File và kích thước:
`story.webm` 5 674 139 B (AV1 1080), `story.mp4` 5 920 894 B (H.264), `story-720.webm` 3 723 814 B, `story-720.mp4`
3 884 996 B, `story-poster.webp` 50 358 B, `story-poster-720.webp` 30 196 B. Script: `chisa_game_assets/_scripts/build_story_video.sh`.
Chân trang ghi công "đoạn video nền trong game thuộc về Kuro Games".

1. **Khung cao đúng bằng hero, giữ 10:9, không cắt** (Sếp chọn 26/12: "chạm trên dưới, không cắt"). Khung không có
   padding, margin, inset, viền hay giới hạn chiều cao: `.hero-media` là size container, khung cao `100cqh`, rộng
   `100cqh × --story-aspect-native`, sát mép phải; màn rộng hơn 10:9 thì hai bên là nền đen, chữ hero nằm ở phần đen
   bên trái (đè lên mép video đã mờ, ở lớp trên). Chỉ khi viewport hẹp hơn khung đó thì khung hẹp lại và `cover` cắt
   hai bên quanh mặt, sàn 4:5 (`--story-aspect-min`); dưới 1024 px trang đã xếp video lên trên chữ nên thực tế không
   độ rộng nào bị cắt. Đo (khung video 1200×1080):

   | Viewport | Hero (trên–dưới) | Khung (trên–dưới) | Hộp | Cắt |
   |---|---|---|---|---|
   | 1861×1349 | 0–1349 | 0–1349 | 1499×1349 | 0 % |
   | 1920×1080 | 0–1080 | 0–1080 | 1200×1080 | 0 % |
   | 1440×900 | 0–900 | 0–900 | 1000×900 | 0 % |
   | 1366×768 | 0–768 | 0–768 | 853×768 | 0 % |
   | 768×1024 (xếp chồng) | | khung trên cùng | 681×613 | 0 % |
   | 375×812 (xếp chồng, dưới thanh đầu 56 px) | 56–952 | 56–394 | 375×338 | 0 % |
2. **Viền mờ.** Kiểu cũ Sếp chọn, chỉ còn hai bên: một lớp `.vig` duy nhất (vignette elip rất cao + dải trái/phải + phủ
   20 %), đạt màu sân khấu đặc ở mép trái và phải; mép trên và dưới không có dải tối, video chạm sát. Độ dày dải là
   `--story-vignette-band` (0,82 = mỏng hơn 18 % so với bản gốc, 26/12). Không lớp video thứ hai, không blur.
3. **Thứ tự lớp (kiểm thử hình ảnh).** nền sân khấu < video (z 1) < viền mờ (z 2) < chữ, hoa văn, nút (z 3), ở cả sáng
   và tối, mọi độ rộng. Kiểm thử hồi quy: chụp 1440 và 375, so khung với hero (trên và dưới trùng nhau) và lấy mẫu độ
   sáng ở mép trái khung (≤ 5/255).
4. **Thanh đỏ dưới nút.** Dài bằng cột chữ cộng phần thừa `--hero-rule-overhang` = `clamp(24px, 3cqi, 48px)`, cố ý
   không khít. Nó nằm ở lớp chữ (trên video), nên chỗ thừa có thể chồng nhẹ lên khung mà không bị che. Trên điện
   thoại phần thừa ≤ `--space-4`, không vượt lề. Đo phần thừa: 48 px (1920), 43 (1440), 41 (1366), 39 (1280), 28 (1024), 19 (768), 16 (375).
5. **Âm thanh.** Bật tiếng mặc định như Endfield: thử `play()` có tiếng; trình duyệt chặn thì phát im, hiện "Chạm vào
   trang để bật tiếng" và bật ở cú pointerdown/keydown thật đầu tiên, trừ khi người dùng đã tắt. `DEFAULT_STORY_VOLUME
   = 0.15`, chỉ dùng lần đầu; giá trị đã lưu (`localStorage chisa-hero-sound`) thắng. Nút tắt tiếng có `aria-pressed`,
   thanh âm lượng gốc có nhãn và số hiện (mặc định 15), vùng bấm 44 px. Fade 400 ms; dừng khi ra khỏi màn, khi tab ẩn,
   khi media khác phát, khi `pagehide`. Giảm chuyển động hoặc Save-Data: chỉ poster. iOS: âm lượng chỉ đọc nên mặc định
   15 % không áp dụng, ẩn thanh trượt, chỉ còn tắt/bật.

### 6.13 Thước vị trí ở rail (vòng 6)

Bộ đếm `n/N` và các chấm lấy từ một nguồn trạng thái cuộn duy nhất (`scroll-state.js`, hàm thuần `activeSection`, mục 6.13):
ở đỉnh trang luôn là mục 1; ở đáy (`scrollY + innerHeight ≥ scrollHeight − 1`) luôn là mục cuối, kể cả khi mục cuối
ngắn hơn màn hình; còn lại là mục cuối cùng có mép trên đã qua đường dò 40 % chiều cao màn. Chấm hiện tại mang
`aria-current`. Bấm chấm hoặc Tab tới chấm cũng cập nhật đúng số (kiểm tra lại ở `scrollend`). Đã kiểm ở 1440, 768,
375: đáy trang 3/3, cuộn ngược 2/3 rồi 1/3, cuộn nhanh và phím End/Home đúng. Trang Giới thiệu dùng cùng hàm (4 mục).
Kiểm thử: `scroll-state.test.mjs`.

## 7. Ngôn ngữ chuyển động

### 7.1 Được phép tự chuyển động

Chỉ những thứ sau, mỗi thứ gắn với tiến trình thật hoặc một lần tải trang (A1):

1. Dàn dựng hero của Trang chủ, một lần mỗi lần tải trang (mục 6.8).
2. Đầu sợi chỉ khi đang nhận token; icon bước "đang chạy" khi có `agent.step` đang chạy.
3. `ResonanceScene` khi **đang có lượt trả lời** (các dải rung nhẹ) và trong 400 ms sau khi chỉ số cảm xúc đổi.
4. Vạch đỏ ở mép trên khi chunk của trang đang nạp quá 300 ms.

Cảnh cuộn ở Giới thiệu **không** tự chạy: nó chỉ chuyển khi người dùng cuộn qua một bước (chuyển động do người dùng gây
ra), rồi đứng yên. Không có: chấm nảy vô hạn, shimmer, pulse, vòng HUD xoay, 3D xoay khi rảnh, nền chuyển động, chữ
chạy (marquee).

### 7.2 Bảng chuyển động

| Sự kiện | Chuyển động | Thời lượng / easing |
|---|---|---|
| **Tải Trang chủ** (khoảnh khắc dàn dựng của trang) | Khối màu quét vào theo cạnh chéo; sợi chỉ kéo ngang; "Chisa" lộ bằng `clip-path`; phần còn lại hiện bằng opacity; các sợi 3D căng ra từ nút thắt | 480 / 420 (+200) / 360 (+320) / 240 (+560) ms; `--ease-cut` cho khối và sợi chỉ, `--ease-out` cho chữ |
| **Tải Giới thiệu** (khoảnh khắc dàn dựng của trang) | Sân khấu showcase đầu tiên quét vào khi lần đầu vào khung nhìn; cuộn chỉ hiện từ điểm | 480 ms, `--ease-cut` |
| Bước showcase đổi | Cảnh nội suy tới trạng thái của bước; thước O4 tô thêm một đoạn; mũi khâu bước mới đặc lại | 400 ms, `--ease-out`; vẽ lại chỉ trong 400 ms đó rồi dừng vòng vẽ |
| Vào section mới (cuộn) | Không có hiệu ứng vào. Ranh giới chéo O3 và đổi nền là chuyển tiếp | Tĩnh |
| Chuyển trang (router) | Trang cũ mờ 120 ms; trang mới hiện 200 ms; trang kể chuyện chạy dàn dựng riêng của nó | `--ease-in` / `--ease-out` |
| Gửi tin | Tin người dùng vào bằng opacity + dịch 4 px | `--dur-2`, `--ease-out` |
| Câu trả lời xong | Mũi khâu từ rỗng thành đặc | `--dur-2` |
| Mở/đóng hộp thoại | Vào: opacity + scale 0,98 → 1; ra ngắn hơn | `--dur-3` / `--dur-exit` |
| Mở ngăn kéo, sheet | Trượt từ cạnh | `--dur-3`, `--ease-out` |
| **Cắt chỉ** (`/clear`, xoá cuộc trò chuyện) | Khe hở mở trên sợi chỉ, phần dưới mờ đi, rồi nội dung thay thế hiện | 320 + 200 ms, `--ease-cut` |
| **Chuyển màn bằng khối** (đăng nhập thành công, gửi yêu cầu xoá → "Đã lên lịch xoá") | Khối O7 quét ngang theo cạnh chéo che màn cũ rồi rút | 360 ms tổng, `--ease-cut` |
| Mở rộng `StepTimeline`, nhóm nguồn | `grid-template-rows: 0fr → 1fr` | `--dur-2` |
| Tooltip, nhãn rail | Opacity | `--dur-1`, trễ 300 ms khi hover, không trễ khi focus |
| Đổi giá trị thanh cảm xúc | Bề rộng thanh | `--dur-3`, `--ease-out` |
| Hover (chỉ `any-hover`) | Đổi màu nền/viền | `--dur-1` |

Không có fade/slide hàng loạt cho từng khối khi cuộn (A4).

### 7.3 Giảm chuyển động

Khi `prefers-reduced-motion: reduce` (A3):

- Bỏ khoảnh khắc mở đầu, chuyển màn bằng khối, cắt chỉ (thay bằng đổi tức thì + `SystemLine`).
- Hộp thoại, ngăn kéo: chỉ opacity 100 ms.
- Đầu sợi chỉ không kéo dài; hiện chữ "Chisa đang trả lời" tĩnh.
- `ResonanceScene` thay bằng phương án 2D tĩnh (10.4).
- `scroll-behavior: auto`.
- Dàn dựng hero: hiện ngay trạng thái cuối. Showcase: sân khấu đổi tức thì theo bước, dùng SVG tĩnh thay 3D.
- Thanh tiến độ cuộn trên mobile vẫn chạy (nó là vị trí, không phải trang trí) nhưng không có easing.

### 7.4 Chuyển tiếp section và ngân sách chuyển động

- **Ranh giới section** là đường cắt chéo O3 (`clip-path` cố định, không chạy) cộng đổi nền. Đây là cách tạo nhịp mạnh
  như Endfield mà không cần hiệu ứng khi cuộn.
- **Khối màu theo cuộn:** chỉ sân khấu showcase dính (`position: sticky`); không parallax, không phóng to theo cuộn.
- **Một vòng vẽ:** cảnh 3D chỉ có `requestAnimationFrame` khi đang nội suy (≤ 400 ms sau mỗi thay đổi) hoặc khi có lượt
  trả lời; ngoài ra canvas đứng yên, GPU nghỉ. Tab ẩn (`visibilitychange`) thì dừng hẳn.
- **Ngân sách:** mỗi khung hình ≤ 4 ms JS cho cảnh; không layout thrash khi cuộn (đọc vị trí bằng IntersectionObserver,
  không `scroll` listener đọc `getBoundingClientRect` mỗi khung); INP ≤ 200 ms giữ nguyên (`tech.md` mục 3).

## 8. Luồng tài khoản, trí nhớ và quyền riêng tư

### 8.1 Đăng nhập, đăng ký, OAuth

`AuthDialog` giữ toàn bộ hành vi của `AuthModal` hiện tại: chế độ `login`, `register`, `forgot`, `resend`, `reset`,
`change`; Turnstile ở các chế độ đang có; 403 chưa xác minh → nút "Gửi lại email xác minh"; nút Google/Discord theo
`capabilities`; liên kết thông báo quyền riêng tư.

| Kích thước | Bố cục |
|---|---|
| ≥ 1024 | `Dialog split` 960: trái là panel tối 360 px với `ShearsScene` (3D, mục 10) và một câu mô tả ngắn; phải là form |
| 768–1023 | `Dialog md`, không 3D |
| < 768 | Trang toàn màn, không 3D, nút đóng ở góc trên |

Trạng thái thêm: đang gửi (nút busy), lỗi trường (dưới ô), lỗi chung (`InlineAlert` đầu form), thông báo kết quả
(`InlineAlert` ok), thông báo từ redirect OAuth (`StatusRegion`). Khi đăng nhập thành công: chuyển màn bằng khối phẳng.

### 8.2 Phương thức đăng nhập, chuyển phiên vãng lai

- Mục "Phương thức đăng nhập" ở `/tai-khoan/dang-nhap`: một hàng cho mỗi cách (Google, Discord, Mật khẩu), trạng thái chữ
  "Đã liên kết" / "Chưa liên kết", nút "Liên kết" / "Huỷ liên kết"; xác nhận huỷ liên kết ngay trong hàng (giữ cách hiện
  tại, đã đúng mẫu), lỗi hiện trong mục.
- `GuestTransferPrompt` giữ nguyên quy tắc IAM-008: nút mặc định và được focus là "Không, giữ nguyên".

### 8.3 Trí nhớ dài hạn và `/clear`

**Trí nhớ dài hạn** (`/tai-khoan/tri-nho`):

| Trạng thái | Hiển thị |
|---|---|
| Đang tải | Skeleton 3 hàng |
| Tắt | Công tắc tắt, câu giải thích hiện có |
| Bật, chưa có mục | "Chisa chưa nhớ điều gì." |
| Bật, có mục | Danh sách dày, mỗi hàng có `IconButton` "Xoá mục này" |
| Lỗi | `InlineAlert` + "Thử lại" |

Tắt công tắc và "Xoá trí nhớ dài hạn" dùng `ConfirmDialog` phá huỷ thay cho `window.confirm` (S4). Chữ trong hộp: dùng
lại đúng `CONFIRM_DISABLE`, `CONFIRM_ERASE` của `memoryApi.js` làm thân, thêm tiêu đề và nút đúng tên:

- Tắt: tiêu đề "Tắt trí nhớ dài hạn?"; nút "Tắt và xoá trí nhớ" / "Giữ trí nhớ".
- Xoá: tiêu đề "Xoá trí nhớ dài hạn?"; nút "Xoá trí nhớ" / "Giữ trí nhớ".

**`/clear`** (gõ trong ô nhập, hoặc mục "Xoá ký ức" trong menu cuộc trò chuyện):

- Gọi `DELETE /api/v2/me/memory` (WP-6, thay cho `DELETE /api/v1/chat/clear/{id}`), kể cả khi là phiên vãng lai nếu
  server cho phép; quyền do server quyết. 204 = xong; 202 `pending_retry` = đang hoàn tất trong nền.
- Hộp xác nhận (phá huỷ): tiêu đề "Xoá ký ức?"; thân: "Chisa sẽ quên mọi ký ức, mọi cuộc trò chuyện và trạng thái cảm
  xúc với tài khoản này. Trí nhớ dài hạn có công tắc riêng trong Tài khoản. Không hoàn tác được."; nút "Xoá ký ức" /
  "Giữ lại". (Câu xác nhận hiện nay "Senpai có chắc chắn muốn xóa đi mọi kỷ niệm…" là `window.confirm`, không phải
  persona server; Q6 xin duyệt thay.)
- Kết quả 204: cắt chỉ, log trống, `SystemLine` "Đã xoá ký ức và mọi cuộc trò chuyện."
- Kết quả 202: `SystemLine` "Đã xoá phần lớn ký ức. Phần còn lại sẽ được xoá trong nền."
- Lỗi: `InlineAlert` "Chưa xoá được ký ức. Thử lại sau ít phút." + "Thử lại"; không cắt chỉ.
- Ranh giới phạm vi P-5 (chỉ xoá ký ức, không xoá nguồn ingestion) do server quyết; UI không nhắc tới nguồn.
- Nếu Sếp giữ đường v1 làm rollback (`VITE_CHAT_V2=false`): lớp dữ liệu giữ nhánh v1 như hiện nay; UI không đổi (Q11).

### 8.4 Tải dữ liệu (P-2, WP-5 đã merge ở #226)

Ở `/tai-khoan/quyen-rieng-tu`. Chỉ phiên tài khoản (Bearer của tài khoản). Hợp đồng lấy từ `docs/api/openapi.json` của
`HBC`:

| Gọi | Kết quả |
|---|---|
| `POST /api/v2/me/exports` | 202 → `DataExportView`; 429 "One export per 24 hours" kèm header `Retry-After` (giây) |
| `GET /api/v2/me/exports` | 200 → mảng `DataExportView` (mới nhất trước) |
| `GET /api/v2/me/exports/{export_id}/download` | 200 tệp ZIP; 404 không còn tệp; 409 chưa sẵn sàng; 422 id sai dạng |

`DataExportView` = `{ id: uuid, status: "running" | "ready" | "failed", created_at: ISO, expires_at: ISO | null,
size_bytes: int | null }`. Tệp sống 48 giờ. Tệp là ZIP chứa JSON.

Không có cờ capability riêng cho tải dữ liệu: mục hiện cho mọi phiên tài khoản; nếu `GET /me/exports` trả 401/403 thì
ẩn khối và hiện lời mời đăng nhập lại.

```
Tải dữ liệu của bạn
Tệp ZIP (định dạng JSON) gồm cuộc trò chuyện, ký ức, trí nhớ dài hạn và thông tin tài khoản.
Tệp được giữ 48 giờ. Mỗi tài khoản tạo được một tệp mỗi 24 giờ.

[ Tạo tệp dữ liệu ]
```

| Trạng thái (bản ghi mới nhất từ `GET /me/exports`) | Hiển thị | Hành động |
|---|---|---|
| Đang tải danh sách | Skeleton hai hàng | |
| Không có bản ghi, hoặc bản mới nhất đã hết hạn (`expires_at` < bây giờ) | Đoạn giới thiệu | "Tạo tệp dữ liệu" (`primary`) |
| `running` | Thanh tiến độ không xác định + "Đang tạo tệp. Có thể rời trang này, tệp vẫn được tạo." + "Yêu cầu lúc 14:02, 26/12/2026" (`created_at`) | Không nút; hỏi lại `GET /me/exports` mỗi 10 s **chỉ khi trang đang mở và tab đang hiện**; dừng khi rời trang |
| `ready` | "Tệp đã sẵn sàng." + kích thước (`size_bytes`, ví dụ "2,4 MB"; null thì bỏ) + "Tải được tới 14:30, 28/12/2026" (`expires_at`; null thì bỏ câu) | "Tải tệp ZIP" → `fetch` có Bearer → blob → tên `chisa-du-lieu-2026-12-26.zip` |
| Đang tải xuống | Nút busy "Đang tải…", giữ bề rộng | |
| `failed` | "Chưa tạo được tệp. Tệp có thể vượt giới hạn 100 MB, hoặc máy chủ gặp lỗi. Thử tạo lại sau." | "Tạo lại" (nếu chưa tới hạn mức; nếu tới thì như 429) |
| `POST` 429 | "Mỗi tài khoản tạo được một tệp mỗi 24 giờ. Tạo lại được sau 09:15, 27/12/2026." (bây giờ + `Retry-After`; thiếu header thì bỏ giờ) | Nút vô hiệu tới giờ đó |
| Tải xuống 404 | "Tệp không còn nữa (đã hết hạn hoặc đã xoá). Tạo tệp mới nếu cần." | Làm mới danh sách |
| Tải xuống 409 | "Tệp chưa tạo xong." | Về trạng thái `running` |
| Tải xuống 422 hoặc lỗi mạng | "Chưa tải được tệp. Thử lại." | "Thử lại" |

Thời gian theo giờ máy người dùng, định dạng `HH:mm, dd/MM/yyyy`; dung lượng dùng dấu phẩy thập phân. Email (nếu có)
chỉ báo tệp đã sẵn sàng; tải chỉ trong phiên đăng nhập (Q7 thiết kế WP đã duyệt), nên không có URL tải nào ngoài phiên.

### 8.5 Xoá tài khoản (P-1, WP-4)

Nút "Xoá tài khoản…" (`danger`, icon kéo, sọc O6) ở cuối `/tai-khoan/quyen-rieng-tu`. **Chỉ hiện khi**
`GET /api/v1/auth/capabilities` có `account_deletion: true` và phiên là tài khoản (khách không thấy; server cũng trả
403 cho khách). Bấm mở `DeleteAccountDialog` (`lg`, dải sọc O6 ở mép trên).

**Bước 1: hiểu hệ quả**

```
Xoá tài khoản?

Sẽ bị xoá vĩnh viễn sau 7 ngày:
  ◆ mọi cuộc trò chuyện, ký ức và trí nhớ dài hạn
  ◆ trạng thái cảm xúc của Chisa với tài khoản này
  ◆ email, mật khẩu và các phương thức đăng nhập
  ◆ liên kết với Discord

Được giữ lại:
  ◇ nhật ký audit của hệ thống (bắt buộc giữ, không chứa nội dung trò chuyện)
  ◇ ký ức trên Discord: dùng /clear trong từng máy chủ và trong tin nhắn riêng để xoá

Trong 7 ngày chờ, tài khoản bị khoá và mọi thiết bị bị đăng xuất.
Muốn huỷ: đăng nhập lại trước ngày xoá.

Nên tải dữ liệu trước khi xoá.  [Tải dữ liệu]   (cuộn tới khối 8.4)
```

**Bước 2: xác thực lại và xác nhận** (cùng hộp)

| Tài khoản | Xác thực lại | Gửi |
|---|---|---|
| Có mật khẩu | `PasswordField` "Mật khẩu hiện tại" (`autocomplete="current-password"`, cho dán) | `current_password: "<mật khẩu>"` |
| Chỉ OAuth | Không có ô. Server yêu cầu lần đăng nhập gần nhất trong 10 phút. Nếu không, server trả 401 `reauth_required` và hộp hiện nút "Đăng nhập lại bằng Google" / "… Discord" | `current_password: null` |

- Checkbox (Q7 đã duyệt): "Tôi hiểu tài khoản sẽ bị xoá vĩnh viễn sau 7 ngày." Tick mới bật nút.
- Nút: "Xoá tài khoản" (`danger`) / "Giữ tài khoản" (`secondary`, focus mặc định).
- Request: `POST /api/v2/me/account/deletion`, Bearer của tài khoản, body **đúng hai trường**:
  `{"confirm": "delete my account", "current_password": string | null}`. Không gửi trường nào khác.
- "Đăng nhập lại" (OAuth): lưu `chisa.returnTo = "/tai-khoan/quyen-rieng-tu?xoa=1"` rồi đi luồng OAuth đăng nhập bình
  thường. Quay về (đã đăng nhập mới) thì trang mở lại hộp ở bước 2; người dùng tick và bấm lại trong 10 phút. Tham số
  `xoa=1` bị xoá khỏi URL ngay khi đọc.

| Phản hồi | UI |
|---|---|
| 202 `{"status": "scheduled", "erase_after": ISO}` | Server đã xoá cookie refresh. App xoá phiên trong bộ nhớ, quên token khách cũ, rồi chuyển màn bằng khối tới `ScheduledDeletionPage` với ngày `erase_after`. Người dùng đã bị đăng xuất |
| 401 `{"detail": {"code": "reauth_required"}}` | `InlineAlert` "Cần đăng nhập lại để xác nhận. Lần đăng nhập gần nhất đã quá 10 phút." + nút đăng nhập lại (OAuth) |
| 401 khác (tài khoản có mật khẩu) | Lỗi dưới ô "Mật khẩu không đúng." |
| 403 | "Phiên vãng lai không có tài khoản để xoá." (trường hợp hiếm: nút vốn đã ẩn) |
| 409 `admin_role_active` | `InlineAlert`: "Tài khoản đang giữ vai trò Admin nên không xoá được trên web. Người vận hành cần thu hồi vai trò trước." Nút gửi bị vô hiệu |
| 409 `{"detail": {"code": "deletion_pending", "erase_after": ISO \| null}}` | Đã có yêu cầu trước đó: chuyển tới `ScheduledDeletionPage`; `erase_after` null thì trang nói "Tài khoản đã có yêu cầu xoá." không có ngày |
| 422 | "Yêu cầu không hợp lệ. Tải lại trang rồi thử lại." (không hiện chi tiết kỹ thuật) |
| 429 | "Thử quá nhiều lần. Chờ một lát rồi thử lại." (+ giờ từ `Retry-After` nếu có) |
| Lỗi mạng / 5xx | "Chưa gửi được yêu cầu. Tài khoản chưa bị thay đổi. Thử lại." |

**`ScheduledDeletionPage`** (route `/tai-khoan/da-len-lich-xoa`, không cần phiên; khối màu O7 toàn màn, căn giữa,
không 3D):

```
Đã lên lịch xoá tài khoản
        02/01/2027            (--text-2xl, ngày từ erase_after)
Tài khoản bị khoá và đã đăng xuất trên mọi thiết bị.
Muốn giữ tài khoản: đăng nhập lại trước ngày này.
[ Về Trang chủ ]  [ Trò chuyện với tư cách khách ]
```

Ngày truyền qua `history.state` (không qua URL). Vào thẳng route mà không có state: hiện bản không ngày.

### 8.6 Đăng nhập khi tài khoản đang chờ xoá

**Nguồn tín hiệu:**

| Đường | Tín hiệu |
|---|---|
| Mật khẩu: `POST /api/v1/auth/login` | 409 `{"detail": {"code": "account_pending_deletion", "cancel_token": string \| null, "erase_after": ISO \| null}}` |
| OAuth callback | Chuyển hướng tới `PUBLIC_APP_URL/#auth_error=account_pending_deletion&cancel_token=…&erase_after=…` (**fragment**, không phải query) |

Hàm `consumeOAuthRedirect` hiện chỉ đọc query; module `auth-landing` mới đọc **cả query lẫn fragment**, lấy
`auth_error`, `cancel_token`, `erase_after`, rồi `history.replaceState` xoá fragment ngay (token không ở lại thanh địa
chỉ, lịch sử hay log). Các fragment email hiện có (`#verify-email=`, `#reset-password=`) vẫn đi qua
`consumeAuthFragment` như cũ.

**`PendingDeletionDialog`** (mở trên trang đang đứng, hoặc Trang chủ nếu đến từ OAuth):

| Dữ liệu | Hiển thị | Nút |
|---|---|---|
| `cancel_token` có, `erase_after` có | "Tài khoản đang chờ xoá" / "Tài khoản sẽ bị xoá vĩnh viễn vào 02/01/2027. Huỷ xoá để đăng nhập và dùng tiếp như cũ." | "Huỷ xoá và đăng nhập" (`primary`), "Giữ lịch xoá" |
| `cancel_token` có, `erase_after` null | Câu thứ hai thành "Tài khoản đã có yêu cầu xoá. Huỷ xoá để đăng nhập và dùng tiếp như cũ." | như trên |
| `cancel_token` null | "Không huỷ được nữa" / "Tài khoản đang được xoá vĩnh viễn, nên không thể huỷ hay đăng nhập nữa." | "Đóng" |

- "Huỷ xoá và đăng nhập" → `POST /api/v1/auth/deletion/cancel`, header `X-Chisa-Client: web`, body
  `{"cancel_token": "…"}`.
  - 200: body là phản hồi phiên như đăng nhập, kèm cookie refresh → app nhận phiên như đăng nhập thường → `StatusRegion`
    "Đã huỷ yêu cầu xoá. Tài khoản dùng được như cũ." → về route đã lưu (`chisa.returnTo`) hoặc trang đang đứng.
  - 400 (token sai, hết hạn, đã dùng, hoặc việc xoá đã bắt đầu): "Không huỷ được bằng yêu cầu này. Yêu cầu chỉ có hiệu
    lực 10 phút. Đăng nhập lại để thử huỷ lần nữa." + nút "Đăng nhập lại". Nếu việc xoá đã bắt đầu, lần đăng nhập sau sẽ
    nhận `cancel_token: null` và hiện trạng thái "Không huỷ được nữa".
  - Lỗi mạng: "Chưa gửi được. Thử lại." (token còn trong bộ nhớ, còn hạn thì thử lại được).
- Token sống 10 phút: hộp không đếm ngược (tránh áp lực), chỉ nói hạn khi lỗi.
- "Giữ lịch xoá" → đóng hộp, giữ phiên vãng lai; không gọi API.
- `cancel_token` chỉ giữ trong state của hộp: không `localStorage`, không `sessionStorage`, không log, không telemetry.

## 9. Trạng thái trống, lỗi, đang tải

Mọi vùng dữ liệu có đủ 4 trạng thái (S1, S2). Quy tắc chung:

- Không hiện loader cho tác vụ < 1 s; 1–10 s: skeleton (nội dung) hoặc nút busy (hành động); > 10 s: thanh tiến độ hoặc
  câu nói rõ việc đang chạy nền (tải dữ liệu).
- Không bao giờ hiện "trống" khi còn đang tải.
- Lỗi luôn có: điều gì hỏng, bước tiếp theo, nút thử lại khi thử lại có nghĩa. Không xin lỗi chung chung.

| Vùng | Đang tải | Trống | Lỗi |
|---|---|---|---|
| Danh sách cuộc trò chuyện | 4 hàng skeleton | "Chưa có cuộc trò chuyện nào. Nhắn cho Chisa để bắt đầu." + nút "Cuộc trò chuyện mới" (focus ô nhập) | "Không tải được danh sách cuộc trò chuyện." + "Thử lại" |
| Luồng chat | 6.3 | Màn trống với lời chào | 6.3 |
| Nguồn trong câu trả lời | (đến cùng câu trả lời) | Không vẽ khu nguồn | Ảnh nguồn lỗi: ẩn ảnh, giữ chữ |
| Panel cảm xúc | Thanh rỗng tĩnh | 6.4 | 6.4 |
| Trí nhớ dài hạn | 8.3 | 8.3 | 8.3 |
| Phương thức đăng nhập | (dữ liệu có sẵn trong phiên) | | Lỗi liên kết hiện trong mục |
| Tải dữ liệu | 8.4 | 8.4 | 8.4 |
| Admin audit | Skeleton bảng 5 hàng | 6.5 | 6.5 |
| 3D | Phương án 2D hiện ngay, cảnh 3D thay vào khi sẵn sàng | | Lỗi WebGL: giữ phương án 2D, không báo lỗi |
| Toàn app: JS lỗi | `ErrorBoundary`: "Trang gặp lỗi. Tải lại trang để tiếp tục." + "Tải lại" | | |
| Tắt JavaScript | `<noscript>`: "Chisa cần JavaScript để trò chuyện." | | |

## 10. 3D: dùng ở đâu và vì sao

### 10.1 Danh sách

Mọi cảnh là **đám mây điểm và đường chỉ** (không mesh tô bóng, không texture), cùng ngôn ngữ "bản vẽ kỹ thuật" và cùng
một renderer. Từ 2026-12-26 Sếp cho dùng model Chisa, Kumokiri và Tacet Mark (mục 10.6); chúng cũng được vẽ bằng điểm và
đường, không tô bóng, để cùng một ngôn ngữ với các cảnh procedural.

| Mã | Cảnh | Ở đâu | Vì sao | Loại |
|---|---|---|---|---|
| **3D-1** | `LoomScene`: **khung chỉ** (khoảng 64 sợi căng hội tụ về một nút thắt) | Hero Trang chủ | Hình ảnh đầu tiên của site: mọi sợi chỉ (mọi cuộc trò chuyện) nối về Chisa; nút thắt nằm đúng độ cao sợi chỉ của cột chữ | **procedural** |
| **3D-2** | `SpoolScene`: **cuộn chỉ** (lõi, hai vành, chỉ quấn) | Showcase "Trí nhớ" ở Giới thiệu | Ký ức là chỉ quấn vào cuộn; cuộn qua bước là quấn thêm; bước 3 cắt chỉ | **procedural** (prototype đã chạy) |
| **3D-3** | `ResonanceScene`: **cuộn chỉ cộng hưởng** (8 dải xoắn quanh lõi) | Panel cảm xúc ở Trò chuyện; sheet cảm xúc mobile | 8 chiều cảm xúc RESONA thành một hình nhìn một liếc; bổ trợ `EmotionMeter` | **procedural** |
| **3D-4** | `BookScene`: **sách cũ mở** | Showcase "Dẫn nguồn" | Tư liệu gốc; sợi chỉ nối trang sách tới số nguồn | **needs model** (placeholder procedural) |
| **3D-5** | `ForkScene`: **âm thoa** và sóng | Showcase "Cảm xúc" | Cộng hưởng là ngôn ngữ của Wuthering Waves; âm thoa phát 8 dải sóng | **needs model** hoặc procedural (âm thoa là hình đơn giản, dựng bằng code được) |
| **3D-6** | `NetworkScene`: **mạng chỉ** nối nhiều nút | Showcase "Discord" | Một Chisa, nhiều máy chủ, ký ức riêng mỗi máy chủ | **procedural** |
| **3D-7** | `KumokiriScene`: **Kumokiri**, vũ khí kéo của Chisa (thay kéo thợ may M1) | Showcase "Trí nhớ" bước 3 (hai lưỡi khép cắt chỉ); panel trái hộp đăng nhập ≥ 1024 px | Motif cắt chỉ = xoá ký ức (đã duyệt), nay bằng chính vũ khí của Chisa | **asset game** `kumokiri.glb` (mục 10.6); thiếu thì placeholder procedural kéo |
| **3D-8** | `ChisaFigure`: **model Chisa** vẽ bằng điểm | Showcase "Cảm xúc" ở Giới thiệu; đầu panel cảm xúc ở Trò chuyện (≥ 1280 px) | Tư thế và ánh sáng đổi theo trạng thái RESONA thật, nên hình cho biết cảm xúc hiện tại | **asset game** `chisa_web.glb`; thiếu thì dấu O8 (`ChisaMark`) |
| **3D-9** | `TacetMark`: **Tacet Mark** | SVG: dấu thương hiệu trên rail và loader; GLB: tuỳ chọn ở mở đầu Giới thiệu | Dấu Âm Hằng của Chisa, nhận diện nhân vật | **asset game** `tacet_mark.svg` / `.glb`; thiếu thì dấu O8 |

Từ vòng 5, 3D-2, 3D-7, 3D-9 (GLB) và 3D-8 trên trang Giới thiệu dùng chung **một sân khấu hạt** (`ParticleShowcase`,
mục 10.8): cùng một đám mây điểm đổi hình giữa các model bằng hiệu ứng tan, mưa hạt và kết hình như Endfield. Cuộn chỉ
được giữ (là một model trong sân khấu), không bỏ.

Tại một thời điểm chỉ có **một** canvas WebGL (`SceneHost`): cảnh trong khung nhìn mượn canvas, cảnh rời khung nhìn nhả.
Trang Trò chuyện chỉ nạp 3D-3; Trang chủ chỉ 3D-1; Giới thiệu nạp từng cảnh khi section của nó sắp vào khung nhìn.

### 10.2 Cảnh procedural

| Cảnh | Hình học | Ánh xạ dữ liệu / bước | Số điểm |
|---|---|---|---|
| 3D-1 khung chỉ | 64 đường cong bậc hai từ điểm trên mép khung tới nút thắt; 1 trong 5 sợi màu `--block-thread`, còn lại `--on-block` độ mờ 0,35 | Không dữ liệu; vị trí nút thắt theo bố cục | ≤ 64 × 96 đỉnh đường |
| 3D-2 cuộn chỉ | Lõi trụ (bán kính 0,5) và hai vành (đĩa rải điểm, bán kính 0,5 tới 0,95) khoảng 5 000 điểm; chỉ quấn là đường xoắn 6 000 điểm bán kính 0,54 | Uniform `wound ∈ [0,1]` cắt chỉ phía trên độ cao đã quấn: bước 1 = 0,33, bước 2 = 0,66; bước 3 = chỉ rời cuộn theo đường cong | 11 000 |
| 3D-3 cộng hưởng | 8 đường xoắn, mỗi đường khoảng 1 500 điểm; lõi mờ 1 000 điểm | Chiều `i`, giá trị `v` → bán kính `r0 + v·Δr`, độ sáng `0,35 + 0,65·v`; dải vừa đổi tô `--accent` 400 ms | ≤ 13 000 |
| 3D-5 âm thoa (fallback) | Hai nhánh trụ dẹt, cuống, đế, rải điểm trên mặt; 8 vòng sóng đồng tâm | Biên độ vòng `i` theo chiều cảm xúc mẫu | ≤ 8 000 |
| 3D-6 mạng chỉ | 7 nút (vòng điểm) đặt trên mặt cầu, sợi chỉ cong nối nút trung tâm tới từng nút | Bước 2 tách mỗi nút thành vòng ký ức riêng | ≤ 6 000 |

- Màu lấy từ token qua `getComputedStyle` để khớp chế độ màu; đổi chế độ thì cảnh vẽ lại một lần.
- Camera cố định, nghiêng 20 tới 25°. Tương tác chuột, chạm, bàn phím theo mục 10.5. Không tự xoay khi không ai chạm.
- Canvas `aria-hidden`; lớp bắt kéo phía trên canvas có nhãn (mục 10.5); nội dung đọc được nằm ở chữ của bước và
  `FactList`.

### 10.3 Model cần tìm (giao agent khác tìm)

Quy tắc chung cho mọi model: giấy phép **CC0** (ưu tiên) hoặc **CC-BY 4.0** (ghi công trong
`docs/design/ui-redesign/CREDITS.md` và trang Giới thiệu); không CC-BY-NC, không "Editorial", không model trích từ game,
không gì của Gryphline, Hypergryph. Asset của Kuro Games theo mục 10.6 (Sếp duyệt 2026-12-26), không theo mục này. Định dạng glTF/GLB, OBJ hoặc FBX (chỉ dùng lúc build). Không cần
texture. Nguồn gợi ý: Poly Haven, Kenney, ambientCG, Smithsonian 3D (CC0), Sketchfab lọc CC0/CC-BY, Quaternius, Poly Pizza.

| Mã | Vật thể | Yêu cầu hình | Polycount | Phong cách | Nếu không tìm được |
|---|---|---|---|---|---|
| **M1** (3D-7, chỉ còn là placeholder khi chưa có `kumokiri.glb`) | **Kéo thợ may (tailor's shears)** cổ điển, hai lưỡi dài, tay cầm vòng, không thương hiệu | Hai lưỡi là hai đối tượng hoặc tách được để xoay quanh chốt | 2 000–50 000 tam giác | Thực tế hoặc low-poly sạch; không hoạt hình | Placeholder procedural: hai lưỡi là tam giác dài rải điểm, hai vòng tay cầm, một chốt |
| **M2** (3D-4) | **Sách bìa cứng cũ, đang mở** khoảng 90–120°, thấy gáy và mép trang | Một mesh; trang có độ cong; tốt nhất có vài trang rời để lật (không bắt buộc) | 1 000–30 000 tam giác | Thực tế, không chữ, không logo trên bìa | Placeholder procedural: hai mặt cong (trang) + hộp mỏng (bìa), rải điểm |
| **M3** (3D-5, tuỳ chọn) | **Âm thoa** kim loại có đế cộng hưởng hoặc không | Hai nhánh song song, cuống | 500–10 000 tam giác | Thực tế | Dựng procedural (10.2), không cần tìm |

**Xử lý offline:** script dev-only (`frontend/scripts/bake-points.mjs`, chạy bằng Node với three.js là devDependency)
đọc model, lấy mẫu bề mặt (`MeshSurfaceSampler`) thành 6 000–12 000 điểm, lượng tử hoá Int16, ghi
`public/scenes/<tên>.bin` (mục tiêu ≤ 64 kB mỗi cảnh, nén gzip/br bởi Caddy). Runtime không nạp glTF và không có
three.js (`tech.md` mục 2.6).

### 10.4 Điều kiện bật 3D và phương án thay

3D chỉ chạy khi **tất cả** đúng:

- Có WebGL2 (`canvas.getContext('webgl2')` thành công);
- Không `navigator.connection.saveData`;
- `navigator.deviceMemory` không có hoặc > 2;
- Công tắc "Hiệu ứng 3D" ở `/tai-khoan/giao-dien` đang bật (mặc định bật);
- Vùng chứa đang hoặc sắp hiển thị (IntersectionObserver, lề 50 % khung nhìn) và tab đang mở.

Giảm chuyển động không tắt 3D (từ 2026-12-26): cảnh vẫn hiện và xoay tay được, chỉ bỏ parallax, quán tính và nội suy (10.5).

Ngược lại: SVG 2D tĩnh, cùng kích thước, cùng dữ liệu, đổi theo bước như 3D (không nội suy). Mất context WebGL
(`webglcontextlost`): chuyển ngay sang 2D, không thử lại trong phiên. Phương án 2D luôn hiện trước, cảnh 3D thay vào khi
sẵn sàng, nên không có ô trống lúc nạp.

### 10.5 Tương tác chuột, chạm, bàn phím

Học từ Endfield (`reference-analysis.md` mục 15): model là thứ duy nhất phản hồi chuột, cho xoay để xem và tự về tư thế
đẹp, không chiếm cuộn. Luật: mỗi tương tác phải lộ ra hoặc điều khiển một thứ thật (một góc nhìn, một con số, một trạng
thái), không có hiệu ứng chỉ để vui mắt.

| Cảnh | Chuột | Chạm | Bàn phím | Giảm chuyển động |
|---|---|---|---|---|
| 3D-1 khung chỉ (hero) | Rê trong khối hero: nút thắt nghiêng về con trỏ tối đa 28 px, các sợi căng lại theo (đầu sợi ở mép khung đứng yên); rời khối thì về giữa. Nội suy 0,14 mỗi khung, dừng vòng vẽ khi tới đích | Không có (không có "rê" khi chạm) | Không có (thuần trang trí có nghĩa, không chứa thông tin riêng) | Tắt hẳn |
| 3D-2 cuộn chỉ, 3D-4 sách, 3D-5 âm thoa, 3D-6 mạng chỉ (Giới thiệu) | Kéo trên model: ngang xoay quanh trục đứng (0,008 rad/px), dọc nghiêng ±0,35 rad. Thả: quán tính, vận tốc × 0,92 mỗi khung. Đứng yên 2,5 s: về tư thế của bước hiện tại, nội suy 0,06 mỗi khung. Con trỏ `grab`, lúc giữ `grabbing` | Kéo ngang trên model xoay; vuốt dọc cuộn trang (`touch-action: pan-y` trên lớp bắt kéo, chỉ phủ vùng model, không phủ cả sân khấu). Không nghiêng dọc khi chạm | Lớp bắt kéo `tabindex="0"`, `role="img"`, `aria-roledescription="mô hình 3D"`, nhãn nêu tên vật và trạng thái ("Cuộn chỉ trí nhớ, quấn 2 phần 3. Kéo hoặc dùng phím mũi tên trái phải để xoay."). ←/→ xoay 15° mỗi lần, không cuộn trang | Vẫn kéo xoay được; không quán tính; về tư thế ngay (không nội suy) sau 2,5 s; bước cuộn đổi trạng thái tức thì |
| 3D-7 Kumokiri | Như hàng trên, thêm: kéo trên một lưỡi (raycast trúng `blade_main` hoặc `blade_secondary`) thì **mở/khép hai lưỡi quanh `pivot`** (0°–38°), kéo chỗ khác thì xoay. Ở bước 3 của "Trí nhớ", khép hết lưỡi = sợi chỉ đứt (cùng hành động với `/clear`, chỉ minh hoạ, không gọi API) | Một ngón: xoay; mở/khép bằng nút "Mở lưỡi" bên dưới (vùng chạm 44 px) vì kéo trên lưỡi nhỏ quá với ngón tay | ←/→ xoay, ↑/↓ mở/khép lưỡi; nhãn nêu góc mở ("Kumokiri, lưỡi mở 20 độ") | Như hàng trên; cắt chỉ hiện ngay, không hoạt cảnh. 27/12: bản kim loại ở Dấu ấn dùng bấm/giữ để cắt, xem 10.11b |
| 3D-8 Chisa | Kéo xoay quanh trục đứng (không nghiêng, tránh góc nhìn xấu). Quán tính, về tư thế sau 2,5 s. Tư thế = chiều RESONA trội nhất (`trust`, `attachment`, `shyness`, `curiosity`, `calm`, `joy`, `sadness`, `annoyance`, hoặc `idle` khi chưa có dữ liệu); chuyển tư thế 600 ms khi chiều trội đổi. Ánh sáng: độ sáng điểm theo cường độ chiều trội, một đèn viền `--accent` khi chiều trội là `annoyance` hoặc `sadness` | Như cuộn chỉ | ←/→ xoay; nhãn nêu tư thế bằng chữ ("Chisa, đang bình yên") và đọc cùng `EmotionMeter` | Không đổi tư thế bằng hoạt cảnh: đổi thẳng sang tư thế cuối; vẫn xoay tay được |
| 3D-3 cuộn cộng hưởng (chat) | Rê lên một dải: dải đó tô `--accent`, chú thích nổi cạnh con trỏ "Gắn bó 0,62" (tên chiều + giá trị thật, cùng số với `EmotionMeter`). Không xoay (panel hẹp, không cần) | Chạm một dải: hiện chú thích 3 s | Mỗi chiều đã có trong `EmotionMeter` (danh sách đọc được), canvas không cần focus | Chú thích hiện không mờ dần |

**Không có WebGL** (hoặc điều kiện 10.4 không đạt): SVG tĩnh, không kéo, không lớp bắt kéo, không chú thích nổi; nhãn
của SVG nêu cùng trạng thái. Điều kiện 10.4 đổi một chỗ: giảm chuyển động **không** tắt 3D nữa (vì xoay tay vẫn được),
chỉ tắt parallax, quán tính và mọi nội suy.

**Hiệu năng:** sự kiện con trỏ chỉ gắn trên lớp bắt kéo hoặc khối hero, gộp về một lần vẽ mỗi khung
(`requestAnimationFrame`), không setState của React khi rê (giá trị nằm trong ref của cảnh); `setPointerCapture` khi kéo
để thả ngoài canvas vẫn kết thúc; vòng vẽ dừng khi đã đứng yên và đã về tư thế. Hint "Kéo để xoay ..." là chữ 12 px trên
sân khấu, ẩn khi không có WebGL.

### 10.6 Asset từ game (Sếp duyệt 2026-12-26)

Quyết định của Sếp thay luật cũ "không dùng asset của Kuro Games": được dùng icon giao diện, Tacet Mark, Kumokiri và
model Chisa, với ba điều kiện:

1. **Không commit** vào repo (repo công khai). Mọi tệp nằm trong `frontend/public/game-assets/`, thư mục này nằm trong
   `.gitignore`. Triển khai chép thư mục lên VPS riêng (`tech.md` mục 8, WP-UI-13).
2. **Luôn có phương án thay của dự án**: thiếu tệp thì dùng SVG hoặc placeholder procedural của chúng ta, không lỗi,
   không ô trống (`tech.md` mục 2.10).
3. **Ghi công** ở chân trang mọi trang: "Dự án cá nhân của người hâm mộ, không liên kết với Kuro Games. Nhân vật Chisa,
   icon và thiết kế trong game thuộc về Kuro Games." Model của tác giả khác (nếu có) ghi tên và giấy phép theo yêu cầu
   giấy phép, ở trang Giới thiệu và `CREDITS` triển khai cùng thư mục asset.

Lời thoại persona không đổi (CON-001).

| Asset | Tệp (do agent dựng 3D xuất ra `chisa_game_assets/`, chép vào `game-assets/`) | Ở đâu | Thay khi thiếu |
|---|---|---|---|
| Tacet Mark | `tacet_mark.svg`, `tacet_mark.glb`, `tacet_mark.webp` | SVG: dấu trên đầu rail (thay O8 ở vị trí thương hiệu), loader chuyển trang (vẽ dần nét, một lần, không lặp), favicon thì **không** (favicon được commit). GLB: tuỳ chọn ở mở đầu Giới thiệu, xoay tay được | Dấu O8 |
| Kumokiri | `kumokiri.glb` (node `blade_main`, `blade_secondary`, `pivot`), `kumokiri.webp` | 3D-7: showcase "Trí nhớ" bước 3 và panel trái hộp đăng nhập | Kéo procedural (M1 placeholder) |
| Chisa | `chisa_web.glb` (khoảng 3 MB, Draco, khung xương, 9 hoạt cảnh tư thế theo tên chiều RESONA + `idle`, không morph mặt), `chisa_web.webp` | 3D-8: showcase "Cảm xúc" ở Giới thiệu; đầu panel cảm xúc ở Trò chuyện ≥ 1280 px. Nạp lười khi vùng sắp vào khung nhìn; máy yếu, `saveData` hoặc tắt "Hiệu ứng 3D" thì dùng ảnh WebP tĩnh | Ảnh WebP; thiếu cả ảnh thì `ChisaMark` |
| Icon giao diện | `icons/*.png` (mục 10.7) | Rail, nút tài khoản, trạng thái | SVG một nét của dự án |

Avatar trong chat vẫn để trống tạm (Sếp gửi sau); model Chisa không thay avatar.

### 10.7 Icon từ game

Nguồn: `Category:UI_Icons` trên wiki Wuthering Waves (fandom), tải qua MediaWiki API, khoảng 1 yêu cầu mỗi giây,
User-Agent chung, chỉ những icon có chỗ dùng. Danh mục chỉ có 84 icon, chủ yếu là menu game (nhiệm vụ, ba lô, sự kiện),
nên chỉ thay được icon điều hướng và vài nút tài khoản; nút thao tác (gửi, xoá, đóng, menu, đổi chế độ màu) và trạng
thái vẫn dùng SVG.

| Chỗ dùng | Icon game (tên tệp wiki) | Tệp cục bộ | Vì sao hợp |
|---|---|---|---|
| Rail: Trang chủ | Icon Map | `icons/home.png` | Bản đồ = điểm xuất phát |
| Rail: Giới thiệu | Icon Guidebook | `icons/about.png` | Sổ hướng dẫn |
| Rail: Trò chuyện | Icon Friends | `icons/chat.png` | Bạn bè, trò chuyện |
| Rail: Discord | Icon Co-op Mode | `icons/discord.png` | Chơi nhiều người, máy chủ chung |
| Rail: Tài khoản | Icon Resonators | `icons/account.png` | Hồ sơ nhân vật |
| Tài khoản: Giao diện | Icon Settings | `icons/settings.png` | Cài đặt |
| Rail: Admin | Icon Utilities | `icons/admin.png` | Công cụ |
| Thông báo quyền riêng tư | Icon Announcement | `icons/notice.png` | Thông báo |
| Đăng xuất | Icon Quit Game | `icons/signout.png` | Thoát |
| Tài khoản: Trí nhớ | Icon Data Bank | `icons/memory.png` | Kho dữ liệu |
| Tài khoản: Tải dữ liệu | Icon Backpack | `icons/export.png` | Mang đồ theo |

Đã tải **11** tệp PNG gốc (84–132 px, tổng 78 kB; wiki mặc định trả WebP nên tải kèm `format=original`). Giữ SVG cho: gửi, dừng, xoá/cắt, đóng, menu, mũi tên bước, đổi
chế độ màu, cảnh báo, ok, đang chạy, 8 chiều cảm xúc (danh mục không có icon cảm xúc; cảm xúc đọc bằng chữ và thanh).

Cách hiển thị: icon game là ảnh màu trên nền trong suốt; dùng làm **mask** (`mask-image`) tô bằng `currentColor`, nên
đổi màu theo chế độ và trạng thái như SVG, đạt tương phản như chữ cạnh nó (≥ 4,5:1 cho icon trạng thái, ≥ 3:1 cho icon
control). Kích thước 28 px (nét của icon game mảnh, 24 px làm mất chi tiết; đo trên prototype) trong vùng chạm 44 px; màu `--ink` thay vì `--ink-muted` vì cùng lý do. Ảnh luôn `aria-hidden`; tên nằm ở nhãn của link hoặc nút (nút chỉ có
icon giữ `aria-label` và tooltip như cũ). Không dùng icon game để trang trí đầu tiêu đề (NM11).

### 10.8 Sân khấu hạt: xoay và đổi model (vòng 5)

Sếp chê cuộn chỉ và màu của nó "phèn", yêu cầu học cách Endfield xoay model và đổi model bằng đám mây hạt (video khảo sát
từ 0:40). Số đo ở `reference-analysis.md` 16.1–16.2. Thiết kế lại theo bản sắc Chisa: đen và đỏ, chế độ sáng vẫn giữ sân
khấu đen trong khung trắng Endfield.

**Model và điểm.** Mỗi model là một tệp điểm nướng sẵn (`points/<tên>.bin`, định dạng `CHPT` ở `tech.md` 2.12), lấy mẫu
từ chính mesh: điểm rải theo diện tích mặt, cộng 1/3 số điểm nằm trên cạnh sắc (góc gấp > 30° hoặc cạnh biên), nên hình
đọc như bản vẽ kỹ thuật bằng hạt (Endfield cũng dồn điểm lên cạnh). Mỗi điểm mang mã phần (`part`): Kumokiri có
`blade_main` 0, `blade_secondary` 1, `pivot` 2 (lưỡi mở quanh chốt); cuộn chỉ có lõi, vành, cạnh vành và chỉ đỏ.

| Model | Nguồn điểm | Thay khi thiếu |
|---|---|---|
| Cuộn chỉ (3D-2) | Procedural trong code (được commit) | Luôn có |
| Kumokiri (3D-7) | `kumokiri.glb` → `points/kumokiri.bin` (16 000 điểm) | Kéo procedural |
| Tacet Mark (3D-9) | `tacet_mark.glb` → `points/tacet_mark.bin` | Dấu sóng procedural |
| Chisa (3D-8) | `chisa_web.glb` khi agent dựng 3D xong (trang Giới thiệu dùng điểm; panel chat dùng GLB có tư thế, mục 10.5) | Không có trong sân khấu |

**Đổi model (1,9 s, một vertex shader).** Mỗi điểm có `aStart` (vị trí ở model cũ) và `aTarget` (model mới), một số ngẫu
nhiên `aSeed`; JS chỉ đẩy `uProgress` 0 → 1, mọi chuyển động tính trên GPU. Ghép cặp điểm cũ/mới ngẫu nhiên.

| Pha | `uProgress` | Điều xảy ra | Theo Endfield |
|---|---|---|---|
| Tan | 0 → 0,30 | Model cũ trôi theo trường curl noise (2 bậc, không phân kỳ), mờ dần `1 − smoothstep(.55, 1)`, 6 % điểm ngả đỏ | Tan từ dưới lên, ánh vàng ấm khoảng 0,45 s; ánh vàng đổi thành đỏ Chisa |
| Mưa | 0,18 → 0,8 | Điểm mới rơi từ trên (cao 1,3 đơn vị) xuống chỗ của nó, **theo độ cao: phần dưới tới trước** (`start = .18 + .25·h + .08·seed`), mỗi điểm bay 0,49 của tiến trình, `easeOutCubic`; 1 trong 5 điểm kéo vệt dài (`LINES`, trễ 0,04, độ mờ 0,22) | Vệt dọc mảnh, dựng từ dưới lên, khoảng 1,3 s |
| Kết hình | → 1 | Điểm cuối cùng chạm đích đúng ở 1; năng lượng chuyển động giảm một nửa mỗi khoảng 0,35 s | Ease-out, tổng 1,7–2,0 s |

Bấm đổi model khi đang đổi thì xếp hàng, chạy ngay sau. Xoay được trong suốt lúc đổi; tư thế nghỉ chuyển dần từ model cũ
sang model mới (không giật góc).

**Vì sao trông "đắt" (và cách làm lại không dùng glow).** Endfield không có bloom; độ sáng đến từ **cộng dồn điểm chồng
nhau** (lúc mưa đỉnh sáng gấp khoảng 2 lần lúc nghỉ). Chúng ta làm giống: blend cộng (`ONE, ONE`, màu nhân sẵn alpha),
kích thước điểm theo phối cảnh, **độ sáng theo chiều sâu** (`mix(.22, .95, depth)`, điểm xa tối đi), điểm tròn mềm 2–3 px
CSS. Màu: mực `--stage-ink` #F5F1F1 (trắng ngà ấm) cho thân, đỏ `--stage-thread` #FF3B53 cho phần mang nghĩa (chỉ ký ức,
chốt Kumokiri) và các điểm đang bay. Mỗi model có hệ số sáng riêng (`gain`, cuộn chỉ 1, Kumokiri 0,7, Tacet Mark 0,6) vì
model mảnh dồn điểm nên dễ cháy trắng; hệ số nội suy trong lúc đổi.

**Sân khấu.** Nền `--stage-0`: đen #000 ở chế độ sáng (khối đen trong trang trắng, như Endfield đặt model trên nền tối),
#0F0A0B ở chế độ tối để tách khỏi nền trang #000. Không vignette, không lưới nền (NM13). Vòng 8: nền sân khấu dùng
`--stage-bg` (đỏ nhẹ từ góc dưới trái, mục 3.5.2), ngoại lệ NM12 Sếp đã duyệt.
Bộ chọn model: nút trước/sau 44 px khung mỏng (Q22), tên model (`aria-live="polite"`), số "2/3". Mỗi model có tỉ lệ,
góc nghiêng, độ lệch tâm và góc nghỉ riêng (Kumokiri nằm chéo 24°, lệch trái để cân với thước dọc).

**Xoay (học từ Endfield, mục 16.1).** Kéo: góc theo con trỏ nhưng làm mượt 18/s (không giật theo từng sự kiện); thả: quán
tính × 0,92 mỗi khung 60 Hz (dừng trong khoảng 0,5 s như Endfield); đứng yên 1,2 s thì **lò xo tới hạn** (ω = 7/s, không
vọt quá) đưa model về góc nghỉ trong khoảng 1 s, vận tốc quán tính còn lại được chuyển cho lò xo để hai lực không giằng
nhau. Không tự xoay khi không ai chạm. Phím, chạm và nhãn như 10.5 (thay 2,5 s bằng 1,2 s và nội suy bằng lò xo).

**Cấp thiết bị.** Chọn một lần khi tạo canvas:

| Cấp | Khi nào | Điểm | DPR tối đa | Vệt |
|---|---|---|---|---|
| Cao | Desktop, ≥ 5 lõi CPU | 16 000 | 1,5 | 1/5 điểm |
| Vừa | ≤ 4 lõi, hoặc màn < 768 px, hoặc con trỏ thô (điện thoại, máy tính bảng) | 8 000 | 1 | 1/5 điểm |
| Thấp | 30 khung liên tiếp > 33 ms (hạ một bậc, một lần, dựng lại buffer; prototype chỉ ghi log), hoặc `?tier=low` | 4 000 | 1 | Không |

Ngân sách: một draw `POINTS` + một draw `LINES` mỗi khung, ≤ 2 ms GPU ở cấp cao trên GPU tích hợp; vòng vẽ dừng khi đã
đứng yên và không có đổi model; canvas rời khung nhìn thì nhả.

**Giảm chuyển động:** đổi model tức thì (không tan, không mưa), không quán tính, về góc nghỉ ngay; vẫn xoay tay được.
**Không WebGL2/WebGL:** SVG tĩnh của model hiện tại (10.4), bộ chọn vẫn đổi được SVG.

`freezeAt(p)` trong prototype chỉ để chụp ảnh giữa lúc đổi; không có trong sản phẩm.

### 10.8b Sân khấu hạt "Dấu ấn" (vòng 6, thay luật trả về tư thế nghỉ của 10.8)

- Chỉ Kumokiri và Tacet Mark (Sếp quyết 26/12: Chisa không lên sân khấu hạt). Điểm lấy mẫu lại từ `kumokiri.glb` mới
  (có hoa văn và tua `tassel`; tua đi theo lưỡi chính khi mở) và `tacet_mark.glb`.
- **Xoáy khi đổi model:** cộng thêm một góc quanh trục đứng theo tiến độ, mỗi hạt lệch pha và bán kính; 1,9 s.
- **Xoay là một trạng thái liên tục** (góc + vận tốc góc), giữ nguyên qua lần đổi: model mới thừa hưởng góc và vận
  tốc hiện tại; xoáy chỉ cộng thêm và kết thúc ở vận tốc phụ bằng 0, nên không khựng sau khi đổi. Đo 5 lần đổi liên
  tiếp: 0 khung vận tốc 0.
- **Tự xoay khi rảnh:** `AUTO_YAW_SPEED` 6°/s, chiều cố định `IDLE_YAW_DIRECTION = +1` (ngược kim đồng hồ nhìn từ
  trên, mặt trước đi trái → phải); xoáy dùng cùng dấu.
- **Kéo rồi thả:** model ở yên góc người dùng để lại, không bật về tư thế nghỉ. Vận tốc lúc thả giảm dần về vận tốc tự
  xoay: cùng chiều thì trôi tự nhiên (`INERTIA_DAMPING = 3 / IDLE_EASE_S`, `IDLE_EASE_S` 1 s); ngược chiều thì phanh
  mạnh (`BRAKE_DAMPING` 18/s, cú quăng 6 rad/s dừng sau ~0,23 s) rồi tăng dần sang chiều đúng, vận tốc liên tục. Pitch
  về ngang sau 1,2 s. Phím mũi tên theo cùng luật.
- Dừng khi ra khỏi màn hoặc tab ẩn. Giảm chuyển động: không tự xoay, không quán tính, góc đứng yên chỗ thả.

### 10.9 Cắt không gian (thay cuộn chỉ, vòng 6)

Nhịp theo cuộn: chỉ căng → xoắn vàng khoá → xuyên lớp → nhát chém Kumokiri → mảnh đỏ → lộ cảnh; cuộn ngược thì chạy
ngược; giảm chuyển động thì một khung tĩnh mỗi nhịp; máy yếu bớt lớp và mảnh. Một canvas WebGL, toàn bộ là hình
thủ tục.

1. **Màu lớp theo độ sâu** (reference-analysis 17.6): lớp ngoài đỏ `--cut-layer-outer`, từ giữa độ sâu chuyển qua
   `--cut-layer-mid` sang xanh tím `--cut-layer-inner`, lõi và xoắn vàng sáng tím nhạt `--cut-core`; nội suy OKLab.
   Khi zoom vào trong, màu đậm dần sang tím; cuộn ngược thì ngược lại. Sợi chỉ và nhát chém giữ đỏ; mảnh vỡ lấy màu
   lớp camera đang ở. Khung tĩnh giảm chuyển động có cùng dải màu.
2. **Phạm vi cuộn (10.9.8):** tiến độ = (scrollY − start) / (end − start) với `end = min(cuối mục, maxScroll)`, nên
   luôn chạm 1,0 ở đáy trang dù mục ngắn. Đã kiểm 1440 (start 310, end 1195, maxScroll 1455: tiến độ 1/1 ở đáy).
3. Không chớp trắng toàn màn (WCAG 2.3.1).

### 10.10 Chisa có rig: ba trang phục (vòng 6)

- File: `chisa/{torn,default,swimsuit}/chisa_<outfit>_web.glb` (2,46–2,86 MB, Draco), mỗi file 18 clip giống nhau,
  33 morph chung; `swimsuit` có thêm 10 morph `swimsuit__*` và skeleton riêng.
- **Chọn trang phục** `selectOutfit` (thuần, theo lượt): `torn` khi max(sadness, irritation) ≥ 0,40 (ra < 0,30, vào
  sau 1 lượt, ra sau 2); `swimsuit` khi attachment ≥ 0,90 (ra < 0,85, vào sau 2 lượt, ra sau 1); còn lại `default`.
  Ưu tiên torn > swimsuit > default: Chisa đang buồn không bao giờ mặc đồ ăn mừng.
- **Chọn clip** `resolveClip(outfit, label, intensity)`: ưu tiên clip riêng `<outfit>__<name>`, rồi clip chung; dưới
  0,5 dùng `<label>_low`. Từ vòng 11 mỗi trạng thái phát **đúng một clip nguyên vẹn** (không trộn xoay khớp), xem 10.10b.
- Đổi trang phục: crossfade ngắn (240 ms), giảm chuyển động thì đổi tức thì. Hạt xoáy chỉ dành cho Kumokiri và Tacet Mark.
- Vật liệu: giữ `alphaMode`; BLEND thì `depthWrite = false` và vẽ sau; mọi vật liệu hai mặt.
- Khung hình: panel cảm xúc trang chat (≥ 1280 px) và mục "Cảm xúc" trang Giới thiệu dùng khung ngực trở lên.
- **Giới hạn đã biết:** `torn` và `default` gần như giống hệt ở cả khung toàn thân lẫn khung ngực (chỉ khác texture
  hư hại ở vạt áo dưới), nên người dùng khó thấy khác biệt. Đề xuất: thêm một dấu hiệu nhỏ ở chip trang phục, hoặc
  khung rộng hơn khi đang `torn`.
- An toàn: chỉ hình ảnh trang phục đổi; persona và logic guard không đụng tới.
- Vật liệu đích: kiểu MToon (tech 2.15). Ảnh chụp trang phục đồ bơi không commit vào repo công khai.
- Bản dựng thử dùng ảnh tĩnh render bằng Blender (Eevee, môi trường `kumokiri_env.hdr`) cho đúng khung và vật liệu,
  điều khiển bởi đúng `selectOutfit`/`resolveClip`; bản thật render GLB trực tiếp (xem tech 2.15 và Q35).

### 10.10b Chuyển cảm xúc có chuyển động (vòng 7)

Hợp đồng chuẩn giữa avatar và RESONA (trường đọc từ `turn.completed`, hằng số RESONA phụ thuộc, luật trang phục và
clip, checklist cập nhật): [avatar-resona-contract.md](../avatar-resona-contract.md). Sửa luật ở đây thì sửa cả tài liệu đó.

Sếp 26/12: đổi cảm xúc phải có chuyển động, không cắt từ tư thế này sang tư thế kia.

1. **Phát nguyên clip (vòng 11, Sếp duyệt 27/12).** Trộn nhiều clip theo góc xoay khớp làm vỡ tiếp xúc: tay dừng giữa
   không trung, hai tay đang nắm tách ra, cử chỉ nửa vời (khảo sát tư thế 27/12: Vui cũ = 0,875 joy + 0,125 joy_low; ở
   0,6 mọi cử chỉ là ba phần tư `_low`). Nay mỗi trạng thái chọn **đúng một** clip (18 clip, chung kênh xương và 33 morph
   mặt); hai clip chỉ chồng nhau trong lúc crossfade.
2. **Dải cường độ** (`pose-select.js`, `selectPose`). Chiều trội v: v < 0,25 → `idle`; 0,25 ≤ v < 0,5 → `<nhãn>_low`;
   v ≥ 0,5 → `<nhãn>` (0,25 là giữa dải hiện dần cũ 0,15–0,35; 0,5 trùng `LOW_BAND_LIMIT` của `resolveClip` nên ảnh tĩnh
   và model sống chọn cùng clip). **Trễ:** lên bậc ngay ở mốc, xuống bậc chỉ khi v < mốc − 0,05; nhãn đang hiện giữ đến
   khi chiều khác vượt hơn 0,05, nên giá trị quanh mốc hay hai chiều gần bằng nhau không nhảy qua lại. Trạng thái null
   (khách, tắt trí nhớ) là `idle`. Ánh xạ chiều → clip và luật trang phục giữ nguyên.
3. **Crossfade** (`createCrossfade`): đổi clip thì trộn theo thời gian 0,5 s, ease smoothstep, từ hỗn hợp đang hiện (đổi
   hướng giữa chừng không giật, kể cả quay lại clip đang mờ đi). Hết 0,5 s chỉ còn một clip trọng số 1. Trong 0,5 s đó
   tiếp xúc có thể tách thoáng qua; đó là cái giá chấp nhận được. Clip không bao giờ reset, mọi action vẫn `play()`.
   Morph mặt nằm trong clip nên đi cùng crossfade, liên tục; lớp mặt (miệng, `E_JoyRelax`, chớp mắt v6, morph tắt, morph
   đồ bơi) đọc nhãn từ cùng lựa chọn đó. Test: `pose-select.test.mjs` (6 test: dải, dự phòng clip, trễ bậc, trễ nhãn,
   tiến độ crossfade, đổi hướng).
   Clip `trans__*` vẫn nằm trong GLB nhưng **không phát** cho đến khi Sếp quyết (không xoá, không dùng);
   `resolveTransition` trong `outfit-policy.js` giữ làm tham chiếu.
   `avatar-resona-contract.md` (chỉ có trên `HBC`) mục 3 còn ghi luật trộn cũ (hiện dần 0,15–0,35, h, 0,6 s, clip
   chuyển tiếp): phải sửa theo mục này khi nhánh này merge.
4. **Đổi trang phục.** Tư thế, thời điểm clip và morph giữ nguyên; chỉ lưới và vật liệu đổi. Hai lưới cùng vẽ chỉ trong lúc
   chuyển, che bằng dissolve 0,8 s: default → torn thì vết rách lan ra từ ba điểm (ngực, tay áo trái, hông phải) với mép
   sáng đỏ Chisa; các cặp khác dissolve nhiễu sạch. Tôn trọng công tắc Q33.
5. **Giảm chuyển động.** Đổi trang phục: fade 150 ms, không dissolve (cắt ở nửa thời gian). Đổi clip: crossfade rút còn
   0,15 s (không cắt cứng để tránh giật tư thế).
6. **Thời điểm.** Cảm xúc chỉ đổi khi sự kiện `completed` của lượt tới, không đổi trong lúc đang stream câu trả lời.
   Tiêu cực (áo rách) xét bằng `mood_valence` khi có (vào < 0, ra ≥ 0,05; Q32), không có thì luật nhóm chiều.
7. **Bản dựng thử.** Giới thiệu → Cảm xúc có nút "Chuỗi mẫu: bước tiếp": vui → tò mò → buồn (rách) → dịu lại → rất gắn bó
   (đồ bơi). Ảnh chụp trang phục đồ bơi không commit.

**Morph riêng của đồ bơi (Sếp duyệt 26/12).** Chiều trội → morph: joy → `swimsuit__star_eyes`, shyness →
`swimsuit__blush`, sadness → `swimsuit__tears`, curiosity → `swimsuit__question`, irritation → `swimsuit__sweat`; trọng số
`clamp((v − 0,5) / 0,4)`, chỉ morph của chiều trội bật. **Mắt trái tim và nháy mắt đã bỏ (Sếp, 26/12):** attachment dùng mặt gắn bó
chung, không morph mắt riêng; `swimsuit__heart_eyes` và `swimsuit__wink` luôn ghi 0 mỗi khung hình.

### 10.10c Xem gần: xoay và phóng to Chisa (vòng 7)

Sếp chọn cho người dùng tự nhìn gần để thấy khác biệt giữa trang phục.

- Kéo ngang để xoay, cùng luật với sân khấu hạt (quán tính, không bật về). **Chisa không tự xoay**: cô nhìn người đang
  nói chuyện, và mặt quay đi thì mất biểu cảm đang thể hiện.
- Phóng to kẹp từ toàn thân (0) qua cận ngực (1, mặc định) tới cận mặt (1,5). **Cử chỉ hợp tác** (như bản đồ nhúng, Sếp báo
  26/12: cuộn từ Dấu ấn xuống Cảm xúc bị con lăn phóng model thay vì cuộn trang): con lăn thường **luôn cuộn trang**, kể cả
  khi trỏ nằm trên canvas, không bao giờ `preventDefault`; chỉ Ctrl hoặc ⌘ + con lăn mới phóng (trình duyệt gửi chụm
  trackpad dưới dạng ctrl+wheel nên chụm cũng phóng). Con lăn thường đi qua model thì hiện nhắc "Giữ Ctrl và cuộn để phóng to"
  (⌘ trên Mac) giữa sân khấu, không chặn trỏ, tắt sau 1,2 s, tối đa một lần mỗi 4 s; giảm chuyển động thì bỏ hiệu ứng mờ dần.
  Nút −/+ (nhãn "Thu nhỏ", "Phóng to", bước 0,15) cạnh "Đặt lại góc nhìn". Từ 27/12 sân khấu Dấu ấn cũng phóng được
  theo đúng luật này (mục 10.11a).
- Cảm ứng: `touch-action: pan-y`, một ngón vuốt dọc vẫn cuộn trang, một ngón kéo ngang xoay, hai ngón phóng.
- Bàn phím (canvas có focus): `+`/`-` phóng, mũi tên trái/phải xoay, `0` hoặc Home đặt lại. Nút "Đặt lại góc nhìn".
- Pure helpers trong `view-controls.js` (6 test, gồm `wheelAction` và `shouldShowHint`).
- Vòng 8: trang có thể truyền khung riêng cho zoom 1 (`home`) và tâm ngang (`anchorX`); sân khấu Cảm xúc dùng cận đầu tới
  hông, khung chat giữ cận ngực.

### 10.10d Mặt, viền và tóc váy có vật lý (vòng 7, Sếp 26/12)

Sửa phía renderer sau lượt Sếp thử bản sống (mắt cười "^^" bị mống mắt và mi đâm xuyên mí, răng lởm chởm, lông mày
phình, viền đồ bơi dày và đứt, đồ bơi bạc màu, tròng mắt kéo giãn khi đổi cảm xúc). Phần lưới và morph do agent 3D sửa
trong GLB; các luật dưới đây giữ đúng dù GLB cũ hay mới.

1. **Morph theo tên.** Mỗi lưới đầu (mặt, mắt, mi, lông mày, răng, lưỡi, miệng) đọc và ghi morph qua
   `morphTargetDictionary` của chính nó, không bao giờ theo chỉ số, không chép mảng giữa lưới. Track `weights` của glTF
   tách thành một track mỗi tên (bỏ track toàn 0); track scale bị bỏ, không clip nào được phóng to bộ phận mặt. Mỗi
   khung lấy một tư thế theo tên từ các lưới clip điều khiển rồi ghi vào mọi lưới đầu có tên đó (`morph-pose.js`, 17 test).
2. **Lưới an toàn cho mắt.** Vui giữ mắt mở như mọi cảm xúc khác (Sếp quyết 26/12, cố định): `E_Smile_L/R` luôn ghi 0
   trên cả ba trang phục, kể cả khi clip có key. Vui thể hiện bằng lông mày (`B_Happy`), miệng cười và tư thế. Chớp mắt
   (`E_Close`) là thủ tục, luôn chạy. Mí trên hơi thư giãn khi vui chỉ qua morph gốc `E_JoyRelax` do agent 3D vẽ trên
   rig gốc (chờ Sếp duyệt, chưa có trong GLB): có morph thì lấy giá trị clip, clip không key thì dốc mượt theo joy
   0,55–0,9 khi joy trội; không có morph thì bỏ qua. Tổng `E_Sad`, `E_Anger`, `E_Insipid`, `E_Stare`, `E_Focus`,
   `E_JoyRelax` bị kẹp ở 0,6; chớp mắt và nước mắt được miễn.
   **Chớp mắt thủ tục (`blink.js`, 8 test), BẬT (`BLINK_ENABLED = true`, 27/12) trên mặt v6:** cả ba GLB dùng chung
   mặt có `E_Close`, `E_CloseHide`, `E_CloseReopen`. Nhịp đo từng khung từ video game: nhắm 100 ms (ease-in), giữ 133 ms
   (ngẫu nhiên 100–167 ms mỗi lần), mở ease-out bậc ba trong 267 ms (đã mở trên 90 % sau 150 ms, phần đuôi tới 267 ms).
   Cách nhau ngẫu nhiên 2,5–6 s, 15 % chớp đôi (lần hai bắt đầu 180 ms sau khi lần một mở xong). Với trọng số w (0 mở,
   1 nhắm): `E_Close = w`; `E_CloseHide = smoothstep(0,8; 1; w)`; `E_CloseReopen = min(2w, 1) · (1 − smoothstep(0,45;
   0,8; w))` chỉ khi đang mở lại, bằng 0 lúc nhắm và lúc giữ. Ghi sau mixer (clip không key ba morph này), sau lớp kẹp
   mắt và `E_JoyRelax`; các mí khác nhân (1 − w), lông mày không đổi. Dừng khi canvas khuất hoặc tab ẩn và trong lúc
   đổi trang phục (lần đang chạy được mở xong). Giảm chuyển động vẫn chớp nhưng không chớp đôi. `E_Smile_L/R` vẫn câm
   (không có cười nhắm mắt), `swimsuit__heart_eyes/wink` vẫn câm. Đã xem ở 1440 và 375: nhắm, giữ, mở lại, khi vui, buồn,
   bực và nghiêng 57°, không lộ nhãn cầu (`screens/live-blink-v6-*`). Ngoại lệ NM14 (quyết định của điều phối): chớp mắt
   là vi biểu cảm của nhân vật sống, vòng lặp duy nhất được phép.
   Lông mày: các dáng `B_Happy/Sad/Anger/Cheerful/Flat` là thay thế, tổng ≤ 1; `B_*_Add` không kẹp.
   **Miệng (Sếp 26/12, "chỉnh nhẹ"):** clip giữ `M_Smile_L/R` khoảng 0,5 ở mọi trạng thái nên buồn vẫn như cười. Renderer
   nhân `M_Smile` với `1 − smoothstep(0,25; 0,6; max(sadness, irritation))`, thêm `M_Ennui_L/R` tới 0,35 theo sadness
   0,3–0,8 và `M_Anger` tới 0,25 theo irritation 0,3–0,8 (đã xem cận mặt; `M_Trapezoid` là dáng há miệng nên không
   dùng). Nhóm cười và nhóm tiêu cực tổng ≤ 1. Vui, tin tưởng, dễ chịu, gắn bó giữ nguyên miệng của clip.
3. **Viền.** Vỏ lộn ngược đẩy theo không gian màn hình, 1,25 px ở khung mặc định, như nhau cho cả 3 trang phục; pháp
   tuyến trung bình theo vị trí (sinh lúc nạp) để vỏ không rách ở đường nối UV. Không viền cho tóc, mọi lưới đầu có
   morph (mắt, mi, lông mày, răng, miệng), vật liệu BLEND và decal; vật liệu MASK có viền nhưng bỏ phần bị cắt theo
   alpha. Màu viền = màu gốc × 0,32. Viền mảnh dần rồi tắt khi phóng từ 1,05 tới 1,4.
4. **Màu.** Mặt sáng = đúng màu texture (đèn chính/π + đèn phụ/π = 1), không tone map; đồ bơi nhiều da sáng nên trước đây
   bị Neutral nén và bạc màu. Không rim trên mắt và điểm sáng mắt.
5. **Tacet Mark** (cánh tay phải, cả 3 trang phục): ưu tiên nướng vào texture da; nếu là lưới decal (tên vật liệu chứa
   `tacet` hoặc `decal`) thì không viền, alpha có kiểm độ sâu, polygon offset, dốc bóng phẳng để mực không bị kéo về màu bóng.
6. **Vật lý tóc, váy, thân mềm.** Kiểu VRM SpringBone (`spring-bones.js`, 9 test; `spring-rig.js`): mỗi khớp một đuôi
   verlet, độ cứng kéo về tư thế clip đang phát, trọng lực, gió nhẹ khi đứng yên, va chạm cầu và con nhộng, góc lệch kẹp.
   Bước cố định 60 Hz, 2 bước con, tối đa 4 bước mỗi khung; khung cách > 100 ms (đổi tab) thì đặt lại tư thế nghỉ. Kéo
   xoay sinh lực quán tính tự nhiên vì mô phỏng ở không gian thế giới. Chuỗi và collider đọc từ extras glTF
   `chisa_springs` hoặc sidecar `chisa_<outfit>_springs.json` (hay trường `springs` trong manifest); không có thì không
   có vật lý. Đổi trang phục giữ trạng thái chuỗi khi tên xương khớp. Bậc cao và chuẩn: mọi chuỗi; bậc yếu: chỉ chuỗi
   `essential`; giảm chuyển động: tắt. `?colliders` vẽ collider để chỉnh. Xương đầu chuỗi chỉ theo clip; góc lệch kẹp
   theo từng khớp; tóc mái không mô phỏng; váy và vạt áo khoác cùng có vật lý hoặc cùng không.
   **Mặc định tắt** (công tắc `physics`, Sếp chưa duyệt sau lượt thử đầu bị xù tóc); cổng và cách bỏ: tech 2.17.

### 10.12 Màn mở đầu khi cuộn tới lần đầu (Sếp 27/12)

Mỗi section có một màn mở đầu riêng, chạy **một lần mỗi lần tải trang**, lúc section lần đầu lọt vào màn hình. Màn mở
đầu kể đúng chủ đề của section bằng chính vật liệu của nó (chỉ đỏ, hạt, viền tan), không có hiệu ứng trồi lên chung cho
mọi khối. Trạng thái cuối trùng từng điểm ảnh với bố cục tĩnh hiện có.

**Luật chung** (`prototype/intro.js`, 5 test node)

- Kích hoạt: `firstView(el)` dùng IntersectionObserver, chạy khi ít nhất 35% section hiện ra (`INTRO_THRESHOLD`). Gắn
  `data-intro = pending | playing | done` lên section để CSS biết pha.
- Một lần: sau `done` observer ngắt, cuộn ngược lên rồi xuống không chạy lại. Không dùng sessionStorage: tải lại trang là
  một lần xem mới (người duyệt và người xem demo cần thấy lại), và không lưu gì về người dùng.
- Rời màn hình giữa chừng: dừng đúng chỗ (`data-intro-paused` dừng CSS, các vòng render tự dừng khi khuất), quay lại thì
  chạy tiếp chứ không chạy lại. Tab ẩn cũng dừng (`html[data-doc-hidden]`, vòng render đã nghe `visibilitychange`).
- Không vòng lặp vô hạn (NM14): mọi màn có độ dài cố định rồi về trạng thái thường.
- Giảm chuyển động (`prefers-reduced-motion`, hoặc `?reduced`): bỏ hẳn màn mở đầu, hiện ngay trạng thái cuối. Ảnh duyệt có
  thể tắt bằng `?intro=off`.
- Không chặn cuộn, không nghe wheel. Chữ và nút có mặt từ khung hình đầu và luôn trong cây truy cập; chỉ phần trang trí
  (đường kẻ, hạt, model, vòng sóng) chờ màn mở đầu. Chỉ đổi màu viền, `transform`, `opacity` và uniform shader nên CLS = 0.
- `html[data-intros]` đặt ngay trong `<head>` nên không có khung hình nào hiện trạng thái cuối rồi mới ẩn đi.

**Từng section của trang Giới thiệu**

| Section | Chuyển động | Thời lượng, easing | Vì sao hợp chủ đề |
|---|---|---|---|
| Mở đầu (`#top`) | Đường kẻ trên của mục lục chạy từ trái sang như một sợi chỉ đỏ rồi dịu về màu kẻ; bốn đường kẻ dưới chạy tiếp, mỗi đường trễ 70 ms | 520 ms + 420 ms đổi màu; đường dưới 600 ms bắt đầu từ 380 ms; `--ease-out` | Chỉ đỏ là motif của Chisa; mục lục là nơi "kéo căng" các phần sắp tới |
| Trí nhớ (`#memory`) | Chín sợi chỉ của cảnh cắt không gian lần lượt căng ngang màn hình, xen kẽ hai phía, rồi cuộn trang tiếp quản như cũ | 1,1 s, mỗi sợi trễ 4% | Đúng cảnh mở đầu của chính section: chỉ được căng trước khi bị cắt |
| Dấu ấn (`#marks`) | Hạt bắt đầu là bụi rải trong một khối nhiễu quanh sân khấu, rồi gom về điểm lấy mẫu từ GLB; lõi về trước, mũi lưỡi về sau; hạt đang bay ánh đỏ rồi về màu vật liệu | 2,2 s (bậc thấp 1,2 s), easeOutCubic theo từng hạt | Ví dụ của Sếp; Kumokiri "hiện hình" từ đám bụi |
| Cảm xúc (`#emotion`) | Chisa hiện ra qua mép tan của shader đổi trang phục (từ dưới lên); vòng sóng cộng hưởng quét một vòng từ vị trí 3 giờ | Chisa 1,1 s; vòng 1,2 s trễ 200 ms; `--ease-out` | Dùng lại đúng hiệu ứng tan khi đổi trang phục, nên lần đầu gặp đã báo trước cách cô đổi trạng thái |

Dấu ấn chạy hoàn toàn trên GPU: một uniform `uIntro` 0→1 trong cùng vertex shader, vị trí bụi và độ trễ tính từ `aSeed`
và khoảng cách tới tâm, không có vòng lặp CPU theo từng hạt, giữ nguyên số điểm 48k / 24k / 8k. Bản stills (không có
three.js) chỉ mờ dần 300 ms. Khi Chisa đang đổi trang phục, việc đổi trang phục chiếm shader tan và màn mở đầu kết thúc
ngay.

**Mẫu cho các trang Phase 2**

| Trang | Màn mở đầu | Ghi chú |
|---|---|---|
| Chat | Khung Chisa hiện ra qua mép tan như Cảm xúc, một lần mỗi lần tải | Danh sách tin nhắn và ô nhập không có màn mở đầu: người dùng tới để gõ |
| Đăng nhập, đăng ký | Một sợi chỉ đỏ chạy dưới tiêu đề như đường kẻ mục lục | Ô nhập có mặt và nhận focus ngay |
| Trang chủ, giới thiệu khác | Theo đúng bảng trên: mỗi section chọn chuyển động từ chất liệu của chính nó | Không section nào dùng hiệu ứng trồi lên chung |
| Cài đặt, tài khoản, quyền riêng tư, admin | Không có | Trang tác vụ; màn mở đầu chỉ làm chậm |

### 10.11 Kumokiri đặc (vòng 6)

Từ 27/12 là mesh game Norinde (`kumokiri_norinde.glb`, xem 6.9): texture màu và normal 1024 px, metallic/roughness đặt tay
cho từng bộ (sơn đỏ, thép đen). Kim loại PBR có clearcoat, cần môi trường lọc trước (`kumokiri_env.hdr`, dự phòng `kumokiri_env.webp`). Lưỡi mở quanh
`pivot`, tua `tassel` đung đưa, kéo để xoay và tự xoay theo luật 10.8. Bản dựng thử: 24 khung quay × 2 trạng thái
(khép, mở) render từ Blender; tua chưa đung đưa được trong ảnh tĩnh.

### 10.11a Phóng to dùng chung cho mọi sân khấu (Sếp 27/12)

Sân khấu Dấu ấn (đám hạt và Kumokiri kim loại) phóng to giống hệt Cảm xúc (10.10c): con lăn thường cuộn trang, Ctrl/⌘ +
con lăn hoặc chụm trackpad phóng, hai ngón chạm phóng, `+`/`-` khi sân khấu có focus, nút −/+ và "Đặt lại góc nhìn" ở mép
dưới khối, nhắc "Giữ Ctrl và cuộn để phóng to" giữa model, dòng gợi ý dưới bộ bước "Kéo để xoay, Ctrl + cuộn để phóng to".
Khoảng phóng 0,7 tới 1,6; đổi Hạt ↔ Kim loại giữ nguyên mức phóng; nút −/+/đặt lại tác động lên khung nhìn đang hiện.

Một module, không chép: `view-controls.js bindZoomGestures` (con lăn hợp tác, chụm, phím) do cả `bindView` (Chisa, Kumokiri
kim loại) lẫn đám hạt dùng; `zoom-ui.js` (tên phím theo hệ điều hành, nhắc 1,2 s) dùng cho cả hai trang. Hai sân khấu trên
một trang không tranh nhau: trình nghe gắn trên chính bề mặt model, nên chỉ sân khấu dưới con trỏ phản ứng; Ctrl + con lăn
trên model luôn `preventDefault` (trình duyệt không phóng trang), con lăn thường không bao giờ bị chặn (trang không bị khoá
cuộn); ngón thứ hai biến thao tác kéo thành chụm, kéo xoay một ngón không đổi.

### 10.11b Kumokiri kim loại tương tác: cắt (Sếp 27/12)

Chỉ bản kim loại (đám hạt không đổi). Bấm vào cây kéo: lưỡi khép rồi mở lại (một nhát cắt). Nhấn giữ: lưỡi khép và giữ khép
suốt lúc giữ; thả ra: lưỡi mở về độ mở nghỉ (độ mở đặt bằng mũi tên lên/xuống, mặc định đúng như đám hạt). Bấm và kéo vẫn chỉ
xoay.

- Phân biệt: di quá `SNIP_MOVE_PX` = 6 px là kéo xoay, không cắt; giữ yên `SNIP_HOLD_MS` = 220 ms là giữ; thả trước đó là
  một nhát. Chỉ lần nhấn trúng model (raycast qua camera hiện tại) mới tính; nhấn vào nền sân khấu chỉ xoay.
- Chuyển động: khép nhanh 110 ms ease-out nhẹ; mở chậm hơn 320 ms ease-out-back, vượt khoảng 5 % quãng mở một lần rồi
  dừng đúng ở độ mở nghỉ. Không vòng lặp. Thả khi lưỡi đang khép thì nhát cắt vẫn khép hết rồi mới mở.
- Bàn phím: Space hoặc Enter khi sân khấu có focus (nhấn = nhát, giữ = giữ khép); cảm ứng như chuột, vuốt dọc cuộn trang
  thì huỷ (lưỡi mở lại). Giảm chuyển động: trạng thái nhảy ngay, nhát cắt hiện trạng thái khép 160 ms.
- Bản lề là nút `pivot` của GLB (bản Norinde lấy từ `Bone_Prop002`), hai lưỡi chia đôi góc mở như 10.11, tối đa 37°. Bản
  procedural (`?kumo=procedural`) có cùng tên nút nên cũng cắt được.
- Logic thuần trong `snip.js`: `snipGesture` (bộ rút gọn cử chỉ) và `createBlades` (chuyển động lưỡi), 10 test.

## 11. Hướng dẫn câu chữ tiếng Việt

### 11.1 Giọng

| Bề mặt | Giọng | Ví dụ |
|---|---|---|
| Lời Chisa (tin nhắn, lời chào, câu tâm trạng, câu lỗi do server gửi) | Persona, **giữ nguyên chữ**, không biên tập | `GREETING`, `emotion_caption`, `turn.failed.message` |
| Chrome gần chat (gợi ý ô nhập, menu) | Trung tính, ngắn, không đại từ khi tránh được | "Nhắn cho Chisa…" |
| Tài khoản, quyền riêng tư, xoá, tải dữ liệu | Trung tính, chính xác, không đại từ; nêu số liệu cụ thể (7 ngày, 48 giờ, 100 MB) | "Tài khoản sẽ bị xoá vĩnh viễn vào 02/01/2027." |
| Admin | Hành chính, thẳng, giữ thuật ngữ vận hành | "Chuỗi bị phá vỡ tại seq 1042." |

Chrome hiện nay trộn "Senpai" (giọng Chisa) với "bạn". Đề xuất: chrome mới **không dùng đại từ** khi có thể; chỉ giữ
"Senpai" ở chỗ là lời Chisa. Những chuỗi chrome đang có "Senpai" (ví dụ `LAST_METHOD_HINT`, câu trong `MemorySettings`)
sẽ được viết lại trung tính: xin duyệt ở Q6.

### 11.2 Quy tắc

1. Nút bắt đầu bằng động từ, nói đúng điều xảy ra: "Tạo tệp dữ liệu", "Tải tệp ZIP", "Xoá tài khoản", không "OK",
   "Đồng ý", "Xác nhận" chung chung.
2. Hộp xác nhận: tiêu đề là câu hỏi về đúng hành động ("Xoá cuộc trò chuyện này?"), thân nói hệ quả và "Không hoàn tác
   được" khi đúng như vậy, hai nút mang tên hành động ("Xoá cuộc trò chuyện" / "Giữ lại").
3. Lỗi: điều gì hỏng + làm gì tiếp. Không "Đã xảy ra lỗi" trơn, không xin lỗi, không "!".
4. Trống: đây là gì + vì sao trống + bắt đầu bằng cách nào (một nút).
5. Ngày giờ: `HH:mm, dd/MM/yyyy`; dung lượng: `2,4 MB` (dấu phẩy thập phân); thời gian: `3,2 s` (giữ `formatSeconds`).
6. Câu ngắn; một ý một câu; tránh cấu trúc dịch từ tiếng Anh ("được thực hiện bởi").
7. Đặt dấu "xoá, hoà, khoẻ" thống nhất.

### 11.3 Chuỗi chrome đề xuất mới (không phải persona)

| Chỗ | Chuỗi |
|---|---|
| Placeholder ô nhập | Nhắn cho Chisa… |
| Gợi ý dưới ô nhập | Enter để gửi, Shift+Enter xuống dòng, /clear để xoá ký ức, Quyền riêng tư (bốn mục tách bằng khoảng trắng; mobile bỏ hai mục đầu) |
| Nút gửi (tên truy cập) | Gửi tin nhắn |
| Cuộc trò chuyện mới | Cuộc trò chuyện mới |
| Xoá cuộc trò chuyện: tiêu đề / thân / nút | Xoá cuộc trò chuyện này? / Chisa sẽ quên nội dung cuộc trò chuyện này. Không hoàn tác được. / Xoá cuộc trò chuyện, Giữ lại |
| Sau khi xoá | Đã xoá cuộc trò chuyện. |
| Danh sách trống | Chưa có cuộc trò chuyện nào. Nhắn cho Chisa để bắt đầu. |
| Lỗi tải danh sách | Không tải được danh sách cuộc trò chuyện. Thử lại. |
| Nhãn dữ liệu trên sợi chỉ | 3,2 s và 4 nguồn (hai nhãn tách bằng khoảng trắng) |
| Panel cảm xúc trống | Chisa chưa có số liệu cảm xúc cho phiên này. |
| Mất mạng | Mất kết nối mạng. Tin nhắn sẽ gửi được khi có mạng lại. |
| Phiên hết hạn | Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục với tài khoản. |
| Bỏ qua (skip link) | Bỏ qua tới ô nhắn |

Chuỗi của luồng xoá tài khoản, tải dữ liệu và `/clear` nằm ở mục 8.

## 12. Truy cập (WCAG 2.2 AA)

### 12.1 Yêu cầu

| Tiêu chí | Cách đạt |
|---|---|
| 1.1.1 Nội dung không phải chữ | `ChisaMark` `aria-hidden` khi có tên bên cạnh, `role="img"` + "Chisa" khi đứng một mình; icon trang trí `aria-hidden`; ảnh nguồn có `alt` từ server; canvas 3D `aria-hidden` vì có bản chữ tương đương |
| 1.3.1 Cấu trúc | Landmark `header`/`nav`/`main`/`aside`; `ChatLog` `role="log"`; tiêu đề h1 (tên cuộc trò chuyện, ẩn trực quan nếu cần) → h2 → h3; `EmotionMeter` dùng `<meter>`; bảng audit có `<caption>`, `<th scope>` |
| 1.4.1 Không chỉ dùng màu | Trạng thái luôn có icon + chữ; nút phá huỷ có sọc + icon + động từ |
| 1.4.3 / 1.4.11 Tương phản | Mục 3.1: chữ ≥ 4,5:1 (gồm placeholder, gợi ý), viền control và icon mang nghĩa ≥ 3:1 |
| 1.4.4 / 1.4.10 Zoom và reflow | Đơn vị rem theo gốc 16 px; 200 % không mất nội dung; 320 px không cuộn ngang |
| 1.4.12 Giãn chữ | Không cố định chiều cao khối chữ |
| 2.1.1 Bàn phím | Mọi thứ bấm được là `button`/`a`; rail mở bằng phím; sheet có nút đóng (kéo chỉ là phụ) |
| 2.1.2 Không bẫy | `<dialog>` native; Esc đóng; focus trả về nút mở |
| 2.2.2 Dừng chuyển động | Không có chuyển động tự chạy > 5 s ngoài tiến trình thật; 3D tắt được |
| 2.3.3 Chuyển động do tương tác | `prefers-reduced-motion` (7.3) |
| 2.4.1 Bỏ qua khối | Link "Bỏ qua tới ô nhắn" |
| 2.4.3 Thứ tự focus | Danh sách → log → ô nhập → panel cảm xúc |
| 2.4.7 / 2.4.11 / 2.4.13 Focus | Vòng 2 px `--focus` + khe 2 px `--surface-1` (`outline` + `outline-offset`), không bao giờ `outline: none` trơn; header và composer dính không che phần tử đang focus (`scroll-padding`) |
| 2.5.7 Kéo | Kéo sheet, xoay 3D đều có cách khác không cần kéo |
| 2.5.8 Vùng chạm | ≥ 24 × 24 px mọi nơi; mobile 44 × 44 cho nút chính |
| 3.1.1 Ngôn ngữ | `<html lang="vi">`; tên riêng tiếng Anh không cần `lang` riêng |
| 3.2.6 Trợ giúp nhất quán | Link "Quyền riêng tư" luôn ở cùng chỗ (gợi ý dưới ô nhập, chân trang Tài khoản) |
| 3.3.1 / 3.3.3 Lỗi | Lỗi trường gắn `aria-describedby`, nêu cách sửa |
| 3.3.7 Nhập lại | Không bắt gõ lại email để xác nhận xoá (dùng checkbox) |
| 3.3.8 Xác thực dễ tiếp cận | Cho dán mật khẩu, `autocomplete` đúng, không câu đố nhận thức ngoài Turnstile của server |
| 4.1.2 Tên, vai trò, giá trị | `aria-label` cho mọi `IconButton`; `aria-expanded` cho rail, `StepTimeline`; `aria-busy` cho nút đang chạy |
| 4.1.3 Thông báo trạng thái | `StatusRegion` `role="status"`; lỗi `role="alert"`; câu trả lời xong đọc một lần |

### 12.2 Bàn phím

| Phím | Ở đâu | Hành động |
|---|---|---|
| `Enter` / `Shift+Enter` | Ô nhập | Gửi / xuống dòng |
| `Esc` | Hộp thoại, sheet, ngăn kéo, xem trước nguồn | Đóng |
| `Tab` / `Shift+Tab` | Mọi nơi | Theo thứ tự 2.4.3 |
| `↑` `↓` | Danh sách cuộc trò chuyện (khi focus trong danh sách) | Chuyển mục (roving tabindex) |
| `Ctrl/⌘ + K` | Toàn app | Focus ô nhập (không chiếm phím tắt của trình duyệt) |

### 12.3 Kiểm thử

Tự động bằng axe-core trong trình duyệt tích hợp cho mỗi màn và trạng thái (`tech.md` mục 6); thủ công: chỉ bàn phím,
NVDA + Firefox và TalkBack, zoom 200 %, 320 px, `prefers-reduced-motion`, tắt WebGL (`chrome://flags` hoặc
`webgl2` giả lỗi trong test).

## 13. Tiêu chí chấp nhận theo màn

Mỗi màn đạt khi qua **cả** danh sách riêng dưới đây **và** checklist chống slop (mục 15) **và** có ảnh trước/sau ở
desktop 1440 + mobile 375 cho các trạng thái trống, có dữ liệu, lỗi (R2).

**AC-CHAT (chat)**
1. Khách mở trang là gửi được tin, không qua màn đăng nhập.
2. Stream v2 hiển thị bước, token, nguồn, ảnh, thông báo chế độ đúng như hiện nay (cùng `chatV2.js`, `steps.js`,
   `citations.js`; test `node --test` hiện có vẫn qua).
3. Sợi chỉ: mũi khâu cho mỗi câu trả lời xong, nhãn thời gian và số nguồn đúng dữ liệu; đầu sợi chỉ chỉ kéo dài khi có
   token đang về.
4. Đủ mọi trạng thái ở 6.3; không có trạng thái giả.
5. Mỗi nguồn mở được bằng chuột và bàn phím; xem trước hiện khi focus.
6. Ở 320 px không cuộn ngang; composer không bị bàn phím ảo che.
7. Trình đọc màn hình đọc câu trả lời một lần khi xong, không đọc từng token.

**AC-LIST (danh sách cuộc trò chuyện)**
1. Mỗi mục là `button`, chuyển mục bằng `↑↓`; xoá qua `ConfirmDialog`.
2. 4 trạng thái ở mục 9.
3. Rail ở 1024–1279 mở được bằng bấm, focus, và hover (chỉ `any-hover`).

**AC-EMO (panel cảm xúc)**
1. `EmotionMeter` đúng thứ tự, đúng giá trị, một sắc, có `<meter>`.
2. Câu tâm trạng hiển thị đúng chuỗi server/dự phòng, không sửa chữ.
3. 3D-1 phản ánh đúng 8 giá trị; khi không đủ điều kiện thì 2D hiện cùng dữ liệu.
4. Không có chuyển động khi rảnh.

**AC-AUTH (đăng nhập và tài khoản)**
1. Mọi chế độ và nhánh lỗi của `AuthModal` hiện tại còn nguyên (test `authUi`, `identityUi` qua).
2. OAuth, liên kết, huỷ liên kết, chuyển phiên vãng lai (IAM-008: mặc định "không") hoạt động như cũ.
3. Trang Tài khoản thay 4 modal rời; mỗi mục có trạng thái đang tải/lỗi.
4. 3D-2 chỉ ở ≥ 1024 px và chỉ khi đủ điều kiện.

**AC-MEM (trí nhớ dài hạn và `/clear`)**
1. Không còn `window.confirm` (S4).
2. `/clear` gọi `DELETE /api/v2/me/memory`; xử lý 204, 202, lỗi đúng 8.3.
3. Cắt chỉ chỉ chạy khi server xác nhận thành công.

**AC-EXPORT (tải dữ liệu)**
1. Đủ mọi trạng thái ở 8.4, gồm 429 với giờ tính từ `Retry-After`.
2. Hỏi trạng thái chỉ khi mục đang mở, mỗi 10 s, dừng khi đóng.
3. Tải bằng `fetch` + blob với bearer; không có URL tải nào nằm ngoài phiên.

**AC-DELETE (xoá tài khoản)**
1. Nút chỉ hiện khi `capabilities.account_deletion === true`.
2. Hộp nêu đủ: cái bị xoá, cái giữ lại, ngày, cách huỷ, gợi ý tải dữ liệu.
3. Xác thực lại đúng loại tài khoản; xử lý 202, 401 `reauth_required`, 409 `admin_role_active`, 409 `deletion_pending`.
4. Có `Idempotency-Key`, `confirm: "delete my account"`.
5. Sau 202: phiên cục bộ bị xoá, hiện `ScheduledDeletionPage` với ngày server trả.
6. Đăng nhập (mật khẩu và OAuth) nhận 409 → `PendingDeletionDialog`; huỷ được bằng `cancel_token`; 400 hết hạn xử lý
   đúng; token không ghi storage.

**AC-ADMIN**
1. Không còn class Bootstrap; dùng component chung, mật độ dày.
2. Step-up là hộp thoại modal; mã khôi phục chỉ hiện một lần (giữ `createOneTimeReveal`).
3. Bảng audit có đủ 4 trạng thái, phân trang như cũ; xuất audit như cũ.
4. Có mã QR khi đăng ký TOTP (nếu Sếp duyệt Q9).

**AC-GLOBAL**
1. `lang="vi"`, `<title>Chisa</title>`, favicon của Chisa; không còn `App.css`, `react.svg`; không trang nào tham chiếu `vite.svg` hay ảnh cũ trong `public/` (tệp giữ nguyên, Q16).
2. JS ban đầu, CSS, font, LCP, INP trong ngân sách `tech.md` mục 3.
3. axe-core 0 lỗi nghiêm trọng/nặng ở mọi màn và trạng thái đã liệt kê.

**AC-SHELL (khung site và router)**
1. Mọi route ở 6.6 mở được bằng đường dẫn trực tiếp (tải lại trang không 404) và bằng rail; nút back/forward đúng.
2. Rail, tiêu đề tab, gauge, trang 404 sinh từ registry; thêm một trang thử nghiệm chỉ cần một module + một dòng registry
   (có test chứng minh).
3. Mỗi trang là một chunk riêng; Trang chủ không tải mã của Trò chuyện, Admin hay cảnh 3D của trang khác.
4. Tham số xác thực ở query và fragment được đọc và xoá trước khi router chạy; `chisa.returnTo` chỉ nhận đường dẫn nội bộ.

**AC-HOME (Trang chủ)**
1. Hero đúng 6.8: khối màu, sợi chỉ nối vào nút thắt cùng độ cao, `FactList` ba số thật, hai nút.
2. Dàn dựng < 1,1 s, chạy một lần mỗi lần tải; giảm chuyển động thì hiện ngay trạng thái cuối.
3. Mỗi khung nhìn có tối đa một khối màu (kiểm bằng ảnh chụp 1440 và 375 ở mọi vị trí cuộn có section).
4. LCP ≤ 2,5 s trên mobile giả lập 4G chậm; chữ hero là LCP, không phải canvas.

**AC-ABOUT (Giới thiệu)**
1. Bốn showcase; bước đổi đúng khi đi qua dải 55–75 % khung nhìn; cảnh chỉ vẽ khi đổi bước.
2. Mục lục và gauge chỉ đúng section đang xem; link anchor cuộn tới đúng section, focus vào tiêu đề.
3. Không WebGL: SVG đổi theo bước, không mất chữ hay số.
4. Chunk 3D của từng cảnh chỉ tải khi section sắp vào khung nhìn.

**AC-DISCORD**
1. Trang hiện trạng thái "Chưa mở" và danh sách điều sẽ có; không có nút hay ô nhập giả.
2. Đổi `load` trong registry sang module khác không cần sửa module nào khác.

**AC-ACCOUNT (Tài khoản)**
1. Năm mục con có đường dẫn riêng; khách thấy lời mời đăng nhập, mục Giao diện vẫn dùng được.
2. Phiên hết hạn ở bất kỳ mục nào: mời đăng nhập lại, quay về đúng mục.

## 14. Câu hỏi cho Sếp

Đã duyệt ở vòng 1 (không hỏi lại): Q1 hướng thị giác (giữ hệ, tăng độ ngầu), Q2 motif sợi chỉ và kéo, Q3 theo hệ thống có
công tắc, Q4 bỏ emoji đầu câu tâm trạng, Q5 giữ câu Chisa khi lỗi + thêm ô báo trung tính có "Thử lại", Q6 viết lại
trung tính chuỗi chrome, Q7 xác nhận xoá bằng checkbox, Q9 mã QR TOTP, Q10 chưa làm biểu đồ audit, Q11 không vẽ UI riêng
cho v1, Q12 đỏ dùng chung với sọc và icon kéo, Q13 component mới viết TypeScript. (Q8 được thay bằng quyết định ở Q16.)

Đã duyệt ở vòng 2 (2026-12-26), theo đề xuất:

| Câu | Quyết định |
|---|---|
| Q14 | Đường dẫn tiếng Việt không dấu (`/gioi-thieu`, `/tro-chuyen`, `/tai-khoan/...`); `/admin` giữ nguyên |
| Q15 | Tài khoản là một trang có 5 mục con (mục 6.11), thay hộp thoại |
| Q17 | Router `wouter` + registry tự viết |
| Q18 | OGL ở runtime, three.js chỉ dùng lúc build để nướng model |
| Q19 | Được dùng model CC-BY, ghi công ở trang Giới thiệu và `CREDITS.md` |
| Q20 | Câu hero như prototype; chân trang "Dự án cá nhân, không liên kết với Kuro Games." |
| Q21 | Trang Discord giữ chỗ với ba dòng "sẽ có" |

**Q16 (quyết định của Sếp: "Chưa xoá").** Không xoá ảnh nào trong `frontend/public`, kể cả 8 ảnh không được tham chiếu
(18,6 MB) và 4 ảnh đang dùng. WP-UI-0 và WP-UI-10 **không** xoá tệp; giao diện mới chỉ ngừng tham chiếu tới các ảnh
này. Việc xoá (và câu hỏi dọn lịch sử git) là quyết định riêng của Sếp sau này. Bảng ảnh để tham khảo:

| Tệp | Dung lượng | Tình trạng hiện tại |
|---|---|---|
| `chisa_kiss.gif` | 5,69 MB | Không được tham chiếu |
| `chisa_beauty.gif` | 4,80 MB | Không được tham chiếu |
| `chisa_cat_spin.gif` | 3,22 MB | Không được tham chiếu |
| `chisa_ahegao.gif` | 2,68 MB | Không được tham chiếu |
| `play_chisa.gif` | 1,53 MB | Không được tham chiếu |
| `Chisa_eat.jpg` | 0,28 MB | Không được tham chiếu |
| `chisa_cutting.gif` | 0,26 MB | Không được tham chiếu |
| `chisa_black_pussy.jpg` | 0,13 MB | Không được tham chiếu |
| `Chisa_lewd1.png` | 8,47 MB | Nền CSS ở UI cũ; UI mới không dùng |
| `dance_chisa.gif` | 5,17 MB | UI cũ; UI mới không dùng |
| `chisa_drink.gif` | 2,48 MB | UI cũ; UI mới không dùng |
| `pet_chisa_gif.gif` | 26 kB | Avatar ở UI cũ; UI mới không dùng |

Hệ quả: các tệp này vẫn được phục vụ công khai từ `public/` cho tới khi Sếp quyết. Ngân sách tải trang của UI mới không
bị ảnh hưởng vì không trang nào tải chúng.

**Avatar.** Sếp sẽ gửi ảnh sau. Tới lúc đó, chỗ avatar của Chisa (lời chào ở hero, lượt trả lời, trang Tài khoản) dùng
dấu O8 (nút thắt) trong ô vuông 40 px, màu `--ink` + `--accent`, `aria-hidden` (tên "Chisa" có ở chữ bên cạnh). Khi có
ảnh: WebP tĩnh ≤ 20 kB, hai cỡ 64/128 px, thay đúng component `ChisaMark`, không đổi bố cục.

Đã duyệt ở vòng 3 (2026-12-26), theo đề xuất:

| Câu | Quyết định |
|---|---|
| Q22 | Ô nhập và nút giữ khung mỏng: bo 2 px, viền `--line`. Đây là ngoại lệ duy nhất của luật không khung (NM1), không áp cho nội dung |
| Q23 | Câu của người dùng không có nền: chữ đậm căn phải, treo trên vạch mực 2 px; được thêm nhãn nhỏ "Bạn" trên vạch nếu cần phân biệt |

Sau duyệt, Sếp nhận xét ảnh chat sáng: nền trắng ánh xám xanh "tệ quá", và yêu cầu học màu trắng của trang Endfield.
Đã sửa: đo hệ trắng của Endfield và đặt lại token sáng theo đó (mục 3.1): các lớp gần trắng trung tính, tách vùng bằng
đường kẻ đen `--rule` hoặc khối đen, chiều sâu bằng chữ nền nhạt `--ghost`, không tô nền ô nhập, nút gửi, rãnh thanh.

Vòng 4 (2026-12-26): Sếp duyệt dùng asset game (icon, Tacet Mark, Kumokiri, model Chisa) với điều kiện không commit, có
phương án thay và ghi công (10.6), và yêu cầu model 3D tương tác được bằng chuột (10.5). Khối hồng `--accent-tint` sau
"Trí nhớ" ở chế độ sáng được thay bằng nền trắng + đường kẻ dọc (`--lead-fill`, mục 3.1). Câu hỏi mới:

| Câu | Hỏi | Đề xuất |
|---|---|---|
| Q24 | Danh mục UI_Icons chỉ có 84 icon menu game, nên chỉ thay được 11 chỗ (rail, mục tài khoản, đăng xuất, thông báo). Nút thao tác, trạng thái và 8 chiều cảm xúc vẫn là SVG. Chấp nhận phạm vi này? | Chấp nhận; nếu Sếp muốn thêm, chỉ ra danh mục icon khác trên wiki |
| Q25 | `chisa_web.glb` nén Draco cần bộ giải WebAssembly (khoảng 280 kB, thêm `'wasm-unsafe-eval'` vào CSP). Hay nhờ agent dựng 3D xuất bản không Draco (chỉ lượng tử hoá, Caddy nén br, tệp có thể 5–7 MB)? | Giữ Draco, nạp bộ giải lười từ `game-assets/draco/` |
| Q26 | Có tệp `tacet_mark.svg` thì Tacet Mark thay dấu O8 ở đầu rail và loader. Dấu O8 vẫn là favicon và avatar tạm (vì được commit). Đồng ý? | Đồng ý |
| Q27 | Model Chisa ở panel cảm xúc chỉ hiện khi màn ≥ 1280 px (panel hẹp hơn thì chỉ cuộn cộng hưởng + thanh). Đồng ý? | Đồng ý |

**Sếp duyệt Q24–Q27 theo đề xuất ngày 2026-12-26:**

| Câu | Quyết định |
|---|---|
| Q24 | Icon game chỉ thay 11 chỗ của 10.7; nút thao tác, trạng thái, 8 chiều cảm xúc giữ SVG |
| Q25 | Giữ Draco, nạp bộ giải lười từ `game-assets/draco/` khi model sắp vào khung nhìn. CSP thêm `'wasm-unsafe-eval'` vào `script-src` (chỉ cho biên dịch WebAssembly, không cho `eval` JS); ghi ở `tech.md` 2.8 và 2.10 |
| Q26 | Có `tacet_mark.svg` thì Tacet Mark thay O8 ở đầu rail và loader; O8 vẫn là favicon, avatar tạm và phương án thay |
| Q27 | Model Chisa ở panel cảm xúc chỉ khi ≥ 1280 px. Tư thế ứng với các nhãn RESONA hiện tại (10.5); agent dựng 3D đang làm các tư thế trong Blender |

Vòng 5 (2026-12-26): Sếp chê cuộn chỉ và màu của nó "phèn", yêu cầu học cách xoay mượt và đổi model bằng đám mây hạt của
Endfield (video từ 0:40), và hiệu ứng mở sidebar khi rê (1:53). Đã làm: sân khấu hạt đen đỏ với điểm lấy mẫu từ mesh thật
(10.8), rail mở rộng phủ lên trang khi rê hoặc focus (6.7). Câu hỏi mới:

| Câu | Hỏi | Đề xuất |
|---|---|---|
| Q28 | Ở chế độ sáng, sân khấu 3D vẫn là khối đen (hạt sáng cộng dồn chỉ đẹp trên nền tối; Endfield cũng đặt model trên nền tối giữa trang trắng). Đồng ý? | Đồng ý; phần chữ quanh sân khấu vẫn trắng Endfield |
| Q29 | Giữ cuộn chỉ làm model đầu tiên của sân khấu (nó chở nghĩa "ký ức quấn thêm" của bước 1–2), Kumokiri ở bước 3 (cắt chỉ), Tacet Mark là model thứ ba chỉ xem bằng nút chọn? | Đồng ý |
| Q30 | Sân khấu Giới thiệu chưa có model Chisa (thư mục `chisa/` của agent dựng 3D còn trống). Khi có `chisa_web.glb`, thêm Chisa làm model thứ tư bằng điểm, đặt ở showcase "Cảm xúc"? | Đồng ý; trước khi có tệp thì không hiện chỗ trống |

### Vòng 6: cập nhật câu hỏi

- **Q24 (mở rộng, Sếp yêu cầu 26/12):** dùng bộ icon kỹ năng của Chisa. 7 icon (16 yêu cầu API tổng). Gán: Moment of
  Nihility (Resonance Liberation) cho chỗ ultimate/cắt không gian ở trang chủ, đầu hộp /clear và nhịp chém; Sight of
  Unraveling cho nhịp xoắn; Unraveling - Law Zero cho nút gửi; Reverberance - Return cho nút Xoá; All Ends Here cho
  thẻ Cảm xúc; Inescapable Fate cho loader; Fractured Composition cho nhịp vỡ. Mỗi chỗ giữ SVG dự phòng. 8 chiều
  cảm xúc vẫn SVG.
- **Q28 (đã quyết 26/12):** sân khấu 3D giữ nền tối ở chế độ sáng. Hạt to và rõ hơn một chút như Endfield: đường kính trung bình 2,3 px CSS (trước 1,6), lõi sáng hơn, mép tròn mềm giữ nguyên; bậc ít hạt tăng kích thước theo căn bậc bốn của tỉ lệ số hạt (thấp ×1,41).
- **Q29:** thay bởi Q30.
- **Q30 (đã quyết):** Sếp quyết 26/12, Chisa không lên sân khấu hạt.
- **Q31 (đã đóng 26/12):** tím là yêu cầu của chính Sếp, chấp nhận, chỉ trong sân khấu tối.
- **Q32 (đã đóng 26/12):** `turn.completed` có `mood_valence` (PR #230, SRS v2.8.6 §8.2; −1..1, mốc nền 0,1, null khi
  không có trạng thái). Là phép thử tiêu cực chính: vào áo rách khi < 0, chỉ ra khi ≥ 0,05 (valence trôi từng bước nhỏ
  mỗi lượt; không có dải này thì tâm trạng quanh 0 làm áo đổi qua lại; 0,05 là nửa đường về mốc 0,1). Null hoặc thiếu
  thì dùng luật nhóm chiều (sadness/irritation vào ≥ 0,40, ra < 0,30).
- **Q33 (đã quyết 26/12):** có công tắc "Đổi trang phục theo cảm xúc" ở Tài khoản → Giao diện, mặc định bật. Tắt thì
  không bao giờ đồ bơi; áo rách vẫn theo cảm xúc tiêu cực.
- **Q34 (đã đóng 26/12):** giữ torn > swimsuit > default.
- **Bảng morph đồ bơi (đã duyệt 26/12):** joy → star_eyes, shyness → blush, sadness → tears, curiosity → question,
  irritation → sweat (spec 10.10b). Sếp bỏ mắt trái tim (attachment → heart_eyes) cùng ngày; morph đó luôn bằng 0.
- **Q35 và Q36 (đã duyệt 26/12):** three.js nạp lười chỉ cho Chisa và Kumokiri đặc; sân khấu hạt giữ WebGL tự viết.
  Bản dựng thử lấy bằng `prototype/vendor/fetch-three.mjs` (gitignore); frontend thêm gói ở Phase 2. Nội dung câu hỏi gốc:
- Q35 (gốc): renderer cho Chisa và Kumokiri đặc. OGL không có sẵn PBR + clearcoat + PMREM + skin/morph theo glTF;
  three.js có đủ (GLTFLoader, DRACOLoader, RGBELoader, PMREMGenerator) nhưng nặng hơn (~150 kB gzip). Đề xuất: dùng
  three.js nạp lười chỉ cho hai chỗ này, OGL giữ cho sân khấu hạt và cắt không gian. Bản dựng thử chưa có three.js
  (cần Sếp cho phép tải gói), nên đang dùng ảnh tĩnh Blender.
- **Q36 (mới):** cho phép tải three.js (gói npm `three`, kèm `examples/jsm` loader và bộ giải Draco) về máy để bản dựng
  thử render Chisa trực tiếp với shader kiểu MToon và Kumokiri PBR? Chưa có bản sao nào trên máy, và agent không tự tải
  khi chưa có lời Sếp. Khi chưa có, ảnh tĩnh Blender 400×480 bị phóng to nên mờ và ánh sáng chưa phải toon.

### Vòng 8: Sếp đã quyết (26/12)

- Khung Chisa ở sân khấu Cảm xúc: giữ cận đầu tới hông (model khoảng 49 % bề rộng sân khấu).
- Gradient: **duyệt** nền `--stage-bg` (đỏ nhẹ góc dưới trái, lạnh rất nhẹ góc trên phải, nhiễu chống vân) là ngoại lệ
  duy nhất của NM12, chỉ cho nền sân khấu 3D. Các phần còn lại của NM4 và lệnh cấm lưới nền của NM13 giữ nguyên.
- Vòng đo kiểu thước O4: **không duyệt**. Thay bằng `ResonanceRing`: sợi chỉ đỏ thành sóng tần số, theo chủ đề cộng hưởng
  và tần số âm của Wuthering Waves, tự thiết kế, không dùng asset giao diện game.
- Nhãn cột phải: "Tâm trạng".

### Vòng 9: Sếp đã quyết (26/12)

- Trang Giới thiệu mặc định là bố cục ghép: Mở đầu C, Trí nhớ B, Dấu ấn A, Cảm xúc C (6.9).
- Dấu ấn: hai đám mây hạt là chủ thể; Kumokiri kim loại là chế độ xem trong cùng sân khấu, không phải hình riêng (6.9).
- Vui giữ mắt mở như mọi cảm xúc, vĩnh viễn: không cười nhắm mắt, không nheo mắt. `E_Smile_L/R` luôn bằng 0
  (`SILENCED_MORPHS.all`); vui thể hiện bằng lông mày `B_Happy`, miệng cười và tư thế. Mí hơi thư giãn chỉ qua morph gốc
  `E_JoyRelax` vẽ trên rig gốc, khi Sếp duyệt (10.10d).
- Đồ bơi bỏ mắt trái tim và nháy mắt (10.10b).

## 15. Đối chiếu checklist chống slop

Nguồn: [ai-slop-guide.md](ai-slop-guide.md) mục 4 và 5.

### 15.1 Checklist cổng duyệt

| Mục | Spec đáp ứng thế nào |
|---|---|
| T1 | Mọi màu là token (3.1); lint chặn literal màu ngoài `tokens.css` (`tech.md` 7.2) |
| T2 | Thang chữ, khoảng cách, bán kính, cao độ, chuyển động là token (3.2–3.7); stylelint chặn px lẻ |
| T3 | Bỏ Bootstrap hoàn toàn (`tech.md` 2.2); không dùng palette framework |
| T4 | Inline style chỉ cho giá trị động (bề rộng thanh cảm xúc) |
| T5 | Xoá `App.css`, `src/assets/react.svg`; ngừng tham chiếu `public/vite.svg` (không xoá, Q16); `lang="vi"`, `<title>Chisa</title>`, favicon Chisa (AC-GLOBAL 1) |
| F1 | Hai họ: Chakra Petch, Be Vietnam Pro; không mono; không Inter/Roboto (3.2) |
| F2 | Cả hai font có subset tiếng Việt; phép thử chuỗi dấu chồng trong PR (3.2) |
| F3 | Thang 7 bậc; thân 16/26 (1,625); tin nhắn ≤ 68ch (3.2) |
| F4 | Không viết hoa nhãn; không mono; không đánh số trang trí. Số chỉ dùng cho nguồn (thứ tự thật do server đánh) và phân trang |
| P1 | Không gradient, không tím (3.1) |
| P2 | Không dùng `backdrop-filter`; lớp phủ hộp thoại là màu đặc có alpha |
| P3 | Bán kính theo vai trò (3.6); 3 bậc cao độ; không glow |
| P4 | Không ảnh dưới chữ; bỏ ảnh nền 7 % của luồng chat; 3D nằm trong khung riêng, không dưới chữ |
| W1 | Không emoji trong chrome; icon điều hướng là PNG game tô bằng mask (10.7), còn lại SVG một nét; emoji trong câu tâm trạng: Q4 |
| W2 | 0 dấu "!" trong chrome; không câu quảng cáo (11) |
| W3 | Bảng thuật ngữ (4); một quy tắc đặt dấu "xoá" |
| W4 | Không trộn tiếng Anh; danh sách tên riêng được phép (4) |
| W5 | Mọi lỗi nêu điều gì hỏng và bước tiếp (9, 11.2) |
| W6 | Persona giữ nguyên chữ; chỗ muốn đổi nằm ở Q4, Q5, Q6 |
| S1 | Bảng 4 trạng thái cho mọi vùng (9) |
| S2 | Không loader < 1 s; skeleton khớp bố cục; không "trống" khi đang tải (9) |
| S3 | Bỏ chấm "Backend kết nối"; dải mất mạng gắn sự kiện `offline` thật (6.1, 6.3) |
| S4 | Không `window.confirm`; `ConfirmDialog` cho mọi thao tác phá huỷ (8.3, 11.2) |
| S5 | Mọi thứ bấm được là `button`/`a`; `IconButton` bắt buộc `aria-label` (5.1) |
| A1 | Chỉ 3 chuyển động tự chạy, đều gắn tiến trình thật (7.1) |
| A2 | Mọi chuyển tiếp ≤ 400 ms, easing token, không `linear` (3.7, 7.2) |
| A3 | Giảm chuyển động tắt mọi thứ không thiết yếu, kể cả 3D (7.3, 10.4) |
| A4 | Một khoảnh khắc dàn dựng duy nhất: mở app lần đầu trong phiên (7.2) |
| X1 | Bảng tương phản (3.1): chữ ≥ 4,5:1 gồm placeholder |
| X2 | `--line` ≥ 3:1 trên mọi bề mặt; icon mang nghĩa dùng `--ink` |
| X3 | Focus ring 2 px + khe (12.1); không `outline: none` trơn |
| X4 | Vùng chạm ≥ 24 px, mobile 44 px (12.1) |
| X5 | `StatusRegion` `role="status"`/`alert` (5.1, 12.1) |
| X6 | Bàn phím toàn phần (12.2); 320 px không cuộn ngang (3.5) |
| R1 | Spec có token, thang chữ, lưới, ngôn ngữ chuyển động trước khi code (3, 7) |
| R2 | Mỗi PR có ảnh trước/sau 3 trạng thái × 2 kích thước (13; `tech.md` 6.3) |
| R3 | Câu trả lời cho "chi tiết nào chỉ đúng cho Chisa?": sợi chỉ = mạch ký ức, cắt chỉ = `/clear`, cuộn chỉ = 8 chiều cảm xúc RESONA, kéo = motif nhân vật; mỗi PR ghi câu trả lời cho màn của nó |

### 15.2 17 phát hiện trong UI hiện tại

| # | Phát hiện | Cách giải quyết trong spec |
|---|---|---|
| 1 | Bong bóng "suy luận sâu" gradient tím, pulse/shimmer, emoji ⚙️ | Bỏ; `StepTimeline` + đầu sợi chỉ thay thế (5.2, 7.1). Đường v1 `loop_thinking_started` hiện chữ tĩnh "Chisa đang suy luận sâu" |
| 2 | Emoji đầu câu tâm trạng; 🌸 ở tin `/clear` | Emoji câu tâm trạng: Q4; tin `/clear` thay bằng `SystemLine` chrome (8.3) |
| 3 | `--text-muted` 2,0:1 | `--ink-muted` 6,5:1 / 7,1:1 (3.1) |
| 4 | `outline: none` ở ô chat, ô đăng nhập | Focus ring token (12.1, X3) |
| 5 | `App.css` chết, `<title>frontend</title>`, `lang="en"`, `vite.svg`, `react.svg` | AC-GLOBAL 1; lớp hữu dụng (`.msg-system`, `.chisa-msg-image`, `.live-timeline-row`) được viết lại trong component mới |
| 6 | Glow đỏ, thẻ tâm trạng gradient | Không glow, không gradient (3.1, 3.6) |
| 7 | Chấm "Backend kết nối" giả | Bỏ (6.1); trạng thái mạng thật (6.3) |
| 8 | Không thang chữ, Inter 5 độ đậm qua `@import` | Thang 7 bậc, 2 font tự host, 2 độ đậm (3.2) |
| 9 | ~55 literal màu, 8 màu cầu vồng inline, `--red-light` không định nghĩa | Token duy nhất; `EmotionMeter` một sắc (3.1, 6.4) |
| 10 | Bootstrap import hai lần, `btn-primary` không theme | Bỏ Bootstrap (`tech.md` 2.2); Admin dùng component chung |
| 11 | Đỏ lỗi 3,28:1, xanh thành công 3,59:1 | `--thread` 5,8:1, `--ok` 5,6:1 (3.1) |
| 12 | `window.confirm`, `div onClick`, nút chỉ icon không tên | `ConfirmDialog`, `button`, `aria-label` (5.1, 5.2) |
| 13 | Danh sách không trạng thái trống/lỗi; 3 chấm nảy; lỗi xin lỗi | Mục 9; skeleton; Q5 |
| 14 | Ảnh nhân vật nền 7 %, header `backdrop-filter` | Bỏ cả hai (P2, P4) |
| 15 | "Cuộc trò chuyện"/"Đoạn hội thoại", "Xóa"/"Xoá", "!" | Bảng thuật ngữ, quy tắc dấu, 0 "!" (4, 11) |
| 16 | Bo 20 px, pill 999 px, `CHISA.AI` viết hoa, badge tia sét | Bán kính theo vai trò (3.6); wordmark "Chisa" chữ thường-hoa đầu; bỏ badge |
| 17 | Không bố cục mobile, một `prefers-reduced-motion` | Lưới 4 bậc (3.5), mobile (6.2), giảm chuyển động toàn cục (7.3) |

### 15.3 Ngoại lệ do Sếp chỉ định: nền đen + đỏ

Hướng dẫn chống slop liệt kê "nền gần đen + một màu chói" là mẫu mặc định của thiết kế AI (mẫu 2). Chế độ tối vòng 2 là
đen + đỏ theo yêu cầu trực tiếp của Sếp (đỏ là màu của Chisa). Spec giữ yêu cầu đó và giảm rủi ro như sau:

| Rủi ro của mẫu 2 | Cách giảm |
|---|---|
| Màu nhấn chỉ là "vệt sáng" rải khắp nơi | Đỏ có hai vai trò tách bạch: khối (mảng bản sắc, tối đa một mỗi khung nhìn) và tín hiệu (chỉ, nút, trạng thái). Mỗi chỗ dùng đỏ có trong bảng O1–O8 |
| Đen ám xám (`#0B0B0B`, `#111`) thay cho đen | Đen tuyền `#000000`; bề mặt phụ ánh đỏ (`#0F0A0B`, `#1C1114`), không xám trung tính |
| Không có bố cục, chỉ có nền và chữ sáng | Khối màu lớn cắt chéo, ranh giới section chéo, sân khấu showcase: bố cục mang bản sắc, không chỉ màu |
| Glow, neon | Không glow, không gradient, không bóng màu |
| Áp cho mọi đề tài | Đỏ gắn với nhân vật (màu của Chisa) và với motif (sợi chỉ đỏ); chế độ sáng trắng đen đỏ dùng cùng hệ |

Mục F4 của checklist (đánh số) được làm rõ: số chỉ xuất hiện khi là vị trí thật (gauge "2/3", mục lục theo vị trí
section, "Bước n/3", số nguồn do server đánh, phân trang).

### 15.4 Cổng Né mẫu (hoanbucon.id.vn)

Nguồn: [phân tích tham chiếu](reference-analysis.md) mục 13 (đặc trưng N1–N15 đo trên trang hoanbucon.id.vn, trang Sếp
chỉ ra là mẫu cần né). Mỗi PR giao diện tự kiểm mọi dòng; một dòng sai là chưa qua cổng.

| Mã | Kiểm tra (đạt khi đúng) | Né đặc trưng |
|---|---|---|
| NM1 | Không vùng nội dung nào có viền bốn cạnh, nền mờ hoặc nền khác màu chỉ để "đóng hộp"; vùng được chia bằng đường kẻ tràn mép hoặc khối màu tràn mép | N1 |
| NM2 | Không hộp lồng hộp: tối đa một cấp vùng; trong vùng là chữ, danh sách hàng kẻ, hình | N1, N15 |
| NM3 | Vết cắt O3 chỉ ở khối màu tràn mép hoặc đường ráp chéo hết chiều cao; tối đa một vết mỗi khối; không vát cả bốn góc; nút và thẻ nhỏ không vát | N2 |
| NM4 | Không dấu góc chữ L, không ngoặc góc, không khung HUD (vòng 8: `ResonanceRing` là sợi chỉ thành sóng quanh model, không vạch đo, không đóng khung chữ hay nội dung) | N3 |
| NM5 | Không lưới gồm 3 ô trở lên giống hệt nhau (cùng cỡ, cùng cấu trúc) cho nội dung; danh sách dài là hàng kẻ | N4 |
| NM6 | Ít nhất một phần tử mỗi section chạm mép khung nhìn hoặc rail (khối màu, đường kẻ, hình tràn); bố cục không cân đối hai bên | N5 |
| NM7 | Tiêu đề section không có chip mã (`[03_SPECS]`), không `//`, không icon đứng trước; không dùng kiểu "tiêu đề + một đường kẻ tới mép phải" làm khung section | N6 |
| NM8 | Hero không có ô thống kê nổi, không ảnh tròn có vòng quay, không dòng gõ chữ, không chip phiên bản | N7 |
| NM9 | Nút chính nền đặc; hành động phụ là chữ có vạch 2 px; không nút viền mảnh có nền tô 6 %; không viết hoa; không mũi tên/icon đuôi trang trí | N8 |
| NM10 | Không chữ mono cho nhãn, không nhãn trong ngoặc vuông, không mã kiểu `PRJ_04`, không chip trạng thái màu xanh, không nav đánh số `[01]`; số lớn chỉ đứng cạnh thước O4 hoặc trong câu, không trong ô "số lớn + nhãn nhỏ" | N9 |
| NM11 | Không emoji; không icon đứng đầu mọi tiêu đề hay mọi ô; icon chỉ cho control và trạng thái | N10 |
| NM12 | Một màu nhấn (`--accent`) + vai trò khối; không cyan, vàng, xanh lá trang trí; không gradient (ngoại lệ duy nhất, Sếp duyệt 26/12: nền sân khấu `--stage-bg`, mục 3.5.2); không băng cảnh báo sọc vàng đen | N11 |
| NM13 | Không glow, không `text-shadow`, không bóng màu, không scanline hay lưới nền | N12 |
| NM14 | Không hoạt cảnh lặp vô hạn ngoài tiến trình thật (A1); không màn khởi động chặn nội dung; không widget nổi cố định đè nội dung. Ngoại lệ (điều phối quyết định 26/12): chớp mắt thủ tục của Chisa là vi biểu cảm, không phải vòng lặp trang trí (10.10d) | N13 |
| NM15 | Có khoảng trống chủ ý: mỗi khung nhìn desktop có ít nhất một vùng ≥ 25 % chỉ có nền hoặc hình; chữ nhỏ nhất 12 px chỉ cho nhãn dữ liệu | N14 |
| NM16 | Mobile 375 px: không vùng nào bị thu hẹp quá 2 lớp lề; không phần tử cố định nào che nội dung | N15 |

Kết quả của prototype vòng 3: đạt NM1–NM16; ô nhập, nút số nguồn, nút chính là ngoại lệ control đã duyệt ở Q22.

Vòng 5 làm rõ hai mục: **NM13** không cấm blend cộng của các hạt chồng nhau (đó là độ sáng thật của vật liệu, Endfield
cũng không dùng bloom); vẫn cấm bloom hậu kỳ, quầng sáng quanh model, `text-shadow`, lưới nền. **NM12**: sân khấu không
có vignette dù Endfield có (nền xanh than tối dần ra góc là gradient); đỏ trên sân khấu chỉ cho phần mang nghĩa và hạt
đang bay. Prototype vòng 5 rà lại NM1–NM16: đạt; rail mở rộng không có nền khối cho mục hiện tại (NM1).

## 16. Skill đã dùng và kết quả

Vòng 1 (giữ nguyên kết quả, xem lịch sử PR): `frontend-design`, `ui-compare`, `design-system`, `ux-copy`,
`accessibility-review`, `frontend-ui-engineering`, `performance-optimization`, `dataviz`, `design-critique`, `ui-review`,
`design-handoff`, `built-in-browser`.

Vòng 2:

| Skill | Dùng để | Đã đổi gì |
|---|---|---|
| `anthropic-skills:built-in-browser` | Mở lại trang Endfield (không đăng nhập, không nhận cookie phụ, không tải gì), kiểm tra DOM để đo hoa văn; chạy prototype và chụp ảnh | `reference-analysis.md` mục 12; 13 ảnh trong `prototype/screens/` |
| `frontend-design:frontend-design` | Rà hướng mới so với các mặc định của thiết kế AI | Bỏ chuỗi meta nối bằng `·` ở chat ("Đã tra 4 nguồn trong 3,2 giây"); bỏ dải nhãn trên tiêu đề thẻ trí nhớ (lặp số 365 ngày của hero, đọc như eyebrow); giữ một điểm táo bạo mỗi trang (hero, sân khấu showcase) |
| `ui-design-review:ui-review` | Rà 13 ảnh chụp, xếp việc sửa theo độ quan trọng | Gợi ý "Enter để gửi" bị ẩn trên mobile, thay bằng "/clear" và "Quyền riêng tư"; nút icon mobile 36 → 44 px; ô Discord trống nửa dưới được thêm danh sách điều sẽ có; nút thắt mobile dời lên 36 % để không đè `FactList`; vòng cung cảm xúc dời xuống dưới tiêu đề khối |
| `design:design-critique` | Phê bình thứ bậc, nhất quán, khả dụng | Tiêu đề Giới thiệu bị gãy dòng và đè đoạn dẫn: giảm cỡ, `text-wrap: balance`; cuộn chỉ 3D méo phối cảnh: lùi camera; mobile showcase bỏ mục `FactList` thứ ba; xác nhận vai trò hai đỏ (khối và tín hiệu) |
| `design:accessibility-review` | Kiểm WCAG 2.2 AA của prototype và bảng màu | Tính lại mọi cặp tương phản (3.1); phát hiện chữ phụ trên khối đỏ 2,69:1 nên đổi thành trắng ngà; canvas hero thêm `aria-hidden`; nhãn rail hiện cả khi focus; skip link mỗi trang |
| `design:ux-copy` | Câu chữ hero, Discord, xoá tài khoản, tải dữ liệu, chờ xoá | "Có 7 ngày để đổi ý" → "Sau khi bấm xoá, bạn có 7 ngày để huỷ"; trạng thái `cancel_token: null` có câu riêng "Không huỷ được nữa"; mọi câu lỗi WP-4/WP-5 nêu điều gì hỏng và bước tiếp (8.4–8.6) |

Vòng 3 (đối chiếu cổng Né mẫu 15.4):

| Skill | Dùng để | Đã đổi gì |
|---|---|---|
| `anthropic-skills:built-in-browser` | Mở hoanbucon.id.vn ở 1440 và 375 px, cuộn mọi section, rê chuột, đọc style tính toán (không đăng nhập, không gửi form, không nhận cookie phụ, không tải gì); chụp lại prototype | `reference-analysis.md` mục 13 (chỉ danh sách chữ; ảnh trang đó không đưa vào repo theo yêu cầu của Sếp); chụp lại 13 ảnh prototype |
| `frontend-design:frontend-design` | Lập lại ngôn ngữ vùng: chọn trường chia bằng đường kẻ, khối màu tràn mép, đường ráp chéo, chữ lớn khoá với số | Trang chủ: ba thẻ thành một trường 7/5 có dải màu tràn tới rail; tiêu đề section cỡ lớn; số của hero dời lên thước dọc; dải Discord/dữ liệu ngăn bằng đường ráp chéo hết chiều cao, bỏ hộp viền đứt. Giới thiệu: sân khấu tràn rail và hai mép khung nhìn, nhãn tính năng cỡ lớn. Trò chuyện: bỏ khung vát và nền dưới câu trả lời, bỏ nền câu người dùng |
| `ui-design-review:ui-review` | Rà ảnh mới theo NM1–NM16 | Tìm thấy: "Đăng nhập" là nút viền trên khối màu (NM9); lượt đầu ở chat có đường kẻ không nhãn; mục đang mở ở danh sách còn nền hộp (NM1); hình cuộn chỉ mobile đè tiêu đề |
| `ui-design-review:ui-polish` | Sửa các mục trên | "Đăng nhập" thành chữ có vạch 2 px, vẫn cao 44 px; thêm nhãn "Lời chào"; bỏ nền mục đang mở; hình cuộn chỉ mobile vào dòng chảy; số trên thước không gãy dòng |
| `design:design-critique` | Phê bình thứ bậc và nhất quán sau khi sửa | Mắt đi đúng thứ tự: chữ "Chisa" → khối màu → nút chính. Nhất quán: một kiểu vạch cho mọi hành động phụ. Còn mở: nút số nguồn 24 px dưới 44 px trên mobile (đã có từ vòng 1, nằm trong ngoại lệ Q22, đề xuất vùng chạm mở rộng bằng `::after` khi dựng thật) |

Vòng 4 (tương tác 3D và asset game):

| Skill | Dùng để | Đã đổi gì |
|---|---|---|
| `anthropic-skills:built-in-browser` | Đo tương tác chuột của canvas lore Endfield (kéo, thả, rê, lăn chuột, đếm sự kiện); kiểm prototype bằng chuột, bàn phím, 375 px, giảm chuyển động | `reference-analysis.md` mục 15; ảnh giữa lúc kéo `about-light-drag-1440` |
| `frontend-design:frontend-design` | Chọn tương tác có nghĩa: parallax chỉ ở nút thắt hero, chú thích cuộn cộng hưởng hiện đúng số của thanh | Bỏ ý định xoay tự động và parallax cả trang |
| `design:accessibility-review` | Lớp bắt kéo có nhãn, phím mũi tên, giảm chuyển động vẫn xoay tay; icon game làm mask tô `currentColor` | Mục 10.5, 10.7; icon 28 px màu `--ink` |

Plugin "Three.js Games and 3D Sites": skill `threejs-website`/`threejs-game` chưa hiện trong phiên này, xem `tech.md` 2.11.

Vòng 5 (sân khấu hạt và rail mở rộng):

| Skill | Dùng để | Đã đổi gì |
|---|---|---|
| `anthropic-skills:built-in-browser` | Đọc style tính toán của sidebar Endfield ở 1600 px (chỉ đọc, không bấm link, không đăng nhập); chạy prototype, chụp 3 khung giữa lúc đổi model, kiểm kéo, thả, lò xo, phím, 375 px, giảm chuyển động, rail bằng chuột và Tab | `reference-analysis.md` 16.3; 8 ảnh mới hoặc chụp lại |
| `frontend-design:frontend-design` | Chọn chỗ táo bạo: sân khấu đen tuyền trong trang trắng, đỏ chỉ cho phần mang nghĩa | Bỏ vignette và ánh vàng của Endfield; điểm dồn lên cạnh để model đọc như bản vẽ; Kumokiri nằm chéo |
| `agent-skills:frontend-ui-engineering` | Bộ chọn model và rail là control thật: `button` 44 px, `aria-live` cho tên model, `:focus-within`, Esc | Rail mở bằng Tab, Esc thu lại; bỏ tooltip trùng nhãn |
| `ui-design-review:ui-review` | Rà ảnh vòng 5 | Tìm thấy: vệt hạt ở 0,42 cháy thành mảng hồng (giảm vệt còn 1/5 điểm, độ mờ 0,22); Kumokiri nhỏ và nằm cạnh (thêm tỉ lệ, góc nghiêng theo model); Tacet Mark đứng sai trục (sửa đổi trục Z-up của Blender sang Y-up); sân khấu tối trùng nền tối của trang (tách bằng #0F0A0B); bộ chọn đè model trên 375 px (dời lên dưới tiêu đề, bỏ hint) |
| Blender 4.5 (chạy nền, không giao diện) | Lấy mẫu điểm từ `kumokiri.glb`, `tacet_mark.glb` | Hai tệp `points/*.bin` 16 000 điểm, không commit |

## 17. Prototype và tự phê bình

Ba trang HTML/CSS tĩnh trong `docs/design/ui-redesign/prototype/`, dùng chung `proto.css` (token và hoa văn của mục 2.5
và 3), font tự host trong `prototype/fonts/` (OFL, kèm giấy phép):

| Tệp | Nội dung | Ảnh (`prototype/screens/`) |
|---|---|---|
| `home.html` | Hero dàn dựng + khung chỉ (canvas 2D, đại diện 3D-1), section "Chisa làm được gì", section Discord và dữ liệu | `home-light-hero-1440`, `home-light-features-1440`, `home-light-band-1440`, `home-dark-hero-1440`, `home-dark-features-1440`, `home-dark-band-1440`, `home-dark-375` |
| `about.html` | Mở đầu + mục lục, showcase "Trí nhớ" với cuộn chỉ WebGL2 procedural (3D-2) đổi theo 3 bước cuộn, fallback SVG | `about-light-showcase-1440`, `about-dark-showcase-1440`, `about-light-375` |
| `chat.html` | Trò chuyện trong khung site: danh sách, sợi chỉ, câu trả lời có nguồn, lượt đang chạy, panel cảm xúc khối màu | `chat-light-1440`, `chat-dark-1440`, `chat-dark-375` |

Vòng 3 chụp lại toàn bộ 13 ảnh trên sau khi đổi ngôn ngữ vùng; các ảnh sáng được chụp lại lần nữa sau khi bỏ nền xám
(mục 3.1).

Vòng 4: `about.html` kéo xoay cuộn chỉ (quán tính, tự về sau 2,5 s, ←/→, `?reduced` giả lập giảm chuyển động),
`home.html` nút thắt hero theo con trỏ, `chat.html` rê lên cuộn cộng hưởng hiện tên chiều và giá trị, chân trang ghi công
Kuro Games; `proto-assets.js` thay icon rail bằng icon game nếu có `frontend/public/game-assets/icons/` (cần chạy máy
chủ tĩnh ở gốc repo, mở `/docs/design/ui-redesign/prototype/...`). Ảnh chụp lại: `home-light-hero-1440`,
`home-light-features-1440`; ảnh mới: `about-light-drag-1440`.

Vòng 5: `particles.js` (WebGL2 thô, cùng shader sẽ chuyển sang OGL) thay cuộn chỉ cũ trong `about.html` bằng sân khấu
hạt 3 model (cuộn chỉ, Kumokiri, Tacet Mark; Kumokiri và Tacet Mark đọc `frontend/public/game-assets/points/*.bin` nếu
có, không thì dùng hình procedural); rail mở rộng trong `proto.css` cho cả ba trang. Ảnh mới: `about-swap-1-dissolve-1440`,
`about-swap-2-rain-1440`, `about-swap-3-form-1440`, `about-kumokiri-1440`, `home-light-rail-open-1440`; chụp lại:
`about-light-showcase-1440`, `about-dark-showcase-1440` (Tacet Mark), `about-light-drag-1440`, `about-light-375`.

Vòng 10 (27/12, góp ý Sếp): nền trang A/B (`?bg=b`), bỏ viền giữa các vùng (bậc nền + `--elev-1/2`), thanh tiến độ
liền ở Trí nhớ, Ctrl + cuộn ở Dấu ấn, cột chat căn giữa, bộ bước dùng chung, Kumokiri kim loại bấm/giữ để cắt. File mới:
`stepper.js`, `zoom-ui.js`, `snip.js` (kèm test). Ảnh `screens/r10-*`: About từng section sáng/tối 1440/375,
`r10-about-bgb-*` (phương án B), `r10-marks-metal-{rest,held}-1440`, chat/home/account sau, và `r10-before-*` (trước,
dựng từ HEAD c895a04).

Vòng 11 (27/12): bỏ trộn tư thế nhiều clip, mỗi trạng thái phát một clip nguyên vẹn với crossfade 0,5 s (10.10b).
`emotion-blend.js` đổi thành `pose-select.js`. Ảnh `screens/r11-*` (chỉ trang phục thường): `r11-demo-{vui,to-mo,diu-lai}`
và `r11-emo-<chiều>` cho 8 chiều ở 0,85, mỗi ảnh 1440 và 375; Vui giữ hai tay đan nhau, không còn tay lơ lửng.

Mở bằng một máy chủ tĩnh bất kỳ trong thư mục prototype (font cần http, không mở bằng `file://`); `?theme=dark` hoặc
`?theme=light` ép chế độ màu. Kết quả phê bình chi tiết ở [prototype/README.md](prototype/README.md).

## 18. Bàn giao cho giai đoạn 2

- Thứ tự xây dựng và gói việc: `tech.md` mục 8. Kiến trúc module: `tech.md` mục 4.
- Nguồn sự thật: mục 2.5 (hoa văn), 3 (token), 5 (component), 6.6 (registry). Mọi giá trị trong PR phải trỏ về đây.
- Mỗi PR: ảnh trước/sau (R2), câu trả lời R3, axe-core, `npm test`, ngân sách bundle theo route.
- Trường hợp biên phải xử lý:
  - Tên cuộc trò chuyện dài: một dòng, cắt bằng dấu ba chấm, tên đầy đủ trong tooltip và tên truy cập.
  - URL, từ dài trong câu trả lời: `overflow-wrap: anywhere`; khối code cuộn ngang trong khung riêng.
  - Câu trả lời rất dài: tin cũ dùng `content-visibility: auto`; không tự cuộn xuống khi người dùng đã cuộn lên đọc
    (hiện nút "Tới tin mới nhất").
  - Nhiều nguồn (> 8): nhóm bậc nguồn gập, hiện 3 nguồn đầu mỗi nhóm + "Xem thêm n nguồn".
  - Danh sách cuộc trò chuyện dài: phân trang theo API hiện có, không tải hết.
  - Mạng chậm: stream vẫn hiện từng phần; mọi nút busy giữ nguyên bề rộng; chunk trang chậm có vạch tiến độ.
  - Thiếu dữ liệu: không có `elapsedMs` thì bỏ nhãn thời gian; `size_bytes`/`expires_at`/`erase_after` null thì bỏ câu
    tương ứng, không hiện "0" hay "null".
  - Cuộn rất nhanh qua showcase: chỉ bước cuối cùng được vẽ (không xếp hàng hoạt cảnh).
  - Đổi chế độ màu khi cảnh 3D đang mở: vẽ lại một lần với màu mới.
- Phụ thuộc backend: WP-4 (capability `account_deletion`, các route xoá/huỷ, 409 khi đăng nhập, fragment OAuth). PR
  WP-UI có luồng xoá chỉ merge sau khi OpenAPI của WP-4 có trong `HBC`. WP-5 (tải dữ liệu) đã có trong `HBC` (#226).
