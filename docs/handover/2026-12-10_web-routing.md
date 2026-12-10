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

Chủ dự án chấp nhận tra web cho câu canon. Quyết định cuối:

- **Không có ngân sách tìm web.** Đề xuất ngân sách theo người, theo guild và trần theo phút đã bị bỏ hẳn (không còn `RedisWebBudget`, cổng domain, `ADV_WEB_BUDGET_*`, mã `web_budget`, `TurnRequest.guild_id`). Chi phí được kiểm soát bằng: hoãn tìm khi chỉ `maybe` và kho đủ mạnh, cache, và số đo.
- **Không thêm câu chữ nào cho người dùng** khi tìm web bị timeout (câu "chưa tra được thông tin mới nhất" bị từ chối vì thiếu tự nhiên). Mã `degraded` trong `turn.completed` (`web_timeout`, `web_error`, ...) chỉ để nội bộ và vận hành, không hiển thị.

### Những gì giữ lại (ADV-013)

| Phần | Nội dung | Mặc định |
|---|---|---|
| Hoãn khi `maybe` | Câu canon chỉ "có thể" cần web chỉ tìm sau truy hồi và chỉ khi kho yếu | n/a |
| Cache chuẩn hoá | Khoá không phân biệt hoa thường, dấu câu, khoảng trắng; vẫn gồm giới hạn và tập domain của tầng | n/a |
| TTL | news/theory và các lý do khác 1 h (`ADV_WEB_CACHE_TTL_SECONDS`), tìm hoãn cho canon 24 h (`ADV_WEB_CANON_CACHE_TTL_SECONDS`, tối đa 7 ngày) | 3600 / 86400 |
| Timeout | Trong: `TAVILY_TIMEOUT_SECONDS` (3,0 s, trước đây cứng 3,5 s) phải nhỏ hơn timeout ngoài (settings kiểm); ngoài cơ bản `ADV_WEB_TIMEOUT_SECONDS` 3,5 s (trước 2,5 s); tìm kiếm mà câu trả lời phụ thuộc dùng `ADV_WEB_PATIENT_TIMEOUT_SECONDS` 4,0 s. Timeout httpx áp theo từng pha, không phải tổng | 3,0 / 3,5 / 4,0 |

### Số đo (không có nội dung câu hỏi, MON-013)

- `chisa.web.search.calls{outcome=<lý do>}`: cuộc gọi thật tới provider, theo `required`, `theory`, `maybe`, `deferred`, `refine`.
- `chisa.web.search.results{outcome}`: `ok`, `empty`, `cache_hit`, `timeout`, `error`.
- `chisa.web.search.duration{outcome}`: histogram thời gian cuộc gọi thật, gồm cả `timeout`. Dùng p95 của `ok` để chỉnh các timeout về sau; timeout ngoài nên cao hơn p95 một chút.
- Trước đây `web_timeout` chỉ nằm trong bản ghi lượt và log; nay còn có trong `turn.completed.degraded` (nội bộ).

### Cache giữ tự nhiên

- Cache web của Advanced (`WebContext._remember`) chỉ lưu danh sách `[url, title, snippet]` của kết quả tìm, không bao giờ lưu câu trả lời đã soạn. Cache hit chỉ bỏ cuộc gọi Tavily; Composer vẫn viết lại câu trả lời mới mỗi lượt (có test).
- `lore_answer_cache` (cache câu trả lời cuối của v1) chỉ nằm trong `chat_pipeline/` (`cache_stage`, `cache_update_stage`, `context`) và phần dựng `ChatPipeline` trong `AppContainer` của `app/application/dependencies.py`. Đã kiểm bằng grep: `chat_turns.py` và `domain/services/knowledge/` không tham chiếu nó, nên đường lượt v2 không dùng. Nó sẽ bị gỡ cùng v1 ở R6-06b.

### Bộ chấm (`evals/`)

- `check_web`: ca `web: none` chỉ sai khi một tầng web lọt vào câu trả lời; việc có tìm web không còn làm sai. `web: required` giữ nguyên.
- Chỉ số chi phí `canon_web_calls_per_turn` (tỉ lệ lượt canon_control có bước web), trong báo cáo, không có cổng.

### Kiểm tra bổ sung

- `tests/unit/knowledge/test_web_cache_metrics.py`: khoá chuẩn hoá, tách tầng theo domain, TTL canon dài hơn, số đo theo lý do và độ trễ không chứa nội dung, timeout được đếm, cache chỉ chứa kết quả tìm, cache hit vẫn có câu trả lời soạn mới, `degraded` có trong `turn.completed`, ràng buộc timeout trong của settings.
- `tests/unit/evals/test_web_usage.py` cập nhật. `pytest tests/unit` 2929 đạt; mypy, ruff changed-lines, `make lint` đạt.

### Việc còn lại

- Duyệt dòng SRS ADV-013 (timeout, cache TTL, số đo).
- Lượt đo kế: xem `calls{deferred}` và tỉ lệ `cache_hit` trên canon_control.

## Bổ sung: TAVILY_TIMEOUT_SECONDS là hạn tổng (fix/tavily-total-deadline)

- Lỗi: httpx áp timeout cho từng pha (connect, read, write, pool), nên connect chậm cộng read chậm có thể vượt 3 s mà không bị cắt; timeout ngoài ADV (3.5 s) huỷ giữa chừng và lượt mất kết quả.
- Sửa (`app/infrastructure/search/providers.py`): `post_within_deadline` bọc lời gọi bằng `asyncio.timeout` với hạn tổng, timeout từng pha của httpx bằng đúng hạn đó; `httpx.TimeoutException` cũng đổi thành `TimeoutError`. Tavily và Serper (3.5 s, hằng `SERPER_TIMEOUT_SECONDS`) re-raise `TimeoutError`, nên `WebContext` đếm outcome `timeout` như cũ. DDG scraper giữ nguyên (nhiều lần thử tuần tự, là đường dự phòng).
- Chuỗi dự phòng cũ (`WebSearchAgentTool._web_search`) bắt `TimeoutError` rồi thử provider kế, để provider quá hạn không làm đứt chuỗi.
- Kiểm tra (`tests/unit/knowledge/test_lore_theory_web.py`): hạn tổng bị cưỡng chế khi từng pha vừa nhưng cộng lại vượt (Tavily, Serper); timeout pha của httpx thành `TimeoutError`; đường thành công không đổi; outcome `timeout` được đếm. `pytest tests/unit` 2934 đạt.
