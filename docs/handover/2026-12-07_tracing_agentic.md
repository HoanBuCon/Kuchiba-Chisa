# Trace vòng lặp Agentic (pha 2C)

| Mục | Nội dung |
|---|---|
| Ngày | 2026-12-07 |
| Người thực hiện | Agent (Sonnet) |
| Nhánh / PR | worktree từ `feat/tracing`; chưa push, chưa có PR |
| Yêu cầu | MON-010, MON-013, AGT-008; thiết kế `docs/design/tracing.md`, ADR-0007 |

## Thay đổi

- `invoke_agent` bọc một lần chạy vòng lặp, mở bên trong task của agent (`AdvancedTurnService._traced_agent_run`). Task được tạo khi `chat.turn` đang là span hiện tại nên span con lồng đúng, và span không bao qua `yield`. Ghi `outcome` là stop reason và `status=ok`; lỗi hoặc huỷ do adapter đánh `error`.
- `langgraph_runtime`: mọi node trong `_NODES` được bọc `agent.node` (`node=<tên>`) và đăng ký bằng `register_agent_node` lúc `add_node`. Thêm node chỉ cần thêm vào `_NODES`. Runtime nhận cổng telemetry qua tham số `telemetry`.
- `ToolRegistry.execute` mở `execute_tool` (`tool=<tên>`), đây là chỗ duy nhất thực thi công cụ. `ToolRegistry.instrument(telemetry)` gắn telemetry và đăng ký tên từ `specs()`; `dependencies.py` gọi sau khi đã đăng ký đủ công cụ.

## Quyết định

- Tham số và kết quả công cụ không bao giờ thành thuộc tính (MON-013); span chỉ có tên công cụ và status. Lỗi công cụ đánh `error` với `failure_class` là `timeout` hoặc `unknown`.
- Tên công cụ không đăng ký (kể cả `not_a_tool`) thành `other` nhờ allowlist của adapter.
- Registry không gắn telemetry dùng Noop nên test cũ không đổi.

## Kiểm tra

- `tests/unit/agent_tools/test_agent_tracing.py`: cây `invoke_agent` > `agent.node` > `execute_tool` với parent đúng; canary trong câu hỏi, tham số và lỗi công cụ không xuất hiện; tên lạ thành `other`; tập node của graph thật bằng tập node đã bọc và đã đăng ký; tên công cụ từ registry.
- Sửa fake `RecordingTelemetry` trong `test_agent_budget_progress.py` trả span Noop thay vì `None`.
- `tests/unit`: 2120 passed. `lint-imports`: 5 kept. ruff sạch trên phần đã sửa (E501 cũ ở `dependencies.py` không thuộc phạm vi này).

## Chưa kiểm tra

- Chạy thật với Jaeger và exporter OTLP.
- Span `chat` (LLM) của planner lồng dưới `agent.node plan`: do LLM gateway đảm nhiệm, chưa có test trong lát này.

## Việc còn lại

- Ghép với `chat.turn` ở lát Advanced để `invoke_agent` nằm dưới span gốc; test đã kiểm tra lồng dưới `invoke_agent`, chưa kiểm tra cha của nó là `chat.turn`.
