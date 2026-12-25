# Tracing pha 2B: span cho lượt Advanced

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-08 | Claude (subagent) | `worktree-agent-a3cc50d6fa85f507f` (trên `feat/tracing`), chưa có PR |

## Thay đổi

Mỗi lượt Advanced nay có một span gốc `chat.turn` chứa các span `ai.step` theo danh mục bước (`app/domain/observability/steps.py`). Tham chiếu: `docs/design/tracing.md`, ADR-0007.

- **Span gốc:** `AdvancedTurnService.run` chạy thân lượt trong một task riêng (`_traced_turn`) và chuyển sự kiện qua hàng đợi (`_TurnStream`). Span `chat.turn` mở và đóng trong task đó, nên không có span gắn context nào bị giữ qua `yield` của generator. Client chậm vẫn kìm được lượt vì `emit` chờ sự kiện được lấy đi.
- **Thuộc tính:** `chisa.turn_id` ngay từ đầu; `mode` và `lane` khi có sự kiện `started`; trạng thái khi có `completed` (`ok`, hoặc `degraded` cho từ chối: chặn đầu vào, thiếu đồng ý trí nhớ, vi phạm ranh giới). Client ngắt thì `cancelled`.
- **Bước (`ai.step`):** `prepare`, `load_conversation`, `load_personal`, `understand`, `retrieve`, `compose`, `persist`, `deliver`. Phần chuẩn bị (che PII, guard, đồng ý trí nhớ, đính kèm) tách thành `_prepare` để bọc trọn trong một span. Mỗi span chỉ bao phần `await`, không bao `yield`.
- **Truy xuất:** `AdvancedRetrieval` nhận `telemetry` (mặc định no-op) và bọc `lore_search`, `structured_lookup`, `dialogue_fallback`; cắm vào `dependencies.py`.
- **Nội dung (MON-013):** span không mang câu hỏi, câu trả lời hay dữ liệu người dùng; có test quét canary và email.

## Quyết định

- Trạng thái từ chối dùng `degraded` vì adapter chỉ nhận `ok/error/cancelled/degraded` và một lượt từ chối là hoàn tất bình thường, không phải lỗi.
- `invoke_agent` (pha 2C, `_traced_agent_run`) chưa có trên nhánh này; khi gộp, nó chạy trong cùng task nên sẽ nằm dưới `chat.turn`.
- Test `OverlapPersonal` đổi từ `sleep(0.01)` sang `Event`, vì phép đo chồng lấp không nên phụ thuộc độ phân giải đồng hồ.

## Kiểm tra

- `tests/unit/test_chat_turns.py` (4 test mới): cây span và thứ tự bước, quét canary, trạng thái từ chối, đóng stream sớm vẫn kết thúc span.
- `tests/unit/knowledge/test_advanced_retrieval.py`: thứ tự ba bước truy xuất.
- `pytest tests/unit` đạt (2118), `lint-imports` 5 kept, `ruff` sạch.
