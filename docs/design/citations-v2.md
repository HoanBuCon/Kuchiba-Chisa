# Trích dẫn v2 và tiến trình từng bước trên SSE

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Trạng thái | Đang thực hiện; phần diễn đàn cộng đồng chờ chủ dự án duyệt ([ADR-0009](../adr/0009-community-web-tier.md)) |
| Yêu cầu SRS | GRD-001, GRD-002, GRD-005, ADV-013, KNW-008, KNW-010, mục 8.2, PER-005, MON-013 |
| Tham chiếu | IndexBeast (`Elden-Ring/web/src/components/chat/{CitationPopover,SourceList,answerMedia}`, `backend/app/rag/generator.py`) |

## 1. Hiện trạng

- **Chisa.**
  - `turn.completed.citations` chỉ có `evidence_id`, `title_or_url`, `source_kind`, `quote`.
  - Web SPA chỉ hiện một dòng "Nguồn:" với các link, không có số `[n]` trong câu.
  - Discord bỏ qua trích dẫn.
  - Nguồn web được nối vào cuối câu trả lời dưới dạng văn bản.
  - `agent.step` chỉ có ở Agentic. Advanced phát `evidence.added` nhưng frontend bỏ qua.
- **IndexBeast.**
  - LLM tự viết `[n]`, sau đó backend kiểm tra số đó có khớp bằng chứng không. Sai thì bỏ cả câu trả lời.
  - Bấm `[n]` mở popover trích đoạn. Danh sách nguồn có nhãn "Nguồn web".
  - Ảnh gắn theo chỉ số nguồn, kèm giấy phép.

## 2. Cải tiến so với IndexBeast

| Vấn đề ở IndexBeast | Cách làm ở Chisa v2 |
|---|---|
| LLM đánh số, server chỉ kiểm hậu kỳ | **Server đánh số.** Mỗi claim đã kiểm chứng gắn đúng một evidence (GRD-001). Server chèn `[n]` sau câu của claim đó. Số `[n]` không thể bịa. |
| Số thứ tự theo danh sách evidence, có thể nhảy cóc (`[1] [4]`) | Đánh số theo **thứ tự xuất hiện đầu tiên** trong câu trả lời: luôn `[1]`, `[2]`, … liên tục |
| Popover chỉ có tiêu đề và trích đoạn | Thẻ nguồn có tiêu đề, mục, trích đoạn, **ảnh thực thể** (ADR-0003), **tầng tin cậy** và link |
| Nguồn web chỉ có nhãn phụ | Nguồn chia nhóm theo tầng: Tư liệu gốc, Thoại, Web chính thức, Wiki, Cộng đồng. Web và cộng đồng có cảnh báo "không phải tư liệu gốc" (ADV-013) |
| Trạng thái stream chỉ là một chuỗi | **Dòng thời gian từng bước** giống ChatGPT và Claude: hiểu câu hỏi → tra cứu (N nguồn, tên nguồn hiện dần) → sửa sai → web → soạn → kiểm chứng. Khi xong thì thu gọn thành "Đã tra N nguồn · x,y s" |

## 3. Hợp đồng dữ liệu

### 3.1 `turn.completed.citations[]` (thêm trường, giữ trường cũ để lịch sử cũ vẫn đọc được, GRD-005)

```json
{
  "index": 1,
  "evidence_id": "wiki:123:4",
  "title_or_url": "https://wutheringwaves.fandom.com/wiki/Chisa",
  "title": "Chisa",
  "url": "https://wutheringwaves.fandom.com/wiki/Chisa",
  "section": "Profile > Background",
  "source_kind": "wiki",
  "tier": "canon",
  "quote": "…",
  "image": {"url": "/api/v2/images/…", "alt": "…", "attribution": "…"}
}
```

- **`tier`** nhận một trong các giá trị: `canon`, `structured`, `dialogue`, `web_official`, `web_wiki`, `community`.
- **`index`** đánh theo thứ tự trích dẫn đầu tiên. Nguồn web không có claim nào trích dẫn vẫn có `index`, đánh tiếp sau các nguồn đã được trích.
- **`image`** chỉ có khi trang nguồn là trang thực thể có ảnh (`EntityImageService.for_entity`).
- **Bản ghi cũ** (không có `index`) được client đánh số theo thứ tự trong mảng.

### 3.2 Văn bản câu trả lời

- **Chèn số.** Khi bật `CHAT_CITATIONS_V2`, server chèn ` [n]` vào cuối mỗi câu claim, trước dấu câu cuối nếu có. Với câu trả lời trích nguyên văn (extractive), mỗi đoạn trích cũng được đánh số.
- **Khớp với stream.** Các delta `token` vẫn ghép lại đúng bằng `response`, vì số được chèn trước khi stream.
- **Nguồn web.** Không còn nối khối "Nguồn trên mạng" vào văn bản. Nguồn web chuyển thành phần tử của `citations` với `tier` web.
  - Discord và web SPA hiển thị nguồn web từ `citations`. Yêu cầu ghi rõ nguồn web kèm link (ADV-013) được giữ ở cả hai kênh.
  - Khi cờ tắt, hành vi cũ giữ nguyên.

### 3.3 Sự kiện bước cho Advanced (mục 8.2, `agent.step` sẵn có)

```json
{"step": 2, "tool": "retrieve", "status": "started|done|skipped", "message": "<hằng số giọng Chisa>", "count": 6, "elapsed_ms": 820}
```

- **Các bước:** `understand`, `retrieve`, `corrective`, `web`, `compose`, `verify`.
- **Không chứa nội dung.** Sự kiện không mang prompt, truy vấn hay đoạn trích (MON-013). `count` chỉ là số lượng.
- **`evidence.added`** thêm `title` (tên trang, không còn là URL thô) và `tier`. Frontend dùng nó để hiện tên nguồn dần trong lúc tra cứu.
- **Agentic** giữ nguyên các sự kiện hiện có. Frontend dùng chung một component dòng thời gian cho cả hai chế độ.

## 4. Giao diện

- **Dòng thời gian bước** nằm trên bong bóng trả lời.
  - Khi đang chạy: mỗi bước có biểu tượng trạng thái và nhãn giọng Chisa; tên nguồn hiện dần dạng chip.
  - Khi xong: thu gọn thành một dòng có thể mở lại.
- **Số `[n]` trong câu** hiện dạng nhãn nhỏ.
  - Rê chuột hoặc focus thì hiện thẻ xem trước: ảnh, tiêu đề, mục, 2–3 dòng trích, nhãn tầng.
  - Bấm thì mở thẻ đầy đủ (`<dialog>`, đóng bằng Esc).
- **Khối nguồn** dưới câu trả lời là lưới thẻ nhóm theo tầng, mỗi thẻ có số, ảnh thu nhỏ, tiêu đề, mục và tên miền.
  - Nhóm web và cộng đồng có dòng cảnh báo "không phải tư liệu gốc".
- **An toàn.**
  - Chỉ nhận link `http(s)` và ảnh từ đường dẫn cùng origin `/api/v2/images/`. Không dùng `dangerouslySetInnerHTML`.
  - Chỉ biến `[n]` thành nhãn khi `n` có trong `citations`.
- **Discord.** Giữ `[n]` trong văn bản. Thêm embed "Nguồn" liệt kê `[n] tiêu đề — link`, tối đa 10 dòng, có nhãn tầng web/cộng đồng.

## 5. Tầng domain web (phần hạ tầng, làm ngay)

- **Cấu hình theo tầng:**
  - `ADV_WEB_OFFICIAL_DOMAINS` mặc định `wutheringwaves.kurogames.com`;
  - `ADV_WEB_WIKI_DOMAINS` mặc định `wutheringwaves.fandom.com`;
  - `ADV_WEB_COMMUNITY_SOURCES` mặc định **rỗng**.
- **Giữ tương thích.** `ADV_WEB_ALLOWED_DOMAINS` vẫn đọc được: nếu đặt thì là allowlist cũ, các domain trong đó không có tầng riêng.
- **Nguồn cộng đồng khai báo theo tiền tố đường dẫn**, ví dụ `reddit.com/r/WutheringWaves`. Lý do là cho phép cả `reddit.com` thì quá rộng.
  - Truy vấn gửi provider vẫn theo host; kết quả được lọc lại theo tiền tố.
- **Nhãn tầng đi cùng mỗi `WebSource`.** Context Packer đặt nội dung cộng đồng vào khối không tin cậy riêng (ADV-011).
- **Chính sách dùng nguồn cộng đồng cho câu lore chưa bật**, vì đang mâu thuẫn với KNW-008 và ADV-013. Xem ADR-0009.

## 6. Cờ và triển khai

- **`CHAT_CITATIONS_V2`**: mặc định tắt trong code, bật trong `.env` dev. Cờ này điều khiển việc chèn `[n]`, các trường mới trong citation và việc nguồn web chuyển sang dạng có cấu trúc.
- **Sự kiện bước Advanced** luôn phát, vì là sự kiện bổ sung: client cũ bỏ qua `agent.step`.
- **Nhãn giọng Chisa mới** nằm trong `chisa_voice.py` và chờ chủ dự án duyệt câu chữ (PER-005).
- **Kiểm thử:**
  - unit cho việc đánh số;
  - property: mọi `[n]` trong `response` đều có trong `citations`, và chuỗi số liên tục từ 1;
  - test SSE: các delta ghép lại bằng `response`; bước không chứa nội dung;
  - test frontend (vitest) cho parser `[n]` và URL an toàn;
  - test Discord embed;
  - `make openapi-check`.
