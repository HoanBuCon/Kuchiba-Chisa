# Tài liệu công nghệ: giao diện web Chisa, bản làm lại

Ngày: 2026-12-26. Trạng thái: **bản nháp chờ Sếp duyệt** (giai đoạn 1). Đi kèm [spec.md](spec.md).
Nguồn quy tắc: SRS v2 §14 (STD-JS-001 TypeScript cho code mới, STD-JS-002 không bí mật ở frontend), CONTRIBUTING,
[ai-slop-guide.md](ai-slop-guide.md).

## 1. Hiện trạng đo được

| Hạng mục | Giá trị (build `vite build` trên `HBC` b42733b) |
|---|---|
| JS ban đầu | `index.js` 439,5 kB, **142,2 kB gzip** |
| CSS | `index.css` 266,1 kB, **37,9 kB gzip** (phần lớn là Bootstrap, import hai lần) |
| Admin | `AdminConsole.js` 15,9 kB, 5,4 kB gzip (đã lazy) |
| Font | Inter 5 độ đậm từ Google Fonts qua `@import` (chặn render, gửi IP người dùng sang Google) |
| Ảnh màn đầu | `dance_chisa.gif` 5,4 MB (logo + mỗi tin nhắn), `chisa_drink.gif` 2,6 MB |
| `public/` | khoảng 41 MB, gồm nhiều ảnh không dùng; tất cả tải công khai được |
| Cấu trúc | `App.jsx` 1 129 dòng chứa sidebar, chat, cảm xúc, lịch sử, `/clear`; `index.css` 1 001 dòng |
| Test | `node --test` cho lớp dữ liệu (`adminApi`, `authUi`, `chatV2`, `citationsV2`, `config`, `identityUi`, `memoryApi`, `turnstile`) |

Lớp dữ liệu (`chatV2.js`, `auth.js`, `turnstile.js`, `memoryApi.js`, `adminApi.js`, `config.js`, `chat/citations.js`,
`chat/steps.js`) đã tách khỏi UI và có test. **Bản làm lại giữ nguyên lớp này**; chỉ thay lớp hiển thị.

## 2. Quyết định stack

### 2.1 Giữ

| Thành phần | Lý do |
|---|---|
| **React 19 + Vite 7** | Đang chạy tốt, lớp dữ liệu và test gắn với nó; đổi framework không đem lại gì cho app chat một trang |
| **react-markdown** | Đang render câu trả lời và plugin `rehypeCitations`; thay sẽ phải viết lại đường nguồn |
| **lucide-react** | Icon một nét, tree-shake theo icon; hợp quy tắc W1 |
| **axios** | Lớp dữ liệu đang dùng; không đụng (stream SSE đã dùng `fetch`) |
| **`node --test`** | Test hiện có; thêm test cho logic mới cùng kiểu |

### 2.2 Bỏ

| Thành phần | Lý do | Thay bằng |
|---|---|---|
| **Bootstrap 5** (CSS, import hai lần) | Khoảng 30 kB gzip CSS, không theme, kéo palette framework (T3, phát hiện #10) | CSS tự viết theo token |
| Google Fonts `@import` | Chặn render, gửi IP ra ngoài, CSP phải mở `fonts.googleapis.com` | `@fontsource` tự host |
| `App.css`, `vite.svg`, `react.svg` | Chết | Xoá |
| GIF làm avatar/logo | 5,4 MB, chuyển động vô hạn (A1) | Ảnh tĩnh WebP do Sếp chọn (Q8), wordmark chữ |

### 2.3 TypeScript

STD-JS-001 nói code frontend mới **nên** là TypeScript. Đề xuất (Q13 trong báo cáo):

- Thêm `typescript` + `tsconfig.json` với `allowJs: true`, `checkJs: false`, `strict: true` cho tệp `.ts/.tsx`.
- **Component và module mới viết bằng `.tsx`/`.ts`.** Lớp dữ liệu `.js` hiện có giữ nguyên, thêm `.d.ts` mỏng khi cần.
- Vite build TS không cần plugin thêm; kiểm kiểu bằng `tsc --noEmit` trong `npm run typecheck`.
- `node --test` chạy được `.ts` bằng `--experimental-strip-types` (Node 22.6+) cho test của logic mới; nếu Node ở CI cũ
  hơn thì logic thuần (không JSX) viết `.js` + JSDoc.

### 2.4 CSS

- **CSS thuần + CSS Modules** (Vite hỗ trợ sẵn, không phụ thuộc). Một tệp `Component.module.css` cạnh mỗi component.
- **Token** ở `src/styles/tokens.css` (custom properties, hai khối `:root` / `[data-theme="dark"]` +
  `@media (prefers-color-scheme: dark)` khi chọn "Hệ thống").
- **Lớp nền** `src/styles/base.css`: reset tối thiểu, `@font-face` (qua `@fontsource`), focus ring, `prefers-reduced-motion`,
  tiện ích `.u-chamfer-sm/lg`, `.u-visually-hidden`, `.u-hatch`.
- **Cascade layers** `@layer reset, base, components, utilities;` để tránh xung đột specificity.
- Không Tailwind (thêm bước build và từ vựng mới cho một app nhỏ; token CSS đủ dùng), không CSS-in-JS (chi phí runtime).
- `clip-path` cho góc vát; `@container` query cho component co giãn theo cột (thẻ nguồn, panel cảm xúc).

### 2.5 Chuyển động

- **CSS transitions + `@keyframes` + Web Animations API**, không thư viện. Mọi chuyển động trong spec mục 7 là đổi
  opacity/transform/clip-path/kích thước, vừa sức CSS.
- Mở/đóng `<dialog>` có chuyển động dùng `@starting-style` + `transition-behavior: allow-discrete` (Chrome 117+, Safari
  17.5+, Firefox 129+); trình duyệt cũ hơn hiện tức thì, không mất chức năng.
- Hook `useReducedMotion()` (đọc `matchMedia`) cho chỗ JS cần biết (3D, cắt chỉ).
- Loại: `motion` (framer-motion) khoảng 15–35 kB gzip, `gsap` (giấy phép riêng không phải OSI), `lenis` (cuộn mượt, đi
  ngược A3 và gây khó cho trình đọc màn hình).

### 2.6 3D

| Phương án | Kích thước (gzip, ước lượng) | Giấy phép | Kết luận |
|---|---|---|---|
| three.js (r188) | khoảng 130–170 kB cho `Points` + `ShaderMaterial` sau tree-shake | MIT | Loại: gấp 8 lần nhu cầu |
| @react-three/fiber 9 + three | thêm khoảng 40 kB | MIT | Loại |
| OGL 1.0.11 | khoảng 10–25 kB tuỳ phần dùng | Unlicense | Dự phòng nếu tự viết gặp khó |
| **WebGL2 tự viết** | **≤ 8 kB** | của dự án | **Chọn** |

Lý do chọn tự viết: cả hai cảnh chỉ cần **một** draw call `gl.POINTS`, một shader nội suy vị trí giữa hai bộ toạ độ, ma
trận camera đơn giản. Không cần scene graph, ánh sáng, tải glTF.

Thiết kế module `src/scenes/`:

```
scenes/
  capability.ts      # canUse3D(): WebGL2, reduced motion, saveData, deviceMemory
  pointRenderer.ts   # tạo context, compile 2 shader, 1 VAO, vẽ; xử lý webglcontextlost; DPR cap
  orbit.ts           # xoay camera theo kéo chuột/chạm (chỉ khi người dùng chủ động)
  resonance.ts       # 3D-1: sinh 8 helix + lõi, cập nhật bán kính theo 8 giá trị
  shears.ts          # 3D-2: nạp public/scenes/shears.bin hoặc placeholder procedural; hoạt ảnh khép lưỡi
  SceneSlot.tsx      # giữ chỗ, IntersectionObserver, visibilitychange, React.lazy cho cảnh, fallback SVG
  fallback/          # ResonanceFallback.tsx, ShearsFallback.tsx (SVG)
```

- Shader: vertex nhận `aPosA`, `aPosB`, `aSeed`, uniform `uMix`, `uTime`, `uPointSize`, `uMvp`; fragment vẽ điểm vuông
  (không tròn, khớp ngôn ngữ vát) với alpha theo độ sâu. Không ánh sáng.
- Định dạng `.bin`: header 16 byte (magic `CHPT`, version, số điểm, hệ số lượng tử), rồi `Int16 × 3 × n`. Tạo bằng script
  dev-only `frontend/scripts/bake-points.mjs` (đọc OBJ/GLB, lấy mẫu bề mặt theo diện tích tam giác). Script không chạy
  trong build, kết quả commit vào `public/scenes/`.
- Hiệu năng:
  - `devicePixelRatio` cắt ở 1,5 (1 khi `hardwareConcurrency ≤ 4`).
  - Ba bậc số điểm: 12 000 / 6 000 / 3 000; hạ bậc tự động nếu 30 khung liên tiếp > 33 ms; xuống dưới bậc thấp nhất thì
    chuyển sang SVG.
  - Chỉ vẽ khi có thay đổi (dữ liệu, kéo xoay, hoạt ảnh đang chạy). Đứng yên = không có `requestAnimationFrame`.
  - Dừng khi ra khỏi màn hình hoặc tab ẩn; `loseContext()` khi `SceneSlot` unmount.
- Màu đọc từ token bằng `getComputedStyle` khi đổi chủ đề.

### 2.7 Font

| Gói | Phiên bản | Giấy phép | Tệp dùng | Ước lượng |
|---|---|---|---|---|
| `@fontsource/be-vietnam-pro` | 6.0.0 | OFL-1.1 | 400, 600 × (`latin`, `latin-ext`, `vietnamese`) WOFF2 | khoảng 3 × 2 × 12 kB; trình duyệt chỉ tải subset cần (`unicode-range`) |
| `@fontsource/chakra-petch` | 6.0.0 | OFL-1.1 | 600 × 3 subset | khoảng 3 × 13 kB |

Import từng tệp CSS subset cụ thể (không import gói gốc) để Vite chỉ phát ra đúng các tệp đó. Preload 2 tệp
`vietnamese` + `latin` của Be Vietnam Pro 400 trong `index.html`. Không có bản variable cho Be Vietnam Pro trên
fontsource (đã kiểm `npm view`).

### 2.8 CSP

Bỏ Google Fonts cho phép **thu hẹp** CSP ở `deploy/caddy/Caddyfile`: xoá `https://fonts.googleapis.com` khỏi `style-src`
và `https://fonts.gstatic.com` khỏi `font-src`. Canvas WebGL và blob tải dữ liệu nằm trong `'self'`, `blob:` đã có ở
`img-src`; tải tệp ZIP dùng `URL.createObjectURL` + `<a download>` không cần thêm chỉ thị. Đổi CSP là PR riêng, sau khi
font tự host đã lên (WP-UI-1).

## 3. Ngân sách hiệu năng

Môi trường mục tiêu: VPS 4 vCPU / 8 GB (Caddy nén gzip/zstd, sau Cloudflare), máy khách yếu: laptop 4 nhân đời cũ, điện
thoại Android tầm trung, 4G.

| Chỉ số | Hiện tại | Ngân sách | Cách đo |
|---|---|---|---|
| JS ban đầu (chat) | 142,2 kB gzip | **≤ 130 kB gzip** | `vite build` + script `scripts/bundle-budget.mjs` đọc `dist/.vite/manifest.json`, cộng gzip các chunk của entry |
| CSS ban đầu | 37,9 kB gzip | **≤ 20 kB gzip** | như trên |
| Font màn đầu | (Google, không đo) | **≤ 60 kB** tải thực | Network panel trình duyệt tích hợp |
| Ảnh màn đầu | > 5 MB | **≤ 40 kB** (avatar WebP + favicon) | Network panel |
| Chunk 3D (renderer + 1 cảnh) | 0 | **≤ 12 kB gzip** | manifest |
| Dữ liệu điểm `shears.bin` | 0 | **≤ 64 kB** | kích thước tệp |
| Chunk Admin | 5,4 kB gzip | ≤ 15 kB gzip | manifest |
| Chunk luồng xoá/tải dữ liệu (lazy) | 0 | ≤ 8 kB gzip | manifest |
| LCP (4G, máy tầm trung, mô phỏng CPU ×4) | chưa đo | **≤ 2,5 s** | Performance panel |
| INP | chưa đo | **≤ 200 ms** (gõ phím khi đang stream) | Performance panel |
| CLS | chưa đo | **≤ 0,05** | Performance panel |
| 3D | — | 60 fps desktop; sàn 30 fps rồi hạ bậc; 0 khung khi đứng yên | `requestAnimationFrame` đếm khung trong chế độ dev |
| Bộ nhớ GPU | — | ≤ 1 context WebGL tại một thời điểm | kiểm thủ công |

Ghi chú:

- Mức 130 kB vì React 19 + react-dom khoảng 60 kB, react-markdown + remark/rehype khoảng 45 kB, phần còn lại là app. Muốn
  giảm sâu hơn phải lazy react-markdown, không đáng vì câu trả lời đầu tiên cần nó ngay.
- Stream token: render theo khung (`requestAnimationFrame` gom token) để không re-render mỗi token; danh sách tin dùng
  `content-visibility: auto` cho tin cũ thay vì virtualize.
- Trên VPS: tệp tĩnh có hash cache 1 năm `immutable`; `index.html` `no-cache`. Đây là cấu hình Caddy, PR riêng nếu chưa có.

## 4. Cấu trúc thư mục

```
frontend/
  index.html                  # lang="vi", <title>Chisa</title>, favicon, preload font, <noscript>
  public/
    favicon.svg
    avatar/chisa.webp         # do Sếp chọn (Q8)
    scenes/shears.bin         # 3D-2 (nếu có model)
    privacy.html              # giữ
  scripts/
    bake-points.mjs           # dev-only: mesh -> .bin
    bundle-budget.mjs         # kiểm ngân sách sau build
  src/
    main.tsx                  # mount, import styles/index.css
    app/
      App.tsx                 # định tuyến /admin, ErrorBoundary, ThemeProvider, SessionProvider
      AppShell.tsx + .module.css
      session/                # SessionProvider: gói logic phiên hiện ở App.jsx (anonymous, account, refresh, Web Locks)
      theme/                  # ThemeProvider, useReducedMotion
    styles/
      tokens.css  base.css  index.css
    ui/                       # component nền tảng (mục 5.1 spec), mỗi cái một thư mục
      Button/ IconButton/ TextField/ Dialog/ ConfirmDialog/ Sheet/ Drawer/ StatusRegion/ InlineAlert/
      Skeleton/ ProgressBar/ KeyValueList/ Table/ EmptyState/ ErrorState/ Tooltip/ Switch/ ...
    features/
      chat/
        ChatScreen.tsx        # container: dữ liệu + trạng thái
        ChatLog/ MessageUser/ MessageChisa/ StreamingMessage/ ThreadGutter/ Composer/ SystemLine/
        StepTimeline/ citations/ (CitationPill, CitationDialog, SourceList, TierBadge, PreviewCard)
        useChatTurn.ts        # gói streamTurn + reducer stream hiện ở App.jsx
        useThreads.ts         # gói listThreads/loadTurns/rename/delete
        clearMemory.ts        # gọi DELETE /api/v2/me/memory (+ nhánh v1 khi CHAT_V2=false)
      conversations/          # ConversationList, Rail
      emotion/                # ContextPanel, EmotionMeter, MoodCaption
      auth/                   # AuthDialog, ProviderButton, PendingDeletionDialog
      account/                # AccountSheet, LoginMethods, GuestTransferPrompt, Appearance
      memory/                 # LongTermMemory (MemorySettings mới)
      privacy/                # ExportPanel, DeleteAccountDialog, ScheduledDeletionPage, privacyApi.ts
      admin/                  # AdminShell, LoginForm, MfaEnrollment, RecoveryCodes, StepUpDialog, RoleManager, Audit*
    scenes/                   # mục 2.6
    # lớp dữ liệu giữ nguyên tên và vị trí cho tới khi có lý do chuyển:
    auth.js  chatV2.js  turnstile.js  memoryApi.js  adminApi.js  config.js  chat/citations.js  chat/steps.js
  test/                       # node --test, giữ các tệp hiện có, thêm privacyApi.test.js, clearMemory.test.js, ...
```

Quy tắc:

- Container (`*Screen.tsx`, hook `use*`) lo dữ liệu và trạng thái; component trình bày chỉ nhận props.
- Mỗi component ≤ 200 dòng; quá thì tách.
- Không prop drilling quá 3 tầng: phiên và chủ đề đi qua Context; còn lại là state cục bộ hoặc nâng lên một tầng.
- Không thêm thư viện quản lý state hay data-fetching: phạm vi app nhỏ, `useReducer` + Context đủ.
- Lớp dữ liệu mới (`privacyApi.ts`) theo đúng mẫu `memoryApi.js`: hàm thuần nhận `fetchImpl` để test được bằng
  `node --test`.

## 5. Lớp dữ liệu mới cho WP-6

`features/privacy/privacyApi.ts` (hàm thuần, có test):

| Hàm | API | Ghi chú |
|---|---|---|
| `requestAccountDeletion({token, password?, idempotencyKey})` | `POST /api/v2/me/account/deletion` | body `{current_password?, confirm: "delete my account"}`; trả `{kind: 'scheduled', eraseAfter} \| {kind: 'reauth_required'} \| {kind: 'admin_role_active'} \| {kind: 'pending', eraseAfter} \| {kind: 'wrong_password'}` |
| `cancelAccountDeletion(cancelToken)` | `POST /api/v1/auth/deletion/cancel` | trả phiên mới như `login` |
| `parsePendingDeletion(errorOrFragment)` | — | nhận lỗi 409 của `auth.login` hoặc fragment OAuth, trả `{cancelToken, eraseAfter?}` |
| `requestExport(token)` | `POST /api/v2/me/exports` | 202 → `{id, status}`; 429 → `{retryAt}` từ `Retry-After` (giây hoặc HTTP date) |
| `listExports(token)` | `GET /api/v2/me/exports` | chọn tệp mới nhất còn hạn |
| `downloadExport(token, id)` | `GET /api/v2/me/exports/{id}/download` | `fetch` → `Blob`; 404/409 phân loại |
| `clearMemory(token)` | `DELETE /api/v2/me/memory` | 204 → `done`; 202 → `pending_retry` |

Thay đổi ở lớp dữ liệu hiện có (nhỏ, có test):

- `auth.js` `login`: chuyển lỗi 409 `account_pending_deletion` thành lỗi có `code` và `cancelToken` (hiện chỉ ném
  `Error(message)`). Không đổi chữ ký hàm.
- `auth.js` `consumeOAuthRedirect`: đọc thêm `cancel_token` khi `auth_error=account_pending_deletion`, xoá fragment.
- `auth.js` `startOAuth`: thêm tham số tuỳ chọn `intent` (`'reauth'`) cho xác thực lại.
- `getCapabilities`: không đổi; UI đọc `account_deletion`.

API phụ thuộc WP-4/5 đang làm song song. PR WP-UI-6 chỉ merge sau khi `docs/api/openapi.json` trên `HBC` có đủ route; nếu
lệch tên trường, sửa ở `privacyApi.ts` (một chỗ).

Đề nghị gửi WP-4 (không chặn): đưa `erase_after` vào body 409 `account_pending_deletion` và vào fragment OAuth, để hộp
"Tài khoản đang chờ xoá" hiện được ngày.

## 6. Kiểm thử

### 6.1 Tự động

| Loại | Công cụ | Phạm vi |
|---|---|---|
| Logic | `node --test` (có sẵn) | Lớp dữ liệu cũ + mới; reducer stream; `canUse3D`; ánh xạ cảm xúc → hình học; parse `Retry-After`; parse fragment |
| Kiểu | `tsc --noEmit` (mới) | Tệp `.ts/.tsx` |
| Lint JS | `eslint` (có sẵn) + `eslint-plugin-jsx-a11y` | Cấm `div onClick`, thiếu `alt`, thiếu nhãn |
| Lint CSS | `stylelint` + `stylelint-declaration-strict-value` | Màu, cỡ chữ, khoảng cách, bán kính, thời lượng phải là `var(--…)` ngoài `tokens.css`; cấm `outline: none` không kèm thay thế |
| Ngân sách | `scripts/bundle-budget.mjs` | Thất bại nếu vượt mục 3 |
| Từ cấm | script grep nhỏ | Chuỗi chrome: không `!`, không emoji, không "Xóa" (dấu cũ), không `window.confirm` |
| OpenAPI | `make openapi-check` (có sẵn) | Không trôi (UI không đổi API) |

### 6.2 Truy cập

- `axe-core` (MPL-2.0, devDependency) nạp **chỉ trong chế độ dev** qua `import.meta.env.DEV` hoặc chèn bằng
  `javascript_tool` của trình duyệt tích hợp; chạy cho mỗi màn và trạng thái ở spec mục 13. Không có trong bundle production.
- Thủ công theo spec 12.3.

### 6.3 Ảnh trước/sau

- Trình duyệt tích hợp của Claude Desktop (`preview_start` với `vite`), `resize_window` 1440×900 và 375×812, chủ đề sáng
  và tối, `prefers-reduced-motion` (emulate qua `matchMedia` override trong dev).
- Dữ liệu giả cho trạng thái: một `?fixture=` chỉ có trong dev (`import.meta.env.DEV`) nạp bộ dữ liệu tĩnh (lượt có
  nguồn, lỗi, trống, đang stream) để chụp ổn định mà không gọi LLM. Không bao giờ có trong build production.
- Ảnh trước chụp từ `freeze/ui-v1`. Ảnh đính kèm PR, **không** commit vào repo (tránh phình repo); nếu cần lưu, để ở
  `docs/design/ui-redesign/screens/` dạng WebP ≤ 150 kB mỗi ảnh.

## 7. Phụ thuộc

### 7.1 Thêm

| Gói | Loại | Phiên bản | Giấy phép | Kích thước gửi tới người dùng | Bảo trì |
|---|---|---|---|---|---|
| `@fontsource/be-vietnam-pro` | dependency | 6.0.0 | OFL-1.1 (font), MIT (CSS) | chỉ các WOFF2 được import, khoảng 12 kB mỗi subset/độ đậm | Cập nhật 25/12/2026 |
| `@fontsource/chakra-petch` | dependency | 6.0.0 | OFL-1.1 / MIT | khoảng 13 kB mỗi subset | Cập nhật 25/12/2026 |
| `typescript` | dev | 5.x hiện hành | Apache-2.0 | 0 | Microsoft, liên tục |
| `stylelint` | dev | 18.3.0 | MIT | 0 | Cập nhật 23/12/2026 |
| `stylelint-declaration-strict-value` | dev | 1.13.0 | MIT | 0 | Cập nhật 11/11/2026 |
| `eslint-plugin-jsx-a11y` | dev | hiện hành | MIT | 0 | Hoạt động |
| `axe-core` | dev | 4.14.1 | MPL-2.0 (dùng nguyên gói, không sửa mã, chỉ dev) | 0 | Deque, cập nhật 17/12/2026 |
| `qrcode-generator` (chỉ nếu Q9 duyệt) | dependency, trong chunk Admin | 2.0.4 | MIT | khoảng 8 kB gzip, chỉ trong chunk Admin | Cập nhật 08/2025, ổn định, không phụ thuộc con |

### 7.2 Bỏ

| Gói | Lý do |
|---|---|
| `bootstrap` | Mục 2.2 |

### 7.3 Cân nhắc rồi loại

| Gói | Giấy phép | Lý do loại |
|---|---|---|
| `three` 0.188 | MIT | Quá lớn cho một draw call (mục 2.6) |
| `@react-three/fiber` 9.8 | MIT | Kéo theo three + reconciler |
| `ogl` 1.0.11 | Unlicense | Dự phòng; chỉ thêm nếu tự viết vượt 2 ngày công |
| `motion` 15 | MIT | CSS + WAAPI đủ |
| `gsap` 3.15 | Giấy phép riêng "no charge", không OSI | Rủi ro giấy phép |
| `lenis` 1.3 | MIT | Cuộn mượt trái A3 |
| Tailwind, CSS-in-JS | MIT | Mục 2.4 |
| `@axe-core/playwright` | MPL-2.0 | Không thêm Playwright; dùng trình duyệt tích hợp |

Tổng phụ thuộc runtime sau làm lại: React, react-dom, react-markdown, lucide-react, axios, 2 gói font (+ qrcode nếu
duyệt). Ít hơn hiện tại một gói lớn (Bootstrap).

## 8. Kế hoạch chuyển đổi (giai đoạn 2)

Mỗi PR nhỏ, ship được, nhánh riêng từ `HBC`, có ảnh trước/sau, axe, `npm test`, ngân sách. Không có "big bang": app chạy
được sau mỗi PR. Màn cũ và mới **không sống song song qua feature flag** (tốn gấp đôi CSS); thay theo màn, mỗi PR thay
trọn một vùng.

| WP | Nội dung | Phụ thuộc | Ước lượng |
|---|---|---|---|
| **WP-UI-0** | Dọn nền: `lang="vi"`, title, favicon, xoá `App.css`/`vite.svg`/`react.svg`, `tsconfig`, stylelint + jsx-a11y + script ngân sách + từ cấm, `?fixture=` dev | — | S |
| **WP-UI-1** | Token + font tự host + `base.css` (focus ring, reduced motion, layers) + component nền tảng `ui/` (Button, IconButton, TextField, Dialog, ConfirmDialog, StatusRegion, InlineAlert, Skeleton, EmptyState, ErrorState) | 0 | M |
| **WP-UI-2** | Tách `App.jsx`: `SessionProvider`, `useChatTurn`, `useThreads` (không đổi giao diện, có test reducer) | 0 | M |
| **WP-UI-3** | `AppShell` + `ConversationList`/`Rail` + responsive 4 bậc + mobile; bỏ Bootstrap khỏi `main.jsx`/`index.css` ở màn chat | 1, 2 | M |
| **WP-UI-4** | Luồng chat: `ChatLog`, `MessageChisa` vát, `ThreadGutter` sợi chỉ, `StreamingMessage`, `StepTimeline`, nguồn, `Composer`, mọi trạng thái 6.3; thay `window.confirm` xoá cuộc trò chuyện | 3 | L |
| **WP-UI-5** | `ContextPanel`: `EmotionMeter` một sắc, `MoodCaption`, fallback SVG của 3D-1 | 3 | S |
| **WP-UI-6** | Tài khoản: `AuthDialog`, `AccountSheet` (đăng nhập, phương thức, trí nhớ dài hạn, giao diện), `GuestTransferPrompt`; **WP-6 của thiết kế xoá/tải dữ liệu**: `privacyApi`, `ExportPanel`, `DeleteAccountDialog`, `ScheduledDeletionPage`, `PendingDeletionDialog`, `/clear` qua `DELETE /me/memory` | 1, 3; backend WP-4/5 trên `HBC` | L |
| **WP-UI-7** | Admin: bỏ Bootstrap hoàn toàn, component chung, `StepUpDialog`, QR (nếu Q9), bảng audit; gỡ gói `bootstrap` | 1 | M |
| **WP-UI-8** | 3D: `scenes/` renderer, `capability`, 3D-1 `ResonanceScene`, 3D-2 `ShearsScene` (model hoặc placeholder), script `bake-points`; công tắc "Hiệu ứng 3D" | 5, 6 | M |
| **WP-UI-9** | Chuyển động dàn dựng: khoảnh khắc mở đầu, cắt chỉ, chuyển màn bằng khối; thu hẹp CSP Caddy (bỏ Google Fonts) | 4, 6 | S |
| **WP-UI-10** | Rà toàn bộ: axe mọi màn, bàn phím, NVDA, 320 px, zoom 200 %, ngân sách, checklist slop; ảnh trước/sau tổng hợp; handover | tất cả | S |

S ≈ ½ ngày, M ≈ 1–2 ngày, L ≈ 2–3 ngày công agent. Đường găng: 0 → 1 → 3 → 4/6. WP-UI-5, 7 chạy song song sau 1/3.

Gợi ý giao việc: WP-UI-0, 5, 7, 9 nhẹ, hợp Sonnet medium; WP-UI-2, 4, 6, 8 nhiều quyết định, nên Opus.

## 9. Rủi ro

| Rủi ro | Khả năng | Ảnh hưởng | Giảm thiểu |
|---|---|---|---|
| Tách `App.jsx` làm hỏng luồng phiên (refresh, Web Locks, guest token) | Trung bình | Cao | WP-UI-2 riêng, không đổi giao diện, viết test reducer trước; chạy lại `authUi`/`identityUi` |
| API WP-4/5 đổi tên trường so với tài liệu thiết kế | Trung bình | Trung bình | Một lớp `privacyApi.ts`; merge WP-UI-6 sau khi OpenAPI có trên `HBC` |
| 3D làm máy yếu nóng/giật | Thấp | Trung bình | Điều kiện bật (spec 10.4), hạ bậc tự động, 0 khung khi đứng yên, công tắc tắt |
| Không tìm được model kéo có giấy phép | Trung bình | Thấp | Placeholder procedural (spec 10.3) |
| Font thiếu glyph tiếng Việt hiếm | Thấp | Trung bình | Phép thử F2 trong WP-UI-1, fallback `system-ui` |
| `clip-path` vát cắt mất focus ring | Trung bình | Trung bình | Focus ring vẽ trên phần tử bọc ngoài, không trên phần tử bị clip; kiểm trong WP-UI-1 |
| `@starting-style` chưa có ở trình duyệt cũ | Thấp | Thấp | Hiện tức thì, không mất chức năng |
| Motif sợi chỉ bị coi là trang trí | Thấp | Trung bình | Mọi trạng thái sợi chỉ gắn dữ liệu thật (spec 2.2); Q1, Q2 |
| Lời persona bị sửa vô tình khi chuyển component | Trung bình | Cao (CON-001) | Chuỗi persona lấy từ server/hằng số cũ, không chép lại; script so khớp chuỗi `GREETING` và câu tâm trạng trong test |
| Đổi hai bề mặt sáng/tối làm người dùng quen giao diện tối hiện tại khó chịu | Trung bình | Thấp | Theo hệ thống + công tắc (Q3) |
| Ảnh nhạy cảm trong `public/` bị tải công khai | Đang xảy ra | Cao | Q8; dọn trong WP-UI-0 nếu Sếp duyệt |
