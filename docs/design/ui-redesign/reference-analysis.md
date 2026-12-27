# Phân tích website tham chiếu: Arknights: Endfield

Ngày: 2026-12-26. Người viết: agent thiết kế (Opus), giai đoạn 1 của đợt làm lại giao diện web.
Đối tượng: https://endfield.gryphline.com (bản tiếng Việt và en-us).

Tài liệu này mô tả **cách website vận hành**, để học ngôn ngữ thiết kế. Nó không phải bản vẽ để sao chép. Mọi asset
của Gryphline/Hypergryph (logo, artwork, ảnh nhân vật, model 3D, font độc quyền, âm thanh, mã nguồn) chỉ được quan sát,
không được đưa vào repo. Vì vậy tài liệu **không nhúng ảnh chụp**: các tham chiếu khung hình trỏ tới bộ khung trích từ
video khảo sát của Sếp, lưu ngoài repo.

## 0. Nguồn và cách khảo sát

| Nguồn | Nội dung | Cách dùng |
|---|---|---|
| Video khảo sát của Sếp | 2560×1440, 124 giây, cuộn hết trang chủ bản tiếng Việt | Trích khung, xem toàn bộ |
| `every2s/t_001…t_062` | 1 khung mỗi 2 giây | Bố cục từng khu |
| `scenes/s_001…s_035` | Khung đổi cảnh | Ranh giới các khu |
| `motion/m_001…m_063` | Lưới 4×2, 8 khung cách 0,25 giây, mỗi tấm phủ 2 giây | Suy ra chuyển động và easing |
| Trình duyệt tích hợp | Mở trực tiếp trang, desktop 1024×768 và mobile 375×812 | Đọc DOM, CSS, tài nguyên đã tải, kiểm script |

Không đăng nhập, không bấm "OK" ở banner cookie (banner chỉ có một nút đồng ý, nên để nguyên), không tải file nào.

Ký hiệu trong tài liệu: `t_006` là khung 2 giây thứ 6 (khoảng giây 10–12); `m_017` là tấm chuyển động thứ 17 (giây 32–34).

## 1. Cấu trúc trang và mô hình điều hướng

Trang chủ là **một trang dài duy nhất** (Next.js App Router, `/[lang]`), chia thành các khu có `id` để neo:
`#home`, `#operator`, `#lore`, `#information`, `#calendar`, `#gameplay`, `#aic`, `#notice`, rồi footer.

| Khu | Nền | Nội dung | Khung |
|---|---|---|---|
| `#home` | Artwork sự kiện tràn màn hình | Logo sự kiện, khối "Tải xuống" (store, PS5, nhãn 18+) góc dưới phải | `t_001`, `t_004` |
| `#operator` (Cán viên) | Trắng, khối vàng lớn | Chân dung nhân vật, tên trong ngoặc `[ Kay ]`, cặp nhãn–giá trị (Phe, Chủng tộc, CV), trích dẫn, mô tả; cột avatar dọc để chọn | `t_006`–`t_020` |
| `#lore` (Truyền sử) | Xanh than tối, vệt phát sáng mờ góc trên phải | Model 3D dạng đám mây điểm trong vòng tròn HUD, tên lớn, carousel 6 mục có bộ đếm `1/6` | `t_021`–`t_037` |
| `#information` (Truyền thông) | Đen, ảnh video nền | Carousel video, bộ đếm, nút "Thêm video", modal YouTube | `t_038`–`t_046` |
| `#calendar` | Banner cam của sự kiện | Dòng thời gian bản cập nhật dạng Gantt | `t_047`, `m_046`–`m_048` |
| `#gameplay`, `#aic` | Trắng | Chữ `// ENDFIELD` khổng lồ chạy ngang, ảnh lớn có nhãn dọc, carousel ảnh | `t_048`–`t_053` |
| `#notice` (Tin tức) | Trắng, dải vàng dọc | Carousel tin, nút "Thông tin khác" | `t_054`–`t_059` |
| Footer | Gần đen | Chọn ngôn ngữ (dropdown), logo, pháp lý, nhãn tuổi | `t_056`, `t_057` |

**Điều hướng:**

- **Thanh rail dọc bên trái** (khoảng 28 px ở 1280 px rộng), cố định suốt trang: logo, 7 icon khu, rồi nhóm tiện ích
  (tài khoản, nạp, người tạo, âm thanh) ở đáy. Icon khu hiện tại được tô đậm.
- Rê chuột vào rail thì nó **mở rộng thành ngăn kéo có nhãn chữ** (`m_002`, `m_061`, `t_058`–`t_061`), không đẩy nội dung.
- Bấm một mục: trang **nhảy cuộn** tới khu đó và hash URL đổi (`#lore`).
- Mobile (375 px): rail biến mất, thay bằng **thanh trên cùng** gồm logo, nút âm thanh, nút "Go to Game" và nút menu.
- Không có scroll-snap (`scroll-snap-type: none`). Phần cuộn nằm trong một `contentWrapper` riêng, không phải `body`.

**Bài học cho Chisa:** rail icon mở rộng khi rê chuột là cách tốt để giữ chỗ cho nội dung chính mà vẫn có nhãn khi cần.
Ta dùng ý này cho danh sách cuộc trò chuyện trên desktop hẹp, nhưng **phải có nhãn khi dùng bàn phím** và không phụ
thuộc hover (mobile không có hover).

## 2. Lưới và bố cục

- **Đơn vị rem co giãn theo viewport.** `html { font-size }` là 6,4 px ở viewport 1024 px (1024/160) và 5,56 px ở
  375 px dọc. Mọi kích thước viết bằng rem, nên **toàn trang co giãn tỉ lệ như một poster**. Media query chủ yếu theo
  `orientation` (363 quy tắc portrait, 116 landscape) chứ không theo breakpoint rộng.
- Bố cục desktop dựa trên **bất đối xứng**: khối chữ trái khoảng 35–40 % rộng, hình ảnh/3D chiếm phần còn lại và tràn
  mép phải (`t_006`, `t_022`).
- Chữ nền khổng lồ (`ENDFIELD` xám rất nhạt ở khu Cán viên, `// ENDFIELD` đen ở Gameplay) đóng vai trò **lớp cấu trúc**,
  nằm dưới nhân vật và trên nền.
- Khối màu đặc hình chữ nhật (khối vàng) đặt lệch lưới, cắt qua chữ nền, tạo chiều sâu bằng phẳng.
- Nhãn dọc xoay 90° (`GAMEPLAY`, `AIC`, `ENDFIELD`) gắn ở cạnh ảnh như gáy sách.

**Bài học cho Chisa:** bố cục bất đối xứng và khối màu phẳng là học được. Rem co giãn theo viewport **không hợp với app
chat**: người dùng cần chữ đọc ổn định và zoom 200 % phải hoạt động (WCAG 1.4.4). Ta dùng rem cố định theo cỡ chữ người
dùng và lưới cột.

## 3. Hệ chữ

Font đã tải (đọc từ `document.fonts` và tài nguyên):

| Font | Vai trò quan sát | Bản quyền |
|---|---|---|
| Novecento Sans Wide (Medium, DemiBold, Bold) | Tiêu đề rộng, tên khu, `DIJIANG` | Thương mại (Synthview), không dùng |
| Gilroy (Light, Medium, ExtraBold) | Thân bài, nhãn | Thương mại (Radomir Tinkov), không dùng |
| Space Grotesk | Số, nhãn kỹ thuật | OFL, nhưng là dấu hiệu nhận dạng của trang này, ta tránh |
| HarmonyOS Sans (4 độ đậm) | Tiếng Việt/CJK fallback | Giấy phép Huawei, không dùng |

Quan sát:

- **Hai giọng chữ rõ rệt:** một sans rộng, đậm, giãn chữ cho tiêu đề; một sans hình học nhẹ cho thân.
- Tên trong ngoặc vuông `[ Camille ]`, mã nhỏ kiểu `REC`, `1/6` cạnh carousel.
- Novecento không có dấu tiếng Việt, nên chữ Việt rơi về HarmonyOS: dấu và chữ tiêu đề lệch nhau (`t_021`,
  "TRUYỀN SỬ"). Đây là **lỗi của trang tham chiếu mà Chisa phải tránh**: font của ta phải có đủ dấu chồng.

## 4. Hệ màu

Màu đếm được từ CSS của trang (số lần xuất hiện trong quy tắc):

| Màu | Số lần | Vai trò |
|---|---|---|
| `rgb(25,25,25)` | 82 | Mực chính |
| `rgb(255,255,255)` | 69 | Nền sáng |
| `rgb(255,250,0)` (#FFFA00) | 42 | Màu nhận diện: khối vàng, thanh tiến độ, nút carousel đang chọn |
| Thang xám D9, 99, E5, F2, B3, CC, 33… | > 100 | Bề mặt và đường kẻ |
| `rgb(255,240,0)` | 4 | Biến thể vàng |

- Trang **luân phiên sáng/tối theo khu**: Cán viên trắng, Truyền sử xanh than, Truyền thông đen, Gameplay trắng.
  Chuyển khu vì vậy cũng là chuyển "không khí".
- Một màu nhận diện duy nhất (vàng chanh) và gần như không có màu khác ngoài artwork.
- Một **thanh màu nhỏ nhiều sắc** (`color-bar.png`: hồng, xanh ngọc, vàng) dùng như dấu nhận dạng dưới tên nhân vật.

**Bài học cho Chisa:** luân phiên sáng/tối theo vai trò màn hình là học được. Vàng chanh trên trắng/đen là **chữ ký của
Endfield**; dùng lại sẽ thành bản sao. Theo hướng dẫn chống slop, cặp "nền tối + một màu chói" chỉ hợp lệ khi màu mang
nghĩa. Chisa cần một màu riêng có lý do riêng (xem `spec.md` mục 2).

## 5. Icon và nhãn kỹ thuật (HUD)

- Icon rail: nét đơn, đặc, cỡ nhỏ, cùng lưới.
- **Vòng tròn HUD** quanh model 3D (`t_022`–`t_037`): một vòng mảnh, hai cung dày xoay chậm, vạch chia độ như mặt
  đồng hồ. Vòng là ảnh `ring.png` cộng phần xoay bằng CSS.
- **Bộ đếm carousel** `1/6`, `01/010 LAST`, `NEXT 02/010`: nhãn kỹ thuật mang thông tin thật (vị trí).
- **Cặp khoá–giá trị** dạng chip đen chữ trắng: `Phe | Rhodes Island`, `Chủng tộc | Perro`.
- Nhãn khu dạng hai tầng: chữ nhỏ tiếng Anh `LORE` trên chữ lớn tiếng Việt `TRUYỀN SỬ`, kèm một icon vuông.
- Dải "tape" vàng chéo kiểu băng cảnh báo công trường ở chân khu Cán viên (`t_006`, `ARKNIGHTS: ENDFIELD / LORE`).

**Bài học cho Chisa:** HUD ở đây phần lớn **mang dữ liệu** (vị trí, phân loại). Đó là ranh giới ta giữ: mã kỹ thuật
chỉ xuất hiện khi chứa dữ liệu thật của Chisa (bậc nguồn, số bước truy xuất, thời gian, chỉ số cảm xúc).

## 6. 3D / WebGL

### 6.1 Ở đâu

Chỉ **một canvas WebGL2** trên toàn trang, nằm trong `#lore` (`__03-Lore_canvasContainer`). Kích thước bộ đệm 1801×1080
ở desktop, khung hiển thị vuông 375×375 ở mobile (bộ đệm 937×1080). Các khu khác không có WebGL: nhân vật là ảnh PNG
nền trong suốt cộng video, hiệu ứng là CSS, Lottie và video.

### 6.2 Kỹ thuật (suy luận từ tài nguyên và script đã tải)

- **Thư viện:** three.js, nạp lười trong các chunk riêng (`89e1c093…js` 208 kB và `a8f12803…js` 314 kB chưa nén, có
  `THREE`, `ShaderMaterial`, `Points`, `gl_PointSize`). Không thấy react-three-fiber.
- **Dữ liệu model:** không dùng glTF. Mỗi model là một tệp nhị phân riêng: `spaceship.bin` 676 kB, `factory.bin` 531 kB,
  `anchor.bin` 88 kB… Đây gần như chắc chắn là **mảng toạ độ điểm đã lấy mẫu sẵn** (Float32/Int16), nạp bằng `fetch`
  khi khu Truyền sử sắp vào màn hình.
- **Kết xuất:** `THREE.Points` với `ShaderMaterial` tự viết. Điểm trắng, cỡ nhỏ, một số điểm vàng rải rác (cùng màu
  nhận diện), cộng các **vệt dọc dài** như mưa ánh sáng.
- **Chuyển giữa hai model** (`m_023`, `m_026`, `m_029`, `m_034`, `m_036`): điểm của model cũ rơi/tan xuống đáy, rồi
  các điểm của model mới **rơi từ trên xuống thành vệt dọc** và hội tụ vào hình. Đây là nội suy vị trí trên GPU giữa hai
  bộ toạ độ, có độ trễ khác nhau cho từng điểm (theo chiều cao), và vệt dọc là điểm bị kéo dài theo vận tốc. Thời gian
  khoảng 1,5–2 giây.
- **Khi đứng yên:** model xoay chậm quanh trục đứng (quỹ đạo camera), khoảng 20–30 giây một vòng (`m_024`, `m_027`).
- **Liên kết cuộn:** khi cuộn qua khu (`m_021`, `m_022`, `m_037`), canvas cố định trong khung, góc camera đổi theo
  vị trí cuộn.
- Nền: gradient xanh than cộng ảnh `points-bg.png` (lưới điểm mịn) và một vệt sáng đa sắc mờ góc trên phải.

### 6.3 Mobile

Cùng canvas, khung vuông trên đầu, chữ xếp dưới. Hiệu năng giữ bằng cách giảm kích thước khung.

**Bài học cho Chisa:**

- Một canvas, một chỗ, có lý do. Không rải 3D khắp nơi.
- **Lấy mẫu điểm offline** (mesh → tệp `.bin` toạ độ) giúp runtime không cần trình nạp glTF và có thể dùng WebGL2 thuần
  hoặc một thư viện rất nhỏ.
- Đám mây điểm là cách rẻ trên GPU yếu (một draw call) và có thể làm thủ tục (procedural) mà không cần model.
- **Không** sao chép: hiệu ứng "mưa điểm rơi rồi hội tụ" là chữ ký của trang này. Chisa dùng một hành vi chuyển động
  riêng, gắn với ý niệm "sợi chỉ" (xem `spec.md` mục 7).

## 7. Ngôn ngữ chuyển động

### 7.1 Số liệu từ CSS

| Thời lượng | Số lần | | Easing | Số lần |
|---|---|---|---|---|
| 0,3 s | 97 | | `ease-in-out` | 32 |
| 0,2 s | 59 | | `ease-out` | 20 |
| 0,4 s | 8 | | `linear` | 11 |
| 1 s, 1,4–2 s | 11 | | `cubic-bezier(1, 0, 0.7, 1)` | 2 |

Phần lớn tương tác nhỏ (hover, đổi trạng thái) là 0,2–0,3 s. Các chuyển cảnh lớn (khối màu, 3D) dài 1–2 s và có vẻ chạy
bằng JS (framer-motion, Lottie, `requestAnimationFrame`). `cubic-bezier(1,0,0.7,1)` là đường "nén rồi bung", dùng cho
khối màu quét.

### 7.2 Mẫu chuyển động quan sát được

| Mẫu | Mô tả | Khung |
|---|---|---|
| **Quét khối màu** | Một khối vàng đặc quét ngang lấp kín màn hình, rồi rút đi để lộ nội dung (sau loader); khi đổi nhân vật, khối vàng nhỏ "chớp" lại vị trí | `m_002`–`m_003`, `m_005` |
| **Đổi nhân vật** | Chữ cũ mờ dần cùng một vệt nhiễu ngang; ảnh nhân vật mới hiện bằng opacity + phóng nhẹ; một số nhân vật có video intro (dơi bay, cánh mở) trước khi đứng yên | `m_006`–`m_018` |
| **Carousel ảnh "ngưỡng vàng"** | Ảnh mới hiện ra trước dưới dạng **ảnh 1-bit vàng/đen** (posterize), rồi màu thật quét vào từ trái | `m_052`, `m_053` |
| **Carousel video** | Ảnh nền mờ về đen, rồi hiện ảnh mới có tách kênh RGB nhẹ (chromatic aberration) | `m_038`–`m_042` |
| **Đổi model 3D** | Điểm rơi thành vệt rồi hội tụ; chữ tên cũ mờ, tên mới hiện | `m_023`–`m_036` |
| **Vòng HUD** | Hai cung dày xoay liên tục, chậm | `t_022`–`t_037` |
| **Dải chữ khổng lồ** | `// ENDFIELD` chạy ngang theo cuộn (parallax ngang) | `m_048`–`m_050` |
| **Thanh vàng dọc** | Ở khu Tin tức, dải vàng mọc từ dưới lên khi khu vào màn hình | `m_053` |
| **Rail mở rộng** | Ngăn kéo trượt ra khi rê chuột, khoảng 0,3 s | `m_002`, `m_061` |
| **Modal video** | Lớp phủ mờ, khung đen hiện tức thì, nút đóng vàng | `m_043`–`m_045` |

### 7.3 Nhận xét

- Trang có **nhiều** chuyển động tự chạy (vòng xoay, nhân vật thở, 3D xoay, dải chữ). Với trang marketing của game thì
  hợp; với app chat dùng hằng ngày thì gây mệt và vi phạm hướng dẫn chống slop (M3, A1).
- Chuyển động có **chủ đề chung**: khối phẳng cắt nhanh, ngưỡng màu, vệt quét. Nó nhất quán vì dùng ít mẫu, lặp lại.
- Kiểm `prefers-reduced-motion`: chỉ thấy **một** truy vấn trong chunk JS (`5578-…js`). Phần lớn hiệu ứng không tôn
  trọng tuỳ chọn này. Chisa phải làm tốt hơn.

## 8. Loader và chuỗi mở đầu

`m_002`–`m_004`, khoảng 3–4 giây:

1. Màn đen (xám rất đậm), logo nhỏ ở giữa, dòng tagline nhỏ bên dưới.
2. **Thanh tiến độ dọc** màu vàng chạy dọc mép trái, kèm **số phần trăm** lớn dần (4 % → 38 % → 68 % → 97 % → 100 %).
   Phần trăm có vẻ gắn với tài nguyên đã tải thật.
3. Ở 100 %: khối vàng quét từ trái sang, phủ kín màn hình (khoảng 0,5 s).
4. Khối vàng rút đi kèm hiệu ứng nhoè, lộ artwork hero (khoảng 0,5 s).
5. Nhạc nền (`bgm.mp3`, 2,8 MB) được nạp nhưng chỉ phát khi người dùng bật.

**Bài học cho Chisa:** loader có số phần trăm thật là FUI có nghĩa. Nhưng app chat **không được bắt người dùng chờ
3–4 giây**. Chisa chỉ có một "khoảnh khắc mở đầu" ngắn (≤ 900 ms tổng, không chặn tương tác) ở lần vào đầu tiên của
phiên, và bỏ hẳn khi `prefers-reduced-motion`.

## 9. Responsive

- Desktop: rail trái + nội dung bất đối xứng. Ngang hẹp (≤ 1440, ≤ 1024, ≤ 480 px hoặc cao ≤ 769/480/380 px) có các
  bậc thu nhỏ.
- Mobile dọc: thanh trên, menu hamburger, khu xếp một cột, canvas 3D vuông, ảnh nhân vật cắt khung hẹp.
- `(any-hover: hover)` (26 quy tắc) tách hiệu ứng hover khỏi thiết bị cảm ứng. Đây là chi tiết đáng học.
- `(scripting: none)` có quy tắc riêng: trang có phương án khi tắt JS (ít nhất cho phần chữ).

## 10. Mẹo hiệu năng quan sát được và chi phí thật

| Quan sát | Đánh giá |
|---|---|
| three.js tách chunk, chỉ nạp khi gần khu Truyền sử | Tốt, học |
| Model là `.bin` điểm, 88–676 kB, `fetch` khi cần | Tốt, học |
| Một canvas duy nhất, khung nhỏ trên mobile | Tốt, học |
| `(any-hover: hover)` cho hover | Tốt, học |
| Ảnh lớn: nhiều PNG 1–2 MB, một JPG nền 4,9 MB, `kv_v1d7.jpg` 4,96 MB | Nặng |
| Tổng tải khi cuộn tới khu Truyền sử: **167 request, khoảng 44 MB** | Quá nặng cho Chisa |
| `layout-…js` 1,24 MB chưa nén | Quá nặng |
| Nhạc nền 2,8 MB nạp sớm | Không cần cho Chisa |
| SDK tài khoản và analytics bên thứ ba nạp ở mọi trang | Không áp dụng (Chisa tự host, không analytics bên thứ ba) |

**Kết luận cho Chisa:** học cách tổ chức (tách chunk 3D, dữ liệu điểm nhị phân, một canvas, hover có điều kiện), không
học khối lượng. App của ta chạy trên VPS 4 vCPU và phục vụ máy yếu; ngân sách nằm ở `tech.md` mục 3.

## 11. Tóm tắt: học gì, tránh gì

| Học (cấu trúc) | Tránh (chữ ký hoặc chi phí) |
|---|---|
| Rail icon mở rộng có nhãn | Vàng chanh #FFFA00 và cặp vàng/đen |
| Luân phiên bề mặt sáng/tối theo vai trò | Chữ nền khổng lồ tên thương hiệu |
| Nhãn kỹ thuật mang dữ liệu thật (bộ đếm, khoá–giá trị) | Ngoặc `[ Tên ]` và `//` làm trang trí |
| Một canvas 3D, dữ liệu điểm offline, nạp lười | Hiệu ứng "mưa điểm rơi rồi hội tụ" |
| Hover chỉ khi `any-hover` | Loader 3–4 giây, nhạc nền |
| Chuyển cảnh bằng khối phẳng cắt nhanh, ít mẫu lặp lại | Vòng HUD xoay vô hạn, nhân vật "thở" liên tục |
| Hai giọng chữ tương phản rõ | Font thiếu dấu tiếng Việt |
| | Ảnh 1–5 MB, 44 MB một lượt xem |

## 12. Vòng 2: hoa văn, khối màu và bố cục

Sếp yêu cầu học cách Endfield tạo điểm nhấn bằng hoa văn, màu sắc và bố cục. Khảo sát lại khung hình video (`t_grid_01`,
`t_grid_06`) và trang thật bằng trình duyệt tích hợp (chỉ đọc DOM và CSS tính toán, không đăng nhập, không nhận cookie
phụ, không tải tệp). Mục này mô tả **cách làm**; không lấy hình, màu vàng, logo, font hay tài nguyên của Gryphline.

### 12.1 Đo được trên trang

| Hạng mục | Quan sát | Cách làm kỹ thuật |
|---|---|---|
| Sọc chéo | Sọc −45° trên băng và nút | `linear-gradient(-45deg, …)` hard stop, không ảnh |
| Thanh nhận diện nhiều màu | Một thanh mảnh chia đoạn ba màu (hồng, vàng, xanh ngọc) cạnh logo và tiêu đề | `linear-gradient(90deg, …)` với điểm dừng cứng, không chuyển sắc |
| Thước đoạn xám | Dải đoạn ngắn đều nhau như thước, cạnh tiêu đề và đáy ảnh | Gradient lặp hard stop |
| Hoa văn nền | Tệp `block-bg.svg` lặp; `star.png` rải điểm; texture riêng cho nút phân trang | Ảnh nền nhỏ lặp |
| Lộ ảnh | 16 phần tử dùng `mask-image`; nhiều `clip-path: polygon/inset` cho hiệu ứng quét | Mask và clip, không canvas |
| Icon và nét | 138 SVG nội tuyến | SVG |
| Tiêu đề section | Icon nhỏ + nhãn tiếng Anh nhỏ + tiêu đề tiếng Việt lớn + vạch mã vạch tí hon + dải màu dọc | Tổ hợp cố định, lặp mọi section |
| Tab dọc | Một tab vàng đứng cạnh khung ảnh, tên section xoay 90° | `writing-mode` / `rotate` |
| Chữ chạy | `// ENDFIELD` khổng lồ chạy ngang | marquee CSS |
| Khối sau nhân vật | Mảng vàng cắt chéo một góc đặt sau hình nhân vật | `clip-path` |
| Ranh giới section | Bản vẽ line-art isometric, băng "hazard" sọc, khối cột xám so le cạnh ảnh | SVG, gradient |

### 12.2 Cách Endfield tạo điểm nhấn

1. **Ít loại hoa văn, lặp rất nhất quán.** Khoảng sáu loại (sọc, thanh đoạn, thước, mã vạch, chữ chạy, khối cắt chéo),
   mỗi loại xuất hiện ở cùng một vai trò trên mọi section. Người xem học "ngữ pháp" sau hai section.
2. **Khối màu mang vật thể chính.** Mảng màu phẳng lớn, cắt chéo, đặt sau thứ quan trọng nhất (nhân vật, sản phẩm).
   Mỗi khung nhìn thường chỉ có một mảng như vậy.
3. **Đường kẻ dài dẫn mắt.** Tiêu đề luôn đi kèm một đường hoặc dải kéo dài tới mép, tạo trục ngang cho cả section.
4. **Đo lường làm trang trí có lý do.** Thước, bộ đếm, mã: đồ hoạ "kỹ thuật" gắn với vị trí (trang thứ mấy, tiến độ).
5. **Ranh giới section mạnh.** Đổi nền, cạnh chéo, bản vẽ line-art: mỗi section là một "phòng" riêng, không phải luồng
   thẻ liên tục.
6. **Bố cục bất đối xứng.** Chia 40/60 hoặc 30/70, khối tràn một mép, chữ căn trái theo lưới; hiếm khi căn giữa.

### 12.3 Học và không học

| Học (cách làm) | Chisa làm thế nào | Không học (hình, chữ ký) |
|---|---|---|
| Bộ hoa văn nhỏ, có tên, vai trò cố định | Bộ O1–O8 (spec 2.5): sợi chỉ, mũi khâu, vết cắt, thước vạch, sóng cộng hưởng, sọc chéo, khối màu, nút thắt | Hình cụ thể của Endfield: thanh ba màu, mã vạch, `block-bg.svg`, sao, băng hazard |
| Một khối màu mang vật thể chính | O7: đen (sáng) / đỏ (tối), tối đa một mỗi khung nhìn, mang cảnh 3D hoặc thông tin quan trọng nhất | Màu vàng, khối sau nhân vật |
| Đường kẻ dài ở tiêu đề | `SectionHead`: tiêu đề + sợi chỉ đỏ tới mép + mũi khâu | Nhãn tiếng Anh nhỏ trên tiêu đề, icon + mã |
| Đo lường gắn vị trí | Gauge mũi khâu "2/3", thước tiến độ cảnh, "Bước n/3" | Bộ đếm giả, mã kiểu `SEC-02` |
| Ranh giới section mạnh | Cạnh chéo O3 + đổi nền | Bản vẽ isometric, chữ chạy `// TÊN` |
| Bất đối xứng | Hero 46/54, showcase sân khấu/bước, lưới 7/5 | Tab dọc xoay chữ |
| Cảnh 3D dính khi cuộn qua bước | Showcase ở Giới thiệu | Model, nhân vật, hiệu ứng mưa điểm |

### 12.4 Màu: vì sao đen tuyền và đỏ

- Endfield dùng nền sáng/tối luân phiên với **một** màu nhận diện bão hoà (vàng) làm khối, còn lại là đen, trắng, xám.
  Điểm nhấn đến từ **diện tích** của màu (khối lớn), không từ số lượng màu.
- Chisa áp cùng nguyên tắc với màu của mình: đỏ là khối ở chế độ tối, đen là khối ở chế độ sáng (đỏ lúc đó là tín hiệu).
  Nền tối là đen tuyền `#000000`, không xám than: bản vòng 1 (`#1B2026`) bị Sếp đánh giá là "AI slop" vì đọc như mọi
  dashboard tối.
- Không dùng màu thứ hai làm điểm nhấn. Màu trạng thái (xanh thành công, vàng cảnh báo) chỉ xuất hiện kèm icon và chữ, ở
  diện tích nhỏ.

## 13. Đặc trưng cần né (hoanbucon.id.vn)

Vòng 2 bị Sếp nhận xét là "nhìn phát biết AI slop" vì container và thẻ giống trang https://hoanbucon.id.vn/. Trang đã
được mở ngày 2026-12-26 bằng trình duyệt có sẵn, ở 1440×900 và 375×812, cuộn qua sáu section (Overview, Info, Specs,
Arsenal, Intel, Transmission), rê chuột lên thẻ và nút, đọc style tính toán bằng DevTools. Chỉ đọc: không đăng nhập,
không gửi form liên hệ, không bấm Turnstile, không nhận cookie phụ, không tải tệp. Màn khởi động được qua bằng nút mở
trang (không phải đồng ý điều khoản).

Theo yêu cầu của Sếp, ảnh chụp trang này không được đưa vào repo; danh sách dưới đây là bản ghi duy nhất.

Số đo chung: nền `rgb(5 8 17)`; container tối đa 1280 px, lề 32 px, căn giữa; 6 section cao 850–1 870 px; 7 họ chữ
(Inter, Fira Code, Rajdhani, Orbitron, Chakra Petch, một font "Cyberpunk", Arial); 212 phần tử dấu góc; 17 hoạt cảnh
lặp có tên (`headerGlowSweep`, `pulse-green`, `cyberBeaconPing`, `bannerBorderPulse`, `traceMeteorStream`, `spin`,
`orbitFloat1–3`, `satPulse`, `satOrbitSpin`, `hazardWarnBlink`, `footerGlowSweep`…).

Cột "Vòng 2 có chung?" so với prototype vòng 2 (commit 8464669). Cột cuối là cách thay trong hệ của Chisa, đã áp vào
prototype vòng 3 và thành cổng NM1–NM16 (spec 15.4).

| # | Đặc trưng đo được trên hoanbucon.id.vn | Vòng 2 có chung? | Thay bằng |
|---|---|---|---|
| N1 | **Mọi nhóm nội dung là một hộp**: nền mờ `rgba(10 18 32 / .75)` hoặc `rgba(6 12 26 / .85)`, viền 1 px cyan alpha 16–35 %, bóng `0 14px 38px rgb(0 0 0 / .6)` + bóng trong cyan. Hộp lồng hộp 2–3 cấp (panel Info chứa 9 thẻ; panel Specs chứa các ô; ô chứa chip) | **Có**: thẻ tính năng (nền `--surface-0` + viền trong `--line-subtle`), câu trả lời của Chisa (nền `--surface-1` + viền trong), ô Discord viền đứt, câu người dùng nền xám | Không hộp cho nội dung. Vùng chia bằng đường kẻ `--line` tràn mép và khối màu tràn mép; nội dung đặt thẳng trên nền (NM1, NM2) |
| N2 | **Vát góc trên mọi hộp và nút**: hình bát giác vát 12 px cả bốn góc cho thẻ, hoặc vát 10 px hai góc đối cho nút và thẻ vệ tinh | **Có**: thẻ tính năng vát 16 px hai góc, câu trả lời vát 10 px, sân khấu Giới thiệu vát 64 px hai góc | Vết cắt chỉ là cấu trúc: một vết ở khối màu tràn mép, hoặc đường ráp chéo chạy hết chiều cao giữa hai vùng. Không vát hộp, nút (NM3) |
| N3 | **Dấu góc chữ L** 2 px cyan ở góc trên trái và dưới phải của mọi thẻ, ô, video (212 phần tử) | Không | Giữ không dùng (NM4) |
| N4 | **Lưới ô giống hệt nhau**: 3 cột thẻ dự án cùng cỡ, 3 cột thẻ blog, 3 cột thẻ thông tin, 3 cột ô ngôn ngữ có chip "INSTALLED", 5 cột ô mạng xã hội | **Một phần**: ba thẻ tính năng trong lưới 7/5 (không giống hệt nhưng vẫn là "thẻ trong lưới") | Một trường không đều: dải màu tràn rail bên trái, hai mục trên nền bên phải ngăn bằng đường kẻ. Danh sách dài là hàng kẻ (NM5) |
| N5 | **Container căn giữa 1 280 px** cho mọi section, lề 32 px; không gì chạm mép ngoài nền | **Một phần**: hero và khối màu đã tràn mép, nhưng section tính năng và sân khấu có lề bao quanh | Mỗi section có ít nhất một phần tử chạm rail hoặc mép khung nhìn; sân khấu Giới thiệu tràn rail và hai mép (NM6) |
| N6 | **Tiêu đề section**: chữ hoa font hiển thị (Orbitron/Cyberpunk) + chip mã viền `[03_SPECS]` + một đường kẻ chạy tới mép phải; tiêu đề phụ có `//` và icon đứng trước | **Một phần**: `.sec-head` là "tiêu đề + sợi chỉ tới mép phải + mũi khâu", cùng hình dạng | Section mở bằng đường kẻ tràn mép; tiêu đề rất lớn (`clamp(3rem, 6vw, 5.5rem)`) đặt trên nền, đoạn dẫn căn đáy cột phải; không chip, không `//`, không icon (NM7) |
| N7 | **Hero hai cột**: chip phiên bản "CYBER OPERATOR OS v2.77 // NODE_277 ACTIVE", wordmark phát sáng, dòng gõ chữ, câu trích có vạch trái, dải banner ảnh, hai nút viền; bên phải ảnh tròn có vòng quay và ba thẻ "vệ tinh" nổi (9+, 16+, 100 %) | **Một phần**: ba số của hero xếp thành dải thống kê ở chân khối | Số đặt tại ba vạch của thước dọc O4, có đường dẫn tới thước; không ảnh tròn, không vòng quay, không thẻ nổi (NM8) |
| N8 | **Nút**: viền 1 px màu nhấn, nền tô 6 % cùng màu, vát hai góc 10 px, Rajdhani 16 px 700 viết hoa, giãn chữ 1 px, icon đuôi (→, mũi tên ra ngoài) | **Một phần**: nút phụ và "Đăng nhập" là nút viền mảnh | Nút chính nền đặc, không vát; hành động phụ là chữ đậm có vạch 2 px, cao 44 px; không viết hoa, không icon đuôi (NM9) |
| N9 | **Nhãn và số**: nhãn nhỏ Fira Code 12 px, ngoặc vuông `[AI / VISION]`, mã `PRJ_04 //`, chip "● INSTALLED" xanh lá, nav đánh số `[01] OVERVIEW`, thẻ "số lớn + nhãn nhỏ", "100% ONLINE" | Không (vòng 1 và 2 đã cấm mono, ngoặc, chữ hoa) | Giữ cấm; số lớn chỉ đứng cạnh thước O4 (`DatumLock`) hoặc trong câu (NM10) |
| N10 | **Icon và emoji ở mọi nơi**: icon trước mọi tiêu đề, trong mọi ô, trên mọi nút; emoji trong tiêu đề (👋, 🔭, 📚) | **Một phần**: thẻ "dẫn nguồn" có icon sách trang trí | Bỏ icon trang trí; icon chỉ cho control và trạng thái (NM11) |
| N11 | **Bốn màu nhấn**: cyan `#00F0FF`, hồng `#FF0055`, vàng `#FFB700`, xanh lá; thanh tiến độ gradient cyan→hồng; băng cảnh báo sọc vàng đen | Không | Một màu nhấn + vai trò khối (NM12) |
| N12 | **Phát sáng và lớp phủ**: `box-shadow: 0 0 35px` cyan, `text-shadow` neon, bóng trong, scanline và lưới phủ nền | Không | Giữ không dùng (NM13) |
| N13 | **Chuyển động lặp**: 17 hoạt cảnh vô hạn (quét sáng, nhấp nháy, quỹ đạo, quay), màn khởi động chặn nội dung, dòng gõ chữ, hai widget nổi cố định ở góc phải dưới (trình phát nhạc, "power report") | Không | Giữ A1 (chỉ chuyển động gắn tiến trình thật), không widget nổi (NM14) |
| N14 | **Mật độ**: mọi chỗ đều có hộp hoặc chữ 12 px; khoảng cách thẻ đều 16–24 px; không có vùng trống chủ ý | Không (vòng 2 thoáng) | Giữ khoảng trống chủ ý: mỗi khung nhìn desktop có một vùng lớn chỉ có nền hoặc hình (NM15) |
| N15 | **Mobile**: mọi thứ xếp thành một cột cùng các hộp đó; hộp trong hộp ăn bề rộng (ô trong panel trong section); widget nổi và video nổi che nội dung | **Một phần**: thẻ tính năng xếp dọc vẫn là hộp | Mobile là các vùng ngăn bằng đường kẻ, tối đa 2 lớp lề, không phần tử cố định che nội dung (NM16) |

Tóm lại: thứ làm vòng 2 "giống" trang trên không phải màu (đỏ đen khác hẳn cyan) mà là **hình học của hộp**: thẻ có viền
trong, góc vát đặt lên hộp, tiêu đề kèm đường kẻ tới mép, và số xếp thành dải thống kê. Endfield làm ngược lại: khối màu
tràn mép, đường ráp chéo, đường kẻ và thước chia không gian, thông tin đặt thẳng lên nền, chữ rất lớn khoá với số. Vòng 3
đi theo cách đó.

## 14. Hệ màu trắng của Endfield (đo cho chế độ sáng)

Sếp chê nền sáng vòng 3 ánh xám xanh và yêu cầu học cách trang Endfield dùng màu trắng. Đo ngày 2026-12-26 bằng hai
nguồn: `getComputedStyle` trên trang https://endfield.gryphline.com/en-us (chỉ đọc), và lấy mẫu điểm ảnh sáng (tổng
R+G+B > 600) từ 97 khung hình của video khảo sát (`every2s` và `scenes`, thu về 160×90).

| Vai trò | Giá trị đo | Nơi dùng trên Endfield | Token của Chisa |
|---|---|---|---|
| Nền trang | `#FFFFFF` (khung nền 1610×983); video: `#FCFCFC` chiếm đa số điểm sáng | Nền section sáng, băng trang trí | `--surface-0` `#FFFFFF` |
| Lớp gần trắng thứ hai | `#FAFAFA` | Khung modal (đặt trước, tài khoản) | `--surface-1` `#FAFAFA` |
| Lớp thứ ba | `#F0F0F0`, `#EDEDED`, `#E6E6E6`; video: `#F0F0F0`–`#F4F4F4`, `#E8E8E8` | Menu ngôn ngữ, mảng trang trí bên phải album, chi tiết nhỏ | `--surface-2` `#F0F0F0` (chỉ chi tiết nhỏ) |
| Đường kẻ trang trí | `#F2F2F2` 2,7 px (44 lần), `#E6E6E6` 3,3 px, `#D9D9D9` | Khung, vạch trang trí trên nền trắng | `--line-subtle` `#D9D9D9` |
| Đường kẻ mảnh mang nghĩa | `#8F8F8F` 0,67 px (28 lần) | Đường chia, viền control | `--line` `#8F8F8F` |
| Chữ chính | `#191919` (đa số), `#000000`, `#141414` | Tiêu đề, thân bài | `--ink` `#191919` |
| Chữ phụ | `#808080`, `#999999`; icon SVG `#B3B3B3`, `#7C7C7C`, `#999999` | Nhãn, chú thích, icon phụ | `--ink-muted` `#5C5C5C` (cùng sắc, đậm hơn để đạt 4,5:1) |
| Chữ nền cỡ cực lớn | "ENDFIELD" 213–325 px, màu chữ trong suốt, nền sọc đen −45° cắt theo chữ, độ mờ 0,6 trên nền trắng | Tạo chiều sâu cho section sáng | `--ghost` `#EDEDED` (chữ đặc nhạt; sọc chéo đã dành cho phá huỷ O6) |
| Khối đen | `#000000`, `#101010` (chân trang, dải 1690×488), `#191919`, `#1F1F1F` | Chân trang, dải nội dung tối | `--block` `#101010` |
| Màu nhấn | `#FFFA00` vàng | Nút, băng nhấn | Không lấy; Chisa dùng `--accent` `#C0122C` |

Nhận xét:

- Mọi màu trung tính trên trang đều có R = G = B: không ánh xanh, không ánh hồng. Khung hình video lệch rất nhẹ về ấm
  (B − R trung bình −6,9 trên điểm sáng, do nén và ánh vàng), không có ánh lạnh.
- Chiều sâu ở phần sáng đến từ ba thứ: đường kẻ mảnh, chữ nền cỡ cực lớn rất nhạt, và khối đen tràn mép. Trang gần như
  không tô panel bằng xám; các lớp `#FAFAFA`/`#F0F0F0` chỉ xuất hiện ở modal, menu và chi tiết nhỏ.
- Chữ phụ của Endfield (`#808080`, `#999999`) không đạt AA, nên Chisa giữ sắc trung tính nhưng đậm hơn.
- Chế độ tối của Chisa không bị ảnh hưởng: nền vẫn là đen tuyền `#000000`, các lớp phụ ánh đỏ (`#0F0A0B`, `#1C1114`),
  không có đen ánh xanh.

## 15. Tương tác chuột với 3D của Endfield (đo 2026-12-26)

Khảo sát chỉ đọc trên `https://endfield.gryphline.com/en-us`, khung nhìn 1024×768 và 1211×908 CSS px: không đăng nhập,
không nhận cookie phụ, không tải gì. Gắn bộ đếm sự kiện `passive` lên canvas để biết sự kiện nào tới được canvas.

| Câu hỏi | Kết quả đo |
|---|---|
| Phần tử 3D | Một canvas WebGL2 duy nhất (three.js, có `__THREE__`) trong section `#lore`, gần tràn khung nhìn trừ rail; đám mây điểm tàu "DIJIANG", nút trước/sau chuyển model (carousel lore). Hero và Operators là video, ảnh và chuyển động CSS, không phải WebGL |
| Rê chuột (hover, parallax) | Không thấy parallax theo con trỏ: đứng yên ở (150, 120) và (900, 700) cho hai ảnh khác nhau chỉ ở mức trôi tự thân. Model tự trôi rất chậm (xoay và chao nhẹ) khi không ai chạm |
| Kéo để xoay | Có. Kéo ngang 400 px làm tàu quay khoảng 90° (từ nhìn ngang sang nhìn gần mũi tàu). Canvas nhận `pointerdown`, `pointermove`, `pointerup` |
| Quán tính và lò xo | Sau khi thả, model **không** đứng ở góc vừa kéo: trong khoảng 1 s nó quay về tư thế mặc định (nhìn ngang) theo đường giảm tốc rồi tiếp tục trôi tự thân. Cảm giác là lò xo có giảm chấn, không có quán tính văng tiếp |
| Click, chọn | Không có điểm chọn trên model; chọn model bằng nút trước/sau và thanh tiến trình bên phải |
| Gắn với cuộn | Không: lăn chuột trên canvas vẫn cuộn trang (đo: sự kiện `wheel` tới canvas, `scrollY` tăng 200 px). Không chiếm cuộn |
| Con trỏ | `cursor: grab` trên canvas. Không đo được việc đổi sang `grabbing` trong lúc giữ |
| Cảm ứng | `touch-action: auto` trên canvas, nên vuốt dọc vẫn cuộn trang; chưa kiểm được kéo xoay bằng ngón tay |
| Easing | Quay về tư thế mặc định theo kiểu giảm tốc mượt (ease-out), không nảy |

**Học gì:** model là thứ duy nhất phản hồi chuột, phản hồi bằng cách cho xoay xem và tự về tư thế đẹp; không chiếm cuộn,
không parallax trang trí. **Khác của Chisa:** chúng ta thêm quán tính ngắn (giảm chấn 0,92 mỗi khung) để cảm giác cầm vật
thật, nhưng vẫn quay về sau 2,5 s đứng yên; thêm bàn phím và đường cho giảm chuyển động mà Endfield không có; parallax
chỉ có ở khung chỉ hero và gắn với ý nghĩa (nút thắt nghiêng về phía người dùng), không phải trang trí (spec mục 10.5).

## 16. Xoay, đổi model bằng hạt và sidebar của Endfield (đo 2026-12-26, vòng 5)

Nguồn: video khảo sát từ 0:40 (tách khung 30 khung/giây, không thưa hơn 15; bảng khung và đường cong độ sáng nằm ở
scratchpad của phiên, không đưa vào repo), cộng DOM trực tiếp của trang ở 1600 px cho sidebar (chỉ đọc style tính toán).

### 16.1 Xoay model

| Đại lượng | Đo được | Áp dụng (spec 10.8) |
|---|---|---|
| Kéo nhanh | Tới khoảng 30° mỗi khung 15 fps; model bám tay, không trễ thấy được | Bám tay, làm mượt 18/s để khỏi giật theo từng sự kiện |
| Sau khi thả | Giảm tốc và dừng trong khoảng 0,4–0,6 s | Quán tính × 0,92 mỗi khung 60 Hz (dừng khoảng 0,5 s) |
| Về tư thế | Trang trực tiếp: tự về tư thế đẹp trong khoảng 1 s, không vọt quá | Đứng yên 1,2 s, lò xo tới hạn ω = 7/s |
| Tự xoay khi rảnh | Rất chậm (ước ≤ 6°/s; khó tách khỏi thao tác kéo trong video) | Không tự xoay (luật 10.1: chuyển động phải do người hoặc dữ liệu) |
| Camera | Cố định trong mọi lần đổi model | Cố định |

### 16.2 Đổi model bằng đám mây hạt

Ba lần đổi được đo: Dijiang → Ankhor (khoảng 45 s), Ankhor → AIC (51,4–53 s), Landbreaker → Dijiang (71,27–73,2 s).

| Pha | Đo được |
|---|---|
| Tan | Model cũ tan **từ dưới lên**, khoảng 5 % hạt ngả vàng ấm (209, 208, 147), khoảng 0,45 s (71,27–71,73) |
| Mưa | Hạt mới rơi từ trên thành **vệt dọc mảnh** (1 px, alpha thấp), dựng hình **từ dưới lên** (so le theo độ cao), khoảng 1,3 s; vệt dài nhất ở 71,6 s |
| Đỉnh sáng | 72,13–72,5 s sáng gấp khoảng 2 lần lúc nghỉ: dấu hiệu **cộng dồn** (blend cộng), không phải bloom |
| Lắng | Năng lượng chuyển động giữa hai khung giảm một nửa mỗi khoảng 0,35 s (155 → 40 trong 72,2–73,2 s): ease-out |
| Tổng | 1,7–2,0 s |

Vì sao trông "đắt": hạt tròn mềm 4–6 px video (2–3 px CSS), gần trắng (213, 214, 211); mật độ cao và **dồn lên cạnh** nên
hình đọc như khung dây; độ sáng giảm theo chiều sâu; nền xanh than gần đen (8, 8, 16) sáng dần lên (27, 30, 45) ở góc
trên trái (vignette); không thấy bloom hậu kỳ hay quầng sáng. Chúng ta giữ cộng dồn, dồn cạnh, sáng theo chiều sâu, hạt
mềm; đổi vàng thành đỏ Chisa; bỏ vignette (NM12).

### 16.3 Sidebar mở khi rê (1:53)

| Đại lượng | Đo được (DOM 1600 px + video 120 fps) |
|---|---|
| Khung | Vùng chứa giữ 75 px; từng mục rộng 75 → 225 px **phủ lên** nội dung (nội dung không dịch) |
| Kích hoạt | `mouseenter` trên vùng chứa, không trễ |
| Bề rộng | `width .3s ease`, `transform .3s ease` |
| Nhãn | `opacity .2s ease` + `transform .3s ease` từ `translateX(-11.3px)` về 0; **không so le** (mọi `transition-delay` 0) |
| Mục hiện tại | Lớp nền #E6E6E6 210 × 50 px, đổi chỗ bằng `transform/height/width .3s` |
| Icon | `color .2s` |
| Video | Mở đạt khoảng 95 % trong khoảng 100 ms (0 → 60 % trong 33 ms); đóng còn 25 % sau 33 ms, đuôi tới khoảng 230 ms |
| Màn ≤ 1248 px | Đổi sang menu ngăn kéo (`transform .3s`) |

Áp dụng ở spec 6.7: giữ số đo thời gian và kiểu phủ; thêm mở bằng focus bàn phím, Esc, trễ đóng 150 ms; bỏ nền xám mục
hiện tại (NM1), giữ vạch đỏ.

## 17. Ultimate của Chisa (chisa_ultimate.mp4): nhịp cắt không gian

Nguồn: `H:/Downloads/Chisa_Frontend_Assets/chisa_ultimate.mp4`, xem từng khung (không commit).

| Nhịp | Thời điểm | Quan sát |
|---|---|---|
| Chỉ căng | 6–9 s | các sợi đỏ thẳng dần, cắt chéo khung |
| Xoắn vàng khoá | 9–13 s | xoắn ốc tỉ lệ vàng, vòng ngắm; ánh tím |
| Chớp trắng | 13,2–13,9 s | độ sáng Y 150→231, rồi cắt cứng 14,47 s |
| Đường hầm | từ 14,5 s | 12–14 lớp ngũ giác, mỗi lớp xoắn 8–10°, cả khối quay 10–15°/s |
| Nhát chém | ~23,2 s | cung trăng −20°, chớp 2 khung Y 95→194→76 |
| Vỡ mảnh | từ 23,8 s | mảnh tam giác bay ra |
| Trăng khuyết | 25,3–27,5 s | |

Web không chép chớp trắng toàn màn (WCAG 2.3.1): nhát chém chỉ sáng ở lõi 4 px.

### 17.6 Màu lớp theo độ sâu (đo 26/12)

Lấy mẫu điểm sáng nhất (top 2 %) ở mép và mặt lớp, khung 15 s và 17 s (640 px):

| Vùng | Mẫu đo | Token web |
|---|---|---|
| Lớp ngoài | #B52E00, #FED0C1 (lõi đỏ cam cháy sáng) | `--cut-layer-outer` #FF3B53 (đỏ Chisa) |
| Lớp giữa | #74385E, #821A22 → #4F3B71 | `--cut-layer-mid` #A23C8C |
| Lớp trong | #5257A0, #1D5FBE, #2E2652 | `--cut-layer-inner` #5A5FD0 |
| Lõi, quầng mắt xoắn | #FDFCFA lõi, quầng #FEA7DB → #AC65A8 → #563774 | `--cut-core` #E4DCFF |

Điểm đổi màu bắt đầu ở khoảng giữa độ sâu: web dùng `DEPTH_SHIFT = [0.45, 0.8]` (đỏ giữ tới 45 % độ sâu, tới 80 % thì
thành xanh tím). Pha trộn trong OKLab để không qua nâu xám. Chỉ đỏ của web giữ đỏ (sợi chỉ, nhát chém Kumokiri);
mảnh vỡ lấy màu của lớp chúng vỡ ra. Câu hỏi Q31 (tím có trái P1 không) vẫn mở; tím chỉ nằm trong sân khấu tối.

## 18. Video nền và âm thanh của Endfield

- BGM là file riêng `_next/static/media/sound/bgm.3ce37f.mp3`, phát qua WebAudio, không có thẻ `<audio>`.
- `localStorage['ef-official-sound-control'] = {"state":{"enabled":true},"version":0}`: bật tiếng mặc định, nhớ lựa chọn.
- Nút loa ở rail trái, nhãn "Sound: On"; trạng thái `Header_mute` / `Header_active`.
- Mục Information: video `muted loop`, `object-fit: cover`, đặt lệch trái; lớp `::after`
  `linear-gradient(rgba(0,0,0,0) 40%, #000 90%), linear-gradient(270deg, rgba(0,0,0,0) 50%, #000 90%)` trên nền
  `rgba(0,0,0,.2)`; ở 375 px đổi sang 40 %→80 % và 270deg 50 %→85 % (.6) →(.8). Video thứ hai tạm dừng khi ra khỏi màn.
- Lần đo sau (điều phối viên): `bottom: 172px`, lớp `fadeOut`, một `::after` với `rgba(0,0,0,0.2)` và
  `linear-gradient(rgba(0,0,0,0) 40%, #000 80%), linear-gradient(270deg, rgba(0,0,0,0) 50%, rgba(0,0,0,.6) 85%, rgba(0,0,0,.8))`;
  không vignette tròn, không blur, không mask, không lớp nhân đôi; nguồn 2578×1080.
  **Đã đo, không dùng: Sếp chọn vignette cũ của mình (26/12/2026).**
- Trang Media `/en-us/video` chỉ là danh sách video, không có video nền.

## 16.7 Bổ sung vòng 6: tự xoay khi rảnh

Mô hình Endfield tiếp tục quay chậm khi không ai chạm (≤ 6°/s quanh trục đứng). Web dùng 6°/s, chiều cố định ngược kim
đồng hồ nhìn từ trên (mặt trước đi từ trái sang phải), cùng chiều với xoáy khi đổi model.

## 19. Bố cục trang Giới thiệu: nghiên cứu và ba phương án (26/12)

Sếp nhận xét trang Giới thiệu lệch trái: cả bốn phần đều đặt hình bên trái, chữ bên phải, nên trang nặng một bên và
đơn điệu. Mục này gom nguyên tắc từ nguồn có kiểm chứng, đề xuất ba hệ bố cục và ghi khuyến nghị. Bản dựng thử:
`prototype/about.html?layout=A|B|C`; không có tham số thì giữ bố cục hiện tại.

### 19.1 Nguồn và điều rút ra

| Nguồn | Phát hiện | Áp dụng cho Chisa |
|---|---|---|
| Flaherty, "Zigzag Image–Text Layouts Make Scanning Less Efficient", NN/g 2017 | Ảnh mang thông tin được nhìn dù bố cục thẳng hay zigzag; ảnh trang trí trong zigzag khó bỏ qua và làm mắt vấp | Chỉ đổi phía khi mỗi sân khấu **là** nội dung (3D tương tác, không trang trí). Không zigzag cho khối chữ thuần |
| Pernice, "F-Shaped Pattern of Reading on the Web", NN/g 2017 | Chữ không có tín hiệu định dạng bị đọc theo hình F, nội dung bên phải bị bỏ sót | Tiêu đề lớn và nhãn phải nằm ở mép trái hoặc ngay trên chủ thể; cột phải chỉ chứa chi tiết, không chứa điều quan trọng nhất |
| Pernice, "Text Scanning Patterns: Eyetracking Evidence", NN/g 2019 | Quét kiểu "bánh tầng" (đọc tiêu đề và tiêu đề phụ) hiệu quả nhất | Mỗi sân khấu có đúng một tiêu đề lớn + một nhãn nhỏ; giữ hệ tiêu đề Section/Step hiện có |
| Butterick, *Practical Typography*, "Line length" | 45–90 ký tự mỗi dòng | Cột chữ giữ `max-inline-size` 36–52ch; chữ căn giữa chỉ dùng cho câu ngắn (≤ 3 dòng) |
| WCAG 2.2: 1.4.10 Reflow, 1.4.8 Visual Presentation | Không cuộn hai chiều ở 320 px; dòng ≤ 80 ký tự | Mọi phương án về một cột trên điện thoại; không phương án nào đổi thứ tự đọc DOM |
| Endfield (mục 2, 12 ở trên, đo trực tiếp) | Bất đối xứng 40/60, mỗi section là một "phòng" có ranh giới mạnh | Giữ ranh giới section; nhưng Endfield **đổi phía** giữa các khu (Cán viên chữ trái, Truyền sử 3D giữa vòng tròn), không lặp một phía |
| Trang sản phẩm Apple, trang chủ HoYoverse và Wuthering Waves (khảo sát chung, chưa đo bằng công cụ) | Nhịp: một khoảnh khắc căn giữa tràn màn hình, xen các đoạn chia đôi đổi phía, và câu nhấn lớn làm điểm nghỉ | Dùng làm khung cho phương án A và C |

Nguyên tắc rút gọn:

1. **Cân trọng lượng thị giác theo trang, không theo từng section.** Một section lệch là bình thường (bất đối xứng tạo
   lực); bốn section lệch cùng phía thì cả trang nghiêng.
2. **Nhịp bằng biến thể có quy luật.** Đổi neo (trái, phải, giữa) theo thứ tự đoán được; ít nhất một khoảnh khắc căn giữa
   tràn màn hình làm cao trào.
3. **Một tiêu điểm mỗi khung nhìn.** Chủ thể 3D đặt gần điểm một phần ba hoặc chính giữa; chữ không chồng lên mặt hay
   tâm chủ thể. Ánh đỏ `--stage-bg` đặt **phía sau chủ thể**, không phía sau chữ.
4. **Chữ quan trọng ở mép trái hoặc trên chủ thể; chi tiết ở cột phải.** Đúng với dữ liệu F-pattern.
5. **Điện thoại: một cột, thứ tự DOM.** Bố cục desktop chỉ đổi vị trí bằng CSS grid, không đổi thứ tự đọc.

### 19.2 Ba hệ bố cục

Ký hiệu neo: T (chủ thể trái), P (phải), G (giữa), TB (tràn màn hình). Lưới 12 cột, lề `--page-margin` giữ nguyên.

| Section | Hiện tại | A: đổi neo, kết ở giữa | B: chủ thể luôn giữa | C: nhịp biên tập |
|---|---|---|---|---|
| Mở đầu | Chữ cột 1–7, mục lục 9–12 | Giữ nguyên | Căn giữa cột 3–10, mục lục thành hàng ngang | Tiêu đề rộng cột 1–10, mục lục thành 4 cột ngang |
| Trí nhớ | Sân khấu T (1–8), bước 9–12 | Giữ T | TB, vết cắt giữa (0,5), bước đè cột 10–12 | TB, vết cắt lệch phải (0,66), bước đè cột 1–4 |
| Dấu ấn | Sân khấu T (1–8), chữ 9–12 | **Lật P**: chữ 1–4, sân khấu 5–12 cắt chéo mép trái | TB, kéo ở giữa, chữ đè cột 10–12 | **Câu nhấn** lớn tràn ngang, rồi sân khấu TB bên dưới |
| Cảm xúc | Chisa ở 0,37, cột tin 9–12 | **G**: Chisa 0,5, tiêu đề trên trái, cột tin dưới phải (đường chéo Z) | G: Chisa 0,5, tiêu đề trái, cột tin 10–12 | **Lật P**: Chisa 0,64, cột tin trái dưới, nút đặt lại phải |
| Góc ánh đỏ | Dưới trái mọi nơi | Trí nhớ dưới trái, Dấu ấn dưới phải, Cảm xúc dưới giữa | Dưới giữa mọi sân khấu | Trí nhớ dưới phải, Dấu ấn trên giữa, Cảm xúc dưới phải |
| Vòng sóng | Tâm 0,37 | Tâm 0,5, `min(84svh, 46vw)` | Tâm 0,5, `min(80svh, 44vw)` | Tâm 0,64 |
| Chuyển section | Viền 1 px | Viền 1 px; cạnh chéo đổi phía theo sân khấu | Viền 1 px; các sân khấu nối liền nhau | Viền 1 px; câu nhấn làm khoảng nghỉ trước Dấu ấn |
| Điện thoại | Một cột | Như hiện tại | Mở đầu căn giữa, còn lại như hiện tại | Mục lục 2×2; câu nhấn đứng trước sân khấu Dấu ấn |

Kỹ thuật: góc ánh sáng là biến `--glow-at` / `--cool-at` (mặc định `0% 100%` / `100% 0%`), `--stage-bg` được tính lại
trên từng `.stage-light` nên mỗi section đặt góc riêng mà không thêm gradient mới. Tâm vết cắt Trí nhớ đọc theo bố cục khi
khởi tạo (`cutCenter()`), tâm Chisa và vòng sóng theo `--emo-anchor`.

Ảnh chụp (1440 × 900, mỗi section một ảnh; 375 gộp 2–3 khung):
`screens/layout-{A,B,C}-{intro,memory,marks,emotion}-1440.jpg`, `screens/layout-{A,B,C}-375.jpg`.

### 19.3 Đánh giá

| Tiêu chí | A | B | C |
|---|---|---|---|
| Cân trái phải cả trang | Tốt: T, P, G | Tốt nhất về đối xứng, nhưng tĩnh | Tốt: rộng, TB-trái, câu nhấn, P |
| Nhịp và biến thể | Rõ, đoán được | Yếu: ba sân khấu giống nhau, mất nhịp | Mạnh nhất, nhưng nhiều kiểu nhất phải bảo trì |
| Chữ đọc được | Tốt: chữ không đè canvas | Kém hơn: bước Trí nhớ và chữ Dấu ấn đè lên hình động | Bước Trí nhớ đè lên vết cắt (đọc được nhưng nhiễu) |
| F-pattern | Tiêu đề luôn trái hoặc trên chủ thể | Tiêu đề trái, chi tiết phải: khớp | Câu nhấn trái; cột tin Cảm xúc ở trái: khớp |
| Rủi ro NM | Thấp | NM15 (vùng trống) mất ở sân khấu TB | Thấp; câu nhấn lớn cần giữ đúng một lần |
| Điện thoại | Như hiện tại | Như hiện tại | Đổi thứ tự hiển thị Dấu ấn (CSS), DOM giữ nguyên |
| Công sức chuyển sang app | Ít nhất | Trung bình (lớp đè chữ) | Nhiều nhất |

### 19.4 Khuyến nghị: A, mượn một nét của C

Chọn **A**. Lý do:

1. Sửa đúng lỗi Sếp nêu (lệch trái, đơn điệu) bằng nhịp T → P → G mà không đè chữ lên canvas, nên giữ được độ dễ đọc đã đo
   ở vòng 8.
2. Khớp dữ liệu NN/g: mỗi lần đổi phía đều là một sân khấu mang thông tin (3D tương tác), không phải ảnh trang trí, nên
   zigzag không gây vấp; tiêu đề vẫn ở trái hoặc ngay trên chủ thể.
3. Cảm xúc được đặt giữa làm cao trào ở cuối trang, giống khu Truyền sử của Endfield, và vòng sóng có tâm đối xứng nên
   đọc rõ nhất.
4. Ít thay đổi nhất khi chuyển sang app thật; điện thoại không đổi.

Đánh đổi: phần mở đầu và Trí nhớ vẫn trái; nếu Sếp muốn mở đầu mạnh hơn, mượn phần mở đầu rộng của C (tiêu đề cột 1–10,
mục lục 4 cột ngang) mà không đổi phần còn lại. Không khuyến nghị B: ba sân khấu tràn màn hình giống nhau làm mất nhịp, và
chữ đè lên hình động khó đạt tương phản ổn định.

Chờ Sếp chọn; mặc định vẫn là bố cục hiện tại.

## 20. Dấu ấn: trưng bày một vật thể (27/12)

Sếp nhận xét Dấu ấn vẫn "phèn". Lỗi đo trên bản hiện tại (1440 và 2000):

- Hai mảng nền (trang đen bên trái, sân khấu bên phải) nối bằng một mép chéo không mang nghĩa gì.
- Cột chữ trái nhỏ và trôi; mép trái không thẳng hàng (câu giới thiệu x ≈ 230, công tắc x ≈ 130 ở 2000).
- Tiêu đề, bộ đổi mô hình và "Kéo để xoay" dồn vào góc trên của sân khấu.
- Chủ thể lệch hẳn sang phải, giữa khung trống; không có cảm giác trưng bày.
- Chấm đỏ lạc gần đáy sân khấu: không phải phần tử DOM (điểm đó chỉ có canvas hạt). Nguyên nhân gần như chắc chắn là
  mũi lưỡi Kumokiri (điểm hạt tô đỏ). Ở cỡ 1,9 và một số góc tự xoay (yaw 0,5–1,9), lưỡi dưới quét quá đáy sân khấu và
  mép chéo, nên chỉ còn một mẩu đỏ ở mép. Đã tái hiện lưỡi chạm đáy ở yaw 0,5 và tràn ra ngoài ở 1,3–1,9; chưa tái hiện
  đúng toạ độ (817, 1030) của ảnh Sếp.

### 20.1 Nguồn và điều rút ra

| Nguồn | Phát hiện | Áp dụng |
|---|---|---|
| Endfield (mục 2, 12, 16 ở trên, đo trực tiếp) | Vật thể hạt đặt giữa một nền liền, không chia mảng; chữ là nhãn nhỏ bám mép lưới | Một nền liền cho cả section; chữ bám cột lưới, không nổi trôi |
| NN/g, "Product photos on listing pages" (nngroup.com/articles/product-photos-listing-pages) | Ảnh lớn chỉ có ích khi cho thấy chi tiết; ảnh to mà xa vẫn không giúp | Cỡ vật thể đủ lớn để thấy chốt, lưỡi, tua; không phóng đến mức tràn khung |
| Baymard, "Ensure sufficient image resolution and zoom" (baymard.com) | Người dùng cần phóng và xoay để xem chi tiết; thiếu cử chỉ chạm là lỗi phổ biến trên điện thoại | Giữ kéo để xoay và cử chỉ hợp tác; nút và nhãn điều khiển nằm sát vật thể |
| ConversionXL, "Product image size and value" (conversionxl.com/research-study/product-image-size-value) | Với sản phẩm thiên về thiết kế, ảnh nhỏ hơn cùng nhiều khoảng trống được đánh giá cao hơn | Vật thể chiếm khoảng 45–55 % chiều cao sân khấu và có khoảng thở, không lấp kín |
| Trang hiện vật bảo tàng (Cleveland Museum of Art "Collection Online"; Art Institute of Chicago "In the round"; Smithsonian 3D) | Mỗi hiện vật một trang: vật thể là tâm, nhãn (tên, chi tiết) đứng thành một khối cạnh hoặc dưới, công cụ xem ngay cạnh | Phương án 2 (tủ kính) và hàng chú thích của phương án 1 |
| Trang sản phẩm Apple, trang nhân vật HoYoverse và Wuthering Waves (khảo sát chung, **chưa đo bằng công cụ**) | Khoảnh khắc trưng bày căn giữa trên nền liền; trang nhân vật dùng tên rất lớn phía sau chủ thể | Phương án 1 và phương án 3 |

Không đo được: kích thước và toạ độ trên trang Apple, HoYoverse, Wuthering Waves (chỉ nhìn, không có số đo). Ba nguồn
bảo tàng chỉ cho biết cấu trúc trang, không cho số đo bố cục.

Nguyên tắc rút ra:

1. Một nền liền cho cả section. Ánh đỏ `--stage-bg` đặt dưới chủ thể.
2. Sân khấu chính là lưới 12 cột: tiêu đề, bộ đổi mô hình, câu giới thiệu và công tắc cùng chung mép cột.
3. Vật thể là tiêu điểm duy nhất, và cả vòng xoay nằm gọn trong khung (cỡ hạt theo từng bố cục, `--marks-scale`).
4. Chữ chỉ dùng nội dung đã duyệt: câu giới thiệu hiện có, tên vật, "Vị trí: Bắp tay phải". Không thêm lore.

### 20.2 Ba phương án (`about.html?marks=1|2|3`, không tham số là bản hiện tại)

| | 1 Phòng trưng bày | 2 Tủ kính | 3 Áp phích tên |
|---|---|---|---|
| Chủ thể | Giữa, cỡ 1,65 | Cột 1–8, cỡ 1,62 | Giữa, cỡ 1,65, đè lên tên vật |
| Tiêu đề | Trên trái | Đầu cột nhãn 9–12 | Trên trái |
| Bộ đổi mô hình | Giữa hàng chú thích dưới | Dưới tiêu đề, cùng cột | Trên phải |
| Câu giới thiệu | Dưới trái, cột 1–4 | Cột 9–12, ngăn bằng một đường mảnh | Dưới trái, cột 1–5 |
| Hạt / Kim loại, Vị trí | Dưới phải | Cuối cột nhãn | Dưới phải |
| Ánh đỏ | Dưới giữa | Dưới cột chủ thể (34 %) | Dưới giữa |
| Điện thoại | Một cột: tiêu đề, bộ đổi, vật thể (50svh), câu, công tắc (chung cho cả ba) | như 1 | như 1, thêm tên rỗng sau vật |

Đã cân nhắc và bỏ: chú thích có đường dẫn chỉ vào từng bộ phận. Cách này cần chiếu toạ độ 3D theo góc xoay, và tên bộ
phận chưa có trong canon, nên dễ thành lore bịa.

Ảnh chụp:
- 1440: `screens/about-marks-{1,2,3}-1440.jpg`, `screens/about-marks-2-tacet-1440.jpg`
- 2000 (thu nhỏ vừa khung): `screens/about-marks-{1,2,3}-2000.jpg`
- 375: `screens/about-marks-1-2-375.jpg`, `screens/about-marks-3-375.jpg`

### 20.3 Đánh giá và khuyến nghị

| Tiêu chí | 1 | 2 | 3 |
|---|---|---|---|
| Sửa hai mảng nền, mép trái lệch | Có | Có | Có |
| Trọng tâm khung | Giữa | Giữa trái, cân với cột nhãn | Giữa |
| Nhịp trang (Trí nhớ trái, Cảm xúc phải) | T → G → P, rõ nhất | T → T → P, lặp Trí nhớ | T → G → P |
| Chữ dễ đọc | Ba khối nhỏ ở mép dưới | Tốt nhất: một khối liền | Như 1 |
| Rủi ro AI slop | Thấp | Thấp | Chữ rỗng khổng lồ là motif phổ biến |
| Cảm giác trưng bày | Mạnh | Trung bình (giống trang hiện vật) | Mạnh nhất nhưng ồn |

**Khuyến nghị: phương án 1.** Nó cho trang đúng một khoảnh khắc căn giữa (nguyên tắc 19.1 mục 2), tách hai section liền
nhau cùng đặt chủ thể bên phải mà vòng 9 đã ghi là điểm yếu, và mọi chữ bám mép lưới. Phương án 2 là lựa chọn dự phòng
nếu Sếp muốn chữ tập trung một khối.

**Quyết định (Sếp, 27/12): phương án 2 Tủ kính.** Đây là bố cục mặc định của `about.html`; `?marks=1`, `?marks=3` và
`?marks=0` (bản vòng 9) vẫn mở được để so sánh. Ảnh bản mặc định: `screens/about-marks-default-{1440,2000,375}.jpg`.
Cùng ngày Dấu ấn có thêm màn mở đầu gom bụi thành model (spec 10.12).
