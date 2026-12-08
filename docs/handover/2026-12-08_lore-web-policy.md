# Chính sách web cho câu hỏi lore: loại "giả thuyết" và nguồn cộng đồng

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/lore-web` (tách từ `feat/citations-v2`), chưa có PR |
| Yêu cầu | ADV-003, ADV-012, ADV-013, KNW-008 (bản SRS 2.5.0 do Tech Lead cập nhật song song) |

## 1. Thay đổi

- **Loại câu hỏi mới `LORE_THEORY`.** Dành cho giả thuyết, lore ẩn, giải mã, "cộng đồng nghĩ gì".
  - Prompt và schema của bộ hiểu câu hỏi có thêm loại này.
  - Có một lớp luật không gọi LLM (`asks_for_theory`, `with_theory_rule`): từ khoá rõ ràng ("giả thuyết", "lore ẩn", "giải mã", "cộng đồng nghĩ", "theory"...) ép loại thành `LORE_THEORY` khi LLM đoán canon hoặc không chắc. Câu cá nhân và câu thời sự không bị đổi loại.
  - Khi không có bộ hiểu (hoặc nó lỗi), từ khoá giả thuyết vẫn đủ để gọi web.
- **Quyết định web mới.**
  - `LORE_THEORY`: luôn tìm web song song với corpus và không bị huỷ khi corpus mạnh; web chỉ vào khối ngữ cảnh không tin cậy của Composer.
  - `LORE_CANON`: chỉ gọi web khi bộ hiểu báo `maybe` hoặc `required`, hoặc khi Refine chọn web. Corpus mạnh và `web_need=none` thì không gọi web.
  - `PERSONAL`: không bao giờ gọi web (cả upfront lẫn Refine).
  - `META_CURRENT`, `OUT_OF_CORPUS`: giữ nguyên. Loại chưa biết (`None`): không gọi upfront, Refine được chọn web.
- **Công cụ `web_search` của Agentic** không còn chặn câu lore. Đã gỡ `TurnScope.lore_question` và `ToolErrorKind.DISABLED_FOR_LORE`; SSRF, allowlist tầng và khung nội dung không tin cậy giữ nguyên.
- **Giới hạn domain phía provider.** `IWebSearch.search` và `ISearchProvider.search` nhận `domains`. Tavily gửi `include_domains`; Serper và DDG thêm `(site:a OR site:b)`. Kết quả vẫn được lọc lại theo tầng (`tier_of_url`). `WebContext` truyền host của mọi tầng; khoá cache có thêm tập domain.
- **Cấu hình.**
  - `ADV_WEB_COMMUNITY_SOURCES` mặc định: `reddit.com/r/WutheringWaves,vsbattles.com/threads/wuthering-waves-discussion-thread.168352`.
  - `ADV_WEB_THEORY_MAX_RESULTS` mặc định 5 (tối đa 5); các loại khác dùng `ADV_WEB_MAX_RESULTS` (3).

## 2. Quyết định

- Căn cứ vẫn nguyên: claim canon chỉ trích bằng chứng corpus. Web vẫn là `CONTEXT_KINDS`, không bao giờ là citation của claim. Nguồn web hiện qua citation có tầng (khi `CHAT_CITATIONS_V2` bật) hoặc khối `WEB_SOURCES_LEAD` (khi tắt).
- Khi corpus yếu mà có text web, vẫn đi đường companion không-canon như cũ.
- Theory đặt `web_required` để một corpus mạnh không huỷ lượt tìm web, vì cộng đồng thường chứa điều wiki không có.
- Không thêm chuỗi tiếng Việt mới; không đụng file persona được bảo vệ.

## 3. Sự cố

- Script sửa file ghi sai mã hoá làm cắt cụt một file, đã khôi phục từ git và làm lại.

## 4. Kiểm tra

- `pytest tests/unit`: 2302 test đạt.
- `make lint`: đạt (Ruff changed-lines, import-linter 5 hợp đồng).
- Test mới: theo chính sách (theory luôn gọi web, canon mạnh + none không gọi, canon `required` và `maybe` yếu gọi, personal không gọi, Refine cho lore, công cụ Agentic cho lore), `include_domains` của Tavily, mệnh đề `site:`, khoá cache theo domain, luật từ khoá giả thuyết, mặc định cộng đồng.

## 4b. Sửa sau review (Tech Lead, commit f3a9cb2)

- **Tầng cộng đồng chỉ dùng cho câu giả thuyết.** Các lượt tìm kiếm khác không đọc bài diễn đàn, kể cả câu canon có `maybe` và câu meta.
- **Câu giả thuyết trả lời qua đường companion.** Ngữ cảnh gồm tối đa 3 trích đoạn canon và các bài cộng đồng. Bài cộng đồng gắn nhãn `[community post: player speculation, not canon]` để Chisa tự nói rõ đây là giả thuyết.
  - Không có câu mở đầu cố định: chủ dự án quyết định ngày 08/12 bỏ mọi câu mở đầu do server viết.
  - Lý do: claim chỉ được trích corpus, nên nếu dùng đường có căn cứ thì toàn bộ bài diễn đàn bị bỏ.
- **Tavily trả tối đa 5 kết quả** (`TAVILY_MAX_RESULTS`).
- **Khoá cache web gồm cả giới hạn kết quả**, để lượt tìm hẹp không trả thiếu kết quả cho lượt tìm rộng hơn cùng câu.
- **Một quy tắc tầng tin cậy duy nhất** (`context_packer.tier_of`) cho cả chip tiến trình lẫn thẻ nguồn.
- **Giao diện chỉ biến `[n]` thành nhãn trích dẫn cho nguồn corpus.** Số do model tự viết không bao giờ trỏ sang nguồn web.

## 5. Chưa kiểm tra

- Chạy thật với Tavily và nguồn Reddit/VS Battles; chất lượng và độ phủ của snippet cộng đồng.
- `make openapi-check` không chạy được trong worktree (thiếu cấu hình môi trường); thay đổi không đụng schema API.

## 6. Việc còn lại

- Agentic: câu trả lời dùng web chưa kèm nguồn web dạng trích dẫn. Lỗi này có từ trước, nhưng nay nặng hơn vì câu lore đã được gọi web.
- Golden set: đã thêm ở golden v2.7 (xem `2026-12-08_golden-v2.7.md`).

## 7. SRS 2.5.1: bỏ nốt câu cố định

- `GROUNDED_EXTRACTIVE_FRAME` nay chỉ là `“{quote}”`: khi mọi claim bị loại, câu trích nguyên văn đứng một mình, có `[n]` và thẻ nguồn (GRD-003).
- `AGENT_INTERRUPT_PREFIX` đã xoá: câu hỏi lại hiện đúng như planner viết; prompt planner yêu cầu viết bằng tiếng Việt nhưng vẫn trung tính, không nhắc persona.
