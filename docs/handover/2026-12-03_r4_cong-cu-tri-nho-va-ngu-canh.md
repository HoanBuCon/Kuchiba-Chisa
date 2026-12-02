# Công cụ trí nhớ và mở rộng ngữ cảnh cho làn Agentic (R4)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-memory-context-tools` (từ `HBC`), chưa có PR |
| Yêu cầu | AGT-002, AGT-003, AGT-004, MEM-003, MEM-007, STD-AI-006 |

## Thay đổi

- **`expand_context(evidence_id)`** (`app/domain/services/agent_tools/memory_context_tools.py`): lấy mục trong sổ bằng chứng, rồi đọc đoạn đó cùng một đoạn liền trước và liền sau của cùng trang canon (cổng `ILoreNeighbours`). Trả về một bằng chứng mới, ID là `<id gốc>#context`, nên đoạn gốc vẫn trích dẫn được như cũ. Văn bản cắt ở `EXPANDED_MAX_CHARS` (6000).
- **`recall_memory(query)`**: tìm trí nhớ dài hạn của chính người đang hỏi qua cổng `IMemoryRecall` (`app/domain/interfaces/personal_context.py`). Trả tối đa `MEMORY_LIMIT` (5) mục, mỗi mục cắt ở `MEMORY_MAX_CHARS` (600). Bằng chứng có `kind="memory"`, `source_type="memory"`, ACL `scope="user"` với `subject_id` là chủ trí nhớ, nên Composer không nhầm với lore.
- **Lỗi có kiểu mới:** `ToolErrorKind.UNKNOWN_EVIDENCE` (ID không có trong sổ) và `NOT_EXPANDABLE` (bằng chứng không phải đoạn canon có vị trí chunk, như thẻ `get_entity` hoặc lời thoại). Công cụ ném `ToolRejectedError`, registry đổi thành `ToolResult.error` để planner tự sửa.
- **Ngữ cảnh lượt** (`tool_context.py`): registry gắn sổ bằng chứng của lượt vào từng lần chạy công cụ; `chat_turns._answer_agentic` gắn `TurnScope(request.owner, request.is_guest)` quanh `agent.run`. Nhờ vậy owner không bao giờ đi qua tham số do planner sinh, và `session.py`, `limits.py` không bị sửa.
- **Hạ tầng:** `QdrantLoreIndex.neighbours` (scroll theo `page_id` và khoảng `offset`, vẫn lọc `access_scope=public`); `PostgresPersonalContext.recall` (đọc chính sách trí nhớ, rồi `MemoryRetriever`).
- **Đăng ký:** `_build_chat_turn_runtime` đăng ký hai công cụ sau sáu công cụ tri thức (8 trên tối đa 12).

## Luồng owner và đồng ý

1. `TurnRequest.owner` (đã là khoá theo guild cho Discord, qua `memory_subject`) và `is_guest` vào `TurnScope`.
2. Khách hoặc không có scope: công cụ trả rỗng, không gọi cổng (MEM-007).
3. Thành viên: `PostgresPersonalContext.recall` đọc `allows_long_term_memory`; chưa đồng ý thì trả rỗng, không chạm Qdrant.
4. Tham số có `owner` bị từ chối vì schema `extra="forbid"`.

## Quyết định

- Dùng `ContextVar` thay vì đổi chữ ký `AgentTool.run`: các công cụ cũ không đổi và không cần sửa phiên Agentic. Có test chạy qua LangGraph thật để chắc ngữ cảnh đi tới công cụ.
- `expand_context` chỉ mở rộng đoạn canon; lời thoại nằm ở collection khác nên bị từ chối thay vì đọc nhầm index.
- `recall_memory` dùng cảm xúc trung tính khi chấm điểm (không nạp RESONA), vì công cụ phải là cổng đọc thuần.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit` | 1770 test đạt (19 test mới ở `tests/unit/agent_tools/test_memory_context_tools.py`) |
| ruff trên file đã chạm | Lỗi còn lại đều có sẵn ở `dependencies.py` (E501 và import thừa); ratchet 2144 so với 2162 |
| `lint-imports` | 5 hợp đồng giữ nguyên |
| Phủ | Mở rộng thành công và chặn ở cửa sổ đầu; ID lạ; bằng chứng không mở rộng được; giới hạn kích thước; guest, không scope, không đồng ý; owner lấy từ lượt, không từ tham số; chạy qua đồ thị LangGraph thật |

## Chưa kiểm tra

- `QdrantLoreIndex.neighbours` và `PostgresPersonalContext.recall` chưa chạy với Qdrant và Postgres thật; chỉ kiểm bằng fake ở tầng công cụ.
- Chưa có eval cho hai công cụ.

## Việc còn lại

- Đã xử lý ở lượt review: `_answer_agentic` tách bằng chứng `kind="memory"` khỏi lore; trí nhớ đi vào khối `[MEMORIES]` sẵn có (dữ liệu tham khảo, không phải chỉ thị), không phát sự kiện trích dẫn, và không tính là bằng chứng lore (lượt chỉ có trí nhớ thì Composer nhận lore rỗng và abstain).
- Cập nhật Phụ lục D, catalog metric công cụ và checklist SEC-AGT cho hai công cụ.
- `recall_image`, `web_search`, `emotion_report` chưa làm.
