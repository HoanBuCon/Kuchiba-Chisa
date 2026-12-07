# Handover tổng hợp: trạng thái sau đợt R6 1 và 2 (07/12/2026)

| Mục | Nội dung |
|---|---|
| Ngày | 07/12/2026 |
| Người làm | Claude (Tech Lead), code giao subagent Sonnet trong worktree riêng |
| Nhánh | `HBC` tại `55991db` (merge PR #134) |
| Phạm vi | Trạng thái toàn dự án sau PR #131–#134; việc còn lại của R6; nợ kỹ thuật và nợ đo; cách bắt đầu phiên sau |

## Thay đổi (07/12/2026)

| PR | Nội dung | Handover chi tiết |
|---|---|---|
| #131 | Theo dõi R5: trần `MEMORY_FETCH_CAP` cho reflection, tham số công cụ trong scratchpad Agentic, cleaner `silver-16` (tab label, chat block, siết mẫu rác `File:`), `filelock` 4.3.0, ADR-0006 và CONV-006 (SRS v2.3.3) | (theo dõi nhỏ, không có báo cáo riêng) |
| #132 | Alias Hán-Việt cho entity linking (KNW-009), tắt sau `ENTITY_LINK_HAN_VIET` | [KNW-009](2026-12-07_r5_knw-009-alias-han-viet.md) |
| #133 | R6 đợt 1: P1 ảnh trên v2, P2 community trên v2, P3 `/me/preferences`, P4 `DELETE /me/channel-memory`, P5 eval và `dev_stack` gọi v2, R6-01 gỡ Celery, R6-02 test bảo mật trỏ v2, `InjectionGuard` cho ký ức gọi lại (SEC-RAG-001) | [P1](2026-12-07_r6_p1-anh-v2.md), [P2](2026-12-07_r6_p2-community-v2.md), [P3–P5](2026-12-07_r6_p3-p5-dong-bo-v2.md) |
| #134 | R6 đợt 2: R6-03 tách v2 khỏi v1, R6-04 gỡ visualizer, che PII ở LLM gateway, `/clear` guild trên v2, xoá thread khách quá 30 ngày (SEC-DATA-003) | [R6-03](2026-12-07_r6_03-tach-v2-khoi-v1.md), [R6-04](2026-12-07_r6_04-go-visualizer.md), [clear guild](2026-12-07_r6_clear-guild-v2.md), [SEC-DATA-003](2026-12-07_sec-data-003_xoa-du-lieu-khach.md) |

Ngoài code: đã đăng ký lại 10 lệnh Discord toàn cục (`npm run register:commands`).

## Trạng thái theo lộ trình

| Pha | Trạng thái |
|---|---|
| R0, R1, R3 | Xong (R3 còn ROLE-005 email, QR TOTP, allowlist Caddy: chờ VPS) |
| R2, R4 | Code xong; chưa đo cổng thoát (chờ chủ dự án duyệt chi phí) |
| R5 | Code xong, kể cả KNW-009 (đang tắt); chưa đo cổng thoát |
| R6 | Đã xong P1–P5, R6-01…R6-04 và các mục bảo mật kèm theo; còn R6-05a…R6-14 |

Ước lượng: khoảng 88% khối lượng code, khoảng 65% nếu tính cả cổng thoát. Quy mô (`count_loc`): 806 file, 82.035 dòng code.

## Trạng thái code đã kiểm bằng GitNexus

Chỉ mục được dựng lại ngày 07/12 (`gitnexus analyze --index-only .`, 16.553 node).

- **v2:** 37 route dưới `/api/v2`. Chat và trí nhớ ở `chat_v2.py`, xoá ký ức guild ở `guild_memory_v2.py`, phần còn lại là admin, MFA, audit và liên kết Discord.
- **v1 vẫn còn mount:** `V1_CHAT_ROUTES_MOUNTED = True` ở `app/main.py`.
  - `/api/v1/chat`, `/chat/stream`, `/chat/clear`, `/chat/history`, `/chat/emotions` và `/chat/me/memory-consent`.
  - `/api/v1/community/chat` và `/community/clear`.
- **`chat_engine.py`:** người import trực tiếp chỉ có `app/application/dependencies.py`, `routes/chat.py` và `routes/community.py`. Đây là các điểm phải cắt ở R6-06a/b.
- **Kích thước v1 cần xoá ở R6-06b:** `chat_pipeline/`, `chat_engine.py`, `rag/` cùng hai route `chat.py` và `community.py` có khoảng 6,6 nghìn dòng (`wc -l`). Phần G1 đầy đủ trong kế hoạch còn gồm intent, tool_router, tools v1 và schema.
- **Auth vẫn ở `/api/v1/auth/*` và ingestion admin ở `/api/v1/admin/ingestion/*`:** đây là API còn dùng, không thuộc phạm vi gỡ của R6.
- **`GuestRetentionSweeper`:** được nối ở `app/worker.py` và bật mặc định (`GUEST_RETENTION_ENABLED=True`, 30 ngày).

## Quyết định của chủ dự án (07/12/2026)

- Làm P1 (ảnh Discord) và P2 (community) trên v2, không bỏ tính năng.
- Chọn phương án tối ưu cho kho tin nhắn:
  - Quyết định ghi ở ADR-0006 và CONV-006 (SRS v2.3.3).
  - `thread_turns` là kho duy nhất; `messages`/`conversations` của v1 sẽ bị xoá.
  - Bước contract (R6-12) chỉ lùi được bằng restore.
- Siết mẫu rác `File:`: duyệt.
- Giữ cách ly 3 trang stub.
- Tải Unihan: duyệt.
- Chạy đăng ký lệnh Discord: duyệt.

## Sự cố

- **Scope commit có dấu phẩy (`fix(agent,memory)`) làm đỏ convention-gates:** đã mở lại PR với scope đơn. Scope chỉ được có một từ.
- **pip-audit báo `filelock` 4.2.1:** đã nâng lên 4.3.0.
- **Mẫu YAML viết `"\b"` thành ký tự backspace:** phải viết `"\\b"`.
- **Subagent P4 ban đầu chỉ xoá thread, sai lời hứa của `/clear`:** đã trả lại để xoá đủ phạm vi.
- **Docker Desktop tắt:** không chạy được `make test-isolated` cục bộ cho #134; CI `isolated-verification` xanh.

## Kiểm tra

- PR #131–#134: cả 6 job CI xanh (changed-lines-lint, convention-gates, discord-bot-tests, web-client-tests, secret-scan, isolated-verification).
- Test mới:
  - `tests/unit/test_v2_isolated_from_v1.py` (AST, chặn v2 import v1);
  - `tests/unit/test_mon060_visualizer_removed.py`;
  - `tests/unit/security/test_gateway_provider_pii.py`;
  - `tests/unit/security/test_v2_memory_injection_guard.py`;
  - `tests/integration/test_sec_data_003_guest_retention.py`.

## Chưa kiểm tra

- Gọi vision thật qua gateway (P1): mới có test giả lập.
- Soak v2 trên dev stack thật với ba cờ bật.
- `/clear` trên guild lớn: chạy đồng bộ, có thể vượt timeout 60 giây của bot (chạy lại được).
- Eval E9 cho KNW-009 (cần rebuild gold).
- Toàn bộ cổng đo R2, R4, R5 (xem `knowledge-map.md` mục 17).

## Việc còn lại

Theo `docs/design/r6-v1-removal-plan.md` mục 5:

1. **R6-05a:** lật mặc định `CHAT_V2_ENABLED`, `VITE_CHAT_V2`, `CORE_RAG_CHAT_V2` thành `true` rồi soak ít nhất 7 ngày. Cần Docker và `make dev-start ARGS="--discord"`.
2. **R6-05b/c:** xoá nhánh v1 ở web và bot Discord.
3. **R6-06a:** gỡ mount route v1 (đặt `V1_CHAT_ROUTES_MOUNTED=False` rồi xoá cờ).
4. **R6-06b:** xoá G1. Trước đó phải diễn tập rollback lần 1 (mục 6 của kế hoạch).
5. **R6-07 đến R6-09:** gỡ job v1, community v1 và ingestion legacy.
6. **R6-10 đến R6-12:** theo ADR-0006. Lưu ý R6-12 chỉ lùi được bằng restore.
7. **R6-13, R6-14:** dọn tài liệu và giám sát, gác cổng import-linter, diễn tập tổng thể.

Nợ kỹ thuật nhỏ còn mở:

- Tiền tố trích dẫn reply vẫn bị lưu vào câu hỏi.
- Scratchpad khôi phục từ checkpoint thiếu tham số công cụ.
- Job tóm tắt community lỗi khi người kích hoạt chưa đồng ý trí nhớ.

## Bắt đầu phiên sau

1. Đọc `docs/knowledge-map.md`, rồi báo cáo này.
2. Chạy `git log --oneline -5 HBC` để đối chiếu với `55991db`.
3. Lập chỉ mục GitNexus lại nếu HBC đã đổi (`gitnexus analyze --index-only .`). Dùng `impact`/`context` trước khi xoá code v1.
4. Bật Docker Desktop, rồi chạy `make dev-start ARGS="--discord"` cho R6-05a.
5. Mọi lần đo LLM hoặc rerank trả phí và mọi sửa persona đều cần chủ dự án duyệt.
