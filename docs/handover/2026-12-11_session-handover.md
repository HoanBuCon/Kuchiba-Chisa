# Bàn giao phiên 11/12/2026

Mục đích: tiếp tục đúng chỗ dừng. Đọc kèm [knowledge-map](../knowledge-map.md).

## Đã xong và đã merge vào HBC

- **#158:** cause-first posture, reunion sitting. Bỏ qua 4 mã orjson trong pip-audit, chủ dự án duyệt 11/12, xem lại trước 11/01/2027.
- **#159 (HBC `7864254`):**
  - Vá bảo mật P0–P4: trust boundary chat v2, log hygiene, quyền tối thiểu cho bot Discord (role `chisa_bot`), hardening CI/Docker, chống SSRF ảnh và link upload ký.
  - Tắt route v1, bật mặc định 13 cờ v2.
  - Sửa eval cảm xúc.
  - RESONA appraise-first (phương án E, SRS 2.8.0).
  - Nâng lockfile npm.
- **Suite B sau E** (`.dev/emotion/2026-12-11e/`, 0,42 USD):
  - Hướng cảm xúc 0,935, đổi giọng 0,28/10, kỳ vọng kịch bản 1,00, `tier_fit_angry` 1,00.
  - Nhãn: p50 0,46 s, p95 0,75 s; 2/534 lượt vượt 1 s.

## Nhánh đã push, chưa merge

| Nhánh | Trạng thái | Việc tiếp |
|---|---|---|
| `fix/emotion-eval-recovered` | Xong, đã review | Mở PR, chờ CI, merge |
| `feat/eval-agentic-harness` | **Dở dang**: commit cuối chưa chạy test hay mypy | Chạy `pytest tests/unit/evals`, `mypy app evals`, dry run; review; chạy thử 3 câu trả phí khi chủ dự án duyệt |
| `feat/eval-memory-e9` | QUAL-008 xong theo tác giả, chưa review. Phần E9 **dở dang** | Như trên |

## Quyết định của chủ dự án trong phiên

- Không nới danh sách family trong eval. Khẳng định theo ý nghĩa kịch bản (`recovered`).
- Hai lỗi persona lẻ (guilt-trip `return-t3-30d`, `tier_fit` `tier-rise-01`) chỉ theo dõi qua nhiều lượt đo, chưa sửa.
- Đo lại R2, R4, R5 bằng reranker local. Duyệt viết harness và chạy thử 5 câu golden.

## Đang chờ chủ dự án duyệt

- Tạm đặt `LLM_REQUEST_DEADLINE_SECONDS=180` trong `.env` dev lúc đo, xong trả về 60. Chạy golden v2.7 (202 câu) kèm judge, trần 0,6 USD.
  - Kết quả chạy thử 5 câu: 4/5 đúng, khoảng 0,001 USD mỗi câu.
  - Câu `lore-005` hết giờ vì truy hồi chạy CPU quá 60 s: `subquery_search` 9–17 s, `context_pack` 2–12 s, `corrective` 7,5 s (trace Jaeger).
- `wsl --shutdown` để giải phóng RAM của WSL: lệnh này tắt Docker Desktop.

## Nợ mới ghi nhận

- **Hiệu năng:** reranker local L12 trên CPU làm truy hồi rất chậm. Cần đo và giảm số ứng viên đem rerank ở subquery, context pack và corrective trước khi để L12 làm reranker chính trên VPS 4 vCPU.
- **Vận hành:** không chạy agent test song song với stack dev đang đo, vì máy 16 GB hết RAM.
- **P5:** thay `NO_BOUNDARY_ROUTES` bằng một dependency marker cho route link ký.
- **P2 contract:** xoá cột `user_message`/`assistant_message` của bot.
- **Trên VPS:** ACL log cho uid 10001, ghim image theo digest.
- **P0:** tiền tố `discord:` cho chủ sở hữu DM, cache `jti`.
- **Đợt refactor 2:** P5, P6, P12/tách Qdrant, formatter traceback.
- **Nợ đo lường:** P8/P9.
- **Eval:** `label-noise-01` lượt 10 vẫn `pout`; `week-avg-01` trust tăng quá ít.
- **Sẵn sàng production:** provider LLM dự phòng, kiểm tra tổng hợp, trần chi phí ngày, sao lưu corpus, runbook v2. Chi tiết ở báo cáo sẵn sàng production trong phiên.

## Dọn dẹp còn lại

Worktree agent và nhánh tạm trong `.claude/worktrees/` (`agent-*`, `review-batch`): xoá sau khi ba nhánh trên đã merge.

## Bổ sung cuối phiên

- **PR #161:** sửa `c!setup disable all`. Lỗi có từ trước: tên hàm repository lệch với lệnh, và hàm không trả về danh sách kênh. Chờ CI.
- **Đã duyệt, chưa làm:** chế độ kênh Private trên Discord chưa cô lập ký ức và cảm xúc như lời hứa.
  - Bot chỉ đổi khoá `discord_users` thành `CHANNEL_<id>` (`discord/src/events/messageCreate.js`), còn `ask()` vẫn gửi guild ID thật làm `tenantId` (`discord/src/commands/ask.js`, `discord/src/services/coreRagClient.js`). Core khoá theo (Discord ID, guild), nên Private và Semi-Private trong cùng server dùng chung ký ức.
  - Hướng sửa đã duyệt: một hàm duy nhất suy ra phạm vi ký ức từ chế độ kênh (Private → theo kênh; Semi-Private, Community → guild; DM → DM). Mọi lời gọi Core (`ask`, `askV2`, `/memory`, `/clear`, consent) lấy `tenantId` từ hàm này. Thêm test chứng minh hai chế độ không thấy ký ức của nhau.
  - Giao Sonnet medium ở phiên sau.

## Yêu cầu mới của chủ dự án (12/12): cảm xúc chung theo server

**Phạm vi:** chỉ kênh Semi-Private và Community. Tuyệt đối không áp dụng cho Private.

**Mục tiêu**
- Chisa bị trêu ở Community thì sang Semi-Private vẫn đang giận.
- Footer hiển thị cảm xúc chung.

**Ràng buộc**
- Tách hai bộ `joy`, `sadness`, `irritation`, `shyness`, `curiosity`, `comfort`: bộ **chung** theo server, và bộ **riêng** theo từng người.
- Cảm xúc chung không bao giờ làm thay đổi chỉ số riêng của người khác. Ví dụ A quát thì trust và attachment của Chisa với B không đổi.
- Chung và riêng phải ăn khớp: A quát làm Chisa giận, B vẫn dỗ được để Chisa vui trở lại.

**Việc tiếp**
1. Giao agent Opus nghiên cứu và đề xuất thiết kế. Các điểm cần giải quyết:
   - quy tắc ai được làm thay đổi bộ chung, bộ riêng; tác động chéo;
   - quy tắc lắng dịu (decay);
   - chống một người kéo tâm trạng cả server (giới hạn đóng góp mỗi người);
   - quy tắc chọn tư thế "giận chung nhưng không giận Senpai" (dựa trên cause-first posture);
   - ảnh hưởng tới mức thân mật;
   - hiển thị footer;
   - mở rộng Suite B cho kịch bản nhiều người.
2. Sửa SRS (EMO-*, CONV-005) và ADR-0010 khi chủ dự án duyệt.
3. Code bằng Sonnet. Kiểm tra bằng test thuộc tính (property test): chỉ số riêng của B bất biến trước hành vi của A.

**Liên quan:** không khí phòng hiện có (`app/domain/services/community/ambient_manager.py`) đang khoá theo (guild, kênh), và docstring ghi "cấp server" lệch với code.

**Làm rõ của chủ dự án (12/12):** nghiên cứu **tất cả** cảm xúc, không riêng cơn bực. Thiết kế phải có quy tắc chung–riêng cho từng kênh:
- `joy`, `sadness`, `irritation`, `shyness`, `curiosity`, `comfort`: mỗi kênh có tác động chéo, lắng dịu, giới hạn đóng góp mỗi người, và cách đọc vào tư thế;
- `mood_valence` (đang chỉ nằm ở bộ riêng);
- các chỉ số quan hệ: `trust`, `attachment`, mức thân mật. Các chỉ số này luôn riêng, nhưng phải xác định bộ chung tác động lên chúng ra sao, nếu có.

Ví dụ cần chạy được trong Suite B:
- A khen làm Chisa vui, B vào vẫn thấy Chisa vui;
- A kể chuyện buồn làm Chisa buồn lây, B kể chuyện vui kéo Chisa lên;
- trêu làm Chisa ngại.

## Đính chính (2026-12-25)

Ghi chú ở trên nói không khí phòng đang khoá theo (guild, kênh) là sai. Không khí phòng (ambient mood) khoá theo **guild** (`chisa:guild:{guild_id}:ambient_mood`), dùng chung cho mọi kênh của server; chỉ tóm tắt chủ đề, transcript và bộ đếm tin nhắn mới khoá theo từng kênh.
