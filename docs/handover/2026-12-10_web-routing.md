# Sửa định tuyến web của làn Advanced (golden v2.7, `web_expectation_rate`)

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-10 | Claude (subagent) | `fix/web-routing` (từ `origin/HBC`), chưa có PR |

Tham chiếu: ADV-003, ADV-013, KNW-008, ADR-0009. Nguồn: lượt đo golden v2.7 ngày 09/12 (`.dev/eval/2026-12-09-rerun/`, `.dev/logs/backend.log`, chỉ đọc). Không gọi LLM hay web trả phí; kiểm bằng test đơn vị với provider giả.

## Chẩn đoán từng ca

Cách chấm: `evals/web_usage.py` coi lượt là "đã thử web" khi có bất kỳ sự kiện bước `web` (kể cả `skipped`). Ca `web: none` (canon_control) sai nếu đã thử hoặc trích dẫn tầng web; ca `web: required` sai nếu chưa thử, hoặc đã trả lời mà không trích dẫn tầng yêu cầu. Báo cáo không ghi kết quả bước hiểu câu hỏi, nên phần "LLM trả `maybe`" dưới đây là suy ra từ hành vi, chưa thấy trực tiếp.

| Ca | Quan sát | Nguyên nhân |
|---|---|---|
| ctrl-002, ctrl-006 (dev), ctrl-010, ctrl-012 (holdout) | `web_attempted=true`, chỉ trích dẫn canon/structured; log có "Trying Tavily" nhưng không có "succeeded" (ctrl-012, ctrl-002) hoặc có "succeeded" rồi bị bỏ (ctrl-010) | Bước hiểu câu hỏi trả `web_need=maybe` cho câu canon. `_start_web` khởi chạy tìm kiếm **song song** ngay khi có kế hoạch; truy hồi xong thấy kho mạnh thì `_join_web` huỷ hoặc bỏ kết quả. Cuộc gọi Tavily đã đi (tốn tiền) và bước `web` đã phát ra, nên bộ chấm tính là "đã thử" |
| theory-004, theory-005, theory-006 (dev) | `web_attempted=true`, chỉ trích dẫn canon; log: ba lượt liên tiếp có "Trying Tavily" mà không có "succeeded" và không có "Tavily Search failed" | Tìm kiếm bị `asyncio.wait_for(2,5 s)` cắt (`web_timeout`, lượt vẫn hoàn tất không có web). Các lượt thành công cùng đợt mất 1,0 đến 2,5 s, sát ngưỡng. Quyết định gọi web là đúng; sai ở thời hạn |
| meta-003 (dev) | tương tự: trích dẫn canon (trang Event), log "Trying Tavily" không có "succeeded" | Cùng nguyên nhân: hết 2,5 s. meta-001/002/004 và oos-415/416 cùng đợt thì kịp |

Ghi chú: theory-003 trong đợt này là lỗi LLM (`invalid_response`, `deadline_exceeded`), không phải định tuyến web; không sửa ở đây.

## Sửa

1. **Hoãn tìm kiếm khi chỉ "có thể" cần** (ADV-013 "lore canon có corpus đủ mạnh và không có nhu cầu web thì không gọi web"). Lượt `lore_canon` với `web_need=maybe` không còn khởi chạy tìm kiếm song song. Sau truy hồi, `_late_web_query` chỉ tìm web khi kho không mạnh (cùng điều kiện `_corpus_is_strong` đã có: không abstain, hoặc có danh sách). Kho mạnh thì không có cuộc gọi Tavily và không có bước `web`. `required`, giả thuyết, meta và out_of_corpus giữ nguyên (song song). Quyết định chỉ dựa trên trường có cấu trúc của bước hiểu câu hỏi và bằng chứng truy hồi, không có danh sách từ khoá.
2. **Siết lời nhắc của bước hiểu câu hỏi** (`PLAN_PROMPT`): `none` là mặc định cho sự thật game-world mà wiki đã có; `maybe` chỉ khi có thể là nội dung mới hơn wiki; `required` cho tin tức, patch, sự kiện và ý kiến cộng đồng. Tiền tố cache của hiểu câu hỏi tăng lên `v3` để kết quả cũ không còn được dùng.
3. **Thời hạn kiên nhẫn cho tìm kiếm mà câu trả lời phụ thuộc** (theory, `required`): `WebSettings.patient_timeout_seconds`, cấu hình `ADV_WEB_PATIENT_TIMEOUT_SECONDS` (mặc định 4,0 s, trần 10). Chỉ áp cho tìm kiếm song song (chạy cạnh truy hồi, nên phần lớn thời gian chờ không cộng thêm độ trễ). Tìm kiếm hoãn và `maybe` giữ `ADV_WEB_TIMEOUT_SECONDS` (2,5 s). Provider Tavily tự đặt timeout 3,5 s mỗi pha, nên 4,0 s là mức hữu ích tối đa.

## Quyết định

- Bộ chấm đã đổi theo phản hồi của chủ dự án (xem "Cập nhật sau phản hồi chủ dự án").
- Không đổi lời nhắc persona hay `context_builder`/`persona_loader` (không cần).
- SRS chưa sửa: ADV-013 nói "timeout cấu hình (mặc định 2,5 giây)"; nên bổ sung "tìm kiếm mà câu trả lời phụ thuộc dùng timeout kiên nhẫn riêng (mặc định 4 giây)" ở bản SRS kế tiếp, chủ dự án duyệt.

## Kiểm tra

- Test mới `tests/unit/knowledge/test_web_routing.py` (14 test): phát lại kế hoạch của ctrl-002/006/010/012 (canon + maybe + kho mạnh: không gọi tìm kiếm, không có bước `web`); maybe + kho yếu (tìm sau truy hồi, đủ `started`/`done`); required và out_of_corpus vẫn song song; theory-004/005/006 và meta-003 (tìm chậm hơn timeout cơ bản nhưng trong timeout kiên nhẫn thì vào câu trả lời); quá cả timeout kiên nhẫn thì vẫn `web_timeout` và lượt hoàn tất; tìm kiếm hoãn giữ timeout cơ bản.
- `tests/unit/knowledge/test_advanced_web.py`: helper `_web` đặt timeout kiên nhẫn bằng timeout cơ bản để test timeout cũ giữ nghĩa.
- `pytest tests/unit` đạt (2917), `mypy app evals`, `scripts/ruff_changed_lines.py`, `make lint` đạt.

## Lượt đo kế tiếp cần xác nhận

- canon_control (dev và holdout): `web_attempt_rate = 0` ở các ca `web: none`, `web_expectation_rate >= 0,95`; accuracy không giảm (ctrl-003 đang sai vì lý do khác).
- lore_theory, meta: theory-004/005/006 và meta-003 có tầng web trong `citations`; đếm số lượt có `web_timeout` trong `degraded` (kỳ vọng 0 hoặc rất ít). Nếu còn timeout thì nghi Tavily chậm chứ không phải định tuyến; cân nhắc thử lại một lần ở tầng provider.
- Xác nhận giả định "LLM trả `maybe` cho ca canon" bằng cách ghi `web_need` vào trace/telemetry (chỉ số, không nội dung, MON-013) trong lượt đo; nếu ca canon trả `required` thì sửa này chưa đủ và cần siết lời nhắc thêm.
- Lượt canon mạnh nay không tốn cuộc gọi Tavily nào cho `maybe`: kiểm số cuộc gọi Tavily trong log so với lượt trước.

## Chưa kiểm tra

- Chưa chạy lượt đo nào; chưa thấy trực tiếp `web_need` của từng ca (báo cáo không ghi).
- Chưa biết vì sao Tavily chậm hơn 2,5 s ở ba lượt liên tiếp (giới hạn tốc độ, mạng, hay `include_domains` rộng).

## Cập nhật sau phản hồi chủ dự án (10/12)

Chủ dự án chấp nhận tra web cho câu canon, miễn là có kiểm soát để không bị spam hay phí tài nguyên.

### Kiểm soát chi phí web (ADV-013)

| Kiểm soát | Cách hoạt động | Mặc định |
|---|---|---|
| Hoãn khi `maybe` (đã có) | Câu canon chỉ "có thể" cần web chỉ tìm sau truy hồi và chỉ khi kho yếu | n/a |
| Ngân sách theo người | `RedisWebBudget` (`app/infrastructure/search/web_budget.py`) dùng lại script đếm nguyên tử của hạn mức chat (`consume_daily_quota`): hoặc tính đủ mọi bộ đếm hoặc không tính bộ nào. Khoá chỉ chứa băm của chủ và guild | `ADV_WEB_BUDGET_PER_SUBJECT=20` mỗi cửa sổ |
| Ngân sách theo guild Discord | Cùng script; `TurnRequest.guild_id` lấy từ `principal.tenant_id` | `ADV_WEB_BUDGET_PER_GUILD=100` mỗi cửa sổ |
| Trần toàn hệ thống theo phút | Bộ đếm khoá theo phút, bảo vệ credit Tavily | `ADV_WEB_BUDGET_GLOBAL_PER_MINUTE=30` |
| Cửa sổ | Cửa sổ cố định, không phải cuộn thật (rẻ, nguyên tử; đổi lại có thể dồn một đợt ở ranh giới cửa sổ) | `ADV_WEB_BUDGET_WINDOW_SECONDS=3600`; tắt bằng `ADV_WEB_BUDGET_ENABLED=false` |
| Quá ngân sách hoặc kho đếm lỗi | Không gọi Tavily, lượt trả lời từ kho, mã `web_budget` trong `degraded`; kho đếm không đọc được thì từ chối tìm (bảo vệ credit), không làm hỏng lượt | n/a |
| Cache | Khoá chuẩn hoá: không phân biệt hoa thường, dấu câu, khoảng trắng; vẫn gồm giới hạn và tập domain của tầng. Cache hit không tốn ngân sách | news/theory 1 h (`ADV_WEB_CACHE_TTL_SECONDS`), canon 24 h (`ADV_WEB_CANON_CACHE_TTL_SECONDS`) |

`WEB_CONCURRENCY` không liên quan: đó là số worker uvicorn. `QUOTA_*` là hạn mức nhận lượt chat, không phải tìm kiếm web.

### Số đo (không có nội dung câu hỏi, MON-013)

- `chisa.web.search.calls{outcome=<lý do>}`: cuộc gọi thật tới provider theo lý do `required`, `theory`, `maybe`, `deferred`, `refine`.
- `chisa.web.search.results{outcome}`: `ok`, `empty`, `cache_hit`, `timeout`, `error`, `budget_subject`, `budget_guild`, `budget_global`, `budget_unavailable`.
- `chisa.web.search.duration{outcome}`: histogram thời gian của cuộc gọi thật (cả `timeout`). Dùng p95 của `ok` để chỉnh `ADV_WEB_TIMEOUT_SECONDS` và `ADV_WEB_PATIENT_TIMEOUT_SECONDS`; timeout ngoài nên cao hơn p95 một chút.

### Timeout

- Timeout trong của Tavily nay là `TAVILY_TIMEOUT_SECONDS` (mặc định 3,0 s, trước đây cứng 3,5 s). Settings bắt buộc nó nhỏ hơn `ADV_WEB_TIMEOUT_SECONDS`; timeout ngoài cơ bản tăng từ 2,5 lên 3,5 s (kiên nhẫn vẫn 4,0 s), để chờ ngoài không cắt cuộc gọi sắp thành công. Lưu ý timeout httpx áp theo từng pha (kết nối, đọc), không phải tổng.
- Cách `web_timeout` lộ ra trước đây: chỉ vào `degraded` của bản ghi lượt và log, người dùng không thấy gì. Nay `turn.completed` có thêm `degraded` (mã không nội dung: `web_timeout`, `web_error`, `web_budget`, ...) để web và bot hiển thị. Chưa có câu chữ phía server: cần chủ dự án duyệt (bản nháp trong báo cáo giao việc); chưa sửa UI web hay bot Discord.

### Bộ chấm (`evals/`)

- `check_web`: ca `web: none` chỉ sai khi một tầng web lọt vào câu trả lời (trích dẫn); việc có tìm web không còn làm sai. `web: required` giữ nguyên.
- Chỉ số chi phí mới `canon_web_calls_per_turn` (tỉ lệ lượt canon_control có bước web), có trong báo cáo, không có cổng.

### Kiểm tra bổ sung

- `tests/unit/knowledge/test_web_budget.py` (18 test): ngân sách theo người, guild, phút; không tính bộ đếm khi bị từ chối; kho lỗi thì từ chối; khoá không chứa định danh thô; vượt ngân sách không gọi provider và có `web_budget`; cache hit miễn phí; khoá chuẩn hoá; TTL canon dài hơn; số đo theo lý do và độ trễ không chứa nội dung; `degraded` có trong `turn.completed`; ràng buộc timeout trong của settings.
- `tests/unit/evals/test_web_usage.py` cập nhật và thêm chỉ số chi phí. `pytest tests/unit` 2936 đạt; mypy, ruff changed-lines, `make lint` đạt.

### Việc còn lại

- Duyệt câu chữ thông báo "chưa tra được thông tin mới nhất" và nối vào web/bot (xem báo cáo).
- Duyệt dòng SRS cho ADV-013 (patient timeout, ngân sách, TTL cache).
- Lượt đo kế: xem `calls{deferred}` và tỉ lệ `cache_hit` trên canon_control; đặt cảnh báo khi `budget_global` tăng.
