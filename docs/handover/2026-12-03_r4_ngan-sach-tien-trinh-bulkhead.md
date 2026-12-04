# Trần chi phí, sự kiện tiến trình, bulkhead và metric Agentic (R4, lát 3)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-budget-progress-bulkhead` (từ `HBC`), chưa có PR |
| Yêu cầu | COST-001, COST-002, AGT-006, AGT-009, AGT-012, MODE-006, PERF-005 |

## Thay đổi

- **Trần chi phí mỗi lượt** (COST-002): `AgentLimits.max_cost_usd` (mặc định 0,01 USD, `AGENT_MAX_COST_USD`) và `AgentLimits.prices` (cùng bảng giá `LLM_PRICE_*` của COST-001). Trước mỗi lời gọi planner, `AgentSession` ước chi phí đã tiêu từ token của ngân sách LLM; nếu chi phí đã tiêu cộng một lời gọi trung bình của các lời gọi trước vượt trần thì dừng với `AgentStopReason.BUDGET_COST` (`budget_cost`). Composer vẫn trả lời từ sổ bằng chứng; lượt ghi `degraded=("agent_budget_cost",)` và tăng `chisa.llm.budget.exhausted`. Giá bằng 0 thì không bao giờ chạm trần.
- **Sự kiện tiến trình** (AGT-009): sự kiện `agent.step` đúng như bảng §8.2 của SRS, dữ liệu `{step, tool, status, message}`. `status` là `running` hoặc `done`; `tool` là `plan` (planner) hoặc tên công cụ trong registry (chỉ công cụ đã qua allowlist mới được phát); `message` là hằng số giọng Chisa trong `chisa_voice.py` (`AGENT_PLANNING_LABEL`, `AGENT_TOOL_LABELS`, nhãn mặc định cho công cụ mới). Không có prompt, tham số hay nội dung bằng chứng. Runtime nhận `progress` (callback), `AdvancedTurnService` chạy vòng lặp như một task và chuyển callback thành sự kiện qua `asyncio.Queue`. Sự kiện `plan/running` phát ngay trước lời gọi planner đầu, nên sự kiện tiến trình đầu tiên không chờ LLM (PERF-005, chưa đo thật).
- **Web client**: `frontend/src/chatV2.js` chỉ xử lý `turn.started`, `token`, `turn.completed`, `turn.failed`; sự kiện lạ bị bỏ qua, nên `agent.step` không làm vỡ client. Chưa hiển thị tiến trình trên giao diện.
- **Bulkhead** (AGT-012): `app/application/agent_bulkhead.py` (`AgentBulkhead`), giới hạn lượt Agentic đồng thời trong một process (`AGENT_MAX_CONCURRENT_TURNS`, mặc định 4), tách hẳn khỏi Advanced và companion (hai làn này không đụng tới nó). Không chờ: hết slot thì lượt chạy bằng Advanced với `downgrade_reason=agentic_busy` (`DowngradeReason.AGENTIC_BUSY`) và `notice` giọng Chisa (`AGENTIC_BUSY_NOTICE`) trong `turn.started`, ghi vào `thread_turns.downgrade_reason` như các lý do khác (cột chuỗi, không cần migration). Slot giữ từ khi quyết định chế độ đến hết lượt và luôn được trả (`finally`).
- **Metric** (MODE-006, COST-001), nhãn duy nhất là `outcome` = giá trị enum `AgentStopReason` (đã thêm vào danh sách cho phép của adapter OTEL, nếu không sẽ bị gộp thành `other`): `chisa.agent.turns`, `chisa.agent.planner.calls` và `chisa.agent.tool.calls` (cộng theo số lời gọi), `chisa.agent.forced_finish` (lời gọi planner cuối chỉ được thấy `finish`, `AgentRun.forced_finish`), `chisa.agent.turn.duration` (giây, đo vòng lặp planner và công cụ, chưa gồm Composer), `chisa.agent.bulkhead.in_use` (gauge) và `chisa.agent.bulkhead.rejections`.

## Quyết định

- Ước chi phí chỉ tính planner; chi phí Composer (một lời gọi, vài phần nghìn USD) cộng thêm sau, nên tổng lượt có thể vượt trần một chút. Chọn như vậy để Composer luôn được trả lời, không bỏ đói câu trả lời.
- Bulkhead không xếp hàng: xếp hàng làm sự kiện tiến trình đầu trễ quá 1,5 giây (PERF-005); hạ về Advanced cho người dùng câu trả lời ngay.
- Lượt vào bulkhead rồi mới được phân làn: câu trò chuyện trong chế độ Agentic cũng giữ một slot ngắn. Chấp nhận để mã đơn giản.
- Metric số công cụ chưa có nhãn `tool` như bảng §12 (`chisa.agent.tool.calls` theo `tool, outcome`) vì `AgentRun` mới có tổng số; làm khi cần phân tích theo công cụ.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `tests/unit/agent_tools/test_agent_budget_progress.py` | 12 test đạt: trần chi phí (dừng đúng chỗ, giá 0, giá trị không hợp lệ, vào `degraded`), sự kiện tiến trình (thứ tự, nhãn cố định, không lộ prompt và tham số bằng chuỗi canary, lượt Advanced không phát), bulkhead (đầy thì hạ Advanced kèm notice, trả slot sau lượt, Advanced không đụng, đếm slot và gauge), metric (nhãn enum, forced finish) |
| `pytest tests/unit -q --ignore=tests/integration` | 1765 test đạt |
| `ruff check` file đã đổi; `scripts/ruff_debt_ratchet.py`; `lint-imports` | Đạt (nợ 2145 so với mốc 2162; 5 hợp đồng giữ nguyên) |

## Chưa kiểm tra / việc tiếp theo

- `scripts/ci/export_openapi.py --check` không chạy được ở worktree vì settings không nạp (thiếu biến môi trường như `DISCORD_WORKLOAD_JWT_SECRET`). Không đổi route hay schema OpenAPI; sự kiện SSE mới chưa có JSON Schema riêng (STD-API-008) vì các sự kiện cũ cũng chưa có.
- **Bulkhead toàn cục (xuyên process)** chưa làm: repo chưa có primitive Redis dạng semaphore (chỉ có `RedisTurnLock` khoá theo thread). Việc tiếp theo: semaphore Redis có TTL theo lease, kết hợp với Redis Streams của CH-001.
- Chưa có load test AGT-012 (p95 Advanced tăng không quá 10% khi Agentic bão hoà), chưa đo PERF-005 thật; cần VPS.
- Giao diện web chưa hiển thị `agent.step`; Discord chưa dùng.
- `chisa.mode.downgrades` (Phụ lục B) vẫn chưa phát cho lý do `agentic_busy`.
- Chưa chạy lượt LLM thật; mọi test dùng gateway giả.
