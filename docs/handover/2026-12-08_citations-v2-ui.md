# Giao diện trích dẫn v2 trên web và Discord

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (agent giao diện) |
| Nhánh / PR | `feat/cit-ui` (tách từ `feat/citations-v2`), chưa có PR |
| Yêu cầu | GRD-005, ADV-013; thiết kế ở [citations-v2](../design/citations-v2.md) |

## Thay đổi

- **Web (`frontend/src/chat/`):**
  - `steps.js`, `StepTimeline.jsx`: dòng thời gian bước, nhận `agent.step` và `evidence.added`. Khi xong thu gọn thành "Đã tra N nguồn · x,y s", bấm để mở lại. Lịch sử không có bước.
  - `citations.js`: chuẩn hoá citation cũ và mới, kiểm tra link và ảnh, tách `[n]`, plugin rehype cho `react-markdown`.
  - `CitedMarkdown.jsx`, `CitationDialog.jsx`: nhãn `[n]` có thẻ xem trước (rê chuột hoặc focus) và `<dialog>` thẻ đầy đủ.
  - `SourceGrid.jsx`: lưới nguồn nhóm theo tầng, thay dòng "Nguồn:" cũ.
  - `chatV2.js`: `streamTurn` có thêm `onStep`, `onEvidence`.
- **Discord:** `src/utils/sources.js` dựng embed "Nguồn" (tối đa 10 dòng `[n] tiêu đề — link`); `replyWithChunks` gắn embed vào tin cuối.

## Quyết định

- Không thêm thư viện. `[n]` được xử lý bằng plugin rehype tự viết trên cây markdown, nên không cần chèn HTML thô, và `[n]` trong link hay code không bị đụng.
- `[n]` chỉ thành nhãn khi `n` có trong citations. Khi đang stream chưa có citations nên `[n]` còn là chữ, thành nhãn lúc `turn.completed`.
- Citation cũ (không có `index`, `tier`): đánh số theo thứ tự mảng; tầng suy từ `source_kind` (`web` thành nhóm "Web", không phải tư liệu gốc).
- Ảnh chỉ nhận đường dẫn dưới `<API v2>/images/`, link chỉ `http(s)` không kèm tài khoản.
- Test web dùng `node --test` sẵn có của dự án, không phải vitest.

## Kiểm tra

- Web: `npm test` 56 test đạt; `npm run lint` và `npm run build` sạch.
- Discord: test mới và `replyFormatting` đạt (11/11). 5 file test cũ (`coreRagChatV2`, `linkCommands`, `memoryCommand`, `modeCommand`, `traceparent`) lỗi sẵn vì thiếu biến môi trường `DISCORD_TOKEN` khi chạy `npm test` trần.

## Chưa kiểm tra

- Chưa chạy trình duyệt thật với backend v2 (hover, dialog, bố cục di động); mới có test đơn vị và build.
- Chưa thử embed trên Discord thật.

## Việc còn lại

- Chủ dự án duyệt nhãn mới (PER-005): "Tư liệu gốc", "Thẻ dữ liệu", "Thoại", "Web chính thức", "Wiki", "Cộng đồng", "Web", "không phải tư liệu gốc", "Nguồn trích dẫn", "Nguồn", "Mở trang nguồn ↗", "Đã tra N nguồn · x,y s", "Đã xong · x,y s", "Đang chạy", "Xong", "Bỏ qua", "Nguồn đã tra", "Đóng", đuôi Discord " · web, không phải tư liệu gốc".
- Embed Discord đang cắt ở 10 nguồn, không báo số nguồn bị lược.
