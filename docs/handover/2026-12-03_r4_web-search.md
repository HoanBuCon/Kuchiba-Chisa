# Công cụ web_search cho làn Agentic (R4)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-web-search` (từ `feat/r4-discord-mode`), chưa có PR |
| Yêu cầu | KNW-008, STD-AI-009, AGT-004, AGT-006, Phụ lục D (`web_search`), FR-RAG-010 (v1 giữ nguyên) |

## Thay đổi

- **Cổng** `IWebSearch` / `WebSearchHit(url, title, snippet)` (`app/domain/interfaces/web_search.py`).
- **Adapter** `ProviderWebSearch` (`app/infrastructure/search/web_search_adapter.py`): bọc `TavilySearchProvider` của v1, không viết lại client. Chỉ giữ URL `http/https`, không có user:pass, không phải localhost, `.local`, `.internal`, và IP literal phải công khai (dùng `is_forbidden_ip` của v1). Công cụ không tải trang nên không cần phân giải DNS; nếu sau này tải trang phải đi qua `SafePageFetcher`. Provider v1 trả hai danh sách snippet và URL song song; nếu độ dài lệch nhau thì bỏ cả kết quả, tránh gán sai nguồn. Tiêu đề lấy từ host vì Tavily v1 không trả tiêu đề qua `SearchResult`.
- **Công cụ** `web_search(query)` (`app/domain/services/agent_tools/web_tools.py`): query tối đa 200 ký tự, tối đa 4 kết quả, mỗi snippet cắt ở 500 ký tự, chỉ snippet (không tải trang). Bằng chứng `kind="web"`, `source_type="web"`, `source_id` là URL, `collection="web_search"`, ACL public. Văn bản bọc trong ranh giới `[UNTRUSTED WEB CONTENT from <url>; ...]` ... `[END UNTRUSTED WEB CONTENT]` (STD-AI-009).
- **Tắt cho lore:** `ToolErrorKind.DISABLED_FOR_LORE`; `TurnScope.lore_question` (mặc định `False`). Công cụ ném lỗi có kiểu trước khi gọi bất kỳ dịch vụ nào.
- **Đăng ký:** `_register_web_search` trong `app/application/dependencies.py`. Chỉ đăng ký khi `ENABLE_PAID_SEARCH` bật và có `TAVILY_API_KEY`; ngược lại ghi một dòng log lúc khởi động và planner không thấy công cụ (9 trên tối đa 12).
- `Evidence.kind` thêm giá trị `"web"`.

## Việc người tích hợp phải làm (không sửa `chat_turns.py` theo yêu cầu)

1. **Gắn cờ lore** trong `_answer_agentic`, biến `entities` đã có sẵn:
   `TurnScope(request.owner, request.is_guest, lore_question=any(e != CHISA for e in entities))`
   (cùng quy tắc với `choose_lane`: có thực thể khác Chisa nghĩa là câu về thế giới game). Chưa gắn thì cờ luôn `False` và công cụ không bao giờ từ chối.
2. **Trích dẫn sai nguồn nếu không sửa:** `_answer_agentic` coi mọi bằng chứng khác `memory` là lore (`lore = tuple(item for item in run.evidence if item.kind != MEMORY_KIND)`), rồi đưa vào `AdvancedEvidence` để Composer làm grounding. Bằng chứng web sẽ bị phát sự kiện `evidence` và trích như lore canon. Cần tách `kind == "web"` ra khỏi `lore`: truyền qua kênh riêng như `recalled`, ghi nhãn "nguồn web, không phải canon" trong ngữ cảnh Composer, và không dùng nó để quyết định abstain. Cho tới khi sửa, nên để `ENABLE_PAID_SEARCH` tắt (mặc định).

## Hạn mức

`QUOTA_WEB_*` là hạn mức chat theo chủ thể ở `chat_admission`, đã tính mỗi lượt; v1 không có hạn mức riêng cho từng lần tìm. Công cụ này tính vào `max_tool_calls` (AGT-006) như mọi công cụ khác nên không thêm hạn mức mới. Hạn mức tìm web theo chủ thể (nếu cần) để làm sau.

## Nối vào lượt Agentic

`_answer_agentic` đặt `TurnScope.lore_question` khi có thực thể khác `CHISA`; lượt tiếp nối dùng thực thể của câu hỏi gốc nên `web_search` bị từ chối `DISABLED_FOR_LORE` trên câu hỏi lore. Bằng chứng `kind == "web"` tách khỏi lore như bộ nhớ: không là trích dẫn, không làm căn cứ hay abstain, không phát `evidence.added`, không lưu vào checkpoint. Composer nhận khối riêng ghi rõ là văn bản web, không phải canon và không tin cậy (7 test ở `test_web_search_wiring.py`).

Khi không có lore mà có văn bản web, lượt trả lời qua đường companion (vẫn ghi lane AGENTIC, không trích dẫn, không sự kiện bằng chứng) với khối web ở `tool_result`, dùng ngân sách LOOP vì SMALL_TALK không cấp chỗ cho khối này. Có lore thì giữ đường có căn cứ.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit` | 1825 test đạt (23 test mới ở `tests/unit/agent_tools/test_web_tools.py`) |
| ruff trên file đã chạm | Sáu lỗi còn lại đều có sẵn ở `dependencies.py` (E501) và `evidence.py` (UP); ratchet 2144 so với 2162 |
| `lint-imports` | 5 hợp đồng giữ nguyên |
| Phủ | Đăng ký bật/tắt theo cờ và key; từ chối khi lore và không gọi dịch vụ; cho phép khi không lore hoặc không scope; giới hạn kết quả và snippet; bỏ snippet rỗng; kiểm query dài; chính sách URL (scheme, credential, localhost, IP riêng, `.local`); danh sách lệch; bằng chứng đánh dấu web |

## Chưa kiểm chứng

- Chưa gọi Tavily thật và chưa chạy planner thật với công cụ này (không gọi trả phí).
- Hành vi planner chọn đúng lúc dùng `web_search` chưa đo.
