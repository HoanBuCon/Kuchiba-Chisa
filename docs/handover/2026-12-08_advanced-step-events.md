# Sự kiện bước tiến trình của lượt Advanced (CH-001, MON-013)

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-08 | Claude (agent) | `feat/cit-steps`, nhánh con của `feat/citations-v2`; chưa có PR |

## Thay đổi

- Lượt Advanced (không phải companion, không phải Agentic) phát các sự kiện SSE `agent.step` để giao diện web hiện bước như ChatGPT/Claude: `understand`, `retrieve`, `corrective` (chỉ khi truy xuất có mở rộng), `web` (khi có tác vụ web), `compose`, `verify`.
- Payload: `step` (số thứ tự), `tool`, `status` (`started`, `done`, `skipped`), `message` (nhãn cố định), và tuỳ bước có `count`, `elapsed_ms`. Không có câu hỏi, đoạn trích hay tiêu đề (MON-013).
- Nhãn nằm ở `ADVANCED_STEP_LABELS` trong `app/domain/services/chisa_voice.py`; bộ đánh số và đo thời gian ở `app/application/turn_steps.py`.
- `evidence.added` giờ gửi `title` = `source_title` (hoặc `EVIDENCE_UNTITLED`), thêm `url` (chỉ khi `source_id` là http/https) và `tier` (`canon`, `structured`, `dialogue`). Chỉ phát cho lore; bằng chứng memory/guild_memory/image_memory/web không bao giờ được phát.
- Bot Discord chỉ đọc `turn.failed` và `turn.completed` nên bỏ qua `agent.step`; không cần sửa.

## Quyết định

- Bước `understand` chạy trước `turn.started` (cần biết lane) nên được phát ngay sau `turn.started` với `elapsed_ms` đã đo.
- Bước `web` là `skipped` khi tìm kiếm không để lại nguồn nào (bị huỷ vì kho đã đủ mạnh, hết giờ hoặc rỗng).
- Bước `corrective` dùng cờ `AdvancedEvidence.expanded`.
- Bước Agentic giữ nguyên (`status` là `running`/`done`).

## Kiểm tra

- Test mới: `tests/unit/test_advanced_step_events.py` (thứ tự bước, web có/bỏ qua/không có, companion không có bước, payload sạch, token nối lại đúng, evidence title/url/tier, memory và web không lộ).
- Đã sửa hai test cũ cho khớp (`test_chat_turns.py`, `test_agent_budget_progress.py`). `tests/unit` đầy đủ: 2249 đạt.

## Chưa kiểm tra

- Chưa chạy giao diện web thật với luồng bước.

## Việc còn lại

- Chủ dự án duyệt nhãn tiếng Việt trong `ADVANCED_STEP_LABELS` và `EVIDENCE_UNTITLED`.
- Giao diện web đọc `agent.step` của lượt Advanced.
