# ADR-0009: Web cho câu hỏi lore, theo tầng nguồn chính thức / wiki / cộng đồng

- Trạng thái: Accepted (chủ dự án duyệt 2026-12-08, SRS 2.5.0)
- Ngày: 2026-12-08
- Người quyết định: chủ dự án
- Liên quan: ADV-003, ADV-011, ADV-012, ADV-013, KNW-008, GRD-006, SEC-AGT-001, [thiết kế trích dẫn v2](../design/citations-v2.md)

## Bối cảnh

- **Allowlist hiện tại.** Từ 08/12, chủ dự án cho phép web trong Advanced dùng hai domain: `wutheringwaves.kurogames.com` và `wutheringwaves.fandom.com`.
- **Nhu cầu.** Chủ dự án muốn thêm diễn đàn, vì nhiều chi tiết lore ẩn chỉ được người chơi bàn và giải mã: dòng chữ trong item, bản dịch khác nhau, liên hệ giữa các nhiệm vụ.
- **Xung đột với SRS hiện hành:**
  - KNW-008 và ADV-013 tắt web cho mọi câu hỏi lore canon.
  - Nội dung web không bao giờ được là trích dẫn canon.
  - Vì vậy, nếu chỉ thêm domain diễn đàn vào allowlist thì vô ích: câu hỏi lore, đúng loại câu cần diễn đàn, vẫn không gọi web.

## Khảo sát nguồn (08/12/2026)

| Nguồn | Giá trị cho lore | Rủi ro |
|---|---|---|
| Reddit `r/WutheringWaves` | Có nhiều bài giả thuyết; ví dụ một bài về lý do Rover xoá ký ức đã được chép sang Notion | Lẫn với meme và than phiền; cần lọc theo tiền tố đường dẫn; điều khoản dùng nội dung Reddit: chỉ dùng snippet của provider tìm kiếm, không tự crawl |
| VS Battles, chuỗi thảo luận Wuthering Waves | Đối chiếu bản dịch và scan trong game kỹ | Mục tiêu của diễn đàn là xếp hạng sức mạnh, không phải lore; giọng tranh luận |
| Thảo luận trên Steam | Thấp, chủ yếu than phiền | Nhiễu |
| Kênh lore trên Discord chính thức | Có thể cao nhất | Không tìm kiếm được qua web; không dùng |
| Trang Notion cá nhân | Thay đổi được, không có kiểm duyệt | Không nên mở cả `notion.site` |

## Quyết định

Chủ dự án bỏ quy định "lore canon không dùng web" (KNW-008, ADV-013 bản 2.4.0). Thay bằng chính sách gọi web theo nhu cầu:

| Loại câu hỏi (ADV-003) | Gọi web khi nào |
|---|---|
| Giả thuyết / lore ẩn (loại mới) | Luôn tra song song với corpus, gồm tầng cộng đồng; tối đa 5 kết quả |
| Lore canon | Chỉ khi bước hiểu câu hỏi báo `maybe`/`required` (ví dụ nội dung mới hơn corpus), hoặc khi Tinh chỉnh chọn web vì corpus thiếu nặng |
| Meta/thời sự, ngoài corpus | Theo nhu cầu web của bước hiểu câu hỏi (như trước) |
| Cá nhân | Không bao giờ |

1. **Tầng nguồn:**
   - chính thức: `wutheringwaves.kurogames.com`;
   - wiki: `wutheringwaves.fandom.com`;
   - cộng đồng, khai báo theo tiền tố đường dẫn: `reddit.com/r/WutheringWaves` và chuỗi thảo luận Wuthering Waves trên VS Battles.
2. **Lọc domain ngay ở provider** (`include_domains` / `site:`), rồi lọc lại theo tầng. Lý do: chỉ lọc sau khi nhận kết quả thì kết quả cộng đồng gần như không bao giờ lọt vào top.
3. **Bất biến giữ nguyên:**
   - Nội dung web không bao giờ là claim canon (GRD-001).
   - Nội dung web là dữ liệu không tin cậy, đi qua injection guard, chỉ dùng snippet và không fetch trang.
   - Câu canon có corpus mạnh và không có nhu cầu web thì không gọi web, để giữ chi phí và độ trễ.
4. **Trình bày:** mọi nguồn web nằm trong `citations[]`, có tầng (GRD-006). Nguồn cộng đồng có nhãn "Cộng đồng" và được trình bày là giả thuyết của người chơi.

## Hệ quả

- SRS lên 2.5.0: sửa ADV-003, ADV-013, KNW-008, phụ lục D; thêm GRD-006; cập nhật mục 8.2.
- **Rủi ro:** suy đoán của cộng đồng có thể lẫn vào câu trả lời lore. Cách giảm rủi ro:
  - tầng tin cậy trong Context Packer;
  - claim canon chỉ được trích corpus;
  - giao diện gắn nhãn rõ cho nguồn cộng đồng.
- **Golden set** cần thêm câu giả thuyết và câu lore canon đối chứng, để đo việc nội dung cộng đồng có làm lệch câu canon không. Việc đo cần tìm kiếm trả phí, nên cần chủ dự án duyệt.

## Phương án đã cân nhắc

| Phương án | Lý do không chọn |
|---|---|
| Thêm diễn đàn vào allowlist hiện có | Không có tác dụng với câu lore vì KNW-008; nếu nới KNW-008 thì nội dung cộng đồng lẫn vào câu trả lời canon |
| Crawl diễn đàn vào corpus | Vi phạm phạm vi wiki-only (ADR-0002); nội dung thay đổi liên tục; rủi ro điều khoản |
| Mở web cho mọi câu lore khi corpus abstain | Biến suy đoán của người chơi thành "câu trả lời"; trái với GRD-001 |
