# Test lồng span lượt Agentic

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `test/tracing-agent-nesting` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | ADR-0007, MON-010, MON-013 |

## 1. Thay đổi

- Thêm `test_an_agentic_turn_is_one_trace_rooted_at_chat_turn` vào `tests/unit/agent_tools/test_agent_tracing.py`, dùng `OtelCapture` (exporter trong bộ nhớ) có sẵn.
- Test khẳng định: mọi span của lượt chung một `trace_id` với `chat.turn`; span `execute_tool` có chuỗi tổ tiên `agent.node` rồi `invoke_agent` rồi `chat.turn`; mọi span khác gốc đều có cha; chuỗi canary đặt trong câu hỏi không xuất hiện ở bất kỳ thuộc tính span nào.
- **Không đổi mã production.** Việc `invoke_agent` là con của `chat.turn` và node/tool lồng dưới `invoke_agent` đã được hai test sẵn có chứng minh; test mới bổ sung phần còn thiếu là một trace duy nhất và chuỗi tổ tiên đầy đủ.

## 2. Quyết định

- Không viết lại test sẵn có; chỉ thêm phần chưa được phủ, để tránh trùng lặp.

## 3. Kiểm tra

- `tests/unit/agent_tools/test_agent_tracing.py`: 7 test đạt; test mới đạt ngay, xác nhận ngữ cảnh span truyền đúng qua ranh giới task bất đồng bộ.
- `tests/unit` đầy đủ: 2523 đạt. `make lint` (Ruff changed-lines, debt ratchet, import-linter) đạt. `make test` còn 2 fail và 26 error ở test cũ ngoài `tests/unit` (`tests/test_*.py`, cần dịch vụ thật), không liên quan thay đổi này.

## 4. Chưa kiểm tra

- Chưa kiểm tra với exporter OTLP thật (chỉ exporter trong bộ nhớ).
