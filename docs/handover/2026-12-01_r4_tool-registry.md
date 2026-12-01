# Registry công cụ và sổ bằng chứng cho làn Agentic (R4, lát 1)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-tool-registry` (từ `HBC`), chưa có PR |
| Yêu cầu | AGT-002, AGT-003, AGT-004, AGT-007, STD-AI-006, STD-AI-007, STD-AI-008 |

## Thay đổi

- **Registry** (`app/domain/services/agent_tools/registry.py`): mỗi `AgentTool` có tên, phiên bản, mô tả trung tính, model tham số Pydantic (sinh JSON Schema qua `spec()`), timeout và hàm chạy trả `Evidence`. `ToolRegistry.execute(name, args, step, ledger)` trả `ToolResult` với lỗi có kiểu (`unknown_tool`, `invalid_arguments`, `timeout`, `failed`); công cụ lạ hoặc tham số sai không bao giờ chạy. Lỗi tham số chỉ nêu tên trường, không lặp lại giá trị. Tối đa 12 công cụ, trùng tên bị từ chối.
- **Sổ bằng chứng** (`ledger.py`): chỉ ghi thêm; mỗi mục có `evidence`, `tool`, `step` kèm nguồn, ACL và `corpus_version` lấy từ `Evidence`. `is_citable(id)` cho biết một ID có được trích dẫn không. Bằng chứng thấy lần hai giữ bản ghi đầu.
- **Công cụ** (`knowledge_tools.py`): `advanced_rag` (gọi `AdvancedRetrieval.retrieve`), `search_lore` (`LoreSearchService`), `search_dialogue` (index dialogue, `DialogueSearch`), `get_entity`, `list_quests`, `get_quest` (`StructuredTools`). Tất cả chỉ nhận cổng đọc, không có logic truy xuất mới.
- **Composition root:** `_build_chat_turn_runtime` dựng registry và gắn vào `ChatTurnRuntime.agent_tools`; chưa có nơi nào gọi.

## Quyết định

- Đặt trong miền vì chỉ bọc dịch vụ miền sẵn có; hợp đồng import-linter giữ nguyên.
- `search_dialogue`: index không có bộ lọc quest hay địa điểm, nên `quest` và `location` được nối vào câu truy vấn, `speaker` đi vào kênh nhắc tên. Đây không phải lọc cứng.
- `search_lore` và `advanced_rag` vẫn có thể gọi bộ dịch truy vấn (một lời gọi LLM qua gateway); ngân sách LLM của Agentic (AGT-006) sẽ tính ở lát LangGraph.
- Công cụ chưa nhận ngữ cảnh người dùng: các công cụ hiện tại đều là kho công khai (`scope=public`). `recall_memory` sẽ cần truyền principal khi làm (SEC-AGT-003).

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit` | 1638 test đạt (15 test mới ở `tests/unit/agent_tools`) |
| ruff trên file đã thêm; mypy; `lint-imports` | Đạt (5 hợp đồng giữ nguyên); ratchet nợ ruff 2144 so với 2162 |
| Phủ | Schema từng công cụ; tham số sai/thiếu/dư/quá dài bị từ chối không chạy; công cụ lạ; timeout và lỗi nội bộ; ghi tool/step vào sổ; trần 12 công cụ |

## Chưa kiểm tra

- Chưa chạy với Qdrant và Postgres thật; công cụ mới được kiểm bằng fake.
- Chưa có test fuzz tham số theo AGT-002 (mới có ca có chủ đích).

## Việc còn lại

- Chưa làm do chưa có hàm đọc phía sau: `expand_context`, `recall_memory` (hiện `PostgresPersonalContext.load` trộn cảm xúc và trả chuỗi, không phải `Evidence`), `recall_image`, `web_search`, `emotion_report`.
- `search_lore` chưa có `scope` và `filters`.
- Runtime LangGraph: planner trung tính, ngân sách AGT-006, điều kiện dừng, interrupt, bulkhead, sự kiện tiến trình; đưa vào Composer chỉ qua sổ bằng chứng.
- Cập nhật Phụ lục D và catalog metric `chisa.agent.tool.calls` khi nối vào runtime; checklist SEC-AGT và eval cho từng công cụ.
