# ADR-0009: Tầng nguồn cộng đồng cho web trong Advanced

- Trạng thái: Proposed
- Ngày: 2026-12-08
- Người quyết định: chủ dự án
- Liên quan: ADV-011, ADV-013, KNW-008, SEC-AGT-001, [thiết kế trích dẫn v2](../design/citations-v2.md)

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

## Quyết định đề xuất

1. **Thêm tầng `community`**, khai báo theo tiền tố đường dẫn. Mặc định rỗng.
   - Đề xuất bật trước: `reddit.com/r/WutheringWaves` và `vsbattles.com/threads/wuthering-waves`.
2. **Thêm loại câu hỏi "giả thuyết / lore ẩn"** vào bước hiểu câu hỏi (ADV-003). Ví dụ: "giả thuyết", "lore ẩn", "cộng đồng nghĩ gì", "có ai giải thích".
   - Chỉ loại câu này được gọi web tầng cộng đồng.
   - Câu lore canon thông thường vẫn không dùng web (giữ KNW-008).
3. **Trình bày tách bạch:**
   - Phần trả lời canon (nếu có) đi trước, kèm trích dẫn `[n]`.
   - Phần cộng đồng đi sau, mở đầu bằng câu cố định giọng Chisa nói rõ đây là giả thuyết của người chơi, chưa phải tư liệu gốc.
   - Nguồn cộng đồng có nhãn tầng "Cộng đồng" và không bao giờ được Composer dùng làm claim canon.
4. **An toàn:**
   - Nội dung cộng đồng vào khối không tin cậy của Context Packer (ADV-011).
   - Áp dụng injection guard như mọi nội dung web; chỉ dùng snippet ngắn của provider; không fetch trang.

## Hệ quả

- **Cần sửa SRS:** KNW-008, ADV-013 và ADV-003 (thêm loại câu). Phần này chờ chủ dự án duyệt.
- **Làm ngay được, không sửa SRS:**
  - Hạ tầng tầng domain (mục 5 trong thiết kế trích dẫn v2).
  - Nhãn tầng trong trích dẫn.
  - Tầng cộng đồng để rỗng nên không đổi hành vi.
- **Golden set** cần thêm câu "giả thuyết" và câu lore canon đối chứng, để chứng minh câu canon không bị nội dung cộng đồng làm lệch.

## Phương án đã cân nhắc

| Phương án | Lý do không chọn |
|---|---|
| Thêm diễn đàn vào allowlist hiện có | Không có tác dụng với câu lore vì KNW-008; nếu nới KNW-008 thì nội dung cộng đồng lẫn vào câu trả lời canon |
| Crawl diễn đàn vào corpus | Vi phạm phạm vi wiki-only (ADR-0002); nội dung thay đổi liên tục; rủi ro điều khoản |
| Mở web cho mọi câu lore khi corpus abstain | Biến suy đoán của người chơi thành "câu trả lời"; trái với GRD-001 |
