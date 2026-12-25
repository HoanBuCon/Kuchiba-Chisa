# R4: Interrupt và resume của làn Agentic (AGT-008)

| Ngày | Người thực hiện | Nhánh | PR |
|---|---|---|---|
| 2026-12-03 | Claude (subagent) | `feat/r4-agent-interrupt` (tách từ `feat/r4-discord-mode`) | Chưa mở |

## Thay đổi

- Planner có thêm công cụ `ask_user(question)` (tối đa 200 ký tự), chỉ được đưa ra khi không phải lời gọi cuối và chỉ khi lượt có kho checkpoint. Chọn nó thì vòng lặp dừng với `AgentStopReason.INTERRUPTED` và trả `AgentCheckpoint` (câu hỏi gốc, câu hỏi đã hỏi, các mục sổ bằng chứng, số bước, số lời gọi planner/công cụ).
- Cổng `IAgentCheckpointStore` (domain) và `RedisAgentCheckpointStore` (JSON qua `redis_service`, khoá `chat:v2:agent-checkpoint:<thread>`, TTL). Cấu hình `AGENT_INTERRUPT_TTL_SECONDS` (mặc định 600, 30 đến 86400).
- Lượt bị ngắt: phát sự kiện `interrupt` (`prompt`, `options` rỗng, `expires_at`) theo SRS §8.2, không gọi Composer; câu hỏi là tiền tố giọng Chisa (`AGENT_INTERRUPT_PREFIX`) cộng câu hỏi của planner, qua `apply_boundaries`. Lượt lưu như lượt thường (status `interrupted`) nên lịch sử có câu hỏi; sau đó vẫn phát `token` và `turn.completed`.
- Lượt Agentic kế tiếp cùng thread: nếu có snapshot thì resume (bỏ qua bước chọn làn companion, vì "có" trông như hội thoại). Sổ bằng chứng và bộ đếm tiếp tục, lời đáp vào scratchpad dưới thẻ `<user_reply>` (đã escape). Ngân sách thời gian, token, chi phí là của lượt mới. Composer nhận "câu gốc + lời đáp".
- Huỷ (MODE-005): lượt không phải Agentic (đổi chế độ, khách, không đủ quyền) xoá snapshot; PATCH thread sang chế độ khác Agentic và `PUT /me/channel-mode` sang Advanced gọi `cancel_interrupt`. Bulkhead bận không huỷ.
- Metric `chisa.agent.interrupts` (outcome `resumed`/`cancelled`, đã thêm vào danh sách cho phép của OTEL).

## Quyết định

- Snapshot không chứa prompt đã render: observation dựng lại từ sổ bằng chứng khi resume. Mục kind `memory` bị loại trước khi lưu.
- Một lượt resume không được hỏi lại (tránh vòng hỏi đáp vô hạn).
- Nếu lưu snapshot lỗi hoặc câu hỏi bị ranh giới viết lại, lượt trả lời bình thường bằng bằng chứng đã có, không ngắt.
- Tên sự kiện theo SRS (`interrupt`), không dùng `agent.interrupt`.

## Sự cố

Fake `_GatedRuntime` trong test bulkhead không nhận tham số mới nên treo test; đã nhận `**options`, thêm `wait_for` 1 giây và `faulthandler_timeout = 60` trong `pyproject.toml`.

## Kiểm tra

- 14 test mới ở `tests/unit/agent_tools/test_agent_interrupt.py` (ngắt, không được đưa ở lời gọi cuối, resume tiếp sổ, hết hạn, huỷ, khách/không Agentic, bộ nhớ không lưu, không lộ prompt, vòng Redis) và 3 test route.
- `tests/unit`: 1819 passed. `lint-imports`: 5 kept. Ruff ratchet PASS (2144, nền 2162). Không có thay đổi schema OpenAPI.

## Chưa kiểm tra

- Chạy thật với Redis và LLM; chưa đo planner có hỏi lại đúng lúc không (chưa đo trả phí).
- Metric `expired`: Redis xoá khoá lặng lẽ nên chưa đếm được.
- Chưa có UI web/Discord hiển thị sự kiện `interrupt`; client hiện chỉ thấy câu hỏi trong `response`.

## Việc còn lại

- Đánh giá chất lượng chọn `ask_user` trên các câu mơ hồ của Elden Ring lessons §1.5.
- Đếm `expired` (ví dụ lưu `expires_at` và TTL dài hơn).
