# Tài liệu công nghệ: giao diện web Chisa, bản làm lại

Ngày: 2026-12-26. Trạng thái: vòng 3 và 4 đã duyệt; **vòng 5 (2.12 sân khấu hạt, rail mở rộng) chờ Sếp duyệt** (giai đoạn 1). Đi kèm [spec.md](spec.md).
Nguồn quy tắc: SRS v2 §14 (STD-JS-001 TypeScript cho code mới, STD-JS-002 không bí mật ở frontend), CONTRIBUTING,
[ai-slop-guide.md](ai-slop-guide.md).

Vòng 2 đổi so với vòng 1: app từ một màn chat thành **website nhiều trang** (cần router và registry, mục 2.9 và 4);
3D từ "WebGL2 tự viết, 2 cảnh" thành **OGL ở runtime + three.js chỉ lúc build, 7 cảnh nạp lười** (mục 2.6); ngân sách
tính **theo route** (mục 3); kế hoạch WP thêm khung site, Trang chủ, Giới thiệu, Discord (mục 8).

## 1. Hiện trạng đo được

| Hạng mục | Giá trị (build `vite build` trên `HBC` b42733b) |
|---|---|
| JS ban đầu | `index.js` 439,5 kB, **142,2 kB gzip** |
| CSS | `index.css` 266,1 kB, **37,9 kB gzip** (phần lớn là Bootstrap, import hai lần) |
| Admin | `AdminConsole.js` 15,9 kB, 5,4 kB gzip (đã lazy) |
| Font | Inter 5 độ đậm từ Google Fonts qua `@import` (chặn render, gửi IP người dùng sang Google) |
| Ảnh màn đầu | `dance_chisa.gif` 5,4 MB (logo + mỗi tin nhắn), `chisa_drink.gif` 2,6 MB |
| `public/` | 34,8 MB, 14 tệp; 8 ảnh không được tham chiếu (18,6 MB, danh sách ở spec Q16); tất cả tải công khai được. Sếp chọn "Chưa xoá": UI mới chỉ ngừng tham chiếu, không xoá tệp |
| Định tuyến | Không có router; `main.jsx` dò `/admin` bằng regex trên `location.pathname` |
| Cấu trúc | `App.jsx` 1 129 dòng chứa sidebar, chat, cảm xúc, lịch sử, `/clear`; `index.css` 1 001 dòng |
| Test | `node --test` cho lớp dữ liệu (`adminApi`, `authUi`, `chatV2`, `citationsV2`, `config`, `identityUi`, `memoryApi`, `turnstile`) |

Lớp dữ liệu (`chatV2.js`, `auth.js`, `turnstile.js`, `memoryApi.js`, `adminApi.js`, `config.js`, `chat/citations.js`,
`chat/steps.js`) đã tách khỏi UI và có test. **Bản làm lại giữ nguyên lớp này**; chỉ thay lớp hiển thị và thêm lớp
định tuyến.

## 2. Quyết định stack

### 2.1 Giữ

| Thành phần | Lý do |
|---|---|
| **React 19 + Vite 7** | Đang chạy tốt, lớp dữ liệu và test gắn với nó. Website vẫn là SPA sau Caddy (đã có `try_files … /index.html`); không cần SSR vì không phụ thuộc SEO và mọi trang đều đọc phiên ở client |
| **react-markdown** | Đang render câu trả lời và plugin `rehypeCitations` |
| **lucide-react** | Icon một nét, tree-shake theo icon; giữ cho icon thao tác và trạng thái, và là phương án thay khi thiếu icon game (spec 10.7) |
| **axios** | Lớp dữ liệu đang dùng; không đụng (stream SSE đã dùng `fetch`) |
| **`node --test`** | Test hiện có; thêm test cho logic mới cùng kiểu |

### 2.2 Bỏ

| Thành phần | Lý do | Thay bằng |
|---|---|---|
| **Bootstrap 5** (CSS, import hai lần) | Khoảng 30 kB gzip CSS, không theme, kéo palette framework (T3) | CSS tự viết theo token |
| Google Fonts `@import` | Chặn render, gửi IP ra ngoài, CSP phải mở `fonts.googleapis.com` | `@fontsource` tự host |
| `App.css`, `vite.svg`, `react.svg` | Chết | Xoá `App.css` và `src/assets/react.svg`; `public/vite.svg` chỉ ngừng tham chiếu (Q16: không xoá tệp trong `public/`) |
| GIF làm avatar/logo | 5,4 MB, chuyển động vô hạn (A1) | Dấu O8 (`ChisaMark`, SVG nội tuyến) tới khi Sếp gửi ảnh; sau đó WebP tĩnh ≤ 20 kB |

### 2.3 TypeScript

Q13 đã duyệt. `typescript` + `tsconfig.json` với `allowJs: true`, `checkJs: false`, `strict: true` cho `.ts/.tsx`.
Component, module, registry mới viết bằng `.tsx`/`.ts`; lớp dữ liệu `.js` giữ nguyên, thêm `.d.ts` mỏng khi cần. Kiểm
kiểu bằng `tsc --noEmit` (`npm run typecheck`). `node --test` chạy `.ts` bằng `--experimental-strip-types` (Node 22.6+;
máy dev đang Node 24).

### 2.4 CSS

- **CSS thuần + CSS Modules** (Vite hỗ trợ sẵn). Một `Component.module.css` cạnh mỗi component.
- **Token** ở `src/styles/tokens.css` (hai khối `:root` / `[data-theme="dark"]`, chế độ "Hệ thống" theo
  `prefers-color-scheme`). Prototype `docs/design/ui-redesign/prototype/proto.css` là bản mẫu đã chạy được.
- **Hoa văn** ở `src/styles/ornaments.css`: các lớp `.o-thread`, `.o-stitch`, `.o-stitch--open`, `.o-cut-top`,
  `.o-ruler`, `.o-ruler--v`, `.o-hatch` (spec 2.5); component React (`Stitch`, `Ruler`, `CutEdge`…) chỉ là vỏ mỏng gắn
  lớp này.
- **Cascade layers** `@layer reset, tokens, base, ornaments, components, pages;`.
- Không Tailwind, không CSS-in-JS. `clip-path` cho góc vát và vết cắt; `@container` cho component co giãn theo cột.

### 2.5 Chuyển động

- **CSS transitions + `@keyframes` + Web Animations API**, không thư viện. Dàn dựng hero là 4 hoạt cảnh CSS có
  `animation-delay` (prototype `home.html`).
- Cảnh cuộn: **IntersectionObserver** (dải giữa khung nhìn) đặt `step`, không `scroll` listener. Không dùng CSS
  scroll-driven animations (`animation-timeline`) cho nội dung quan trọng vì Firefox chưa bật mặc định; được dùng như
  trang trí phụ có fallback (thanh tiến độ cuộn mobile).
- `<dialog>` có chuyển động bằng `@starting-style` + `transition-behavior: allow-discrete`; trình duyệt cũ hiện tức thì.
- Hook `useReducedMotion()` cho chỗ JS cần biết (3D, cắt chỉ, dàn dựng).
- Loại: `motion` (15–35 kB gzip), `gsap` (giấy phép riêng, không OSI), `lenis` (cuộn mượt, trái A3).

### 2.6 3D

**Đo thật** (esbuild minify + gzip -9, `react` external, gói tải về `scratchpad`):

| Bundle | Min | Gzip | Giấy phép | Phát hành gần nhất |
|---|---|---|---|---|
| three 0.188, tối thiểu (`WebGLRenderer`, `Scene`, `PerspectiveCamera`, `Points`, `LineSegments`, `BufferGeometry`, `BufferAttribute`, `ShaderMaterial`, `Clock`) | 550,7 kB | **137,5 kB** | MIT | 2026 (liên tục) |
| three + `GLTFLoader` + `MeshSurfaceSampler` | 637 kB | **160,9 kB** | MIT | |
| ogl 1.0.11 core (`Renderer`, `Camera`, `Transform`, `Program`, `Mesh`, `Geometry`, `Vec3`, `Mat4`) | 47,6 kB | **13,7 kB** | Unlicense | 27/01/2025 |
| ogl + `GLTFLoader` | 71,5 kB | **21,0 kB** | Unlicense | |
| WebGL2 tự viết (ước lượng từ prototype `about.html`) | khoảng 6 kB | khoảng 3 kB | dự án | |

**Quyết định:**

- **Runtime: OGL** (13,7 kB gzip, một chunk dùng chung, nạp lười lần đầu có cảnh vào khung nhìn). Lý do đổi so với vòng 1
  ("tự viết"): vòng 2 có 7 cảnh, có camera xoay, có đường (`LINE_STRIP`) và điểm, có đổi kích thước, mất context; OGL đã
  giải quyết các việc đó với chi phí khoảng 10 kB hơn bản tự viết, và mã nguồn đủ nhỏ để đọc hết hoặc vendor nếu thư viện
  ngừng phát triển (OGL ít phát hành từ 01/2025, nhưng API ổn định, không phụ thuộc con).
- **three.js chỉ lúc build**, là `devDependency`, dùng trong `frontend/scripts/bake-points.mjs` (Node) để đọc model
  (GLTFLoader/OBJLoader) và lấy mẫu bề mặt (`MeshSurfaceSampler`) thành tệp `.bin`. Không bao giờ vào bundle.
- **Loại three.js ở runtime**: 137,5 kB gzip cho bản tối thiểu, gấp 10 lần ngân sách chunk 3D, trong khi các cảnh chỉ
  là điểm và đường.
- **Loại `@react-three/fiber`**: kéo three + reconciler.

**Module `src/scenes/`:**

```
scenes/
  capability.ts      # canUse3D(): WebGL2, reduced motion, saveData, deviceMemory, công tắc người dùng
  host.ts            # SceneHost: một OGL Renderer + một canvas cho cả app; mượn/nhả; webglcontextlost; DPR cap
  pointProgram.ts    # Program điểm vuông + đường, uniform màu từ token, alpha theo độ sâu
  loadPoints.ts      # đọc public/scenes/*.bin (header CHPT + Int16×3×n) → Float32Array
  orbit.ts           # xoay camera theo kéo (chỉ khi người dùng chủ động, giới hạn ±25°)
  tween.ts           # nội suy 400 ms rồi dừng vòng vẽ
  loom/  spool/  resonance/  book/  fork/  network/  shears/   # mỗi cảnh: geometry.ts + index.ts (lazy) + Fallback.tsx (SVG)
  SceneSlot.tsx      # giữ chỗ, Fallback trước, IntersectionObserver (lề 50 %), React.lazy cảnh, visibilitychange
  ScrollScene.tsx    # nhận step/progress từ ScrollSteps, gọi scene.setStep()
```

- Mỗi cảnh export cùng một giao diện: `create(host, { theme, reducedMotion }) → { setStep(n), setData(d), resize(),
  dispose() }`. Section không biết OGL tồn tại.
- Định dạng `.bin`: header 16 byte (magic `CHPT`, version, số điểm, hệ số lượng tử), rồi `Int16 × 3 × n`. Script không
  chạy trong build; kết quả commit vào `public/scenes/` (mỗi tệp ≤ 64 kB).
- Hiệu năng: DPR cắt ở 1,5 (1 khi `hardwareConcurrency ≤ 4`); ba bậc số điểm 12 000 / 6 000 / 3 000, hạ bậc nếu 30 khung
  liên tiếp > 33 ms, dưới bậc thấp nhất thì SVG; chỉ vẽ khi có thay đổi; dừng khi ra khỏi màn hình hoặc tab ẩn.

### 2.7 Font

| Gói | Phiên bản | Giấy phép | Tệp dùng | Kích thước thật (prototype) |
|---|---|---|---|---|
| `@fontsource/be-vietnam-pro` | 6.0.0 | OFL-1.1 | 400, 600 × (`latin`, `vietnamese`; `latin-ext` khi cần) WOFF2 | đo: `latin` 20,6 / 21,4 kB, `vietnamese` 11,0 / 11,6 kB (400 / 600); trình duyệt chỉ tải subset cần (`unicode-range`) |
| `@fontsource/chakra-petch` | 6.0.0 | OFL-1.1 | 600, 700 × (`latin`, `vietnamese`) | đo: `latin` 9,4 / 9,3 kB, `vietnamese` 3,2 / 3,2 kB (600 / 700) |

Prototype đã tự host 8 tệp WOFF2 kèm giấy phép OFL trong `prototype/fonts/`. Bản thật import từng CSS subset của
`@fontsource`, preload Be Vietnam Pro 400 `vietnamese` + `latin` và Chakra Petch 700 `latin` (chữ hero) trong
`index.html`.

### 2.8 CSP

Bỏ Google Fonts cho phép **thu hẹp** CSP ở `deploy/caddy/Caddyfile`: xoá `https://fonts.googleapis.com` khỏi `style-src`
và `https://fonts.gstatic.com` khỏi `font-src`. WebGL và blob tải dữ liệu nằm trong `'self'`/`blob:` đã có. Tệp
`public/scenes/*.bin` tải bằng `fetch` cùng origin, không cần chỉ thị mới. Đổi CSP là PR riêng sau khi font tự host đã
lên.

**Mở thêm một chỉ thị (Sếp duyệt Q25, 2026-12-26):** `script-src` thêm `'wasm-unsafe-eval'` để bộ giải Draco
(WebAssembly) của `chisa_web.glb` chạy được. Ghi chú bảo mật:

- Chỉ thị này chỉ cho **biên dịch WebAssembly**; `eval`, `new Function`, `setTimeout(chuỗi)` của JS vẫn bị chặn (khác
  `'unsafe-eval'`). Script vẫn chỉ từ `'self'`, nên kẻ tấn công vẫn cần chèn được script trước mới tận dụng được WASM.
- Bộ giải là tệp tĩnh cùng origin (`/game-assets/draco/`, Apache-2.0, bản chính thức của Google), ghim phiên bản và ghi
  SHA-256 trong script triển khai; không tải từ CDN.
- Chỉ trang có 3D-8 mới nạp bộ giải; tệp điểm của sân khấu (2.12) không cần WASM.
- Đổi trong cùng PR với WP-UI-13 (lúc có model Chisa); trước đó CSP chưa cần mở. Kiểm bằng header thật của Caddy
  (`curl -I`), và một test e2e nạp GLB trong trình duyệt có CSP.

### 2.9 Định tuyến

**Đo thật** (esbuild minify + gzip -9, `react` external):

| Gói | Phiên bản | Giấy phép | Min | Gzip | Cập nhật | Ghi chú |
|---|---|---|---|---|---|---|
| **`wouter`** | 3.13.0 | Unlicense | 6,45 kB | **3,15 kB** | 30/09/2026 | Hook `useLocation`, `useRoute`, `<Switch>`, `<Route>`, `<Link>`; nested route qua `nest`; không phụ thuộc con ngoài `regexparam`, `mitt` |
| `react-router` | 8.5.5 | MIT | 102,8 kB | 34,4 kB | 16/12/2026 | Đầy đủ (data router, loader, action); phần lớn không dùng tới vì dữ liệu đã có lớp riêng |
| Tự viết trên History API | | | | khoảng 1 kB | | Phải tự lo `popstate`, link, khớp mẫu, scroll restore: viết lại thứ `wouter` đã có |

**Quyết định: `wouter` + registry tự viết** (mục 4.2). Lý do: website có 6 khu, route phẳng với vài tham số
(`:conversationId`, mục con tài khoản); không cần loader/action vì lớp dữ liệu đã tách và có test; tiết kiệm 31 kB gzip so
với react-router. Mọi chỗ gọi router đi qua `src/app/router/` (một lớp mỏng `navigate`, `useParams`, `Link`), nên đổi
sang react-router sau này chỉ sửa một thư mục.

- Đích của luồng xác thực đọc **trước** router (`features/auth-landing`), theo spec 6.6.
- Scroll: đổi route thì cuộn lên đầu, trừ khi có anchor (`#tri-nho`) thì cuộn tới section và focus tiêu đề; back/forward
  khôi phục vị trí đã lưu trong `history.state`.
- Tiêu đề tab: `"<label> – Chisa"` từ registry.
- Trang 404 phía client cho route không khớp; Caddy vẫn trả 200 `index.html` (SPA), chấp nhận vì không có SEO.

### 2.10 Asset từ game: manifest và phương án thay

Asset của Kuro Games (spec 10.6) không được commit. Chúng nằm ở `frontend/public/game-assets/` (trong `.gitignore`),
Vite chép nguyên vào `dist/game-assets/` khi build nếu thư mục có mặt; máy dev hay CI không có thư mục thì build vẫn chạy.

```
public/game-assets/            # không commit
  manifest.json                # do người triển khai tạo, liệt kê tệp có thật
  icons/{home,about,chat,discord,account,settings,admin,notice,signout,memory,export}.png
  tacet_mark.svg  tacet_mark.glb  tacet_mark.webp
  kumokiri.glb    kumokiri.webp
  chisa_web.glb   chisa_web.webp
  points/{kumokiri,tacet_mark,chisa}.bin   # điểm nướng sẵn cho sân khấu hạt (2.12)
  draco/                       # bộ giải Draco, chép cùng asset (xem 2.11)
  CREDITS.txt                  # ghi công tác giả model nếu có
```

```json
{ "version": 1, "icons": ["home", "about", "chat"], "tacetMark": { "svg": "tacet_mark.svg", "glb": null },
  "kumokiri": { "glb": "kumokiri.glb", "poster": "kumokiri.webp" }, "chisa": null }
```

- `src/assets/gameAssets.ts`: `loadManifest()` gọi `fetch('/game-assets/manifest.json')` **một lần** khi app khởi động
  (không chặn hiển thị), lỗi hoặc 404 thì trả manifest rỗng. Không thăm dò từng tệp (tránh hàng loạt 404 trong log
  Caddy). Kết quả để trong một store nhỏ (`useSyncExternalStore`), không vào React context lớn.
- `<GameIcon name="chat" fallback={MessageSquare} />`: có trong `manifest.icons` thì render `<span class="gicon">` với
  `mask-image` (tô `currentColor`, `aria-hidden`), không thì render icon lucide. Tên luôn ở nhãn của link hoặc nút.
- Cảnh 3D hỏi manifest trước khi nạp GLB: có `glb` thì nạp, không thì cảnh procedural (Kumokiri → kéo, Chisa → poster
  WebP hoặc `ChisaMark`). Tacet Mark: có SVG thì `<img>` có `alt=""` cạnh tên "Chisa", không thì dấu O8.
- Chân trang luôn có câu ghi công Kuro Games (spec 10.6), kể cả khi thiếu asset.
- Kiểm thử (`node --test`): manifest rỗng, manifest lỗi JSON, manifest thiếu khoá, icon lạ không có trong danh sách
  (bỏ qua). CI chạy không có `game-assets/`, nên mọi test UI tự động đi đường thay thế.
- CSP: cùng origin, không cần đổi `img-src`/`connect-src`. Bộ giải Draco là WebAssembly nên cần thêm
  `'wasm-unsafe-eval'` vào `script-src` (chỉ cho phép biên dịch WASM, không cho `eval` JS).

### 2.11 Tương tác con trỏ và nạp GLB với OGL

Không thêm thư viện nặng; tất cả dùng phần có sẵn của OGL 1.0.11.

- **Lớp bắt kéo** (`scenes/interaction.ts`): một `div` trong suốt phủ đúng vùng model, có `tabindex`, `role="img"`,
  nhãn động (spec 10.5). Canvas dùng chung vẫn `aria-hidden` và `pointer-events: none`. Lớp bắt kéo có
  `touch-action: pan-y`; sân khấu và trang giữ `auto`, nên vuốt bắt đầu ngoài model luôn cuộn trang.
- **Sự kiện**: `pointerdown` → `setPointerCapture`; `pointermove` chỉ ghi `dx/dy` vào ref; một vòng
  `requestAnimationFrame` đọc ref, cập nhật `yaw/pitch/velocity`, vẽ, rồi tự dừng khi đứng yên và đã về tư thế. Không
  `setState` trong lúc rê hay kéo. Hằng số (vòng 5, đo lại theo Endfield): `RAD_PER_PX = 0.008`, `FOLLOW = 18/s`
  (làm mượt góc kéo), `DAMPING = 0.92` mỗi khung 60 Hz (chuẩn hoá theo `dt`), `IDLE_MS = 1200`, lò xo tới hạn
  `SPRING = 7/s` thay `RETURN = 0.06`, `MAX_PITCH = 0.35`, `KEY_STEP = 15°`. Khi lò xo bắt đầu, vận tốc quán tính còn lại
  chuyển thành vận tốc ban đầu của lò xo.
- **Raycast**: `Raycast` của OGL (`castMouse(camera, mouseNDC)` rồi `intersectBounds(meshes)`) trên hộp bao của
  `blade_main`/`blade_secondary` để biết kéo là mở lưỡi hay xoay (Kumokiri), và trên 8 mesh dải vô hình (chỉ để bắt
  tia) của cuộn cộng hưởng để hiện tên chiều + giá trị. Chỉ raycast khi `pointermove` đã gộp theo khung, không raycast
  khi không rê trên canvas.
- **Khung chỉ hero**: một `pointermove` trên khối hero đặt `aim`; nút thắt nội suy tới `aim` (tối đa 28 px), sợi chỉ
  tính lại trong cùng lần vẽ; `pointerleave` đặt `aim = 0`. Bỏ qua khi `pointerType === 'touch'` hoặc giảm chuyển động.
- **Giảm chuyển động**: đọc `matchMedia('(prefers-reduced-motion: reduce)')` và nghe `change`; khi bật: không quán tính,
  không nội suy (gán thẳng), không parallax; xoay tay và bàn phím vẫn hoạt động.
- **GLB**: `GLTFLoader` của OGL (đã đo ở 2.6: +7,3 kB gzip so với core) đọc `kumokiri.glb`, `tacet_mark.glb`,
  `chisa_web.glb`; `GLTFSkin` + `GLTFAnimation` của OGL cho khung xương và tư thế của Chisa. Mesh được vẽ bằng
  `gl.POINTS` qua `pointProgram` (thêm thuộc tính skin cho Chisa) để giữ ngôn ngữ điểm và đường. Chisa nén Draco nên cần
  bộ giải: `draco_decoder.wasm` của Google (Apache-2.0, khoảng 280 kB theo tài liệu Draco, **chưa đo**), nạp lười chỉ
  khi có `chisa_web.glb` và vùng 3D-8 sắp hiện, phục vụ từ `game-assets/draco/` để không vào bundle. Nếu Sếp muốn tránh
  WASM: nhờ agent dựng 3D xuất bản không Draco, chỉ lượng tử hoá (`KHR_mesh_quantization`) và để Caddy nén br (câu Q25).
- **Không** dùng `OrbitControls` hay `three` ở runtime; vòng điều khiển trên dài khoảng 80 dòng.

Thực hành học từ plugin "Three.js Games and 3D Sites" (Sếp bật 2026-12-26): skill `threejs-website`/`threejs-game` chưa
hiện trong danh sách skill của phiên viết tài liệu này, nên chưa đọc được. Các điểm đã áp dụng ở trên là thực hành chung
về điều khiển, chạm, camera và kích thước (một canvas, DPR có trần, `touch-action` chỉ trên vùng tương tác,
`setPointerCapture`, vẽ theo nhu cầu). Ở WP-UI-7 agent dựng phải đọc hai skill đó và ghi vào PR điểm nào được áp dụng;
runtime vẫn là OGL, three.js vẫn chỉ lúc build.

Vòng 5: skill `threejs-website` vẫn chưa có trong danh sách skill của phiên này, nên chưa đọc được; sân khấu hạt (2.12)
theo cùng các thực hành trên.

### 2.12 Sân khấu hạt (spec 10.8)

**Nướng điểm (lúc build, không vào bundle).** Hai đường, cùng một định dạng đầu ra:

- Blender không giao diện (`blender -b --factory-startup --python sample_points.py -- in.glb out.bin 16000`): nhập GLB
  (đọc được Draco), lấy mẫu theo diện tích tam giác, cộng 1/3 số điểm trên cạnh sắc (góc gấp > 30° hoặc cạnh biên, qua
  `bmesh`), chuẩn hoá cạnh dài nhất = 2, đổi trục Z-up của Blender sang Y-up. Đã chạy với Blender 4.5 trên máy Sếp cho
  Kumokiri và Tacet Mark. Script nằm cùng `chisa_game_assets/_scripts/` (không commit, vì đi cùng asset).
- `frontend/scripts/bake-points.mjs` (three.js `MeshSurfaceSampler`, devDependency) cho cảnh procedural và máy không có
  Blender; phải cho ra cùng định dạng.

Định dạng `CHPT`: `"CHPT"` + `uint32` phiên bản (1) + `uint32` số điểm + `float32[4]` mỗi điểm (`x, y, z, part`). 16 000
điểm = 256 kB; có thể lượng tử `Int16` (128 kB) khi cần, đổi phiên bản 2. Tệp từ asset game nằm ở
`game-assets/points/` (không commit); cuộn chỉ sinh trong code.

**OGL.** Một `Program` dùng chung cho hai `Mesh`: `Geometry` điểm (`mode: gl.POINTS`, N đỉnh) và `Geometry` vệt
(`mode: gl.LINES`, 2N đỉnh, thuộc tính `aTail` 0/1; chỉ vẽ 1/5 số đỉnh). Thuộc tính: `aStart`, `aTarget` (`vec3`),
`aSeed`, `aPart` (`float`). Uniform: `uProgress`, `uYaw`, `uPitch`, `uSize`, `uOpen` (góc mở lưỡi quanh `uPivot`),
`uWound` (độ cao chỉ quấn), `uGain`, `uInk`, `uRed`, `uAspect`. `transparent: true`, `depthTest: false`,
`blendFunc: ONE, ONE`, fragment xuất màu nhân sẵn alpha, điểm tròn mềm bằng `gl_PointCoord`. Đổi model: ghi lại
`aStart` = vị trí hiển thị hiện tại (CPU tính lại một lần, không đọc ngược GPU), `aTarget` = model mới, ghép cặp ngẫu
nhiên (`shuffle`), `attribute.needsUpdate = true`, rồi tween `uProgress` 1,9 s tuyến tính (đường cong nằm trong shader).
Prototype `prototype/particles.js` là bản WebGL2 thô của chính shader này, chép sang được.

**Ngân sách:** cấp cao 16 000 điểm, DPR ≤ 1,5; cấp vừa 8 000, DPR 1 (≤ 4 lõi, màn < 768 px, con trỏ thô); cấp thấp
4 000, không vệt (30 khung liên tiếp > 33 ms thì hạ một lần). Bộ nhớ GPU ≤ 1 MB mỗi cấp cao. 2 draw call mỗi khung, vòng
vẽ dừng khi đứng yên. Chunk JS của sân khấu ≤ 6 kB gzip ngoài OGL. Tệp điểm nạp lười khi section sắp vào khung nhìn;
model kế tiếp nạp trước khi người dùng bấm "sau".

**Giảm chuyển động và lỗi:** `uProgress` gán thẳng 1; không quán tính; về góc nghỉ ngay. Mất context: dựng lại buffer từ
mảng CPU đã giữ. 404 tệp điểm: dùng hình procedural của model đó, không báo lỗi người dùng.

**Rail mở rộng** (spec 6.7) là CSS thuần trong `shell/Rail.module.css`: `inline-size` 72 → 240 px trên `:hover` (trong
`@media (any-hover: hover)`), `:focus-within`, `[data-open]`; `transition: inline-size 300ms ease 150ms` (trễ chỉ khi
đóng); nhãn `opacity 200ms, transform 300ms`. JS chỉ cho Esc (`data-dismissed`). Kiểm thử: Playwright rê, Tab, Esc,
`prefers-reduced-motion`, và nội dung chính không dịch chuyển (`getBoundingClientRect().left` không đổi).

### 2.13 Cắt không gian (vòng 6)

WebGL2 thô, một VBO động dựng lại trên CPU theo tiến độ p (`spacecut.js`). Cửa sổ nhịp: căng [0, .16], xoắn [.12, .34],
hầm [.28, .42], zoom [.32, .7], chém [.7, .79], vỡ [.76, .92], lộ [.9, 1]. Bậc máy: cao 12 lớp/40 mảnh; vừa (≤ 767 px
hoặc con trỏ thô) 8/20; thấp (≤ 4 nhân hoặc `?tier=low`) 6 lớp, không mảnh. Màu lớp theo độ sâu đọc từ token CSS
(`--cut-layer-outer|mid|inner`, `--cut-core`), nội suy OKLab trong JS (`depthColour`, `DEPTH_SHIFT`). Phạm vi cuộn:
`end = min(cuối mục, maxScroll)`. Vòng ngắm trắng quanh mắt xoắn đã bỏ theo Sếp. API: `setProgress`, `play` (biến thể
/clear 1 s), `freezeAt`, `state()`.

### 2.14 Video nền và âm thanh (vòng 6)

- Nguồn trong `manifest.json → video.story` (sources có `media` và chuỗi codec, poster, `defaultVolume` 0.15, credit).
  AV1/Opus WebM trước, H.264/AAC MP4 sau; ≥ 768 px dùng 1080, nhỏ hơn dùng 720.
- CSP: thêm `media-src 'self'`. Máy chủ phải hỗ trợ HTTP Range (Python `http.server` không có, chỉ dùng xem thử).
- Autoplay: thử có tiếng, bị chặn thì im lặng + gợi ý, bật ở cử chỉ đầu tiên (`hero-video.js`). iOS: `volume` chỉ
  đọc (ghi rồi đọc lại để biết), ẩn thanh trượt.
- Layout: `.hero-media { container-type: size }`, khung cao `100cqh`, `--story-aspect-native` 10/9, `--story-aspect-min`
  4/5, `--story-vignette-band` 0,82, `--hero-rule-overhang`.

### 2.15 Chính sách trang phục, bộ chọn clip và renderer (vòng 6)

Hợp đồng chuẩn avatar ↔ RESONA: [avatar-resona-contract.md](../avatar-resona-contract.md); số liệu ở đây phải khớp tài liệu đó.

- `features/chisa-model/outfitPolicy.ts`: `OUTFIT_POLICY` (đóng băng, có kiểu), `selectOutfit(state, memo)` thuần theo
  lượt. `features/chisa-model/clipResolver.ts`: `resolveClip(outfit, label, intensity, clips)`. Port test từ
  `prototype/outfit-policy.test.mjs` (9 ca).
- Asset (gitignore, `manifest.json → models`): `models/kumokiri/kumokiri_norinde.glb` (mesh game, `srcProcedural` là
  `kumokiri.glb` cũ, `?kumo=procedural` trong bản dựng thử; `kumokiri-source.js`) + `kumokiri_env.hdr` (dự phòng
  `kumokiri_env.webp`), node `blade_main`, `blade_secondary`, `pivot`, `tassel`. Dựng bằng
  `chisa_game_assets/_scripts/build_kumokiri_norinde.py` (Blender chạy nền): chỉ đọc object `Scissor` của bản Norinde,
  reset cảnh trước khi dựng lại nên không phần nào khác của tệp nguồn vào được GLB hay .blend; chia bốn phần theo xương
  chi phối của từng đảo rời; bỏ tam giác không tia nào từ 64 hướng chạm tới (khép và mở 37°); bản lề ở gốc, mặt lưỡi XY
  của glTF, mũi về -X; texture JPEG 1024 px; Draco. Lấy màu hạt: `texelAt` (`point-colour.js`, có test) đọc texture màu
  nền theo UV, lọc song tuyến, lặp như GPU; `models/tacet_mark/{tacet_mark.svg,.glb}`; `models/chisa/<outfit>/chisa_<outfit>_web.glb`
  + `_fallback.webp`. Đường dẫn cũ `chisa/chisa_web.*` đã bỏ; `points/chisa.bin` không còn trong manifest.
- Nạp: chỉ trang phục đang hiện, tải trước trang phục kế khi cảm xúc gần ngưỡng; tối đa hai file; thiếu thì về
  `default`, rồi `_fallback.webp`. Đổi giữa chừng: mỗi file một `AnimationMixer`, chép `time`/`weight` từng action,
  `update(0)`, đặt morph `swimsuit__*` sau `mixer.update()`.
- Vật liệu Chisa: kiểu MToon (texture gốc gần đủ sáng, dốc bóng 2–3 bậc lấy màu bóng lạnh từ texture, viền rim mảnh,
  outline vỏ lộn ngược trừ bậc yếu), một đèn chính trên-trước-trái + đèn phụ mềm, mặt gần như luôn sáng; sRGB vào/ra,
  tone map Neutral hoặc tuyến tính, phơi sáng ~1 (không ACES vì làm xám màu anime). Giữ `alphaMode`; BLEND
  `depthWrite = false`, vẽ sau phần đục; mọi vật liệu `DoubleSide`; 376/544 khớp nên dùng bone texture. Canvas = hộp CSS
  × DPR (tối đa 2), mép canvas mờ dần bằng mask như viền video.
- Kumokiri: PBR kim loại + `KHR_materials_clearcoat`, bắt buộc môi trường lọc trước (PMREM), tone map Neutral, phơi
  sáng ~1. Bậc yếu: bỏ clearcoat, env LDR.
- **Renderer (Q35, chờ Sếp):** OGL không có sẵn PBR + clearcoat + PMREM + skin/morph glTF + MToon. Đề xuất three.js nạp
  lười (~150 kB gzip) chỉ cho Chisa và Kumokiri đặc; sân khấu hạt và cắt không gian giữ WebGL tự viết. Tự viết trên OGL
  ước 1 500–2 500 dòng. Bản dựng thử chưa có three.js vì tải gói cần Sếp cho phép.
- Bản dựng thử hiện tại: `model-stills.js` dùng ảnh tĩnh render bằng Blender 4.5 (Eevee, `kumokiri_env.hdr`): Kumokiri
  24 khung quay × khép/mở, Chisa 18 clip × 3 trang phục khung ngực, 400×480; 1,9 MB WebP, không commit. Điều khiển bằng
  đúng `selectOutfit`/`resolveClip` và luật xoay 2.16. Hạn chế: ảnh nhỏ bị phóng to nên mờ, ánh sáng PBR chưa phải toon,
  tua chưa đung đưa.

### 2.16 Xoay sân khấu hạt (vòng 6)

Hợp đồng chuẩn avatar ↔ RESONA: [avatar-resona-contract.md](../avatar-resona-contract.md); số liệu ở đây phải khớp tài liệu đó.

Trạng thái xoay là (góc, vận tốc góc), không lò xo về tư thế nghỉ. Hằng số trong `particles.js`: `IDLE_YAW_DIRECTION =
+1` (ngược kim đồng hồ nhìn từ trên, mặt trước trái → phải; shader dùng `SWIRL_DIRECTION` cùng dấu), `AUTO_YAW_SPEED`
6°/s, `IDLE_EASE_S` 1 s, `INERTIA_DAMPING = 3 / IDLE_EASE_S`, `BRAKE_DAMPING` 18/s, `PITCH_SETTLE` 4/s sau `IDLE_MS` 1,2 s.
Mỗi khung khi không kéo: ω ← ω_idle + (ω − ω_idle)·e^(−k·dt), k = phanh khi ω ngược chiều idle, ngược lại quán tính.
Mô phỏng quăng −6 rad/s: chạm 0 sau 0,233 s, gần đủ tốc idle sau ~1,2 s, đổi dấu một lần, bước lớn nhất 0,26 rad/s mỗi
khung. Dừng khi ngoài màn hoặc tab ẩn. Điểm hạt Kumokiri lấy mẫu lại từ GLB mới (`sample_points.py`, 16 000 điểm; tua là
phần 3, đi theo lưỡi chính khi mở).

**Hạt lấy mẫu từ GLB (vòng 9).** `point-sampler.js` nạp GLB qua `gltfLoader()` chung, lấy tam giác theo toạ độ thế giới,
chọn điểm theo diện tích (tìm nhị phân trên tổng tích luỹ, toạ độ trọng tâm ngẫu nhiên, hạt giống cố định 7), nội suy
pháp tuyến và gán màu vật liệu. Không dùng `MeshSurfaceSampler` vì bản three vendored không có `examples/jsm/math`.
Chuẩn hoá về tâm hộp bao, nửa cạnh dài nhất = 1, giống tệp nướng sẵn. 48 000 điểm mất khoảng 61 ms. `point-colour.js`
(thuần, có test) đổi màu tuyến tính sang sRGB, kéo về sắc theo độ bão hoà và nâng độ sáng tối thiểu 0,45 để lưỡi đen vẫn
thấy được; `partFor` đọc tên node cha (`blade_secondary` 1, `pivot` 2, `tassel` 3, còn lại 0). Thứ tự nguồn điểm:
`opts.sample` → tệp `.bin` → hình thay thế. Số hạt theo bậc 48 000 / 24 000 / 8 000; độ sáng nhân `(16000/N)^0.3`, cỡ
hạt `(16000/N)^0.25`. Shader thêm `aNormal`, `aColor`: pháp tuyến xoay cùng swirl, yaw, pitch; viền sáng
`rim = (1 − |n.z|)^1.5`, độ sáng `mix(0.8, 1.8, rim)`, nhạt dần khi đang xoáy đổi model. `STAGING` mỗi model: `scale`,
`roll`, `rest`, `gain`, `shift`; `poseOf(name)` trả tư thế đó cho `kumokiri-live.js` (nhóm `tilt` xoay `roll`, dịch
`shift`, camera đặt khoảng cách theo `fill` và góc nâng 0,32 để model đặc trùng khít đám hạt; đèn key 2,4, rim đỏ 3,2,
fill xanh 0,6). Hai chế độ đồng bộ yaw hai chiều; chế độ ẩn dừng vẽ (`setEnabled`/`setActive`).

### 2.17 Chisa sống: dữ liệu RESONA, chuyển động cảm xúc, renderer (vòng 7)

Hợp đồng chuẩn avatar ↔ RESONA: [avatar-resona-contract.md](../avatar-resona-contract.md); số liệu ở đây phải khớp tài liệu đó.

**Hợp đồng đầu vào.** Sự kiện `turn.completed` (`app/application/turns/delivery.py`) mang `emotions`: dict đúng 8
`EMOTION_DIMENSIONS` (joy, sadness, trust, attachment, irritation, shyness, curiosity, comfort), mỗi giá trị 0..1, null
khi không có trạng thái riêng (khách, tắt trí nhớ); `emotion_caption` (tiếng Việt); và `mood_valence` (PR #230, SRS
v2.8.6 §8.2: −1..1, không làm tròn, null khi không có trạng thái; mốc nền 0,1, tiêu cực là < 0). Adapter `readTurnEvent`
(`prototype/resona-adapter.js`, 3 test) trả `{emotions, label, intensity, attachment, negative}`; `emotions` null thì
trang phục `default`, clip `idle`. `negative`: `mood_valence < 0` khi có; null hoặc thiếu thì luật nhóm chiều. Chính sách
trang phục thêm dải trễ: vào < 0, ra ≥ 0,05. Chỉ cập nhật khi `completed` tới, không trong lúc stream. Điểm tích hợp
Phase 2: `EmotionPanel` trong `frontend/src/App.jsx` đã đọc `emotions`; model nhận cùng dữ liệu đó (chưa sửa code).

**Chuyển động (spec 10.10b, vòng 11).** `pose-select.js`: `selectPose(emotions, outfit, clips, previous)` trả
`{label, tier, clip}`, đúng một clip: bậc 0 `idle` (v < 0,25), bậc 1 `<nhãn>_low`, bậc 2 `<nhãn>` (v ≥ 0,5); hằng số
`TIER_EDGES = [0.25, 0.5]`, `HYSTERESIS = 0.05` (xuống bậc chỉ dưới mốc − 0,05), `LABEL_MARGIN = 0.05` (nhãn đang hiện
giữ đến khi chiều khác vượt hơn 0,05). `createCrossfade()` trộn từ hỗn hợp đang hiện sang một clip trong
`CROSSFADE_S = 0.5` s (`REDUCED_CROSSFADE_S = 0.15`), ease smoothstep, rồi chỉ còn clip đó trọng số 1 (6 test). Mọi
action luôn `play()`, chỉ đổi `setEffectiveWeight`, nên thời gian clip không reset; action trọng số 0 thì
`enabled = false`. Không trộn xoay khớp giữa các clip ngoài cửa sổ crossfade, nên tiếp xúc (tay nắm, tay chạm ngực/cằm)
giữ đúng như clip. Clip `trans__*` không được đặt trọng số (chờ Sếp quyết); `resolveTransition` chỉ còn là tham chiếu.
Code không phụ thuộc tư thế cụ thể: GLB dựng lại cùng tên clip thì chỉ cần tải lại.

**Đổi trang phục.** Mỗi trang phục một `AnimationMixer`; khi đổi, chép `time` từng action theo tên clip, áp trọng số hiện
tại, `update(0)`, rồi vẽ cả hai lưới chỉ trong lúc chuyển. Dissolve trong `onBeforeCompile` của vật liệu toon: trường nhiễu
theo vị trí sau skinning; default → torn dùng khoảng cách tới ba hạt giống cộng nhiễu (rách lan ra), cặp khác dùng nhiễu
thuần; lưới cũ giữ `n ≥ p`, lưới mới giữ `n < p`, mép `|n − p| < 0,04` tô đỏ. Outline ẩn trong lúc chuyển. Morph riêng
của đồ bơi (`swimsuit__star_eyes`, `blush`, `tears`, `question`, `sweat`) đặt sau `mixer.update()` qua
`applyOutfitMorphs` (`morph-pose.js`, có test); `SILENCED_MORPHS` luôn ghi 0 kể cả khi clip hay trọng số mặc định
của GLB có giá trị: `all` = `E_Smile_L/R` (vui giữ mắt mở, Sếp 26/12), `swimsuit` = `swimsuit__heart_eyes`, `swimsuit__wink`.

**Renderer.** `chisa-live.js` và `kumokiri-live.js` qua import map `three` → `vendor/three/build/three.module.js`. Bộ giải
Draco cùng origin (`vendor/three/examples/jsm/libs/draco/gltf/`, Q25; một loader chung ở `three-loaders.js`). Chisa:
`MeshToonMaterial` dải 3 bậc (mặt 2 bậc sáng), rim (không trên mắt), đèn chính 2,2 trên-trước-trái + hemisphere 0,95 để
mặt sáng đúng bằng màu texture, sRGB, **không tone map** (Neutral nén và làm bạc da sáng của đồ bơi), mép canvas mờ bằng
`mask-image`, `_hq` khi manifest có `hq` ở bậc cao. Luật mặt, viền, decal và vật lý: spec 10.10d.
- *Morph theo tên* (`morph-pose.js`, 17 test): lúc nạp, track `X.morphTargetInfluences` (giá trị theo thứ tự morph của
  chính lưới X) tách thành `X.morphTargetInfluences[<tên>]`, PropertyBinding tìm chỉ số qua `morphTargetDictionary`;
  track toàn 0 bị bỏ (mixer trộn phần thiếu với giá trị gốc 0, nên kết quả như cũ và ít interpolant hơn); track `scale`
  bị bỏ. Mỗi khung: `readPose(lưới được clip điều khiển)` → morph riêng trang phục → `shapeFace` (luật mắt, lông mày)
  → `writePose` cho mọi lưới đầu. Mixer trộn kiểu nội suy (tổng trọng số 1, không additive), nên không cộng delta hai lần.
- *Vui không nhắm mắt* (Sếp 26/12, cố định): không còn dốc "^^" và không tắt chớp mắt theo nụ cười. Thứ tự mỗi khung:
  `applyOutfitMorphs` (gồm `SILENCED_MORPHS`) → `applyJoyRelax` → `shapeFace`. `applyJoyRelax` chỉ chạy khi tư thế có tên
  `E_JoyRelax` (tức lưới có morph đó trong `morphTargetDictionary`): giá trị clip > 0 thì giữ, ngược lại
  `smoothstep(joy, 0,55, 0,9)` khi joy trội. `shapeFace` kẹp tổng `E_Sad/Anger/Insipid/Stare/Focus/JoyRelax` ở 0,6 và dáng
  lông mày ≤ 1. Sau đó `composeBlink(pose, blink)` (`blink.js`, 8 test): `blink = { weight, opening }` từ
  `createBlinker({ rng, reduced }).step(dt, canStart)`; `blinkMorphs` cho `E_Close = w`, `E_CloseHide =
  smoothstep(0,8; 1; w)` và `E_CloseReopen = opening ? min(2w, 1) · (1 − smoothstep(0,45; 0,8; w)) : 0` (smoothstep kiểu
  GLSL); chỉ ghi tên mà rig có; các mí trong `EYE_RULES.others` nhân (1 − w), lông mày không chạm. Clip không key
  `E_Close` nên thủ tục sở hữu hoàn toàn. Nhịp `BLINK_TIMING`: nhắm 0,1 s `t²`, giữ ngẫu nhiên 0,1–0,167 s, mở 0,267 s
  `1 − (1 − t)³`; chờ 2,5–6 s; chớp đôi 15 %, cách 0,18 s. `canStart = !incoming` nên lúc đổi trang phục không bắt đầu lần
  mới; khung khuất đã thoát sớm nên đồng hồ dừng theo. **Đang bật** (`BLINK_ENABLED = true`, công tắc lùi); đường ép
  `E_Close = 0` khi tắt đã bỏ. Móc xem lại `holdBlink({ weight, opening })` ghim một trạng thái để chụp khung, `null` trả về
  đồng hồ.
  *Renderer cho chớp mắt:* vật liệu mắt/mi (`/eye|lash/`) là thẻ cắt (`alphaTest = max(nguồn, 0,333)`), không bao giờ
  trong suốt, ghi depth, `DoubleSide`; không `polygonOffset` (chỉ decal có). Texture mặt v6 là WebP không kênh alpha nên
  alphaTest hiện không cắt gì; nó giữ đúng luật khi agent 3D giao thẻ mi có alpha. Không dùng stencil hay `renderOrder`:
  camera chỉ xoay quanh trục đứng, không có góc nhìn cao, và ở 57° với mắt nhắm không lộ nhãn cầu. Viền đã bỏ qua mọi lưới
  có morph (cả nhãn cầu) nên không cần điều kiện theo `E_CloseHide`.
- *Lớp miệng* (`shapeMouth`, `MOUTH_RULES`, sau `shapeFace`): làm mờ `M_Smile_L/R` theo max(sadness, irritation) dải
  0,25–0,6; mỗi chiều tiêu cực nâng dáng của nó lên `peak · smoothstep(ramp)` (sadness → `M_Ennui_L/R` 0,35; irritation →
  `M_Anger` 0,25; dải 0,3–0,8), lấy max với giá trị clip; nếu max nhóm cười + max nhóm tiêu cực > 1 thì chia đều cả hai.
  Chỉ chạm tên mà rig có.
- *Viền*: vỏ `BackSide` dùng thuộc tính `smoothNormal` (trung bình theo vị trí lượng tử 1e-4), đẩy `uWidth` px theo
  hướng pháp tuyến chiếu trên màn hình (×`gl_Position.w`), màu = texture × màu × 0,32, `discard` theo `alphaTest` của
  vật liệu MASK; bề rộng `1,25 × (1 − smoothstep(1,05; 1,4; zoom))` px × DPR, ẩn khi < 0,1 px hoặc đang đổi trang phục.
- *Vật lý* (`spring-bones.js` thuần, 9 test; `spring-rig.js`): trước `mixer.update()` trả các khớp về tư thế bind (khớp
  không có key không đọc nhầm kết quả khung trước), sau đó lấy quaternion clip làm hướng nghỉ, mô phỏng đuôi verlet ở
  không gian thế giới (lực tính theo độ dài xương nên không phụ thuộc đơn vị model), xoay khớp bằng
  `anim × fromUnitVectors(trục, hướng mới)` và cập nhật `matrixWorld` dọc chuỗi. Định dạng sidecar:

  ```json
  { "colliders": [{ "name": "head", "bone": "Bip001Head", "offset": [0, 8, 0], "radius": 9 },
                  { "name": "thigh_L", "bone": "Bip001LThigh", "offset": [0, 4, 0], "tail": [0, 35, 0], "radius": 5 }],
    "chains": [{ "name": "hair_back_L", "root": "Bone_Hair041_L", "stiffness": 3, "drag": 0.45, "gravity": 0.6,
                 "gravityDir": [0, -1, 0], "maxAngleDeg": 30, "hitRadius": 1.2, "wind": 1,
                 "colliders": ["head", "neck"], "essential": true }] }
  ```

  `offset`/`tail`/`radius`/`hitRadius` theo đơn vị cục bộ của xương (đã nhân scale thế giới); `tail` có thì là con
  nhộng; `bones: [...]` thay `root` khi chuỗi rẽ nhánh (`root` đi theo con xương duy nhất, dừng ở chỗ rẽ). Thiếu tham số
  thì dùng mặc định stiffness 4, drag 0,4, gravity 1, maxAngle 8° **mỗi khớp** (cộng dồn dọc chuỗi), hitRadius 0,02,
  wind 1, `fixedRoots` 1 (xương đầu chuỗi chỉ theo clip, sợi tóc không xoay ở chân tóc); thiếu `colliders` thì va
  với mọi collider. Sidecar tham chiếu đã dùng để kiểm: `prototype/springs/chisa_default_springs.reference.json`
  (bỏ tóc mái, gravity 0 vì dáng rủ đã có trong clip, góc 4°/khớp cho tóc, 3° cho váy và vạt áo khoác). Cùng khoá đó đặt trong extras glTF (extras cấp gốc của tệp glTF, hoặc extras của scene) dưới tên `chisa_springs`.

Kumokiri: PBR + clearcoat từ GLB, HDR qua PMREM, lưỡi mở 37° quanh Z cục bộ của `blade_secondary`, tua là lò xo tắt
dần theo tốc độ xoay. Điều khiển chung: `view-controls.js` (6 test). Con lăn theo cử chỉ hợp tác: `wheelAction(e)` trả
`zoom` chỉ khi `ctrlKey || metaKey`, còn lại `scroll` và listener không gọi `preventDefault`; `onScrollHint` báo trang hiện
nhắc, giới hạn bởi `shouldShowHint` (`HINT_COOLDOWN_MS` 4000). `bindView` trả thêm `zoomBy(step)` cho nút −/+.

Màn mở đầu (spec 10.12): `intro.js` (5 test) có `firstView(el, { threshold, reduced, IO })` trả `onPlay`, `onResume`,
`complete` và gắn `data-intro` lên section. Mỗi cảnh có `playIntro({ reduced })` trả Promise khi xong: `ParticleShowcase`
(uniform `uIntro` trong vertex shader, 2,2 s, bậc thấp 1,2 s), `SpaceCut` (độ dài sợi chỉ, 1,1 s, gọi lại khi quay về chỉ
khởi động lại vòng lặp), `mountChisaLive` (dùng lại `uDissolve`/`uSide` của shader đổi trang phục, 1,1 s, theo `dt` nên
`setTimeScale` làm chậm được). `freezeIntro(v)` ở cả ba là móc chụp ảnh duyệt, không thuộc sản phẩm.

**Hiệu năng (Sếp nhắc 26/12).**
- Nạp lười hai tầng: module three.js chỉ import khi stage cách viewport 300 px; GLB chỉ tải trang phục đang hiện, trang
  phục kế tải khi cần đổi (`preload` khi cảm xúc gần ngưỡng). Tối đa hai lưới cùng vẽ, chỉ trong 0,8 s chuyển.
- Vòng render dừng khi canvas ra khỏi màn (IntersectionObserver) hoặc tab ẩn; không render khi không có gì đổi là việc
  Phase 2 (render theo yêu cầu khi đứng yên, giữ 60 fps khi xoay hoặc đang chuyển).
- Bậc thấp (≤ 4 nhân hoặc `?tier=low`): DPR 1, không antialias, không outline (bớt một lượt vẽ mỗi mesh), Kumokiri bỏ
  clearcoat và dùng môi trường LDR. Bậc cao DPR tối đa 2. Mobile < 1280 px không hiện model ở trang chat (Q27).
- Mixer bỏ qua action trọng số 0; shader toon có nhánh dissolve chỉ chạy khi `uDissolveOn`.
- Hạt to hơn (Q28) không đổi số hạt; bậc ít hạt tăng kích thước theo căn bậc bốn tỉ lệ số hạt, chi phí fill nhỏ.
- Phase 2 đo trên máy yếu: mục tiêu khung ≤ 16,7 ms ở bậc cao, ≤ 33 ms ở bậc thấp; quá 30 khung chậm liên tiếp thì hạ bậc.
- Vật lý tóc váy: ngân sách ~1 ms mỗi khung. Đo 26/12 trên máy dev (trình duyệt tích hợp, `visibilityState` visible,
  sidecar tham chiếu 32 chuỗi / 93 khớp, 8 collider): 0,24–0,26 ms mỗi bước 60 Hz (2 bước con), 0,08–0,49 ms mỗi khung
  (cao nhất khi quăng liên tục); lượt đầu 123 khớp: 185 fps đứng yên, 141 fps khi quăng. Bậc yếu chỉ chạy chuỗi
  `essential`, giảm chuyển động tắt hẳn.
- **Công tắc rollback (Sếp chưa duyệt vật lý, 26/12).** `physics` mặc định **tắt**: không tải sidecar, mọi trang phục giữ
  rig rỗng, renderer chạy y như trước khi có vật lý. Bật bằng `?physics=on` hoặc ô "Vật lý tóc và váy" ở bảng thử trang
  Giới thiệu (nhớ trong `localStorage['chisa.physics']`). Bỏ hẳn: giữ tắt (không mã nào chạy), hoặc `git revert` theo thứ
  tự 5c2c00f, 0a3a998, e4747f7, 5d4ff8d rồi xoá các dòng spring trong `chisa-live.js` (vào ở 08463ea và 9ee80ae cùng các
  sửa morph/viền nên không revert nguyên commit được) và ô bật ở `about.html`.
- Cổng bật mặc định (26/12, sidecar tham chiếu): nghỉ gần như trùng khi tắt (lệch trung bình 0,7–1° mỗi khớp tóc do bám
  theo nhịp lắc tóc của clip idle, ảnh `live-physics-rest-*`, `live-physics-bust-*`); tóc mái không mô phỏng; quăng 4 rad/s
  thì tóc lệch ngược chiều xoay và về nghỉ sau ~1,3 s; váy và vạt áo khoác cùng tham số; collider khớp kích thước thân
  (`live-physics-colliders-1440`); chi phí ≤ 1 ms. **Chưa đạt:** chưa chứng minh được không xuyên thân (chưa có collider
  cẳng tay, bàn tay) và sidecar thật của agent 3D chưa giao, nên vẫn để tắt.
- Cổng chạy lại với sidecar thật (26/12 22:26, 34 chuỗi default/torn, 37 swimsuit, 12 collider có cẳng tay và bàn tay,
  đơn vị theo xương). Sửa kèm: chuỗi hai xương (nơ 061/063, tay áo 056, ngực 001) trước đây không sinh khớp vì xương cuối
  không có con; nay lấy đuôi từ `restAxis` của sidecar (`endOffset`, có test), từ 89 lên 95 khớp.
  1. Nghỉ: lệch so với tư thế clip trung bình 0,4–2,6° mỗi nhóm, tối đa 4,4° (kẹp 4°/khớp của sidecar).
  2. Tóc mái: 14 xương trong `excluded`, không mô phỏng.
  3. Quăng 4 rad/s: đỉnh lệch 14°, về dưới 5° sau ~0,4 s.
  4. Váy và vạt áo khoác cùng tham số, không lệch nhau.
  5. Không xuyên thân: đo độ lún của mọi đoạn khớp vào mọi collider (cm, nghỉ / quăng / clip buồn trên torn). Với vật lý
     bật: tối đa 1,6 cm (vạt áo vào cẳng tay), 0,6 cm (váy vào hông, tóc trước vào ngực), 1,7 cm (váy vào cẳng tay khi
     buồn). Cùng phép đo trên tư thế clip gốc (vật lý tắt): 3,9 cm, 0,9 cm, 3,0 cm. Vật lý luôn **giảm** độ lún so với
     khi tắt; phần còn lại là collider bọc rộng hơn thân trong tư thế clip, không thấy xuyên trên ảnh
     (`live-physics-real-on/off-torn-sadness-1440`). Một lỗi sidecar: chuỗi tay áo (056) lún vào đùi 1,0–1,3 cm vì danh
     sách collider của chuỗi không có `thigh_L/R` (agent 3D thêm vào).
  6. Chi phí: 0,28–0,41 ms mỗi bước 60 Hz cho 95 khớp.
  Kết luận: đạt cả 5 cổng (cổng 5 theo nghĩa "không tệ hơn khi tắt, không thấy xuyên"). **Có thể bật mặc định khi Sếp
  duyệt**, sau khi agent 3D thêm collider đùi cho chuỗi tay áo. Hiện vẫn để tắt.

**Lấy three.js.** `node docs/design/ui-redesign/prototype/vendor/fetch-three.mjs` đóng gói `three@0.180.0` (MIT, đổi số
phiên bản trong script khi cần) ở thư mục tạm ngoài repo và chỉ chép `build`, `examples/jsm/loaders`, `utils`,
`libs/draco` vào `prototype/vendor/three/` (gitignore). Không có thư mục đó thì trang dùng ảnh tĩnh. `frontend/package.json`
chưa đổi; Phase 2 thêm `three` và import `three/addons/...` qua Vite, chunk riêng.

### 2.18 Module dùng chung sau góp ý 27/12

Prototype gom các phần trước đó chép ở từng trang thành module nhỏ, giai đoạn 2 chuyển nguyên sang `src/`:

| Module | Vai trò | Test |
|---|---|---|
| `view-controls.js` `bindZoomGestures` | Phóng to hợp tác cho một bề mặt (Ctrl/⌘ + con lăn có `preventDefault`, con lăn thường không chặn, chụm hai ngón, `+`/`-`); `bindView` gọi nó, đám hạt (script cổ điển) được trang gắn qua `import()` | 2 test với event target giả |
| `zoom-ui.js` | Tên phím theo nền tảng, nhắc "Giữ Ctrl…" 1,2 s | 1 |
| `stepper.js` + `.stepper` (proto.css) | Bộ bước ‹ n/N ›, gạch tiến độ, nhãn nhỏ (spec 5.7) | 3 |
| `scroll-state.js` `railProgress` | Thanh tiến độ bước liên tục theo đường đọc (spec 6.9.6) | 2 |
| `snip.js` | Cử chỉ cắt của Kumokiri kim loại (`snipGesture`) và chuyển động lưỡi (`createBlades`), spec 10.11b | 10 |

Ghi chú hiện thực:

- Đám hạt nhận mức phóng nhân vào hệ số chiếu (`m = min(w, h) · scale · zoom`), Kumokiri kim loại nhân vào `pivot.scale`;
  `state()`/`setPose()` của cả hai mang `zoom` để đổi Hạt ↔ Kim loại không nhảy.
- Cắt: `kumokiri-live.js` raycast `THREE.Raycaster` vào cả cây model khi nhấn; đồng hồ giữ là `requestAnimationFrame` chỉ
  chạy khi cử chỉ đang chờ; xoay vẫn do `bindView` nên ngưỡng di chuyển chỉ quyết định có cắt hay không.
- Hệ nền A/B là thuộc tính `html[data-bg]` đặt trong `<head>` (trước khi vẽ), token `--stage-cool` trong suốt mặc định;
  khối media dùng `box-shadow: var(--elev-2)`, không `clip-path` (cắt sẽ mất bóng) và không `filter: drop-shadow` (đắt trên
  canvas WebGL vẽ mỗi khung).

## 3. Ngân sách hiệu năng

Môi trường mục tiêu: VPS 4 vCPU / 8 GB (Caddy nén gzip/zstd, sau Cloudflare), máy khách yếu: laptop 4 nhân đời cũ,
điện thoại Android tầm trung, 4G.

**Theo route** (gzip, đo bằng `scripts/bundle-budget.mjs` đọc `dist/.vite/manifest.json`, cộng chunk của entry + chunk
của route; chunk 3D tính riêng vì nạp sau LCP):

| Route | JS ban đầu | CSS | Chunk nạp sau | Ghi chú |
|---|---|---|---|---|
| Khung chung (entry: React, react-dom, wouter, registry, `SiteShell`, auth-landing, session) | **≤ 75 kB** | ≤ 10 kB | | React 19 + react-dom khoảng 60 kB |
| `/` Trang chủ | khung + **≤ 12 kB** | + ≤ 6 kB | 3D: OGL 14 kB + `loom` ≤ 4 kB | LCP là chữ "Chisa", không phải canvas |
| `/gioi-thieu` | khung + **≤ 15 kB** | + ≤ 6 kB | OGL 14 kB + mỗi cảnh ≤ 5 kB + `.bin` ≤ 64 kB mỗi cảnh có model | Cảnh nạp khi section cách khung nhìn ≤ 50 % chiều cao |
| `/tro-chuyen` | khung + **≤ 60 kB** (react-markdown, remark/rehype khoảng 45 kB + chat) | + ≤ 8 kB | 3D-3 OGL 14 kB + `resonance` ≤ 4 kB (desktop) | Không tải react-markdown ở trang khác |
| `/tai-khoan/*` | khung + **≤ 20 kB** | + ≤ 4 kB | Luồng xoá/tải dữ liệu ≤ 8 kB | |
| `/discord` | khung + **≤ 4 kB** | + ≤ 2 kB | | Giữ chỗ |
| `/admin` | khung + **≤ 20 kB** | + ≤ 4 kB | QR ≤ 8 kB (chỉ khi đăng ký TOTP) | Không rail site |

| Chỉ số chung | Hiện tại | Ngân sách | Cách đo |
|---|---|---|---|
| Font tải thực ở màn đầu | (Google) | **≤ 90 kB** (8 tệp của prototype tổng 89,7 kB; chữ tiếng Việt cần cả subset `latin` lẫn `vietnamese`) | Network panel |
| Ảnh màn đầu | > 5 MB | **≤ 40 kB** (favicon; avatar WebP khi có) | Network panel |
| LCP (4G, máy tầm trung, CPU ×4) | chưa đo | **≤ 2,5 s** mọi route | Performance panel |
| INP | chưa đo | **≤ 200 ms** (gõ khi đang stream; cuộn showcase) | Performance panel |
| CLS | chưa đo | **≤ 0,05** (SceneSlot giữ chỗ đúng kích thước) | Performance panel |
| 3D | | 60 fps desktop, sàn 30 fps rồi hạ bậc; **0 khung khi đứng yên**; ≤ 4 ms JS mỗi khung | đếm khung trong dev |
| Bộ nhớ GPU | | **1** context WebGL tại một thời điểm | kiểm thủ công |

Ghi chú: stream token render theo khung (`requestAnimationFrame` gom token); tin cũ dùng `content-visibility: auto`;
tệp tĩnh có hash cache 1 năm `immutable`, `index.html` `no-cache`.

## 4. Kiến trúc module

### 4.1 Cấu trúc thư mục

```
frontend/
  index.html                    # lang="vi", <title>Chisa</title>, favicon O8, preload font, <noscript>
  public/
    favicon.svg                                 # avatar/chisa-64.webp, chisa-128.webp chỉ thêm khi Sếp gửi ảnh
    (ảnh cũ: giữ nguyên tệp, UI mới không tham chiếu; spec Q16)
    scenes/shears.bin  scenes/book.bin          # chỉ khi có model (spec 10.3)
    privacy.html                                # giữ
  scripts/
    bake-points.mjs             # dev-only, dùng three (devDependency)
    bundle-budget.mjs           # ngân sách theo route
  src/
    main.tsx                    # consumeAuthLanding() → render <App/>
    app/
      App.tsx                   # Providers + <Router/>
      providers/                # SessionProvider, ThemeProvider, CapabilitiesProvider, StatusProvider
      router/                   # lớp mỏng trên wouter: Router.tsx, Link.tsx, navigate.ts, useParams.ts, scroll.ts
      registry.ts               # danh sách PageModule (4.2) — chỗ DUY NHẤT liệt kê các trang
      shell/                    # SiteShell, Rail, RailLink, MobileBar, SectionGauge, RouteProgress, NotFound
    styles/                     # tokens.css  base.css  ornaments.css  index.css
    ui/                         # component nền tảng (spec 5.1): Button, IconButton, TextField, Dialog, ConfirmDialog,
                                # Sheet, Drawer, StatusRegion, InlineAlert, Skeleton, ProgressBar, EmptyState, ErrorState…
    ornaments/                  # Stitch, Ruler, CutEdge, ColourBlock, ResonanceWave, KnotMark (vỏ của ornaments.css)
    sections/                   # hệ section dùng chung (4.3): ScrollPage, SectionHead, ShowcaseSection, ScrollSteps,
                                # FactList, ComingSoonSlot, useSectionObserver
    scenes/                     # 3D (mục 2.6)
    features/
      home/                     # page.ts (PageModule), HomePage.tsx, sections/{Hero,Features,DataBand}.tsx
      about/                    # page.ts, AboutPage.tsx, sections/{Intro,Showcase}.tsx, showcases.ts (dữ liệu 4 showcase)
      chat/                     # page.ts, ChatPage.tsx, components/…, hooks/{useChatTurn,useThreads}.ts, api/clearMemory.ts
      emotion/                  # ContextPanel, EmotionMeter, MoodCaption (dùng trong chat)
      discord/                  # page.ts, DiscordPage.tsx (giữ chỗ) — slot của module thật (4.5)
      account/                  # page.ts, AccountPage.tsx, sections/{Profile,LoginMethods,Memory,Privacy,Appearance}.tsx
      privacy/                  # api/privacyApi.ts, ExportPanel, DeleteAccountDialog, ScheduledDeletionPage
      auth/                     # AuthDialog, ProviderButton, PendingDeletionDialog
      auth-landing/             # consumeAuthLanding(): query + fragment OAuth/email/xoá; returnTo
      admin/                    # page.ts (layout riêng), AdminShell, …
    # lớp dữ liệu giữ nguyên tên và vị trí:
    auth.js  chatV2.js  turnstile.js  memoryApi.js  adminApi.js  config.js  chat/citations.js  chat/steps.js
  test/                         # node --test: tệp hiện có + registry, auth-landing, privacyApi, section observer, scene step
```

### 4.2 Hợp đồng trang (`PageModule`) và registry

```ts
// src/app/registry.ts (rút gọn)
export interface PageModule {
  id: string;                       // 'discord'
  path: string;                     // '/discord'; mục con: '/tai-khoan/:section?'
  label: string;                    // 'Discord' — rail, tiêu đề tab
  icon: LucideIcon;
  nav?: { order: number };          // không có = không lên rail (ví dụ admin, 404)
  layout: 'story' | 'tool' | 'bare';
  access: 'public' | 'account' | 'admin';
  feature?: (caps: Capabilities) => boolean;   // ẩn trang khi cờ tắt
  load: () => Promise<{ default: ComponentType<PageProps> }>;
  sections?: SectionMeta[];         // trang story: id + label cho gauge, mục lục
}
export const pages: PageModule[] = [home, about, chat, discord, account, admin];
```

- `Router.tsx` lặp `pages`, bọc mỗi `load` bằng `React.lazy` + `Suspense` (fallback: `RouteProgress`), áp `layout` và
  `access` (khách vào trang `account` thấy lời mời đăng nhập; trang `admin` dùng phiên admin riêng như hiện nay).
- `Rail` lặp `pages.filter(p => p.nav && (!p.feature || p.feature(caps)))` theo `order`.
- **Thêm một trang = một thư mục `features/<id>/` có `page.ts` + một dòng trong `pages`.** Không sửa shell, rail, router.
- Test `registry.test.ts`: id và path duy nhất, mọi `load` trả component, mọi trang `story` có `sections`.

### 4.3 Hệ section

```ts
export interface SectionModule {
  id: string;                       // anchor: 'tri-nho'
  label: string;                    // mục lục, gauge
  tone: 'surface-0' | 'surface-1';  // nền xen kẽ
  cutTop?: boolean;                 // mép chéo O3
  Component: ComponentType;
}
```

- `ScrollPage` nhận `SectionModule[]`, vẽ `<section id aria-labelledby>`, chèn `CutEdge` khi `cutTop`, báo section đang
  xem cho `SectionGauge` qua context (IntersectionObserver, `rootMargin: '-50% 0px -50% 0px'`).
- `ShowcaseSection` là section có sẵn sân khấu + `ScrollSteps` + `SceneSlot`; dữ liệu một showcase là một object
  (`title`, `scene`, `steps[]`, `facts[]`, `fallback`). Thêm một showcase ở Giới thiệu = thêm một object vào
  `showcases.ts` (và một cảnh trong `scenes/` nếu cần).
- Section không gọi API trực tiếp; cần dữ liệu thì nhận qua props từ trang hoặc hook của feature.

### 4.4 Ranh giới module

| Được import | Từ |
|---|---|
| `features/*` | `ui/`, `ornaments/`, `sections/`, `scenes/` (chỉ `SceneSlot`), `app/router`, `app/providers` (hook), lớp dữ liệu |
| `sections/`, `ornaments/`, `ui/` | chỉ `styles` và nhau theo chiều `sections → ornaments → ui`; không import `features` |
| `scenes/` | `ogl`, `styles` token (đọc qua `getComputedStyle`); không import React ngoài `SceneSlot`/`ScrollScene` |
| `app/` | `features/*/page.ts` (chỉ registry), `ui/`, `ornaments/` |

- **Cấm** `features/a` import `features/b`. Chỗ dùng chung (ví dụ chat dùng `emotion`, account dùng `privacy`) được khai
  báo rõ trong bảng ngoại lệ của ESLint: `chat → emotion`, `account → privacy`, `account → auth`, `* → auth` (mở hộp
  đăng nhập qua `useAuthDialog()`).
- Kiểm bằng `eslint-plugin-boundaries` (MIT) hoặc quy tắc `no-restricted-imports` có sẵn của ESLint; đề xuất dùng
  `no-restricted-imports` (không thêm gói).
- Giao tiếp chéo module qua: URL (điều hướng), Context của `app/providers` (phiên, chủ đề, capabilities, thông báo), sự
  kiện phiên của lớp dữ liệu hiện có.

### 4.5 Cắm module Discord sau này

Hôm nay: `features/discord/page.ts` khai báo `{ id: 'discord', path: '/discord', label: 'Discord', icon: Bot,
nav: { order: 40 }, layout: 'story', access: 'public', load: () => import('./DiscordPage') }`, trang giữ chỗ dùng
`ComingSoonSlot`.

Khi có API:

1. Thêm `features/discord/api/discordApi.ts` (hàm thuần nhận `fetchImpl`, test bằng `node --test`, như `memoryApi.js`).
2. Thêm trang thật `DiscordConsolePage.tsx` (layout `tool`, access `account`) và section/component riêng trong
   `features/discord/`.
3. Đổi `load` trong `page.ts` sang trang thật, thêm `feature: caps => caps.discord_console === true` nếu backend công bố
   cờ (không có cờ thì giữ giữ chỗ cho tới khi Sếp bật).
4. Nếu cần route con (`/discord/:guildId`), khai báo `path: '/discord/:guildId?'` ngay trong `page.ts`.

Không file nào ngoài `features/discord/` và (nếu cần) một capability trong `CapabilitiesProvider` thay đổi. Liên kết tài
khoản Discord vẫn ở `account` (đã có), trang Discord chỉ link sang.

### 4.6 Quy tắc chung

- Container (`*Page.tsx`, hook `use*`) lo dữ liệu và trạng thái; component trình bày chỉ nhận props.
- Mỗi component ≤ 200 dòng. Không prop drilling quá 3 tầng.
- Không thêm thư viện state hay data-fetching: `useReducer` + Context đủ.
- Lớp dữ liệu mới theo mẫu `memoryApi.js`: hàm thuần nhận `fetchImpl`.

## 5. Lớp dữ liệu mới cho WP-6

`features/privacy/api/privacyApi.ts` (hàm thuần, có test). Hình dạng theo spec 8.4–8.6 (WP-4 theo thông báo của
coordinator, WP-5 theo `openapi.json` trên `HBC`):

| Hàm | API | Trả về |
|---|---|---|
| `requestAccountDeletion({ token, currentPassword })` | `POST /api/v2/me/account/deletion`, body đúng `{confirm: "delete my account", current_password: string \| null}` | `{kind:'scheduled', eraseAfter}` (202) · `{kind:'reauth_required'}` · `{kind:'wrong_password'}` (401 khác) · `{kind:'guest'}` (403) · `{kind:'admin_role_active'}` · `{kind:'pending', eraseAfter: string \| null}` (409) · `{kind:'invalid'}` (422) · `{kind:'rate_limited', retryAt}` (429) |
| `cancelAccountDeletion(cancelToken)` | `POST /api/v1/auth/deletion/cancel`, header `X-Chisa-Client: web`, body `{cancel_token}` | 200 → phiên như `login`; 400 → `{kind:'cancel_rejected'}` |
| `parsePendingDeletion(error)` | — | nhận lỗi 409 của `auth.login`, trả `{cancelToken: string \| null, eraseAfter: string \| null}` |
| `requestExport(token)` | `POST /api/v2/me/exports` | 202 → `DataExportView`; 429 → `{retryAt}` từ `Retry-After` |
| `listExports(token)` | `GET /api/v2/me/exports` | `DataExportView[]`, chọn bản mới nhất |
| `downloadExport(token, id)` | `GET /api/v2/me/exports/{id}/download` | `Blob` · `{kind:'gone'}` (404) · `{kind:'not_ready'}` (409) · `{kind:'invalid'}` (422) |
| `clearMemory(token)` | `DELETE /api/v2/me/memory` | 204 → `done`; 202 → `pending_retry` |

`features/auth-landing/consumeAuthLanding()` (hàm thuần trên `URL`, có test): đọc query `auth`, `auth_error` (như
`consumeOAuthRedirect` hiện tại) **và** fragment `auth_error=account_pending_deletion&cancel_token=…&erase_after=…`, cùng
fragment email (`verify-email`, `reset-password`, chuyển cho `consumeAuthFragment` hiện có), rồi `replaceState` xoá
chúng; trả một kết quả có kiểu cho `App` xử lý (mở hộp, hiện thông báo, đi tới `returnTo`).

Thay đổi nhỏ ở lớp dữ liệu hiện có (có test):

- `auth.js` `login`: lỗi 409 `account_pending_deletion` thành lỗi có `code`, `cancelToken`, `eraseAfter` (hiện chỉ ném
  `Error(message)`). Không đổi chữ ký hàm.
- `auth.js` `consumeOAuthRedirect`: giữ cho query; phần fragment chuyển sang `auth-landing`.
- `auth.js` `startOAuth`: trước khi chuyển hướng, lưu `chisa.returnTo` (đường dẫn nội bộ) vào `sessionStorage`.
- `getCapabilities`: không đổi; UI đọc `account_deletion` (WP-4 thêm vào phản hồi).

PR WP-UI có luồng xoá chỉ merge sau khi `docs/api/openapi.json` trên `HBC` có đủ route WP-4; lệch tên trường thì sửa ở
`privacyApi.ts` (một chỗ).

## 6. Kiểm thử

### 6.1 Tự động

| Loại | Công cụ | Phạm vi |
|---|---|---|
| Logic | `node --test` (có sẵn) | Lớp dữ liệu cũ + mới; registry; `consumeAuthLanding`; `returnTo` chỉ nhận đường nội bộ; reducer stream; `canUse3D`; ánh xạ cảm xúc → hình học; bước showcase → trạng thái cảnh; parse `Retry-After` |
| Kiểu | `tsc --noEmit` (mới) | `.ts/.tsx` |
| Lint JS | `eslint` (có sẵn) + `eslint-plugin-jsx-a11y` + `no-restricted-imports` cho ranh giới module (4.4) | |
| Lint CSS | `stylelint` + `stylelint-declaration-strict-value` | Giá trị phải là `var(--…)` ngoài `tokens.css`; cấm `outline: none` trơn |
| Ngân sách | `scripts/bundle-budget.mjs` | Theo route (mục 3) |
| Từ cấm | script grep | Chrome: không `!`, không emoji, không "Xóa", không `window.confirm`, không `·` nối meta |
| OpenAPI | `make openapi-check` | Không trôi (UI không đổi API) |

### 6.2 Truy cập

`axe-core` (MPL-2.0, dev) chỉ trong chế độ dev; chạy cho mỗi route và trạng thái ở spec 13. Thủ công theo spec 12.3, thêm:
cuộn showcase bằng bàn phím (Space/PageDown), mục lục anchor, rail bằng Tab.

### 6.3 Ảnh trước/sau

Trình duyệt tích hợp (`preview_start` với `vite`), 1440×900 và 375×812, hai chế độ màu, giảm chuyển động. `?fixture=` chỉ
trong dev cho dữ liệu chat ổn định. Ảnh trước chụp từ `freeze/ui-v1`. Ảnh đính kèm PR; ảnh lưu repo (nếu có) là JPEG/WebP
≤ 150 kB mỗi ảnh.

## 7. Phụ thuộc

### 7.1 Thêm

| Gói | Loại | Phiên bản | Giấy phép | Gửi tới người dùng | Bảo trì |
|---|---|---|---|---|---|
| `wouter` | dependency | 3.13.0 | Unlicense | **3,15 kB gzip** (đo) | Cập nhật 30/09/2026; 2 phụ thuộc nhỏ |
| `ogl` | dependency, chunk lười | 1.0.11 | Unlicense | **13,7 kB gzip** (đo), chỉ khi có cảnh 3D | Phát hành 27/01/2025; ổn định, không phụ thuộc con; vendor được nếu bỏ rơi |
| `@fontsource/be-vietnam-pro` | dependency | 6.0.0 | OFL-1.1 (font), MIT (CSS) | chỉ WOFF2 được import | Cập nhật 25/12/2026 |
| `@fontsource/chakra-petch` | dependency | 6.0.0 | OFL-1.1 / MIT | như trên | Cập nhật 25/12/2026 |
| `three` | **dev** (chỉ `scripts/bake-points.mjs`) | 0.188 | MIT | **0** | Liên tục |
| `typescript` | dev | 5.x | Apache-2.0 | 0 | Microsoft |
| `stylelint` | dev | 18.3.0 | MIT | 0 | Cập nhật 23/12/2026 |
| `stylelint-declaration-strict-value` | dev | 1.13.0 | MIT | 0 | Cập nhật 11/11/2026 |
| `eslint-plugin-jsx-a11y` | dev | hiện hành | MIT | 0 | Hoạt động |
| `axe-core` | dev | 4.14.1 | MPL-2.0 (dùng nguyên gói, chỉ dev) | 0 | Deque, 17/12/2026 |
| `qrcode-generator` (Q9 đã duyệt) | dependency, chunk Admin | 2.0.4 | MIT | khoảng 8 kB gzip, chỉ khi đăng ký TOTP | Ổn định |

### 7.2 Bỏ

| Gói | Lý do |
|---|---|
| `bootstrap` | Mục 2.2 |

### 7.3 Cân nhắc rồi loại

| Gói | Giấy phép | Lý do loại |
|---|---|---|
| `react-router` 8.5.5 | MIT | 34,4 kB gzip, tính năng data router không dùng (mục 2.9) |
| `three` ở runtime | MIT | 137,5 kB gzip tối thiểu (mục 2.6) |
| `@react-three/fiber` | MIT | Kéo three + reconciler |
| `motion`, `gsap`, `lenis` | MIT / riêng / MIT | Mục 2.5 |
| `eslint-plugin-boundaries` | MIT | `no-restricted-imports` có sẵn đủ cho 4.4 |
| Tailwind, CSS-in-JS | MIT | Mục 2.4 |

Tổng phụ thuộc runtime sau làm lại: React, react-dom, react-markdown, lucide-react, axios, wouter, ogl (lười), 2 gói font,
qrcode (lười, Admin). Bỏ Bootstrap.

## 8. Kế hoạch chuyển đổi (giai đoạn 2)

Mỗi PR nhỏ, ship được, nhánh riêng từ `HBC`, có ảnh trước/sau, axe, `npm test`, ngân sách. App chạy được sau mỗi PR. Màn
cũ và mới không sống song song qua feature flag; trong lúc chuyển, route `/tro-chuyen` có thể tạm render màn chat cũ bọc
trong khung site mới cho tới WP-UI-5.

| WP | Nội dung | Phụ thuộc | Ước lượng |
|---|---|---|---|
| **WP-UI-0** | Dọn nền: `lang="vi"`, title, favicon O8, xoá `App.css` và `src/assets/react.svg`, **không xoá tệp nào trong `public/`** (Q16 "Chưa xoá"; `index.html` ngừng trỏ tới `vite.svg`), `ChisaMark` (dấu O8) làm avatar tạm, `tsconfig`, stylelint + jsx-a11y + `no-restricted-imports` + script ngân sách + từ cấm, `?fixture=` dev | — | S |
| **WP-UI-1** | Token (`tokens.css` theo spec 3.1), font tự host, `base.css`, **`ornaments.css` + `ornaments/`**, component nền tảng `ui/` | 0 | M |
| **WP-UI-2** | **Router + registry + khung site**: `wouter`, `app/router`, `registry.ts`, `SiteShell`, `Rail`, `MobileBar`, `SectionGauge`, `RouteProgress`, `NotFound`, `auth-landing` (đọc query + fragment trước router, `returnTo`); màn chat cũ tạm làm trang `/tro-chuyen`; `/admin` vào registry | 1 | M |
| **WP-UI-3** | Tách `App.jsx`: `SessionProvider`, `useChatTurn`, `useThreads` (không đổi giao diện, có test reducer) | 0 | M |
| **WP-UI-4** | **Hệ section + Trang chủ**: `ScrollPage`, `SectionHead`, `ColourBlock`, `CutEdge`, `FactList`, `ComingSoonSlot`; Hero (dàn dựng, fallback 2D của khung chỉ), "Chisa làm được gì", dải Discord và dữ liệu | 1, 2 | M |
| **WP-UI-5** | Trang Trò chuyện mới: danh sách, `ChatLog`, sợi chỉ, `MessageChisa`, `StreamingMessage`, `StepTimeline`, nguồn, `Composer`, mọi trạng thái spec 6.3; panel cảm xúc (khối màu, `EmotionMeter`, fallback SVG 3D-3); bỏ Bootstrap ở chat | 2, 3 | L |
| **WP-UI-6** | **Trang Tài khoản + WP-6**: 5 mục con, `AuthDialog`, `GuestTransferPrompt`, `privacyApi`, `ExportPanel`, `DeleteAccountDialog`, `ScheduledDeletionPage`, `PendingDeletionDialog`, `/clear` qua `DELETE /me/memory` | 2, 3; backend WP-4 trên `HBC` | L |
| **WP-UI-7** | **3D nền**: `scenes/` (OGL host, capability, pointProgram, loadPoints, tween, `SceneSlot`, `ScrollScene`), 3D-1 khung chỉ (Trang chủ), 3D-3 cộng hưởng (chat), script `bake-points`; công tắc "Hiệu ứng 3D"; rail mở rộng (2.12) | 4, 5 | M |
| **WP-UI-8** | **Trang Giới thiệu**: `ShowcaseSection`, `ScrollSteps`, mục lục; `ParticleShowcase` (2.12: shader đổi model, bộ chọn model, cấp thiết bị); 4 showcase với 3D-2 cuộn chỉ, 3D-4 sách, 3D-5 âm thoa, 3D-6 mạng chỉ, 3D-7 kéo (model hoặc placeholder theo kết quả agent tìm model); fallback SVG từng bước | 4, 7 | L |
| **WP-UI-9** | **Trang Discord giữ chỗ** + kiểm hợp đồng cắm module (test: đổi `load` không sửa file khác) | 4 | S |
| **WP-UI-10** | Admin: bỏ Bootstrap hoàn toàn, component chung, `StepUpDialog`, QR TOTP, bảng audit; gỡ gói `bootstrap`; gỡ mọi tham chiếu tới 4 ảnh của UI cũ, **không xoá tệp** (Q16) | 1, 2 | M |
| **WP-UI-11** | Chuyển động: cắt chỉ, chuyển màn bằng khối, chuyển trang; thu hẹp CSP Caddy (bỏ Google Fonts) | 5, 6 | S |
| **WP-UI-13** | **Asset game**: `gameAssets.ts` + `GameIcon` + tích hợp manifest vào 3D-7/3D-8/3D-9, câu ghi công chân trang; script triển khai `scripts/deploy-game-assets.sh` chép `frontend/public/game-assets/` lên VPS bằng `rsync` vào thư mục web tĩnh (cạnh `dist/`), tạo `manifest.json` từ tệp có thật; chép `points/*.bin`; bộ giải Draco ghim SHA-256 và CSP `'wasm-unsafe-eval'` (2.8); tài liệu bước triển khai trong `docs/` vận hành. Không commit asset | 2, 7, 8 | S |
| **WP-UI-12** | Rà toàn bộ: axe mọi route, bàn phím, NVDA, 320 px, zoom 200 %, ngân sách theo route, checklist slop, một khối màu mỗi khung nhìn; ảnh trước/sau tổng hợp; handover | tất cả | S |

S ≈ ½ ngày, M ≈ 1–2 ngày, L ≈ 2–3 ngày công agent. Đường găng: 0 → 1 → 2 → 4 → 7 → 8. WP-UI-3 chạy song song với 1–2;
WP-UI-5, 6, 9, 10 chạy song song sau 2 (và 3 cho 5, 6).

Gợi ý giao việc: WP-UI-0, 9, 11 nhẹ, hợp Sonnet medium; WP-UI-2, 3, 5, 6, 7, 8 nhiều quyết định, nên Opus. Agent tìm
model 3D (spec 10.3) chạy song song ngay sau khi Sếp duyệt, kết quả cần trước WP-UI-8.

## 9. Rủi ro

| Rủi ro | Khả năng | Ảnh hưởng | Giảm thiểu |
|---|---|---|---|
| Router làm gãy đích luồng xác thực (OAuth, email, xoá tài khoản về `/`) | Trung bình | Cao | `auth-landing` chạy trước router, có test cho từng dạng query/fragment; `returnTo` chỉ nhận đường nội bộ |
| Tách `App.jsx` làm hỏng luồng phiên (refresh, Web Locks, guest token) | Trung bình | Cao | WP-UI-3 riêng, không đổi giao diện, test reducer trước; chạy lại `authUi`/`identityUi` |
| Module dính nhau theo thời gian | Trung bình | Trung bình | `no-restricted-imports` chặn `features/a → features/b` ngoài bảng ngoại lệ; registry là chỗ duy nhất liệt kê trang |
| API WP-4 đổi tên trường | Trung bình | Trung bình | Một lớp `privacyApi.ts`; merge sau khi OpenAPI có trên `HBC` |
| Cảnh 3D làm máy yếu nóng/giật, nhất là Giới thiệu có nhiều cảnh | Trung bình | Trung bình | Một canvas dùng chung, chỉ cảnh trong khung nhìn được vẽ, 0 khung khi đứng yên, hạ bậc, công tắc tắt, fallback SVG |
| OGL ngừng phát triển | Thấp | Thấp | Thư viện nhỏ, không phụ thuộc con, vendor được; mọi chỗ gọi OGL nằm trong `scenes/host.ts` và `pointProgram.ts` |
| Không tìm được model sách/kéo có giấy phép | Trung bình | Thấp | Placeholder procedural (spec 10.3) |
| Asset game lọt vào commit (repo công khai) | Thấp | Cao | `.gitignore` cho `frontend/public/game-assets/`; script ngân sách báo lỗi nếu `git ls-files` có đường `game-assets/` |
| Thiếu asset trên VPS sau triển khai | Trung bình | Thấp | Manifest rỗng thì mọi chỗ đi đường thay thế; script triển khai in danh sách tệp đã chép |
| Sân khấu hạt cháy trắng hoặc giật trên GPU yếu | Trung bình | Trung bình | `gain` theo model, vệt 1/5 điểm, cấp thiết bị và hạ cấp tự động, vòng vẽ dừng khi đứng yên |
| `'wasm-unsafe-eval'` nới CSP | Thấp | Thấp | Chỉ cho biên dịch WASM; script vẫn `'self'`; bộ giải cùng origin ghim SHA-256 (2.8) |
| Model Chisa 3 MB + bộ giải Draco nặng trên mạng yếu | Trung bình | Trung bình | Nạp lười theo vùng, không nạp khi `saveData` hoặc `deviceMemory ≤ 2`, poster WebP trước |
| Đen + đỏ bị đọc là "AI slop" | Trung bình | Trung bình | Spec 15.3: hai vai trò của đỏ, một khối mỗi khung nhìn, bố cục cắt chéo, đen tuyền thay xám |
| Trang kể chuyện làm chậm đường vào chat | Thấp | Trung bình | CTA "Trò chuyện với Chisa" ở hero, rail luôn có Trò chuyện; chunk chat không phụ thuộc chunk Trang chủ |
| `clip-path` cắt mất focus ring | Trung bình | Trung bình | Focus ring vẽ trên phần tử bọc ngoài; kiểm trong WP-UI-1 |
| Lời persona bị sửa vô tình khi chuyển component | Trung bình | Cao (CON-001) | Chuỗi persona lấy từ server/hằng số cũ, không chép lại; test so khớp `GREETING` và câu tâm trạng |
| Ảnh nhạy cảm trong `public/` bị tải công khai | Đang xảy ra | Cao | Q16: Sếp chọn "Chưa xoá". UI mới không tải các ảnh này; việc xoá tệp và dọn lịch sử git là quyết định riêng của Sếp |
