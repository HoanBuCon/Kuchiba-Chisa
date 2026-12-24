# ADR-0008: Advanced RAG v2.1 (truy vấn con, Tinh chỉnh, Context Packer, web có chính sách)

- Trạng thái: Accepted
- Ngày: 2026-12-07
- Người quyết định: chủ dự án
- Liên quan: ADV-001, ADV-003, ADV-007, ADV-009, ADV-011, ADV-012, ADV-013, KNW-008, SLO-ADV, SLO-ADV-EXT, ADR-0005, ADR-0007

## Bối cảnh

Advanced hiện là chuỗi: hiểu câu hỏi (1 LLM) → truy hồi lai một truy vấn → rerank → Composer (1 LLM). Các điểm yếu:

- Câu so sánh hoặc nhiều thực thể chỉ có một truy vấn nên thiếu bằng chứng cho một vế.
- Sửa sai chỉ là một lượt mở rộng; khi vẫn thiếu thì abstain dù viết lại truy vấn có thể cứu được.
- Ngữ cảnh đưa vào Composer không có ngân sách theo phần. Chưa có mở rộng parent, nén cấp câu hay xếp chống lost-in-the-middle, dù ADV-006/007 đã yêu cầu.
- Không có web. Câu meta/thời sự (bản vá, DLC sắp ra) hoặc ngoài corpus chỉ có thể abstain.

Chủ dự án yêu cầu một pipeline đầy đủ hơn, có web, nhưng giới hạn 2–3 lời gọi LLM và kiểm soát ngữ cảnh chặt. Chủ dự án cho thêm 1 lời gọi khi lượt có ảnh.

## Quyết định

1. **Bước hiểu câu hỏi (ADV-003)** trả thêm 1–3 truy vấn con, bộ lọc metadata, loại câu hỏi và nhu cầu web. Vẫn 1 lời gọi, có cache, trường sai định dạng thì bỏ qua trường đó.
2. **Truy hồi song song** theo truy vấn con; web chạy đầu cơ song song khi nhu cầu là `required` hoặc `maybe`.
3. **Sửa sai hai tầng (ADV-007):** tầng 1 tất định; tầng 2 là **Tinh chỉnh** (ADV-012), một lời gọi model nhanh chỉ thấy tiêu đề và đoạn trích ngắn, rồi truy hồi lại đúng một vòng.
4. **Context Packer (ADV-011)** tất định, ngân sách token theo phần. Mặc định khởi điểm, chỉnh sau khi đo: canon 3000, cấu trúc 600, thoại 500, web 900, lịch sử 1500 + tóm tắt 300, trí nhớ 400, khối không tin cậy 400.
5. **Web (ADV-013, KNW-008):** dùng lại `web_search` của Agentic với allowlist riêng. **Lore canon không bao giờ dùng web** (quy định này đã được thay bởi [ADR-0009](0009-community-web-tier.md), SRS 2.5.0). Câu trả lời có web ghi rõ nguồn và không trình bày như canon.
6. **Ngân sách (ADV-009):** 2 lời gọi ở lượt thường, tối đa 3 khi có Tinh chỉnh, cộng 1 lời gọi vision khi có ảnh (tối đa 4). Companion vẫn 1.
7. **SLO:** SLO-ADV ≤ 3,5 giây cho lượt không có web, Tinh chỉnh hay ảnh; SLO-ADV-EXT ≤ 7 giây cho các lượt còn lại.
8. Mỗi phần mới nằm sau một cờ (`ADV_SUBQUERIES`, `ADV_PARENT_EXPANSION`, `ADV_CONTEXT_PACKER`, `ADV_CORRECTIVE`, `ADV_WEB`), mặc định tắt cho đến khi qua đo. Vẫn là Python thuần theo ADR-0005, không có vòng lặp do LLM điều khiển.

## Hệ quả

- Câu so sánh, câu nhiều thực thể và câu meta có đường trả lời thay vì abstain.
- Độ trễ đuôi tăng ở lượt có web hoặc Tinh chỉnh; vì vậy tách SLO-ADV-EXT.
- Chi phí mỗi lượt tăng tối đa một lời gọi model nhanh; mục tiêu tỷ lệ lượt Tinh chỉnh < 20%.
- Web là nguồn không tin cậy mới trong Advanced: phải qua InjectionGuard, đi vào khối không tin cậy và có test chặn web cho câu lore.
- Từng bước có span `ai.step` riêng theo ADR-0007; Packer ghi số token từng phần (chỉ số, không nội dung).
- Phải đo baseline R2 trước, rồi bật từng cờ và đo ablation. Mọi lượt đo trả phí cần chủ dự án duyệt.

## Phương án đã cân nhắc

- **Chuyển Advanced sang LangGraph hoặc vòng lặp agent:** loại. Trái ADR-0005; Agentic đã có cho câu khó.
- **Self-RAG/CRAG đầy đủ với LLM chấm từng đoạn:** loại. Vượt ngân sách 3 lời gọi và tăng độ trễ.
- **Nén ngữ cảnh bằng LLM:** loại. Tốn thêm một lời gọi; nén cấp câu bằng embedding đủ cho ngân sách đã đặt.
- **Web cho mọi câu, kể cả lore:** loại. Web dễ trộn fan theory và thông tin sai với canon.
- **Giữ nguyên 2 lời gọi, không Tinh chỉnh:** loại. Không cứu được các truy vấn hỏng mà tầng tất định không sửa được.

## Ghi chú thay đổi

- **2026-12-11:** chủ dự án quyết định bật mặc định các cờ của mục 8 (`ADV_SUBQUERIES`, `ADV_PARENT_EXPANSION`, `ADV_CONTEXT_PACKER`, `ADV_CORRECTIVE`, `ADV_WEB`) cùng các cờ v2 khác và tắt cờ v1, trước khi có lượt đo ablation đầy đủ; mã v1 chưa xoá. Chi tiết trong [bàn giao 11/12](../handover/2026-12-11_flags-v2-default.md). Câu "mặc định tắt cho đến khi qua đo" ở mục 8 không còn đúng với cấu hình hiện tại; việc đo vẫn là nợ.
