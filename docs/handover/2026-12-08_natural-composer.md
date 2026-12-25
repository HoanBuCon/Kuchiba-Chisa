# Composer lore tự nhiên: trả lời từ kho và web, `[n]` do server đánh số lại

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/natural-composer` (tách từ `HBC`), chưa có PR |
| Yêu cầu | GRD-001, GRD-002, GRD-003, GRD-006, ADV-012, ADV-013, KNW-008 (SRS 2.6.0), CON-001, STD-AI-003 |

## 1. Thay đổi

- **Một Composer lore duy nhất** cho kho, web, hoặc cả hai (`GroundedComposer.compose`).
  - Nguồn được đánh số trong prompt: đoạn kho trước (`[1] [canon: Tiêu đề]`), kết quả web sau (`[k] [web_wiki]`; bài cộng đồng còn nhãn "player speculation, not canon"). Khối web có lời dẫn riêng cho Composer lore, vẫn là dữ liệu không tin cậy.
  - Chisa viết một câu trả lời tự do (`{response, sentiment}`, cùng dạng với làn companion) và ghi `[n]` sau câu dựa vào nguồn. Nhiệt độ 0,7 (DeepSeek: mặc định 1,0, hội thoại 1,3; thấp hơn companion 0,8 để bám nguồn), chỉnh tiếp theo tỷ lệ câu bị lọc khi đo golden.
- **Server xử lý `response`** (`guardrails/natural_answer.py`, `citation_markers.py`):
  - đưa `[n]` đứng sau dấu câu cuối lên trước dấu câu;
  - bỏ `[n]` không trỏ tới nguồn nào;
  - bỏ câu có tên riêng hoặc con số không nằm trong nguồn, câu hỏi, lịch sử, ký ức hay tóm tắt (dùng lại `literal_facts`);
  - đánh số lại theo thứ tự xuất hiện đầu tiên, dùng chung cho kho và web;
  - không còn câu nào thì abstain.
- **Abstain chỉ khi** không có nguồn nào (kho rỗng và web rỗng) hoặc không còn câu nào sau khi lọc. Kho rỗng mà web có kết quả thì trả lời từ web, kể cả câu giả thuyết, câu thời sự và câu lore canon đã tìm web.
- **Trích dẫn.** `citations[]` theo số mới; nguồn web được trích mang `[n]`, nguồn web không được trích nối tiếp phía sau (`_with_web_sources`). Agentic cũng đi đường này, trang web của công cụ `web_search` có tầng mới `web`.
- **Chỉ dẫn mới của Composer lore** là hằng số `NATURAL_LORE_INSTRUCTIONS` (`persona_v2.py`). Câu "Đây không phải nguồn cho lore hay cốt truyện game" bị bỏ khỏi `SEARCH_INSTRUCTIONS` của `GroundedContextBuilder` (bản companion giữ nguyên).
- **Frontend và Discord.** `markerIndexes` cho mọi thẻ nguồn thành nhãn bấm được; embed Discord gắn nhãn "web, không phải tư liệu gốc" cho tầng `web`.
- **Evals.** Bỏ cổng `hedge_rate`, trường `require_hedge`, `is_hedged`; bỏ luật `web_marker` và `web_index_before_corpus` của bộ chấm trích dẫn; thêm tầng `web`. Golden: gỡ `require_hedge` khỏi 12 ca, sửa `tierb-006` thành `midnight rangers`.
- **Tài liệu.** SRS 2.6.0 (GRD-001…003, GRD-006, ADV-013, KNW-008, sơ đồ), ADR-0009 mục "Amended 2026-12-08", `design/citations-v2.md` mục 3.4, `evaluation/golden-v2.7-design.md`, `knowledge-map.md`.

## 2. Đã xoá

`BilingualOutputAssembler` và schema claim hai ngôn ngữ (`bilingual_output.py`), `field_claims.py`, `BilingualClaimCandidate` / `BilingualModelPayload` và các hằng số claim, khung trích nguyên văn và `GROUNDED_QUOTE_SOURCES` ở Composer, nhánh giả thuyết riêng trong `_compose_grounded` và `_canon_context`, `_GROUNDED_RULES` và `build_format_section` của `GroundedContextBuilder`, tên hợp đồng `submit_grounded_answer` ở Composer v2. Pipeline v1 giữ nguyên (`grounded_output.py`, `GROUNDED_EXTRACTIVE_FRAME`, `lore_answer_cache`).

## 3. Quyết định

- **Đánh số.** Nguồn kho không còn "luôn đứng trước" nguồn web: số theo thứ tự xuất hiện; chỉ nguồn web không được trích mới nằm sau cùng.
- **Lọc nhẹ bỏ qua từ đầu câu** (như `invents_names` trước nay), nên một tên bịa đứng ngay đầu câu có thể lọt; đổi lại không bắt nhầm thán từ như "Hmm", "Haha".
- **Câu trả lời không có `[n]`** vẫn được giữ, chỉ không có thẻ nguồn. Chưa tự gắn nguồn thay Chisa vì có thể gắn sai.
- **Cờ `CHAT_CITATIONS_V2` tắt:** server gỡ mọi `[n]`, `citations` chỉ có snapshot kho, nguồn web vẫn nối cuối bằng khối văn bản cũ.

## 4. Kiểm tra

- `pytest tests/unit`: 2339 đạt. `mypy app evals`: sạch. `make lint`: đạt (ratchet 1873/1890, 5 hợp đồng import-linter).
- Frontend: `npm test` 68 đạt, `npm run lint` sạch. Discord: `npm test` 100 đạt.
- Test mới: câu tự do giữ nguyên và đánh số lại, `[n]` lạ bị bỏ, câu có tên hoặc số bịa bị bỏ, chỉ còn web vẫn trả lời, abstain khi hết nguồn, nguồn web mang `[n]`, cờ tắt, persona không đổi (hash lõi và blob prompt gốc vẫn khớp).

## 5. Chưa kiểm tra

- `make openapi-check`: không chạy được trong worktree vì thiếu biến môi trường; schema API không đổi.
- Chưa chạy lượt thật với LLM và tìm kiếm trả phí. Cần đo lại golden v2.7 (giọng tự nhiên, tỷ lệ câu bị lọc, tỷ lệ abstain) trước khi coi là xong.

## 6. Việc còn lại

- Chủ dự án duyệt câu chữ `NATURAL_LORE_INSTRUCTIONS` và việc bỏ một câu khỏi `SEARCH_INSTRUCTIONS` của làn lore trước khi merge.
- Đo lại sau khi duyệt; cân nhắc có gắn nguồn dự phòng khi Chisa không ghi `[n]` nào.
