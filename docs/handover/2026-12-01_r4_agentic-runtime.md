# Vòng lặp Agentic trên LangGraph (R4, lát 2)

| | |
|---|---|
| Ngày | 01/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-agentic-runtime` (từ `HBC`), chưa có PR |
| Yêu cầu | AGT-001, AGT-002, AGT-004, AGT-005, AGT-006, AGT-007, MODE-006, STD-AI-001, STD-AI-008, STD-AI-009 |

## Thay đổi

- **Đồ thị** (`app/infrastructure/agent/langgraph_runtime.py`): `plan` → `validate` → `act` → `check` → quay lại `plan` hoặc kết thúc. Node chỉ gọi `AgentSession`; mọi quyết định nằm ở miền (`app/domain/services/agent_runtime/`), nên đổi sang Python thuần (phương án C của ADR-0005) chỉ cần thay file này. Port: `app/domain/interfaces/agent_runtime.py` (`IAgentRuntime`, `AgentRun`, `AgentStopReason`).
- **Planner** (`planner.py`): system prompt trung tính (không persona, không cảm xúc), tool-calling gốc qua `LLMGateway` (`LLMPurpose.AGENT_PLANNER`, năng lực `TOOL_CALLING`). Gateway mở rộng: `StructuredPrompt.tools`, `LLMResponse.tool_calls`, `ToolCall`; adapter DeepSeek gửi `tools` với `tool_choice=required`, tắt thinking cho planner (nghiên cứu Elden Ring), giữ JSON hỏng dưới dạng `arguments=None` để trả lời lại.
- **Kiểm tra lời gọi** (AGT-002): `ToolRegistry.validate` (allowlist + JSON Schema, không chạy). Lời gọi bị từ chối (công cụ lạ, tham số sai, JSON hỏng, quá ngân sách công cụ, `finish` với ID không có trong sổ) được trả lại cho planner thành `<tool_error ...>` kèm gợi ý sửa; chỉ nêu tên trường, không lặp giá trị.
- **Chạy công cụ**: song song bằng `asyncio.gather`, chỉ đọc, ghi vào sổ bằng chứng theo bước. Kết quả vào ngữ cảnh planner được bọc trong `<untrusted_tool_output>`, thoát `<` và `>`, tối đa 6 kết quả × 320 ký tự mỗi lời gọi (cấu hình được) để token vào không tăng bình phương.
- **Ngân sách** (AGT-006, `AgentLimits`, `AGENT_*` trong settings): ≤ 6 lời gọi LLM gồm cả lời gọi của Composer (nên planner tối đa 5), ≤ 8 công cụ, ≤ 30 giây, trần token của planner 30 000. Lời gọi planner cuối chỉ được thấy công cụ `finish`. Planner dừng sớm khi còn dưới 8 giây để dành cho Composer; công cụ đang chạy bị cắt theo cùng mốc.
- **Điều kiện dừng** (AGT-005): (a) đủ bằng chứng tất định: sổ không rỗng và mọi thực thể trong câu hỏi (do `EntityLinker` nhận ra) xuất hiện trong bằng chứng; (b) planner gọi `finish(evidence_ids)`, chỉ rút ngắn, chọn tập ID cần trích; (c) hết ngân sách (LLM, công cụ, thời gian, token). Câu hỏi một bước kết thúc sau một lần gọi `advanced_rag` (AGT-007).
- **Nối vào lượt chat**: `AdvancedTurnService` nhận `agent` và `agent_limits`. Chế độ hiệu lực `agentic` mà có runtime thì chạy đồ thị; ngược lại hành vi cũ. Câu trò chuyện (triage bằng luật) vẫn vào làn companion ở mọi chế độ (MODE-008), không tốn lượt planner. Câu trả lời do Composer có sẵn viết từ sổ bằng chứng, dùng lại đường xác minh claim hai ngôn ngữ; sổ rỗng thì Composer từ chối trả lời (REL-002), hết ngân sách thì trả lời từ phần đã có.
- **Lưu** (MODE-006): `lane=agentic`, `mode_effective`, `llm_calls`, token, chi phí như cũ; thêm cột `thread_turns.tool_calls` (migration `f4c8a1d7b350`). Dừng vì lý do khác `sufficient`/`finished` ghi vào `degraded` (ví dụ `agent_budget_llm_calls`) và tăng `chisa.llm.budget.exhausted` khi hết ngân sách.
- **Dependency**: `langgraph==1.2.22` ghim cùng 17 gói kéo theo trong `requirements.txt` (`langchain-core`, `langsmith`, ...), đã cài vào `venv` để chạy test. Chưa chạy `pip-audit` cục bộ; CI sẽ chạy.

## Quyết định

- **Không checkpoint** lát này: lượt Agentic ngắn, không interrupt, nên đồ thị biên dịch không có checkpointer và dữ liệu nằm trong `AgentSession` (một đối tượng mỗi lượt). Khi làm AGT-008 phải chuyển trạng thái (sổ, quan sát, bộ đếm) vào state của đồ thị để lưu được, và dùng `AsyncPostgresSaver` theo ADR-0005 (kèm migration bốn bảng).
- **Planner không có lịch sử tool-role**: mỗi lần gọi là một tin nhắn mới gồm câu hỏi, số lượt còn lại và các bước đã làm. Nhờ vậy không dính bẫy HTTP 400 khi bỏ sót phản hồi của `tool_call`, không cần gửi lại `reasoning_content`, và ngữ cảnh được rút gọn có kiểm soát. Đổi lại mất tiền tố cache giữa các lượt (chưa đo).
- Agentic bỏ bước hiểu câu hỏi (một lời gọi LLM): planner tự viết truy vấn tiếng Anh. Phân làn chỉ dùng luật tất định.
- Ở lượt planner cuối, nếu model vẫn gọi công cụ khác `finish`, lời gọi vẫn được kiểm tra và chạy; vòng lặp dừng ở lần kế tiếp vì hết lượt.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit/agent_tools/test_agent_runtime.py` | 25 test đạt (gateway giả có kịch bản, không gọi LLM thật) |
| Phủ | Một bước dừng sau một `advanced_rag`; nhiều bước trong ngân sách; lời gọi song song; lượt cuối chỉ có `finish`; lời gọi sai trả lại planner và sửa được; JSON hỏng; `finish` ID lạ bị trả lại; hết LLM/công cụ/token/thời gian; planner lỗi; không có lời gọi; bọc và thoát nội dung công cụ; prompt trung tính; chế độ `advanced` không chạy đồ thị; trò chuyện không vào vòng lặp; sổ rỗng thì abstain |
| `pytest tests/unit` | 1730 test đạt (kể cả hai test ghim head Alembic, đã cập nhật sang `f4c8a1d7b350`) |
| ruff trên file đã đổi; mypy trên file `app` đã đổi; `lint-imports`; ruff changed-lines; `check_ram_budget` | Đạt (5 hợp đồng giữ nguyên; RAM 6440M / 6656M) |

## Chưa kiểm tra

- Chưa chạy với DeepSeek thật: `tool_choice=required` và việc parse `tool_calls` chỉ được kiểm bằng fake và hàm `_parse_tool_calls`; ASM-001 (thinking + công cụ) vẫn mở, planner hiện luôn tắt thinking.
- Chưa đo token vào theo số lượt trên golden đa bước, chưa đo QUAL-006/QUAL-007.
- Chưa chạy migration `f4c8a1d7b350` trên Postgres thật (test tích hợp cần Docker).
- Điều kiện đủ bằng chứng chỉ dựa trên thực thể đã biết; câu nhiều khía cạnh trên cùng một thực thể có thể dừng sớm. Cần đo trên golden multi-hop.

## Việc còn lại

- AGT-008/009: interrupt và resume (checkpoint Postgres, hết hạn), sự kiện tiến trình (`agent.step`, hằng số giọng Chisa; điểm gắn: các node của đồ thị và `AgentSession`).
- AGT-012: bulkhead riêng cho lượt Agentic (điểm gắn: `LangGraphAgentRuntime.run`).
- `web_search`, `expand_context`, `recall_memory`, `recall_image`, `emotion_report`; cờ `needs_reasoning` để bật thinking cho Composer.
- Trần chi phí USD mỗi lượt (COST-002; hiện chỉ có trần token của planner), metric `chisa.agent.*` và `chisa.agent.tool.calls`, cập nhật Phụ lục D.
- Công tắc bật cho `chat:agentic` ở tầng route vẫn dựa vào `can_use_agentic` có sẵn; Agentic chưa được bật cho người dùng nào ngoài cờ quyền đó.
