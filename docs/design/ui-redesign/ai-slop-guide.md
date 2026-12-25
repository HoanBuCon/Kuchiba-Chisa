# Hướng dẫn chống "AI slop" cho giao diện web Chisa

Ngày: 2026-12-26. Dùng cho: agent thiết kế của đợt làm lại toàn bộ web (`frontend/`), và làm cổng duyệt (merge gate)
cho mọi PR giao diện. Hướng thiết kế: industrial / sci-fi "technical", học từ phong cách website Arknights: Endfield,
nhưng **không sao chép asset** (ảnh, model, logo, font độc quyền, câu chữ).

## 1. Định nghĩa

**AI slop (UI)** là giao diện trông trau chuốt ở cái nhìn đầu nhưng không chứa quyết định thiết kế nào gắn với sản phẩm
này. Mọi lựa chọn (font, màu, bo góc, bóng, chuyển động, câu chữ) đều là giá trị mặc định, nên nó giống mọi trang khác.
Nguyên nhân: mô hình lấy mẫu theo các mẫu có xác suất cao trong dữ liệu huấn luyện ("distributional convergence")
[S1], và các giá trị mặc định của bộ công cụ phổ biến, như `indigo-500` của Tailwind, lan khắp mã nguồn công khai [S2].

Phép thử nhanh: **nếu đổi tên sản phẩm mà giao diện vẫn hợp với một app khác, đó là slop.** Một quyết định chỉ là
quyết định khi trả lời được câu hỏi "vì sao chỗ này như thế, cho Chisa?".

Lưu ý cho hướng sci-fi: nền gần đen + một màu nhấn chói, nhãn ALL-CAPS, chữ mono cho nhãn nhỏ, đánh số `01 / 02`,
ngoặc `[ ]`, ký hiệu `//` chính là bộ "template chrome" mà AI hay sinh ra [S3][S4]. Website Endfield dùng các motif
này (bộ đếm "01 / 37", nhãn ngoặc, tiền tố `//`, cặp khoá–giá trị [S12]), nhưng ở đó chúng **mang thông tin**: vị trí
trong carousel, phân loại, trường dữ liệu. Ta chỉ được dùng motif kỹ thuật khi nó mã hoá thông tin thật.

## 2. Danh mục mẫu slop

Mỗi mục: **Trông thế nào**, **Vì sao là slop**, **Làm gì thay**.

### 2.1 Thị giác

| # | Mẫu | Trông thế nào | Vì sao là slop | Làm gì thay |
|---|-----|---------------|----------------|-------------|
| V1 | Gradient tím/xanh | Nền, nút, khung "AI" phủ gradient tím→xanh/hồng | Dấu hiệu dễ nhận nhất của trang do AI sinh [S1][S2][S4] | Màu mang nghĩa: mỗi màu một chức năng (hành động chính, cảnh báo, thành công) [S5]. Một màu chủ đạo + một màu nhấn sắc [S1]. Không dùng gradient để trang trí |
| V2 | Glassmorphism khắp nơi | `backdrop-filter: blur` trên header, card, modal | Giảm độ tương phản và khó đọc khi nền thay đổi; NN/g khuyên chỉ dùng tiết kiệm [S6] | Bề mặt đặc (solid) theo token cao độ. Kính mờ tối đa ở một lớp phủ, phải đạt WCAG trên nền thật [S6] |
| V3 | Inter / system font, không có phân cấp | Một font, cỡ 12–15px lệch nhau 0.5px | Inter, Roboto là lựa chọn "an toàn" mặc định [S1][S5] | Tối đa 2 họ chữ, khác biệt rõ; thang cỡ chữ cố định; dùng độ đậm/cỡ chênh lớn (vd 400 và 700, không phải 400 và 500) [S1]. Font phải đủ glyph tiếng Việt chồng dấu (ấ, ậ, ỗ) [S13] |
| V4 | Bo góc to cho mọi thứ | `rounded-2xl` / 20px cho card, input, bubble, modal | Một bán kính cho mọi thứ bất kể vai trò [S3][S4] | Bán kính là token theo vai trò (vd 0 cho khung kỹ thuật, 2px cho control). Hướng industrial gợi ý góc vuông/vát (chamfer), nhưng phải nhất quán |
| V5 | Emoji làm icon | 💖 ✨ ⚙️ 🌸 trong nhãn, trạng thái | Emoji hiển thị khác nhau theo hệ điều hành, phá nhịp thị giác, đọc lên trình đọc màn hình [S4] | Một bộ icon SVG vẽ cùng nét, cùng lưới; icon có `aria-hidden` hoặc nhãn. Emoji chỉ được xuất hiện trong lời Chisa nếu persona cho phép |
| V6 | Bóng và glow đồng loạt | Cùng `box-shadow` mềm hoặc glow màu dưới mọi nút, avatar, chấm | Bóng không còn báo cao độ; glow neon trên nền đen là tell [S3][S4] | Thang cao độ 2–3 bậc (nổi nhẹ, nổi, modal) [S7]. Glow chỉ cho một trạng thái có nghĩa (vd đang ghi/đang phát) |
| V7 | Hero giữa + 3 card tính năng | Badge, tiêu đề giữa, 2 nút, 3 card giống nhau | Bố cục mặc định của landing page AI [S2][S4] | Mở bằng thứ đặc trưng nhất của sản phẩm (ở đây: cuộc trò chuyện với Chisa, trạng thái cảm xúc) [S3] |
| V8 | Blob / hình trang trí vô nghĩa | Vòng sáng mờ, khối 3D trôi nổi, lưới neon nền | Trang trí không chứa thông tin [S4] | Mọi họa tiết nền phải là một phần của ngôn ngữ (lưới căn chỉnh thật, vạch đo, mã khu vực có nghĩa) hoặc bỏ |
| V9 | Ảnh minh họa stock / ảnh nền mờ | Ảnh nhân vật 5–10% opacity sau nội dung | Không phục vụ đọc, làm bẩn nền, giảm tương phản không kiểm soát được | Hình nhân vật được đặt có chủ đích (một vùng riêng, có khung, có vai trò), không phủ dưới chữ |
| V10 | Nhãn ALL-CAPS, mono, đánh số vô cớ | `CHISA.AI`, eyebrow viết hoa trên mọi tiêu đề, `01/02/03` cho thứ không có thứ tự | Template chrome [S3] | Số thứ tự chỉ khi nội dung là chuỗi thật; mono chỉ cho dữ liệu máy (ID, thời gian, %); caps chỉ cho mã ngắn |

### 2.2 Chuyển động

| # | Mẫu | Trông thế nào | Vì sao là slop | Làm gì thay |
|---|-----|---------------|----------------|-------------|
| M1 | Mọi thứ fade/slide giống nhau | Mỗi khối trượt lên 8px khi xuất hiện, cùng thời lượng | Đọc ngay ra là sinh tự động [S3][S5] | Một khoảnh khắc dàn dựng duy nhất (vd mở app) [S1][S3]; còn lại chuyển động trả lời hành động của người dùng |
| M2 | Easing không chủ đích | `ease` / `linear` chỗ nào cũng có, 0.15s và 0.8s lẫn lộn | Không có ngôn ngữ chuyển động | Token chuyển động: ease-out cho vào, ease-in cho ra, tránh linear; 100ms phản hồi nhỏ, 200–300ms thay đổi lớn, tối đa ~400ms; vào dài hơn ra [S8] |
| M3 | Idle wobble | Chấm nhảy vô tận, pulse, shimmer, icon quay khi không có gì xảy ra | Chuyển động không báo trạng thái gây xao nhãng; nội dung tự chuyển động phải dừng được (WCAG 2.2.2) [S9] | Chỉ chuyển động khi có tiến trình thật. Tôn trọng `prefers-reduced-motion` ở mọi animation [S8][S9] |

### 2.3 Bố cục

| # | Mẫu | Trông thế nào | Vì sao là slop | Làm gì thay |
|---|-----|---------------|----------------|-------------|
| L1 | Không có lưới | Độ rộng 240px, 290px, 780px rải rác | Không căn theo đâu | Lưới cột + baseline định nghĩa trong token; mọi khung căn vào lưới |
| L2 | Khoảng cách đều nhau | Cùng padding/gap ở mọi cấp | Không có gì dẫn mắt [S5] | Thang khoảng cách hữu hạn (vd 4, 8, 12, 16, 24, 32, 48); gần trong nhóm, xa giữa nhóm [S7] |
| L3 | Không quyết định mật độ | Mọi màn cùng độ thoáng | Chat, bảng cảm xúc, admin có nhu cầu khác nhau | Định nghĩa 2 mật độ (thoáng cho chat, dày cho dữ liệu/admin) và nói rõ màn nào dùng mật độ nào |
| L4 | Thẻ lồng thẻ | Mọi nội dung bọc trong card, card trong card | [S4] | Dùng đường kẻ, khoảng trắng, căn lề để nhóm; card chỉ cho đối tượng độc lập |

### 2.4 Câu chữ

| # | Mẫu | Trông thế nào | Vì sao là slop | Làm gì thay |
|---|-----|---------------|----------------|-------------|
| C1 | Văn quảng cáo rỗng | "Unlock the power of…", "Trải nghiệm AI thế hệ mới" | Câu thay thế được cho mọi sản phẩm [S5] | Gọi đúng tên việc người dùng làm, bằng lời người dùng hiểu [S3] |
| C2 | Giọng không nhất quán | Cùng một thứ có 2–3 tên; trộn Anh–Việt ("Backend kết nối") | Người dùng học đường đi qua từ vựng; đổi tên là lạc [S3] | Bảng thuật ngữ một nghĩa một từ; một hành động giữ tên suốt luồng ("Xoá" → "Đã xoá") [S3] |
| C3 | Tiếng Việt như máy dịch | Cấu trúc câu Anh, thuật ngữ dịch word-by-word, sai chính tả dấu | Lộ ra không ai viết cho người Việt | Viết trực tiếp bằng tiếng Việt; chuẩn hoá một quy tắc đặt dấu (vd "xoá" kiểu mới) cho toàn bộ chrome |
| C4 | Lạm dụng dấu chấm than | "Ký ức đã được xóa!", lỗi kết thúc bằng "!" | Hướng dẫn văn phong lớn khuyên hiếm khi dùng, không dùng trong lỗi/cảnh báo [S10] | Chrome UI: 0 dấu "!". Lời Chisa theo persona (không thuộc phạm vi chrome) |
| C5 | Lỗi xin lỗi và mơ hồ | "Xin lỗi... Em đang gặp sự cố, hãy thử lại sau nhé!" | Không nói chuyện gì xảy ra, cách sửa | Lỗi nói rõ: điều gì hỏng, người dùng làm gì tiếp; không xin lỗi [S3] |

### 2.5 Tương tác và trạng thái

| # | Mẫu | Trông thế nào | Vì sao là slop | Làm gì thay |
|---|-----|---------------|----------------|-------------|
| I1 | Thiếu empty / error / loading | Chỉ thiết kế đường "có dữ liệu" | [S5] NN/g: vùng trống không trạng thái khiến người dùng không biết hệ thống chạy hay hỏng [S11] | Mỗi vùng dữ liệu có 4 trạng thái: đang tải, trống (giải thích + nút hành động trực tiếp [S11]), lỗi, có dữ liệu |
| I2 | Skeleton giả | Khung xám chỉ có header/footer; hoặc báo "không có gì" khi còn đang tải | Skeleton kiểu khung chỉ là spinner trá hình; báo trống sai làm mất tin [S11][S14] | Skeleton khớp bố cục thật; không hiện loader nếu tải < 1s; spinner 2–10s; > 10s dùng thanh tiến độ [S14] |
| I3 | Trạng thái giả | Chấm xanh "đã kết nối" luôn bật | Chỉ báo không phản ánh trạng thái thật [S4] | Chỉ hiện trạng thái đo được; nếu không đo thì bỏ |
| I4 | Tương phản và focus kém | Chữ xám #444 trên nền đen; `outline: none` | Vi phạm WCAG 1.4.3 / 2.4.7 [S9] | Chữ ≥ 4.5:1 (chữ lớn 3:1), thành phần UI ≥ 3:1, focus ring ≥ 2px tương phản ≥ 3:1 [S9][S15] |
| I5 | `window.confirm` / div bấm được | Hộp thoại trình duyệt cho thao tác xoá; `<div onClick>` | Không theo ngôn ngữ thiết kế, không truy cập bằng bàn phím | Dialog riêng có tiêu đề, hệ quả, nút hành động đúng tên; mọi thứ bấm được là `button`/`a` |

### 2.6 Mùi mã sinh ra slop

| # | Mẫu | Làm gì thay |
|---|-----|-------------|
| K1 | Palette mặc định của framework (Tailwind, Material, Bootstrap) không đổi [S2] | Palette riêng định nghĩa trong token; cấm class màu mặc định |
| K2 | Thư viện component dán vào không theme (vd `btn btn-primary` xanh Bootstrap) | Mọi component đi qua token; thư viện chỉ dùng cho hành vi (headless) |
| K3 | Số ma thuật thay token (`13.5px`, `#c62828`, `0.36s`) | Mọi màu, cỡ chữ, khoảng cách, bán kính, bóng, thời lượng lấy từ token; lint chặn literal |
| K4 | File mẫu của scaffold còn sót (`App.css` của Vite, `vite.svg`, `<title>frontend</title>`) | Xoá sạch dấu vết scaffold trước khi review |

## 3. Hướng ngược lại: hệ thống có chủ đích

Một giao diện không slop có **hệ thống viết ra trước khi vẽ** [S3][S7]:

- **Token**: màu (4–6 giá trị có tên theo chức năng: `surface`, `ink`, `ink-muted`, `signal`, `danger`, `ok`), không gian
  (thang hữu hạn), bán kính, cao độ, chuyển động, z-index. CSS custom properties là nguồn duy nhất [S1].
- **Thang chữ**: một bảng cỡ chọn tay (vd 12 / 14 / 16 / 20 / 28 / 40) [S7], dòng thân ≥ 1.5 vì tiếng Việt chồng dấu [S13],
  độ dài dòng < 80 ký tự [S3].
- **Lưới**: cột + gutter + baseline; ghi rõ căn trái hay giữa cho từng loại màn.
- **Ngôn ngữ chuyển động**: 2–3 easing có tên, 3 thời lượng, danh sách những gì được phép tự chuyển động (gần như không gì).
- **Giao diện kỹ thuật kiểu industrial / sci-fi (FUI)**: FUI tốt phải làm thông tin phức tạp đọc được trong một cái liếc,
  và cần kỷ luật nghiêm hơn UI thường; Territory Studio cũng cảnh báo cliché "cứ tô xanh là sci-fi" [S16]. Áp dụng cho
  Chisa:
  - Nhãn kỹ thuật mang dữ liệu thật: mã phiên, thời gian, bậc nguồn trích dẫn (tier), số bước truy xuất, chỉ số cảm xúc.
  - Vạch đo, khung góc, đường dẫn hướng dùng để căn và nhóm, không để lấp chỗ trống.
  - Một màu tín hiệu cho hành động/trạng thái quan trọng; phần còn lại trung tính.
  - Mật độ cao ở bảng dữ liệu (cảm xúc, nguồn, admin), mật độ thoáng ở luồng chat.
  - Học cấu trúc (pagination có số, cặp khoá–giá trị, phân loại bằng nhãn) từ Endfield; tự vẽ mọi asset.

## 4. Checklist cổng duyệt (merge gate)

Mỗi mục kiểm chứng được bằng đọc mã, công cụ đo hoặc ảnh chụp màn hình. PR giao diện chỉ được merge khi đạt hết, hoặc mục
không đạt có ngoại lệ được Sếp duyệt ghi trong PR.

**Token và mã**
- [ ] T1. Mọi màu trong CSS/JSX lấy từ token (`var(--…)`); không có literal hex/rgb/hsl ngoài file token.
- [ ] T2. Mọi cỡ chữ, khoảng cách, bán kính, bóng, thời lượng, easing lấy từ token; không có px lẻ (vd `13.5px`) ngoài file token.
- [ ] T3. Không còn class màu/nút mặc định của thư viện (`btn-primary`, `bg-indigo-*`, palette Tailwind mặc định…).
- [ ] T4. Không có inline `style={{…}}` cho màu, khoảng cách, chữ (chỉ cho giá trị động như `width: %`).
- [ ] T5. Không còn file/asset của scaffold; `<title>` và `lang="vi"` đúng; favicon là của Chisa.

**Chữ**
- [ ] F1. Tối đa 2 họ chữ (không tính mono cho dữ liệu máy); không dùng Inter/Roboto/Arial/system làm font thương hiệu.
- [ ] F2. Font có đủ glyph tiếng Việt chồng dấu: chuỗi "Ấp ậm, ỗ ổ, Thượng Đức ữ" hiển thị không fallback, không đè dòng.
- [ ] F3. Cỡ chữ thuộc thang ≤ 7 bậc; line-height thân ≥ 1.5; độ dài dòng chat ≤ 80 ký tự.
- [ ] F4. ALL-CAPS và chữ mono chỉ dùng cho mã/dữ liệu ngắn; số thứ tự chỉ cho nội dung có thứ tự thật.

**Màu và bề mặt**
- [ ] P1. Không có gradient trang trí; không có tông tím/xanh-tím làm màu thương hiệu.
- [ ] P2. `backdrop-filter` dùng ở tối đa 1 loại lớp phủ, và lớp đó vẫn đạt tương phản chữ.
- [ ] P3. Bán kính và bóng theo vai trò (≤ 3 bậc cao độ); không có glow trên thành phần không mang trạng thái.
- [ ] P4. Không có ảnh/họa tiết nằm dưới văn bản đọc được.

**Icon và câu chữ**
- [ ] W1. Không có emoji trong chrome UI (nhãn, nút, trạng thái, tiêu đề); icon từ một bộ SVG thống nhất.
- [ ] W2. Không có dấu "!" trong chrome UI; không có câu quảng cáo rỗng.
- [ ] W3. Có bảng thuật ngữ; mỗi khái niệm một tên (vd chỉ "cuộc trò chuyện"), mỗi hành động giữ tên suốt luồng; một quy tắc đặt dấu.
- [ ] W4. Không trộn tiếng Anh vào chrome tiếng Việt trừ tên riêng/thuật ngữ trong bảng thuật ngữ.
- [ ] W5. Mỗi thông báo lỗi nêu điều gì hỏng và bước tiếp theo; không xin lỗi chung chung.
- [ ] W6. Lời thoại/persona của Chisa không bị viết lại khi chưa có Sếp duyệt (CON-001).

**Trạng thái và tương tác**
- [ ] S1. Mọi danh sách/vùng dữ liệu có đủ: đang tải, trống (có hướng dẫn + nút hành động), lỗi (có thử lại), có dữ liệu.
- [ ] S2. Không hiện "trống" khi còn đang tải; skeleton (nếu có) khớp bố cục thật; không loader cho tác vụ < 1s.
- [ ] S3. Không có chỉ báo trạng thái giả (mọi chấm/nhãn trạng thái nối với dữ liệu thật).
- [ ] S4. Không dùng `window.confirm/alert/prompt`; thao tác phá huỷ dùng dialog có hệ quả rõ và nút đúng tên.
- [ ] S5. Mọi phần tử bấm được là `button`/`a`, có tên truy cập (`aria-label` khi chỉ có icon).

**Chuyển động**
- [ ] A1. Không có animation lặp vô hạn trừ khi gắn với tiến trình đang chạy thật.
- [ ] A2. Thời lượng ≤ 400ms cho chuyển tiếp UI; easing từ token; không dùng `linear` cho chuyển động không gian.
- [ ] A3. `prefers-reduced-motion: reduce` tắt hoặc thay mọi chuyển động không thiết yếu (kể cả 3D/WebGL).
- [ ] A4. Tối đa một khoảnh khắc chuyển động dàn dựng mỗi màn; không fade/slide hàng loạt cho từng khối.

**Truy cập (WCAG 2.2 AA)**
- [ ] X1. Tương phản chữ ≥ 4.5:1 (chữ ≥ 24px hoặc ≥ 18.66px đậm: ≥ 3:1), kể cả placeholder và gợi ý.
- [ ] X2. Viền control, icon mang nghĩa, trạng thái ≥ 3:1 với nền kề.
- [ ] X3. Không có `outline: none` mà không thay bằng focus ring ≥ 2px, tương phản ≥ 3:1; focus không bị che.
- [ ] X4. Vùng bấm ≥ 24×24 CSS px.
- [ ] X5. Thông báo trạng thái (gửi, lỗi, đã xoá) dùng `role="status"`/`aria-live`.
- [ ] X6. Dùng được hoàn toàn bằng bàn phím; ở 320px rộng không cuộn ngang.

**Quy trình**
- [ ] R1. Tài liệu đặc tả có bảng token, thang chữ, lưới, ngôn ngữ chuyển động trước khi code.
- [ ] R2. PR có ảnh chụp từng màn ở 3 trạng thái (trống, có dữ liệu, lỗi) và ở mobile + desktop.
- [ ] R3. Phép thử đổi tên: người review trả lời được "chi tiết nào chỉ đúng cho Chisa?" cho mỗi màn.

## 5. Slop đang có trong frontend hiện tại

Đo trên `origin/HBC` (b42733b), thư mục `frontend/`. Tương phản tính theo công thức WCAG.

| # | Phát hiện | Vị trí | Mẫu |
|---|-----------|--------|-----|
| 1 | Bong bóng "suy luận sâu" dùng gradient tím, pulse + shimmer vô hạn, emoji ⚙️ quay tròn | `index.css` `.thinking-mode-bubble`, `@keyframes thinking-*`; `App.jsx` ~1052 | V1, V5, M3 |
| 2 | Hơn 20 câu tóm tắt tâm trạng mở đầu bằng emoji (💖 😤 ✨ 💢 🍃…); tin `/clear` thêm 🌸 | `App.jsx` `getEmotionStatusSummary`, ~823 | V5, W1 |
| 3 | Chữ `--text-muted: #444` trên nền `#0d0d0d`/`#141414`: 2.0:1 và 1.89:1, dùng cho placeholder, gợi ý nhập, nút xoá | `index.css` `:root`, `.chat-input::placeholder`, `.input-hint` | I4, X1 |
| 4 | `outline: none` ở ô chat và ô đăng nhập; ô chat chỉ còn viền đỏ alpha 0.4 và bóng 0.07 | `index.css` `.chat-input`, `.auth-input:focus` | I4, X3 |
| 5 | `App.css` không được import ở đâu: còn nguyên CSS mẫu Vite (`.logo`, `.read-the-docs`, `logo-spin`), còn các lớp đang dùng (`.msg-system`, `.chisa-msg-image`, `.live-timeline-row`) thì không có hiệu lực. `index.html` vẫn `<title>frontend</title>`, `lang="en"`, favicon `vite.svg`; còn `src/assets/react.svg` | `src/App.css`, `index.html` | K4, T5 |
| 6 | Glow đỏ (`--red-glow`) trên logo, nút tạo mới, avatar, nút cảm xúc, chấm xanh; thẻ tâm trạng gradient đỏ→tím | `index.css` | V6, V1 |
| 7 | Chỉ báo "Backend kết nối" với chấm xanh luôn bật, không nối với trạng thái thật; chữ tiếng Anh trong chrome | `App.jsx` Sidebar footer | I3, C2 |
| 8 | Không có thang chữ: 10, 11, 11.5, 12, 12.5, 13, 13.5, 14, 14.5, 15px trộn với rem trong `chat.css`; một font Inter 5 độ đậm, tải bằng `@import` | `index.css`, `chat/chat.css` | V3, K3 |
| 9 | ~55 literal màu ngoài token (Material palette `#c62828`, `#4caf50`, `#81c784`, `#90caf9`…); 8 màu cầu vồng cho thanh cảm xúc qua inline style; token `--red-light` dùng nhưng không định nghĩa | `index.css`, `chat.css`, `App.jsx` `EmotionPanel` | K1, K3, T1 |
| 10 | Bootstrap được import hai lần (main.jsx và index.css) cho toàn app nhưng chỉ trang admin dùng, với `btn-primary` xanh mặc định không theme | `main.jsx`, `index.css`, `AdminConsole.jsx` | K2, T3 |
| 11 | Màu đỏ lỗi `#c62828` trên `#141414`: 3.28:1 (nút "Xóa ký ức hội thoại", `.auth-error`); thành công `#2e7d32`: 3.59:1 | `index.css`, `App.jsx` | X1 |
| 12 | Xoá hội thoại và ký ức dùng `window.confirm`; mục hội thoại là `<div onClick>` không vào được bằng bàn phím; nút gửi, nút đóng ngăn kéo chỉ có icon, không có tên truy cập | `App.jsx`, `MemorySettings.jsx` | I5, S4, S5 |
| 13 | Danh sách hội thoại không có trạng thái trống/lỗi; tải lịch sử chỉ có 3 chấm nảy; lỗi chat là "Xin lỗi Senpai... hãy thử lại sau nhé!" | `App.jsx` | I1, C5 |
| 14 | Ảnh nhân vật làm nền mờ 7% dưới toàn bộ luồng chat; header dùng `backdrop-filter: blur(12px)` | `index.css` `.chat-panel::before`, `.chat-header` | V9, V2 |
| 15 | Câu chữ không nhất quán: "Cuộc trò chuyện" / "Đoạn hội thoại" cho cùng một thứ; "Xóa" (App.jsx) và "Xoá" (MemorySettings, AccountPanels) lẫn lộn; dấu "!" trong thông báo hệ thống | `App.jsx`, `MemorySettings.jsx`, `AccountPanels.jsx` | C2, C3, C4 |
| 16 | Bo góc 20px cho bong bóng, ô nhập, modal; pill 999px cho badge, chip; nhãn `CHISA.AI` viết hoa giãn chữ, badge "Chisa AI" với icon tia sét | `index.css` | V4, V10 |
| 17 | Chỉ một `@media` 600px và một `prefers-reduced-motion` (chỉ cho `chat.css`); sidebar 240px và ngăn kéo 290px cố định, không có bố cục mobile | `index.css`, `chat.css` | L1, A3, X6 |

Lưu ý: câu tóm tắt tâm trạng và lời chào là giọng Chisa. Bỏ emoji khỏi chrome là việc thiết kế, nhưng sửa câu chữ của
chúng cần Sếp duyệt (CON-001, quy tắc persona).

## 6. Nguồn

- [S1] Anthropic, "Improving frontend design through Skills": https://claude.com/blog/improving-frontend-design-through-skills
- [S2] Alan West, "Why every AI-built website looks the same: blame Tailwind's indigo-500": https://dev.to/alanwest/why-every-ai-built-website-looks-the-same-blame-tailwinds-indigo-500-3h2p
- [S3] Skill `frontend-design:frontend-design` (Claude, cài trong máy Sếp): danh sách đặc điểm thường gặp của thiết kế do AI sinh, quy tắc chữ, chuyển động, câu chữ.
- [S4] Supercharge, "60 signs of AI slop in UI design": https://supercharge.design/blog/60-signs-of-ai-slop-in-ui-design
- [S5] Kosta Canatselis, "Spot the slop: a UI designer's guide to fixing AI defaults": https://world.hey.com/kostac/spot-the-slop-a-ui-designer-s-guide-to-fixing-ai-defaults-4c448c9c
- [S6] Nielsen Norman Group, "Glassmorphism: Definition and Best Practices": https://www.nngroup.com/articles/glassmorphism/
- [S7] Adam Wathan & Steve Schoger, *Refactoring UI* (hệ thống định trước: thang khoảng cách, thang chữ, cao độ): https://www.refactoringui.com/
- [S8] Nielsen Norman Group, "Executing UX Animations: Duration and Motion Characteristics": https://www.nngroup.com/articles/animation-duration/
- [S9] W3C, WCAG 2.2 (1.4.3, 1.4.11, 2.2.2, 2.3.3, 2.4.7, 2.4.11, 2.5.8, 4.1.3): https://www.w3.org/TR/WCAG22/
- [S10] Mailchimp Content Style Guide, Grammar and Mechanics (dấu chấm than): https://styleguide.mailchimp.com/grammar-and-mechanics/ ; Microsoft Style Guide: https://learn.microsoft.com/en-us/style-guide/punctuation/exclamation-points
- [S11] Nielsen Norman Group, "Designing Empty States in Complex Applications: 3 Guidelines": https://www.nngroup.com/articles/empty-state-interface-design/
- [S12] Website Arknights: Endfield (khảo sát cấu trúc, không sao chép asset): https://endfield.gryphline.com
- [S13] Google Fonts Guide, Diacritics: https://googlefonts.github.io/gf-guide/diacritics.html ; Vietnamese Typography (Donny Truong): https://www.vietnamesetypography.com/design-challenges/
- [S14] Nielsen Norman Group, "Skeleton Screens 101": https://www.nngroup.com/articles/skeleton-screens/
- [S15] W3C, Understanding SC 2.4.13 Focus Appearance: https://www.w3.org/WAI/WCAG22/Understanding/focus-appearance.html
- [S16] Pushing Pixels, phỏng vấn David Sheldon-Hicks và Peter Eszenyi (Territory Studio): https://www.pushing-pixels.org/2014/08/07/the-craft-of-screen-graphics-and-movie-user-interfaces-interview-with-david-sheldon-hicks-of-territory-studio.html ; https://www.pushing-pixels.org/?p=13856
