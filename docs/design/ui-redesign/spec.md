# Đặc tả thiết kế: giao diện web Chisa, bản làm lại

Ngày: 2026-12-26. Trạng thái: **bản nháp chờ Sếp duyệt** (giai đoạn 1). Chưa sửa `frontend/src`.
Phạm vi: toàn bộ web (`frontend/`), gồm chat, tài khoản, trí nhớ, quyền riêng tư, Admin Console, và gói **WP-6** của
[thiết kế xoá tài khoản và xuất dữ liệu](../2026-12-26_account-deletion-and-data-export.md).
Tài liệu đi kèm: [phân tích tham chiếu](reference-analysis.md), [công nghệ](tech.md),
[hướng dẫn chống AI slop](ai-slop-guide.md) (PR #225).

Ràng buộc không đổi: mọi API contract, luồng xác thực và quyền giữ nguyên (`docs/api/openapi.json` không trôi). Lời
thoại persona của Chisa (lời chào, câu tóm tắt tâm trạng, lời Chisa khi lỗi) giữ nguyên chữ (CON-001, W6); chỗ nào thiết
kế muốn đổi thì nằm ở mục 14 thành câu hỏi cho Sếp.

---

## 1. Nguyên tắc thiết kế

1. **Cuộc trò chuyện là sân khấu.** Màn mở đầu là chính cuộc trò chuyện với Chisa, không phải landing page. Khách vào là
   chat được ngay (giữ luồng phiên vãng lai hiện tại).
2. **Kỹ thuật thì phải mang dữ liệu.** Mọi chi tiết "industrial" (vạch đo, mã, khung góc, bộ đếm) chứa một dữ liệu thật
   của Chisa: thời gian trả lời, số nguồn đã tra, bậc nguồn, chỉ số cảm xúc, vị trí trong danh sách. Không có thì không vẽ.
3. **Một điểm táo bạo: sợi chỉ.** Toàn bộ cá tính dồn vào một motif, "sợi chỉ tín hiệu" (mục 2.2). Mọi thứ khác yên,
   kỷ luật, trung tính.
4. **Chuyển động trả lời hành động.** Không có gì tự chuyển động khi không có tiến trình thật. Chỉ một khoảnh khắc dàn
   dựng: lần mở app đầu tiên của phiên.
5. **Tiếng Việt trước tiên.** Font, dòng, thang chữ chọn vì dấu chồng tiếng Việt; câu chữ viết thẳng bằng tiếng Việt.
6. **Máy yếu vẫn dùng tốt.** 3D là phần thêm, nạp lười, có phương án 2D tương đương. Không có WebGL, bật giảm chuyển
   động hay máy yếu thì không mất thông tin nào.
7. **Phá huỷ thì phải rõ.** Mọi thao tác xoá dùng hộp thoại riêng nói rõ cái gì mất, cái gì còn, có hoàn tác được không,
   với nút đúng tên hành động.

## 2. Bản sắc thị giác

### 2.1 Chủ đề

Chisa (Kuchiba Chisa, Wuthering Waves) trong dự án này là một bạn trò chuyện kiểu kuudere: điềm tĩnh, ít lời, quan sát
kỹ, và có trí nhớ. Chủ đề thiết kế: **"bàn đo tín hiệu"**, một mặt bàn kỹ thuật sạch, nơi mỗi câu trả lời được khâu vào
một sợi chỉ đỏ liên tục.

- **Học từ tham chiếu (cấu trúc):** bề mặt sáng/tối luân phiên theo vai trò; rail icon mở rộng có nhãn; nhãn kỹ thuật
  mang dữ liệu (bộ đếm, khoá–giá trị); khối màu phẳng cắt nhanh khi chuyển cảnh; một canvas 3D duy nhất, dữ liệu điểm.
- **Không lấy:** vàng chanh, chữ nền khổng lồ, ngoặc `[ ]` và `//` trang trí, "mưa điểm", vòng HUD xoay, loader dài.

### 2.2 Motif chính: sợi chỉ tín hiệu

Một đường đỏ mảnh (2 px) chạy dọc mép trái của cột hội thoại.

| Chỗ | Sợi chỉ làm gì | Dữ liệu nó mang |
|---|---|---|
| Mỗi câu trả lời của Chisa | Một **mũi khâu** (nút vát góc 8 px) gắn câu trả lời vào sợi chỉ; cạnh nút là nhãn nhỏ thời gian trả lời và số nguồn | `elapsedMs`, số citation |
| Khi Chisa đang trả lời | Đầu sợi chỉ **kéo dài theo luồng token** thật; dừng khi luồng dừng | Tiến trình stream thật |
| Bước truy xuất (StepTimeline) | Các bước là **mũi khâu phụ** nhỏ trên cùng sợi chỉ | `agent.step` |
| `/clear` và xoá cuộc trò chuyện | Sợi chỉ bị **cắt**: một khoảng hở 24 px với hai đầu sờn, rồi phần dưới biến mất | Sự kiện xoá thành công |
| Câu trả lời lỗi | Mũi khâu rỗng (viền, không tô) và nét đứt | `turn.failed` |
| Danh sách cuộc trò chuyện | Cuộc trò chuyện đang mở có một đoạn chỉ ngắn ở mép trái | Mục đang chọn |

Vì sao cho Chisa: Chisa nhớ. Sợi chỉ là hình ảnh của **mạch nhớ liên tục**; cắt chỉ là hình ảnh trung thực của việc xoá
ký ức. Motif này gắn với chức năng (trí nhớ, xoá ký ức) chứ không chỉ là trang trí. Chọn sợi chỉ và kéo còn vì ảnh động
`chisa_cutting.gif` đang có trong dự án. **Câu hỏi Q2** xin Sếp xác nhận motif hợp với nhân vật.

### 2.3 Hình khối

- **Góc vát 45° (chamfer)** ở góc trên trái và dưới phải cho "vật thể": câu trả lời của Chisa, hộp thoại, thẻ nguồn.
  Cỡ vát theo vai trò: 8 px (vật thể nhỏ), 12 px (hộp thoại).
- **Góc vuông 0** cho khung cấu trúc (panel, rail, header).
- **Bo 2 px** cho control (ô nhập, nút, công tắc).
- **Tròn** chỉ cho avatar.
- **Sọc chéo cảnh báo** (hatch 45°, 6 px) chỉ cho vùng và nút phá huỷ. Đây là ký hiệu công nghiệp mang nghĩa "nguy
  hiểm", nên nó được dùng như thông tin, không như trang trí.

### 2.4 Hai bề mặt

| Bề mặt | Dùng cho | Lý do |
|---|---|---|
| **Sáng "tờ đo"** | Mặc định theo hệ thống khi hệ thống sáng: chat, cài đặt, admin | Đọc lâu, dấu tiếng Việt rõ hơn trên nền sáng |
| **Tối "trường sâu"** | Mặc định khi hệ thống tối; luôn dùng cho panel 3D trong hộp thoại đăng nhập và cho màn "Đã lên lịch xoá" | Học cách luân phiên sáng/tối của tham chiếu: chỗ có 3D là chỗ tối |

Người dùng đổi được trong Tài khoản → Giao diện (Hệ thống / Sáng / Tối), lưu ở `localStorage`. Câu hỏi Q3.

## 3. Design tokens

Nguồn duy nhất: `src/styles/tokens.css` (CSS custom properties). Mọi màu, cỡ chữ, khoảng cách, bán kính, bóng, thời
lượng, easing, z-index trong CSS/JSX đều là `var(--…)`. Lint chặn literal ngoài file này (`tech.md` mục 7).

### 3.1 Màu

Đặt tên theo chức năng, không theo sắc. Tương phản tính theo công thức WCAG (script trong PR, giá trị bên dưới).

**Sáng**

| Token | Hex | Dùng cho | Tương phản trên `surface-0` / `-1` / `-2` |
|---|---|---|---|
| `--surface-0` | `#E6E8E6` | Nền app | |
| `--surface-1` | `#F5F6F4` | Panel nổi, bong bóng Chisa, hộp thoại | |
| `--surface-2` | `#D8DCDA` | Vùng lõm: ô nhập, thanh tiến độ rỗng | |
| `--ink` | `#16191C` | Chữ chính, icon | 14,3 / 16,3 / 12,8 |
| `--ink-muted` | `#4A5258` | Chữ phụ, placeholder, nhãn | 6,5 / 7,3 / 5,8 |
| `--line` | `#6E777E` | Viền control, đường kẻ mang nghĩa | 3,7 / 4,2 / 3,3 |
| `--line-subtle` | `#C3C8C6` | Phân cách không mang nghĩa (không dùng cho viền control) | trang trí, miễn 1.4.11 |
| `--thread` | `#B0102C` | Sợi chỉ, hành động chính, link, trạng thái "đang chạy" | 5,8 / 6,6 / 5,1 |
| `--on-thread` | `#FFFFFF` | Chữ trên nền `--thread` | 7,1 |
| `--thread-tint` | `#F3D9DD` | Nền vùng phá huỷ, chọn | `--ink` trên nó 13,3 |
| `--ok` | `#19664C` | Thành công (luôn kèm icon) | 5,6 / 6,4 / 5,0 |
| `--warn` | `#7A5200` | Cảnh báo (luôn kèm icon) | 5,6 / 6,4 / 5,0 |
| `--danger` | `= --thread` | Lỗi, phá huỷ (luôn kèm icon + sọc chéo cho nút) | như trên |
| `--focus` | `#16191C` | Vòng focus 2 px + khe 2 px màu `--surface-1` | 14,3 |

**Tối**

| Token | Hex | Tương phản trên `surface-0` / `-1` / `-2` |
|---|---|---|
| `--surface-0` | `#1B2026` | |
| `--surface-1` | `#242B33` | |
| `--surface-2` | `#141920` | |
| `--ink` | `#E8ECEA` | 13,8 / 12,0 / 14,8 |
| `--ink-muted` | `#A2ACB4` | 7,1 / 6,2 / 7,7 |
| `--line` | `#6F7B86` | 3,8 / 3,3 / 4,1 |
| `--line-subtle` | `#323B45` | trang trí |
| `--thread` | `#FF5A6E` | 5,4 / 4,7 / 5,8 |
| `--on-thread` | `#1B0A0E` | 6,3 |
| `--thread-tint` | `#3A1F27` | |
| `--ok` | `#52C9A0` | 8,0 / 7,0 / 8,6 |
| `--warn` | `#E6B04A` | 8,3 / 7,3 / 9,0 |
| `--focus` | `#E8ECEA` | 13,8 |

Ghi chú:

- Nền tối là xanh than `#1B2026`, không phải gần đen `#0B0B0B`. Sáng là xám khoáng lạnh, không phải kem.
- Đỏ là màu **chức năng duy nhất có sắc độ mạnh**. Đỏ trùng màu phá huỷ là chủ ý: Chisa là người "cắt chỉ". Để không
  nhầm, nút phá huỷ luôn có sọc chéo, icon kéo và động từ "Xoá"; nút chính thường không bao giờ có sọc.
- Không có gradient, không có tím, không có glow. Bóng chỉ ở 3 bậc cao độ (3.6).
- Biểu đồ cảm xúc dùng **một sắc** (`--ink` cho thanh, `--thread` cho thanh đang thay đổi), không dùng 8 màu cầu vồng
  như hiện nay (mục 6.4).

### 3.2 Chữ

| Vai trò | Font | Độ đậm | Lý do |
|---|---|---|---|
| Hiển thị: tiêu đề, tên chế độ, số lớn | **Chakra Petch** (OFL-1.1) | 600 | Góc vát của chữ khớp hình khối vát; có subset tiếng Việt |
| Thân và UI | **Be Vietnam Pro** (OFL-1.1) | 400, 600 | Thiết kế cho tiếng Việt, dấu chồng rõ; có số dạng bảng (`tnum`) cho dữ liệu |

- Tối đa 2 họ chữ (F1). Không dùng font mono; dữ liệu máy (ID, thời gian, %) dùng Be Vietnam Pro với
  `font-variant-numeric: tabular-nums`.
- Chênh độ đậm lớn: 400 và 600 (không 400/500).
- Tự host (WOFF2, subset `latin` + `latin-ext` + `vietnamese`), `font-display: swap`, preload đúng 2 tệp dùng ở màn đầu.
  Bỏ `@import` Google Fonts (lợi cả riêng tư và CSP).
- Phép thử F2: chuỗi "Ấp ậm, ỗ ổ, Thượng Đức ữ — Kuchiba Chisa" phải hiện không fallback, không đè dòng, ở mọi cỡ.

**Thang chữ (7 bậc, F3):**

| Token | Cỡ / dòng | Font | Dùng cho |
|---|---|---|---|
| `--text-xs` | 12 / 16 px | Be Vietnam Pro 600 | Nhãn dữ liệu nhỏ (thời gian, số nguồn), chú thích ảnh |
| `--text-sm` | 14 / 22 px | Be Vietnam Pro 400 | Chữ phụ, danh sách, admin |
| `--text-md` | 16 / 26 px | Be Vietnam Pro 400 | Thân, tin nhắn (dòng 1,625) |
| `--text-lg` | 20 / 30 px | Chakra Petch 600 | Tiêu đề hộp thoại, tiêu đề cuộc trò chuyện |
| `--text-xl` | 28 / 36 px | Chakra Petch 600 | Tiêu đề màn (Tài khoản, Admin) |
| `--text-2xl` | 40 / 48 px | Chakra Petch 600 | Số lớn (ngày xoá trên màn "Đã lên lịch xoá") |
| `--text-3xl` | 56 / 60 px | Chakra Petch 600 | Chỉ ở panel đăng nhập desktop |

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

Ứng dụng dùng **vùng có tên** (CSS grid areas), không dùng lưới 12 cột của trang web.

| Bề rộng | Vùng | Ghi chú |
|---|---|---|
| ≥ 1280 px | `list 288` · `chat 1fr` · `context 320` | Cột chat: nội dung tối đa 760 px, căn trái theo sợi chỉ |
| 1024–1279 | `rail 64` · `chat 1fr` · `context 320` | Danh sách thu thành rail icon, mở rộng thành ngăn kéo 288 khi bấm/rê/focus |
| 768–1023 | `rail 64` · `chat 1fr` | Panel cảm xúc thành ngăn trượt từ phải (overlay) |
| < 768 | `top 56` · `chat 1fr` · `composer` | Danh sách là trang toàn màn trượt từ trái; panel cảm xúc là bottom sheet |
| 320 | như trên | Không cuộn ngang (X6) |

- Căn trái mọi nội dung đọc. Căn giữa chỉ cho màn trống và màn "Đã lên lịch xoá".
- Lưới nền 8 px chỉ hiện ở **vạch đo** của sợi chỉ (mỗi vạch là một lượt), không phủ cả trang.

### 3.6 Bán kính, viền, cao độ

| Token | Giá trị | Vai trò |
|---|---|---|
| `--radius-0` | 0 | Khung cấu trúc |
| `--radius-control` | 2 px | Ô nhập, nút, công tắc |
| `--chamfer-sm` | 8 px | Câu trả lời của Chisa, thẻ nguồn, mũi khâu |
| `--chamfer-lg` | 12 px | Hộp thoại, sheet |
| `--radius-round` | 50 % | Avatar |
| `--border-1` | 1 px | Đường kẻ |
| `--border-control` | 1 px `--line` | Viền control (≥ 3:1) |
| `--elev-0` | không bóng, viền `--line-subtle` | Panel phẳng |
| `--elev-1` | `0 1px 0 rgb(22 25 28 / .12)` | Bong bóng, thẻ nổi nhẹ |
| `--elev-2` | `0 16px 40px rgb(22 25 28 / .24)` | Hộp thoại, sheet, ngăn trượt |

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
| `Avatar` | 32 / 40 px, ảnh tĩnh | `alt="Chisa"` hoặc rỗng khi trang trí |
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
| `MessageUser` | Khối chữ căn phải trong cột, nền `--surface-2`, không bong bóng tròn |
| `MessageChisa` | Vật thể vát `--chamfer-sm` nền `--surface-1`; gồm: `StepTimeline` gập, nội dung markdown có `CitationPill`, caption tâm trạng, `EntityImage`, `SourceList`; nhãn dữ liệu trên sợi chỉ: thời gian, số nguồn |
| `StreamingMessage` | Như trên khi đang chạy; nội dung lớn dần; đầu sợi chỉ kéo dài; không có dấu nháy nhấp nháy |
| `StepTimeline` | Đang chạy: danh sách bước mở; xong: một dòng "Đã tra 5 nguồn · 3,2 s" bấm để mở. Giữ logic `steps.js` |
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
| `AccountSheet` | Một hộp thoại `lg` (mobile: trang toàn màn) có mục bên trái: Hồ sơ, Phương thức đăng nhập, Trí nhớ dài hạn, Quyền riêng tư, Giao diện. Thay cho 4 modal rời hiện nay |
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

`SceneSlot` bọc mọi cảnh 3D: giữ chỗ đúng kích thước, nạp lười, hiện phương án 2D khi không có WebGL, khi
`prefers-reduced-motion`, khi `saveData`, hoặc khi `deviceMemory ≤ 2` (mục 10.4).

## 6. Màn hình và trạng thái

Ký hiệu trong khung ASCII: `│` sợi chỉ, `◆` mũi khâu, `◇` mũi khâu lỗi.

### 6.1 Chat (desktop ≥ 1280)

```
┌──────────────┬──────────────────────────────────────────────┬──────────────────┐
│ Chisa        │ Tên cuộc trò chuyện                [Cảm xúc] │  ResonanceScene   │
│ [+ Cuộc trò  │──────────────────────────────────────────────│  (3D, 288×240)    │
│   chuyện mới]│                                              │                   │
│              │  │                    Câu hỏi của người dùng │  "Câu tâm trạng"  │
│ ▌Lore Rover  │  │                                           │                   │
│  Trà chiều   │  ◆ 3,2 s · 4 nguồn                            │  Tin tưởng ▬▬▬ 62 │
│  …           │  │ ┌◸ Câu trả lời của Chisa, có [1] [2] ─────┐│  Gắn bó   ▬▬  41  │
│              │  │ │ Đã tra 4 nguồn · 3,2 s  ›                ││  …                │
│              │  │ │ Nguồn: Tư liệu gốc (2) · Wiki (2)        ││                   │
│              │  │ └──────────────────────────────────────◿─┘│                   │
│ ──────────── │  │                                           │                   │
│ Tài khoản    │──────────────────────────────────────────────│                   │
│ Quyền riêng  │ [ Nhắn cho Chisa…                      ] [➤] │                   │
│ tư           │ Enter để gửi · Shift+Enter xuống dòng · /clear│                   │
└──────────────┴──────────────────────────────────────────────┴──────────────────┘
```

- Header: tên cuộc trò chuyện (`--text-lg`), nút "Cảm xúc" (chỉ hiện khi panel bị ẩn ở bề rộng nhỏ hơn).
- Chân danh sách: tài khoản (tên hiển thị hoặc nút "Đăng nhập"), không còn chấm "Backend kết nối" giả (S3).
- Gợi ý dưới ô nhập là dữ liệu thật về phím tắt, kèm link "Quyền riêng tư".

### 6.2 Chat (mobile < 768)

```
┌──────────────────────────────┐
│ ☰  Tên cuộc trò chuyện    ♡  │  top 56: mở danh sách / mở cảm xúc (bottom sheet)
├──────────────────────────────┤
│ │          Câu hỏi người dùng│
│ ◆ 3,2 s · 4 nguồn            │
│ │┌◸ Câu trả lời ──────────┐  │
│ ││ …                       │  │
│ │└──────────────────────◿─┘  │
├──────────────────────────────┤
│ [ Nhắn cho Chisa…      ] [➤] │  composer dính đáy, tôn trọng safe-area
└──────────────────────────────┘
```

- Sợi chỉ thu còn cột 16 px. Bàn phím ảo mở thì composer nằm trên bàn phím (`interactive-widget=resizes-content`).
- Không có 3D trong luồng chat mobile; bottom sheet cảm xúc có 3D nếu thiết bị đủ điều kiện (10.4), không thì 2D.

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
- Màu: thanh `--ink`, rãnh `--surface-2`, vạch giá trị trước đó `--thread` 2 px (chỉ hiện 1,5 s sau khi đổi, rồi giữ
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

## 7. Ngôn ngữ chuyển động

### 7.1 Được phép tự chuyển động

Chỉ ba thứ, và mỗi thứ gắn với tiến trình thật (A1):

1. Đầu sợi chỉ khi đang nhận token.
2. Icon bước "đang chạy" trong `StepTimeline` (xoay chậm) khi có `agent.step` đang chạy.
3. `ResonanceScene` khi **đang có lượt trả lời** (các sợi rung nhẹ) và trong 400 ms sau khi chỉ số cảm xúc đổi.

Không có: chấm nảy vô hạn, shimmer, pulse, vòng HUD xoay, 3D xoay khi rảnh, nền chuyển động.

### 7.2 Bảng chuyển động

| Sự kiện | Chuyển động | Thời lượng / easing |
|---|---|---|
| **Mở app lần đầu trong phiên** (khoảnh khắc dàn dựng duy nhất) | Sợi chỉ vẽ từ trên xuống dọc cột chat (320 ms), rồi nội dung hiện bằng opacity (240 ms); không chặn nhập liệu; không chạy lại khi đổi cuộc trò chuyện | 320 + 240 ms, `--ease-out` |
| Gửi tin | Tin người dùng vào bằng opacity + dịch 4 px | `--dur-2`, `--ease-out` |
| Câu trả lời xong | Mũi khâu từ rỗng thành đặc | `--dur-2` |
| Mở/đóng hộp thoại | Vào: opacity + scale 0,98 → 1; ra ngắn hơn | `--dur-3` / `--dur-exit`, `--ease-out` / `--ease-in` |
| Mở ngăn kéo, sheet | Trượt từ cạnh | `--dur-3`, `--ease-out` |
| Rail mở rộng | Bề rộng 64 → 288, nhãn hiện sau 80 ms | `--dur-3` |
| **Cắt chỉ** (`/clear`, xoá cuộc trò chuyện) | Khoảng hở mở trên sợi chỉ (`--ease-cut`), phần bên dưới mờ đi; sau đó nội dung thay thế hiện | 320 ms + 200 ms |
| **Chuyển màn bằng khối phẳng** (học từ tham chiếu, dùng cho: đăng nhập thành công → chat, gửi yêu cầu xoá → màn "Đã lên lịch xoá") | Một khối `--surface-0` quét ngang che màn cũ rồi rút, kiểu "nén rồi bung" | 360 ms tổng, `--ease-cut` |
| Mở rộng `StepTimeline`, nhóm nguồn | Chiều cao (dùng `grid-template-rows: 0fr → 1fr`) | `--dur-2` |
| Tooltip, xem trước nguồn | Opacity | `--dur-1`, trễ 300 ms khi hover |
| Đổi giá trị thanh cảm xúc | Bề rộng thanh | `--dur-3`, `--ease-out` |
| 3D đổi trạng thái | Nội suy vị trí điểm trên GPU | 400 ms, `--ease-out` |
| Hover (chỉ `any-hover`) | Đổi màu nền/viền | `--dur-1` |

Không có fade/slide hàng loạt cho từng khối khi cuộn (A4).

### 7.3 Giảm chuyển động

Khi `prefers-reduced-motion: reduce` (A3):

- Bỏ khoảnh khắc mở đầu, chuyển màn bằng khối, cắt chỉ (thay bằng đổi tức thì + `SystemLine`).
- Hộp thoại, ngăn kéo: chỉ opacity 100 ms.
- Đầu sợi chỉ không kéo dài; hiện chữ "Chisa đang trả lời" tĩnh.
- `ResonanceScene` thay bằng phương án 2D tĩnh (10.4).
- `scroll-behavior: auto`.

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

- Mục "Phương thức đăng nhập" trong `AccountSheet`: một hàng cho mỗi cách (Google, Discord, Mật khẩu), trạng thái chữ
  "Đã liên kết" / "Chưa liên kết", nút "Liên kết" / "Huỷ liên kết"; xác nhận huỷ liên kết ngay trong hàng (giữ cách hiện
  tại, đã đúng mẫu), lỗi hiện trong mục.
- `GuestTransferPrompt` giữ nguyên quy tắc IAM-008: nút mặc định và được focus là "Không, giữ nguyên".

### 8.3 Trí nhớ dài hạn và `/clear`

**Trí nhớ dài hạn** (mục trong `AccountSheet`):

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

### 8.4 Tải dữ liệu (P-2)

Mục "Quyền riêng tư" trong `AccountSheet`. Chỉ hiện với phiên tài khoản. API: `POST /api/v2/me/exports`,
`GET /api/v2/me/exports`, `GET /api/v2/me/exports/{id}/download` (blob, bearer). Hiện nút theo cờ capability mà WP-5
công bố (nếu WP-5 không thêm cờ: hiện khi `GET /me/exports` trả 200; 404/403 thì ẩn mục).

```
Tải dữ liệu của bạn
Tệp ZIP gồm cuộc trò chuyện, ký ức, trí nhớ dài hạn và thông tin tài khoản.
Tệp được giữ 48 giờ. Mỗi tài khoản tạo được một tệp mỗi 24 giờ.

[ Tạo tệp dữ liệu ]
```

| Trạng thái (từ `GET /me/exports`) | Hiển thị | Hành động |
|---|---|---|
| Không có tệp còn hạn | Đoạn giới thiệu trên | "Tạo tệp dữ liệu" (`primary`) |
| Đang chờ / đang tạo | `ProgressBar` không xác định + "Đang tạo tệp. Có thể đóng cửa sổ này, tệp vẫn được tạo." + thời điểm yêu cầu | Không có nút; hỏi lại trạng thái mỗi 10 s **chỉ khi mục đang mở**, dừng khi đóng |
| Xong | "Tệp sẵn sàng · 2,4 MB · hết hạn 14:30, 28/12/2026" | "Tải tệp ZIP" → `fetch` blob, tên `chisa-du-lieu-2026-12-26.zip` |
| Đang tải xuống | Nút busy "Đang tải…" | |
| Hết hạn | "Tệp đã hết hạn." | "Tạo tệp dữ liệu" (nếu chưa tới hạn mức) |
| 429 | "Mỗi tài khoản tạo được một tệp mỗi 24 giờ. Có thể tạo lại sau 09:15, 27/12/2026." (tính từ `Retry-After`) | Nút vô hiệu |
| Lỗi job (`export_too_large` hay lỗi khác) | "Chưa tạo được tệp. Tệp vượt giới hạn 100 MB hoặc máy chủ gặp lỗi. Thử lại sau, hoặc liên hệ người vận hành." | "Thử lại" |
| Tải xuống 404 | "Tệp không còn nữa (đã hết hạn hoặc đã xoá). Tạo tệp mới nếu cần." | |
| Tải xuống 409 | "Tệp chưa tạo xong." | Quay về trạng thái đang tạo |

Thời gian hiển thị theo giờ máy người dùng, định dạng `HH:mm, dd/MM/yyyy`.

### 8.5 Xoá tài khoản (P-1)

Nút "Xoá tài khoản…" (`danger`) ở cuối mục Quyền riêng tư, chỉ hiện khi `capabilities.account_deletion === true` và phiên
là tài khoản. Bấm mở `DeleteAccountDialog` (`lg`, viền phá huỷ, sọc chéo ở dải đầu).

**Bước 1: hiểu hệ quả**

```
Xoá tài khoản?

Sẽ bị xoá vĩnh viễn sau 7 ngày:
  · mọi cuộc trò chuyện, ký ức và trí nhớ dài hạn
  · trạng thái cảm xúc của Chisa với tài khoản này
  · email, mật khẩu và các phương thức đăng nhập
  · liên kết với Discord

Được giữ lại:
  · nhật ký audit của hệ thống (bắt buộc giữ, không chứa nội dung trò chuyện)
  · ký ức trên Discord: dùng /clear trong từng máy chủ và trong tin nhắn riêng để xoá

Trong 7 ngày chờ, tài khoản bị khoá và mọi thiết bị bị đăng xuất.
Muốn huỷ: đăng nhập lại trước ngày xoá.

Nên tải dữ liệu trước khi xoá.  [Tải dữ liệu]
```

- Danh sách gạch đầu dòng là thông tin thật nên dùng dấu `·` như ký hiệu liệt kê hợp lệ (không phải chuỗi meta).
- "7 ngày" lấy từ cờ capability nếu WP-4 công bố số ngày; nếu không, dùng 7 (đã duyệt) và sau khi gửi thì hiện đúng
  ngày `erase_after` server trả.
- Tài khoản đang giữ vai trò Admin: nút gửi bị thay bằng `InlineAlert` khi server trả 409 `admin_role_active`: "Tài khoản
  đang giữ vai trò Admin nên không xoá được trên web. Người vận hành cần thu hồi vai trò bằng công cụ máy chủ trước."

**Bước 2: xác thực lại và xác nhận** (cùng hộp)

| Tài khoản | Xác thực lại |
|---|---|
| Có mật khẩu | `PasswordField` "Mật khẩu hiện tại" → gửi `current_password` |
| Chỉ OAuth | Nút "Đăng nhập lại bằng Google/Discord để xác nhận" → OAuth `intent=reauth`; quay lại thì hộp mở lại ở bước 2, sẵn sàng gửi |

- Xác nhận ý định: ô `Checkbox` "Tôi hiểu tài khoản sẽ bị xoá vĩnh viễn sau 7 ngày." Khi tick thì nút "Xoá tài khoản"
  mới bật. SPA gửi `confirm: "delete my account"` (chuỗi cố định).
  Không bắt gõ lại email: tài khoản Discord có thể không có email (Q7).
- Nút: "Xoá tài khoản" (`danger`) / "Giữ tài khoản" (`secondary`, focus mặc định).
- Gửi kèm header `Idempotency-Key` (UUID tạo khi mở hộp, giữ nguyên khi bấm lại).

| Phản hồi | UI |
|---|---|
| 202 `{status, erase_after}` | Xoá phiên cục bộ (`forgetGuestToken`, bỏ session trong bộ nhớ), chuyển màn bằng khối → `ScheduledDeletionPage` |
| 401 `reauth_required` | Bước 2 hiện `InlineAlert` "Cần xác nhận lại danh tính." và nút đăng nhập lại |
| 401 sai mật khẩu | Lỗi dưới ô mật khẩu "Mật khẩu không đúng." |
| 409 `admin_role_active` | Như trên |
| 409 `deletion_pending` | Hiện `ScheduledDeletionPage` với `erase_after` trả về |
| Lỗi mạng / 5xx | `InlineAlert` "Chưa gửi được yêu cầu. Tài khoản chưa bị thay đổi. Thử lại." |

**`ScheduledDeletionPage`** (bề mặt tối, căn giữa, không 3D):

```
Đã lên lịch xoá tài khoản
        02/01/2027            (--text-2xl, ngày từ erase_after)
Tài khoản bị khoá và đã đăng xuất trên mọi thiết bị.
Muốn giữ tài khoản: đăng nhập lại trước ngày này.
[ Về trang trò chuyện ]   (phiên vãng lai mới)
```

### 8.6 Đăng nhập khi tài khoản đang chờ xoá (409)

Nguồn: `POST /api/v1/auth/login` trả 409 `account_pending_deletion` + `cancel_token`; OAuth về bằng fragment
`#auth_error=account_pending_deletion&cancel_token=…` (đọc trong `consumeOAuthRedirect`, xoá fragment ngay).

`PendingDeletionDialog`:

```
Tài khoản đang chờ xoá
Tài khoản sẽ bị xoá vĩnh viễn vào 02/01/2027.
Huỷ xoá để đăng nhập và dùng tiếp như cũ.
[ Huỷ xoá và đăng nhập ]   [ Giữ lịch xoá ]
```

- Nếu server không trả ngày (fragment OAuth không có `erase_after`): câu thứ hai thành "Tài khoản đã có yêu cầu xoá."
  Đề nghị WP-4 thêm `erase_after` vào body 409 (ghi ở `tech.md` mục 9).
- "Huỷ xoá và đăng nhập" → `POST /api/v1/auth/deletion/cancel {cancel_token}` → 200 + phiên mới → `StatusRegion` "Đã huỷ
  yêu cầu xoá. Tài khoản dùng được như cũ." → chuyển màn bằng khối về chat.
- 400 (token sai/hết hạn, sống 10 phút): "Yêu cầu huỷ đã hết hạn. Đăng nhập lại để huỷ xoá." → quay về form đăng nhập.
- "Giữ lịch xoá" → đóng hộp, vẫn là phiên vãng lai; không gọi API nào.
- `cancel_token` chỉ giữ trong bộ nhớ của hộp, không ghi storage, không log.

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

| Mã | Cảnh | Ở đâu | Vì sao | Loại |
|---|---|---|---|---|
| **3D-1** | `ResonanceScene`: **cuộn chỉ cộng hưởng** | Đầu `ContextPanel` (desktop/tablet), bottom sheet cảm xúc (mobile, nếu đủ điều kiện), màn trống của cuộc trò chuyện mới | Thể hiện 8 chiều cảm xúc của Chisa thành **một hình nhìn được trong một liếc**: 8 dải chỉ quấn quanh một lõi; độ căng (bán kính) và độ sáng mỗi dải theo giá trị một chiều. Bổ trợ cho `EmotionMeter`, không thay nó | **procedural** |
| **3D-2** | `ShearsScene`: **kéo và sợi chỉ** | Panel tối trái của `AuthDialog` (≥ 1024 px) | Màn đăng nhập là lúc duy nhất app "giới thiệu" mình; hình kéo đang giữ một sợi chỉ là motif của bản sắc. Khi đăng nhập thành công, kéo khép lại cắt chỉ (400 ms) ngay trước chuyển màn | **needs model** (có placeholder procedural) |

Chỉ hai cảnh, dùng chung **một** module kết xuất đám mây điểm và **một** canvas tại một thời điểm (không bao giờ có hai
canvas cùng lúc: khi `AuthDialog` mở, `ResonanceScene` dừng và nhả context).

### 10.2 3D-1: cuộn chỉ cộng hưởng (procedural)

- Hình học sinh bằng code: 8 đường xoắn (helix) quấn quanh một trục đứng, mỗi đường khoảng 1 500 điểm (tổng ≤ 12 000);
  một lõi trụ mờ khoảng 1 000 điểm. Không cần tệp model.
- Ánh xạ dữ liệu: chiều `i` có giá trị `v ∈ [0,1]` → bán kính dải `r = r0 + v·Δr`, độ sáng điểm `0.35 + 0.65·v`. Dải có
  giá trị đổi gần nhất tô `--thread` 400 ms rồi về `--ink`.
- Camera cố định, nhìn chéo 20°. Kéo chuột/ngón tay xoay được (người dùng chủ động). Không tự xoay khi rảnh.
- Khi đang có lượt trả lời: các dải rung biên độ rất nhỏ (gắn tiến trình thật, A1); hết lượt thì đứng yên.
- Màu lấy từ token qua `getComputedStyle` để khớp chủ đề sáng/tối.
- Có nhãn truy cập: canvas `aria-hidden`, vì `EmotionMeter` bên dưới đã đọc được đầy đủ.
- Phương án 2D: SVG tĩnh 8 vòng cung đồng tâm có độ dày theo giá trị, cùng ánh xạ, vẽ từ cùng dữ liệu.

### 10.3 3D-2: kéo và sợi chỉ (needs model)

**Model cần tìm** (agent khác sẽ tìm ở nguồn có giấy phép miễn phí):

| Thuộc tính | Yêu cầu |
|---|---|
| Vật thể | **Kéo may / kéo thợ may (tailor's shears)** kiểu cổ điển, hai lưỡi dài, tay cầm vòng; không gắn thương hiệu |
| Dạng | Mesh tĩnh, hai lưỡi là hai đối tượng (hoặc tách được) để xoay quanh chốt; glTF/GLB, OBJ hoặc FBX đều được (chỉ dùng offline) |
| Độ chi tiết | 2 000–50 000 tam giác; không cần texture, chỉ cần hình |
| Giấy phép | Ưu tiên **CC0**; chấp nhận **CC-BY 4.0** (ghi công trong `docs/design/ui-redesign/CREDITS.md` và trong mục "Giới thiệu" của app). Không dùng CC-BY-NC, "Editorial", hay model trích từ game |
| Nguồn gợi ý | Poly Haven, Kenney, ambientCG, Smithsonian 3D (CC0), Sketchfab (lọc CC0/CC-BY), Quaternius |
| Không dùng | Bất kỳ model nào của Wuthering Waves, Kuro Games, Gryphline/Hypergryph, hay fan-rip từ game |

**Xử lý:** script dev-only (`scripts/` của frontend, chạy bằng node) lấy mẫu bề mặt mesh thành khoảng 8 000 điểm mỗi
lưỡi, lượng tử hoá Int16, ghi `public/scenes/shears.bin` (mục tiêu ≤ 64 kB). Runtime không nạp glTF.

**Hành vi:** sợi chỉ (procedural, khoảng 600 điểm theo đường cong Bézier) chạy ngang qua giữa hai lưỡi đang mở 30°.
Đứng yên khi rảnh. Rê/kéo chuột làm camera nghiêng ±8° (người dùng chủ động). Đăng nhập thành công: hai lưỡi khép
(400 ms, `--ease-cut`), sợi chỉ đứt làm hai và rơi nhẹ, rồi chuyển màn.

**Placeholder nếu không tìm được model:** kéo procedural gồm hai lưỡi là hai tam giác dài kéo dãn (điểm rải đều trên
mặt), hai vòng tròn làm tay cầm, một chốt. Nhìn kỹ thuật, kiểu bản vẽ, vẫn đúng motif.

**Phương án 2D:** SVG nét đơn của cùng hình kéo và sợi chỉ (vẽ tay trong repo).

### 10.4 Điều kiện bật 3D và phương án thay

3D chỉ chạy khi **tất cả** đúng:

- Có WebGL2 (`canvas.getContext('webgl2')` thành công);
- Không `prefers-reduced-motion: reduce`;
- Không `navigator.connection.saveData`;
- `navigator.deviceMemory` không có hoặc > 2;
- Vùng chứa đang hiển thị (IntersectionObserver) và tab đang mở (`visibilitychange`).

Ngược lại: SVG 2D tĩnh, cùng kích thước, cùng dữ liệu. Thông tin không mất vì `EmotionMeter` luôn có. Có thêm công tắc
"Hiệu ứng 3D" trong Tài khoản → Giao diện (mặc định bật nếu đủ điều kiện).

Mất context WebGL (`webglcontextlost`): chuyển ngay sang 2D, không thử lại trong phiên.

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
| Gợi ý dưới ô nhập | Enter để gửi · Shift+Enter xuống dòng · /clear để xoá ký ức · Quyền riêng tư |
| Nút gửi (tên truy cập) | Gửi tin nhắn |
| Cuộc trò chuyện mới | Cuộc trò chuyện mới |
| Xoá cuộc trò chuyện: tiêu đề / thân / nút | Xoá cuộc trò chuyện này? / Chisa sẽ quên nội dung cuộc trò chuyện này. Không hoàn tác được. / Xoá cuộc trò chuyện · Giữ lại |
| Sau khi xoá | Đã xoá cuộc trò chuyện. |
| Danh sách trống | Chưa có cuộc trò chuyện nào. Nhắn cho Chisa để bắt đầu. |
| Lỗi tải danh sách | Không tải được danh sách cuộc trò chuyện. Thử lại. |
| Nhãn dữ liệu trên sợi chỉ | 3,2 s · 4 nguồn |
| Panel cảm xúc trống | Chisa chưa có số liệu cảm xúc cho phiên này. |
| Mất mạng | Mất kết nối mạng. Tin nhắn sẽ gửi được khi có mạng lại. |
| Phiên hết hạn | Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục với tài khoản. |
| Bỏ qua (skip link) | Bỏ qua tới ô nhắn |

Chuỗi của luồng xoá tài khoản, tải dữ liệu và `/clear` nằm ở mục 8.

## 12. Truy cập (WCAG 2.2 AA)

### 12.1 Yêu cầu

| Tiêu chí | Cách đạt |
|---|---|
| 1.1.1 Nội dung không phải chữ | Avatar `alt="Chisa"`; icon trang trí `aria-hidden`; ảnh nguồn có `alt` từ server; canvas 3D `aria-hidden` vì có bản chữ tương đương |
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
| 3.2.6 Trợ giúp nhất quán | Link "Quyền riêng tư" luôn ở cùng chỗ (gợi ý dưới ô nhập, chân `AccountSheet`) |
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
3. `AccountSheet` thay 4 modal rời; mỗi mục có trạng thái đang tải/lỗi.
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
1. `lang="vi"`, `<title>Chisa</title>`, favicon của Chisa; không còn `vite.svg`, `react.svg`, `App.css`.
2. JS ban đầu, CSS, font, LCP, INP trong ngân sách `tech.md` mục 3.
3. axe-core 0 lỗi nghiêm trọng/nặng ở mọi màn và trạng thái đã liệt kê.

## 14. Câu hỏi cho Sếp

Xem bản tóm tắt có đề xuất trong báo cáo PR. Danh sách đầy đủ:

- **Q1.** Duyệt hướng thị giác "bàn đo tín hiệu + sợi chỉ đỏ" (mục 2)? Đề xuất: duyệt.
- **Q2.** Motif sợi chỉ và kéo có hợp với Chisa không (mục 2.2)? Đề xuất: giữ; nếu không hợp, Sếp cho một vật/biểu tượng
  khác của nhân vật, hệ thống giữ nguyên chỉ đổi motif.
- **Q3.** Chủ đề sáng/tối: theo hệ thống, có công tắc (mục 2.4)? Đề xuất: theo hệ thống + công tắc.
- **Q4.** Câu tâm trạng dự phòng trong `getEmotionStatusSummary` bắt đầu bằng emoji. Bỏ emoji đầu câu khi hiển thị
  (chữ giữ nguyên)? Đề xuất: bỏ emoji, giữ chữ.
- **Q5.** Các câu Chisa khi lỗi ở client ("(Lỗi kết nối) Xin lỗi Senpai…", "(Lỗi) Em không thể xóa ký ức…") là persona
  nhưng vi phạm C5. Đề xuất: giữ câu Chisa như lời của Chisa trong log, và thêm `InlineAlert` trung tính có nút
  "Gửi lại"/"Thử lại" bên dưới; không sửa chữ.
- **Q6.** Viết lại trung tính (bỏ "Senpai") các chuỗi chrome và hộp xác nhận không phải persona server: câu
  `window.confirm` xoá cuộc trò chuyện và `/clear`, `LAST_METHOD_HINT`, câu trong `MemorySettings`, `AuthModal`? Đề xuất:
  viết lại trung tính theo mục 11.
- **Q7.** Xác nhận xoá tài khoản bằng checkbox thay vì gõ email (mục 8.5)? Đề xuất: checkbox.
- **Q8.** Ảnh Chisa: avatar hiện là GIF 5,4 MB lặp vô hạn; thư mục `public/` có nhiều ảnh nặng và vài ảnh tên nhạy cảm, tất
  cả **đều tải công khai được** qua Caddy. Đề xuất: Sếp chọn một ảnh tĩnh làm avatar (WebP ≤ 20 kB, tác giả/giấy phép rõ),
  bỏ ảnh không dùng khỏi `public/`.
- **Q9.** Thêm mã QR cho đăng ký TOTP (đang là nợ R3)? Đề xuất: thêm, sinh QR ở client bằng thư viện nhỏ hoặc tự viết.
- **Q10.** `AuditActivityStrip` (biểu đồ hoạt động của trang audit đang xem)? Đề xuất: bỏ ở đợt đầu, làm khi có API
  thống kê.
- **Q11.** Bỏ đường v1 (`VITE_CHAT_V2=false`) khỏi UI mới? Đề xuất: giữ ở lớp dữ liệu tới khi R6 xoá v1, UI không vẽ gì
  riêng cho v1.
- **Q12.** Chấp nhận `--danger` trùng `--thread` (đỏ) với quy ước sọc chéo + icon kéo cho phá huỷ? Đề xuất: chấp nhận.
- **Q13.** Component mới viết TypeScript (`.tsx`), lớp dữ liệu `.js` cũ giữ nguyên (STD-JS-001, `tech.md` 2.3)? Đề xuất:
  duyệt.

## 15. Đối chiếu checklist chống slop

Nguồn: [ai-slop-guide.md](ai-slop-guide.md) mục 4 và 5.

### 15.1 Checklist cổng duyệt

| Mục | Spec đáp ứng thế nào |
|---|---|
| T1 | Mọi màu là token (3.1); lint chặn literal màu ngoài `tokens.css` (`tech.md` 7.2) |
| T2 | Thang chữ, khoảng cách, bán kính, cao độ, chuyển động là token (3.2–3.7); stylelint chặn px lẻ |
| T3 | Bỏ Bootstrap hoàn toàn (`tech.md` 2.2); không dùng palette framework |
| T4 | Inline style chỉ cho giá trị động (bề rộng thanh cảm xúc) |
| T5 | Xoá `App.css`, `vite.svg`, `react.svg`; `lang="vi"`, `<title>Chisa</title>`, favicon Chisa (AC-GLOBAL 1) |
| F1 | Hai họ: Chakra Petch, Be Vietnam Pro; không mono; không Inter/Roboto (3.2) |
| F2 | Cả hai font có subset tiếng Việt; phép thử chuỗi dấu chồng trong PR (3.2) |
| F3 | Thang 7 bậc; thân 16/26 (1,625); tin nhắn ≤ 68ch (3.2) |
| F4 | Không viết hoa nhãn; không mono; không đánh số trang trí. Số chỉ dùng cho nguồn (thứ tự thật do server đánh) và phân trang |
| P1 | Không gradient, không tím (3.1) |
| P2 | Không dùng `backdrop-filter`; lớp phủ hộp thoại là màu đặc có alpha |
| P3 | Bán kính theo vai trò (3.6); 3 bậc cao độ; không glow |
| P4 | Không ảnh dưới chữ; bỏ ảnh nền 7 % của luồng chat; 3D nằm trong khung riêng, không dưới chữ |
| W1 | Không emoji trong chrome; icon lucide-react một nét; emoji trong câu tâm trạng: Q4 |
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

## 16. Skill đã dùng và kết quả

| Skill | Dùng để | Kết quả trong tài liệu |
|---|---|---|
| `frontend-design:frontend-design` | Chọn hướng thị giác, kiểm tra kế hoạch với các mặc định của thiết kế AI | Hướng "bàn đo tín hiệu + sợi chỉ" (2); tránh nền gần đen + một màu chói, kem + đất nung; chọn font vì tiếng Việt; một điểm táo bạo |
| `ui-design-review:ui-compare` | So với cách các sản phẩm chat/tài khoản thường giải quyết | Không có công cụ UXKIN, nên so với quy ước công khai (HIG, Material, mẫu web phổ biến). Mẫu phổ biến được giữ: danh sách cuộc trò chuyện bên trái, ô nhập dính đáy, nguồn đánh số trong câu, xoá tài khoản có thời gian chờ + huỷ bằng đăng nhập lại, tải dữ liệu bất đồng bộ có hạn tải. Khác biệt có chủ đích: sợi chỉ thay bong bóng tròn, panel cảm xúc cố định |
| `design:design-system` | Kiểm kê hệ thống hiện có, dựng token và danh mục component | Kiểm kê: 42 hex + 37 rgba literal, 43 cỡ chữ px lẻ, 8 inline style, 4 `window.confirm`, 0 media query ở `index.css`. Kết quả: mục 3, 5 |
| `design:ux-copy` | Câu chữ tiếng Việt cho xoá tài khoản, tải dữ liệu, `/clear`, trống/lỗi | Mục 8, 11; quy tắc giọng theo bề mặt |
| `design:accessibility-review` | Kiểm truy cập UI hiện tại và đặt yêu cầu WCAG 2.2 AA | Mục 12; phát hiện thêm: `<div onClick>` không vào được bằng phím, modal không bẫy focus/Esc, log không `aria-live`, không skip link, không reflow ở 320 px |
| `agent-skills:frontend-ui-engineering` | Kiến trúc component, trạng thái, truy cập | Danh mục component (5), tách dữ liệu/hiển thị, cấu trúc thư mục (`tech.md` 4) |
| `agent-skills:performance-optimization` | Ngân sách và đo trước | Đo gốc: JS 142 kB gzip, CSS 37,9 kB gzip, avatar GIF 5,4 MB; ngân sách ở `tech.md` 3 |
| `dataviz` | Hình thức cho 8 chiều cảm xúc và biểu đồ audit | Thanh ngang một sắc có nhãn trực tiếp thay radar/cầu vồng (6.4); biểu đồ audit tuỳ chọn, một sắc, chú thích phạm vi (6.5) |
| `design:design-critique` | Phê bình prototype | Mục 17 |
| `ui-design-review:ui-review` | Rà prototype, liệt kê việc sửa theo độ quan trọng | Mục 17 |
| `design:design-handoff` | Đóng gói cho giai đoạn xây dựng | Mục 18 |
| `anthropic-skills:built-in-browser` | Mở trang tham chiếu, chụp prototype | `reference-analysis.md`; ảnh prototype |

## 17. Prototype và tự phê bình

Prototype một màn (chat desktop sáng, có panel cảm xúc và trạng thái đang trả lời) ở
`docs/design/ui-redesign/prototype/chat.html`; ảnh ở `prototype/screens/`. Prototype là HTML/CSS tĩnh, dùng đúng token
của mục 3, không dùng asset của bên thứ ba ngoài 2 font OFL (nạp từ Google Fonts chỉ trong prototype; bản thật tự host).

Kết quả phê bình (`design:design-critique`, `ui-design-review:ui-review`) và những gì đã sửa nằm ở
[prototype/README.md](prototype/README.md).

## 18. Bàn giao cho giai đoạn 2

- Thứ tự xây dựng và gói việc: `tech.md` mục 8.
- Nguồn sự thật: mục 3 (token) và mục 5 (component). Mọi giá trị trong PR phải trỏ về đây.
- Mỗi PR: ảnh trước/sau (R2), câu trả lời R3, axe-core, `npm test`, ngân sách bundle.
- Trường hợp biên phải xử lý:
  - Tên cuộc trò chuyện dài: một dòng, cắt bằng dấu ba chấm, tên đầy đủ trong tooltip và tên truy cập.
  - URL, từ dài trong câu trả lời: `overflow-wrap: anywhere`; khối code cuộn ngang trong khung riêng.
  - Câu trả lời rất dài: tin cũ dùng `content-visibility: auto`; không tự cuộn xuống khi người dùng đã cuộn lên đọc
    (hiện nút "Tới tin mới nhất").
  - Nhiều nguồn (> 8): nhóm bậc nguồn gập, hiện 3 nguồn đầu mỗi nhóm + "Xem thêm n nguồn".
  - Danh sách cuộc trò chuyện dài: phân trang theo API hiện có, không tải hết.
  - Mạng chậm: stream vẫn hiện từng phần; mọi nút busy giữ nguyên bề rộng.
  - Thiếu dữ liệu: không có `elapsedMs` thì bỏ nhãn thời gian, không hiện "0 s".
- Phụ thuộc backend: WP-4 (409 có `erase_after`, `intent=reauth`, `cancel` endpoint, capability `account_deletion`),
  WP-5 (route export, cờ capability nếu có). PR WP-6 chỉ merge sau khi OpenAPI của WP-4/5 có trong `HBC`.
