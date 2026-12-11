# Lật mặc định: tắt v1, bật mọi cờ v2

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-11 | Agent Claude | `chore/flags-v2-default`, chưa có PR |

## Thay đổi

- `V1_CHAT_ROUTES_MOUNTED = False` (`app/main.py`): `/api/v1/chat*` và `/api/v1/community*` không còn được gắn. Mã v1 chưa xoá; đặt lại `True` là quay về. `docs/api/openapi.json` sinh lại (mất 8 đường v1).
- Mặc định `True` trong `settings.py`: `RESONA_V3_DECAY_ON_READ/RELATIONSHIP/MOOD/APPRAISAL/SEPARATE_LABELLER/AMBIENT_BLEND`, `ADV_SUBQUERIES/CONTEXT_PACKER/PARENT_EXPANSION/CORRECTIVE/WEB`, `ENTITY_LINK_HAN_VIET`, `MEMORY_REFLECTION_ENABLED`. `.env.example` khớp.
- Bỏ cờ chết `INTENT_ENABLE_L3_SEMANTIC` (chỉ còn trong settings và `.env.example`) và sửa chú thích lỗi mã hoá ở `settings.py`.
- Discord: `/memory` (đồng ý trí nhớ) vẫn gọi `/api/v1/chat/me/memory-consent`, đường này chỉ có ở router v1. Khi `CORE_RAG_CHAT_V2` bật, client giờ dùng `/api/v2/me/preferences` (`memory_enabled`). Nhánh v1 giữ cho đường lùi.
- Test: fixture `v1_client` (app có gắn route v1) cho test route v1; `tests/unit/test_v2_flag_defaults.py` khoá các mặc định mới; test Discord consent v1 đặt cờ rõ ràng, thêm test v2.

## Quyết định

- `ADV_WEB=true` an toàn: `_advanced_web_context` trả `None` khi `ENABLE_PAID_SEARCH=false` hoặc thiếu `TAVILY_API_KEY`. `ENABLE_PAID_SEARCH` giữ `false` (tốn tiền), nên web chưa chạy cho tới khi Sếp bật.
- `ENTITY_LINK_HAN_VIET` và `MEMORY_REFLECTION_ENABLED` bật theo quyết định của Sếp dù chưa có eval entity-linking mới; reflection tốn một lời gọi LLM mỗi thành viên hoạt động mỗi tuần (MEM-010).
- Không cờ nào cần artefact hay khoá thêm để khởi động; validator của settings không đổi.

## Kiểm tra

- `make openapi-check` (script `scripts.ci.export_openapi --check`) pass sau khi sinh lại.
- `tests/unit`, mypy, lint: xem phần trả lời của agent.
- Discord `npm test`: 108 pass.

## Chưa kiểm tra

- Chưa chạy đo golden với cờ mới (tốn tiền, ngoài phạm vi).
- Frontend: nhánh v1 của `App.jsx` và `memoryApi.js` chỉ chạy khi `VITE_CHAT_V2=false`, nay sẽ lỗi 404 nếu bật lại mà chưa gắn route v1.

## Việc còn lại

- `evals --api v1` (`HttpChatTarget`) sẽ 404 khi v1 không gắn; mặc định đã là `v2`.
- `docker-compose.yml` còn `CORE_RAG_CHAT_PATH=/api/v1/chat` (chỉ dùng khi lùi về v1).
- Xoá mã v1 theo `docs/design/r6-v1-removal-plan.md`.
