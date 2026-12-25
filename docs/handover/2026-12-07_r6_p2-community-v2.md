# R6 P2: kênh community chạy qua chat v2 (CONV-005)

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-07 | Claude (subagent) | `feat/r6-p2-community-v2`, chưa có PR |

## Thay đổi

Kênh guild ở chế độ `community` nay hỏi qua `POST /api/v2/chat/turns` kèm khối `community` tuỳ chọn, thay cho `/api/v1/community/chat`. Mã v1 giữ nguyên để R6-08 xoá sau.

- **Request:** `TurnBody.community` gồm `channel_name`, `guild_name`, `recent_messages` (tối đa `COMMUNITY_MAX_HISTORY_MESSAGES`, mỗi dòng bị chặn độ dài; `extra="forbid"`). Guild, kênh và người hỏi lấy từ JWT, không từ body.
- **Quyền:** chỉ principal `workload`, nguồn `discord`, có scope `community:write` và có `tenant_id` + `channel_id`; còn lại 403. Người dùng web không thể tiêm ngữ cảnh.
- **Ngữ cảnh:** `CommunityContextBuilder` (`domain/services/community/context_block.py`) khử tên (phẳng, bỏ ngoặc, tối đa 32 ký tự), che PII, bỏ dòng bị `InjectionGuard` chặn, nén bằng `ChannelTranscriptFormatter`, rồi bọc trong hàng rào `UNTRUSTED CHANNEL TRANSCRIPT`.
- **Composer:** `compose` và `compose_companion` nhận `community` và chuyển các tham số có sẵn của `ContextBuilder.build` (`is_community`, `channel_transcript`, `topic_summary`, `ambient_context`...). Cả Advanced và Agentic dùng chung hai hàm này. Không sửa file persona nào, và không cần chỉ dẫn persona mới vì khối "COMMUNITY CHANNEL ENVIRONMENT" đã có sẵn.
- **Trạng thái dùng chung:** cổng `ICommunityContext`, adapter `RedisCommunityContext` đọc topic summary và ambient mood (có phân rã), và sau khi lượt được lưu thì gọi `apply_turn` của `RedisCommunityStateStore` (idempotent theo `turn_id`), rồi xếp một job bền `COMMUNITY_SUMMARY` (outbox Postgres, worker v1 sẵn có) mỗi `SUMMARIZE_INTERVAL` tin; khoá idempotency `community-summary:{guild}:{kênh}:{bucket}` nên lượt phát lại không tạo job thứ hai. Tâm trạng người hỏi được hoà với ambient như v1.
- **Discord:** `askCommunity` gọi `askV2` (scope `chat:write` + `community:write`) khi `CORE_RAG_CHAT_V2` bật và không có ảnh/tham chiếu; ngược lại giữ đường v1.
- **OpenAPI:** `docs/api/openapi.json` đã cập nhật.

## Quyết định

- Transcript chỉ nằm trong prompt. Bản ghi lượt (`question`) chỉ chứa câu của người hỏi, nên job trí nhớ v2 không trích dòng của người khác vào trí nhớ dài hạn của người hỏi.
- Cập nhật trạng thái chạy tại chỗ sau commit, không qua outbox: job `COMMUNITY_STATE` của v1 đọc bảng `messages`, mà v2 không ghi bảng đó. Lỗi chỉ ghi log, không làm hỏng câu trả lời.
- Tóm tắt topic dùng lại job `COMMUNITY_SUMMARY` của v1, nên bền qua restart. Handler vẫn kiểm tra đồng ý trí nhớ của người kích hoạt: nếu người đó chưa đồng ý, job đó thất bại và bucket kế tiếp (người khác kích hoạt) sẽ tóm tắt.
- Trí nhớ chỉ của người hỏi, khoá theo (Discord ID, guild) như v2; trí nhớ cấp guild của community v1 không còn được ghi nữa (chủ dự án đã chấp nhận).
- Ambient delta tính lại bằng `EmotionEngine` từ cảm xúc trước lượt và sentiment của câu trả lời (cùng đầu vào với commit).

## Kiểm tra

- `tests/unit/test_community_v2.py` (18 test): hồi quy CONV-005 trên v2 (transcript, topic, mood vào prompt; hàng rào; dòng injection và PII bị loại; dòng người khác không vào bản ghi lượt; lượt cập nhật state một lần), ranh giới route (403 cho web, thiếu scope, DM; 422 khi body tự khai id hoặc vượt giới hạn), adapter Redis.
- Discord: 2 test mới trong `coreRagChatV2.test.js`; 68/68 test bot đạt.
- `pytest tests/unit`: 2029 đạt. `ruff` trên file đã đổi, `lint-imports` (5 hợp đồng), `mypy` module đã đổi, `openapi-check` đều đạt. Không gọi LLM trả phí.

## Chưa kiểm tra

- Chạy thật với Redis, Postgres và Discord; `make test-isolated`.
- Lượt Agentic với `community` (dùng chung `_companion`/`_compose`, chưa có test riêng).

## Việc còn lại

- R6-08: xoá `routes/community.py`, `chat_engine.community_chat*`, stage community của pipeline v1, job `COMMUNITY_STATE`/`COMMUNITY_SUMMARY` khi hết cần.
- Ảnh trong kênh community vẫn đi v1 (P1).
