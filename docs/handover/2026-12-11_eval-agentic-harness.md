# Harness đo cổng R4 Agentic: QUAL-007, COST-002, AGT-008

| | |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (agent), theo việc Sếp giao |
| Nhánh / PR | `feat/eval-agentic-harness`, PR vào `HBC`; hoàn thiện ngày 2026-12-25 |
| Yêu cầu | QUAL-007, COST-002, AGT-008, AGT-012 (phần đo), PERF-006, QUAL-001/002 (tuỳ chọn) |

## Thay đổi

Chỉ đụng `evals/`, `tests/unit/evals/`, `data/evaluations/agentic_v1/`; không sửa `app/`, không đổi OpenAPI.

1. **Bộ `agentic-v1`** (`data/evaluations/agentic_v1/agentic_v1.yaml`): 28 case một lượt, cùng schema golden, tất cả `verified: false` và `mode: agentic`. 19 dev và 9 holdout; gồm 9 nhiều bước, 4 liệt kê, 3 chi tiết thoại (nhóm QUAL-007, 16 case), 3 giả thuyết (web bắt buộc), 3 đối chứng canon, 5 case `web: none` tổng cộng, 4 câu hỏi mơ hồ (`ask_user`), 2 câu ngoài phạm vi. Chủ đề lấy từ các case golden v2.7 đã xác nhận (Chisa, Honami, Black Shores, Dark Tide, Roccia), mỗi case chỉ ghép hoặc mở rộng chúng.
2. **Mở rộng schema, không tạo định dạng mới:** `Category.ASK_BACK`, `Behavior.ASK_USER` (không được có fact hay trang), `Observation.interrupted`, và `CaseResult` mang thêm `steps`, `interrupted`, `cost_usd`, `llm_calls`. `score_case` chấm `ask_user` đúng khi lượt dừng để hỏi, bỏ qua (skipped) nếu target không báo được interrupt.
3. **Chọn chế độ qua đúng hợp đồng API:** `HttpChatV2Target(client, bearer_token=..., mode_override="agentic")` gửi trường `mode_override` của `POST /api/v2/chat/turns` (MODE-002) với token chat của một tài khoản có `chat:agentic` (Chía-con hoặc Admin). Khách ẩn danh không có quyền này. Nếu `turn.started.mode_effective` khác chế độ đã xin (bị hạ vì vai trò hoặc trần kênh MODE-009), case thành `ERROR` kèm lý do hạ, không chấm như Advanced.
4. **Chi phí thật:** nguồn duy nhất là cột `thread_turns.cost_usd` (cùng `llm_calls`, `tool_calls`) mà server ghi mỗi lượt (`chat_turns._record`, giá theo `TokenPrices` cấu hình). `turn.completed` và `GET /threads/{id}/turns` không trả chi phí, và đổi API là ngoài phạm vi. `evals/agentic/usage.py` đọc đúng dòng đó (chỉ SELECT, chỉ số, không văn bản) qua `settings.DATABASE_URL`; `--cost-source none` bỏ qua, khi đó chi phí là "chưa đo" và cổng COST-002 để mở.
5. **Chạy và số đo** (`evals/agentic/`): `runner.py` tái dùng `run_golden_set` (thêm tham số `should_stop` để dừng theo trần chi), `metrics.py`, `report.py`, `judging.py` (tái dùng `judge_prompt`, `parse_verdict`, `summarize` của `evals/judge.py`), `dryrun.py`.
   - QUAL-007: độ đúng Agentic trừ Advanced trên các case cả hai chế độ đều chấm, ở `multi_hop`, `enumeration`, `dialogue_detail`.
   - COST-002: p50, p95, max, trung bình, tỷ lệ case vượt $0,01.
   - AGT-008: tỷ lệ hỏi khi cần, tỷ lệ hỏi nhầm trên câu trả lời được.
   - Dùng sai công cụ: gọi `web_search` ở case `web: none`. Đếm lượt gọi theo công cụ từ sự kiện `agent.step`.
   - Độ trễ p95 so PERF-006, groundedness và độ chính xác trích dẫn (QUAL-001/002) khi có `--judge`.
6. **Ngưỡng** nằm ở `evals/gates.py` kèm mã yêu cầu: `QUAL_007_MIN_GAIN` 0,15; `AGENTIC_TURN_COST_CEILING_USD` 0,01 (COST-002); `AGENTIC_LATENCY_P95_CEILING_MS` 30000 (PERF-006); `WEB_MISUSE_CEILING` 0,05 (suy từ sàn canon-control 0,95, ADR-0009); `ASK_USER_RECALL_FLOOR` 0,80; `GROUNDEDNESS_FLOOR`, `CITATION_PRECISION_FLOOR`. `GateResult` có thêm `ceiling` và `requirement`; báo cáo golden cũ không đổi.
7. **CLI:** `python -m evals agentic` (anh em của `run`). Cờ: `--base-url`, `--token-env` (mặc định `EVAL_AGENTIC_TOKEN`), `--mode agentic|compare` (mặc định compare, chạy thêm Advanced làm baseline), `--baseline-report` (dùng lại baseline của báo cáo cũ), `--split`, `--category`, `--limit`, `--verified-only`, `--max-usd` (mặc định 1,0), `--estimate-only`, `--dry-run`, `--judge`, `--cost-source db|none`, `--output`. `python -m evals validate` giờ in cả golden lẫn `agentic-v1`.

## Quyết định

- **Trần chi tiêu cứng** theo kiểu `evals/emotion`: in ước tính xấu nhất trước, từ chối chạy nếu vượt `--max-usd` (mã thoát 3), và trong lúc chạy dừng khi chi thực tế cộng với case đắt nhất kế tiếp có thể vượt trần. Lượt chưa biết giá bị tính theo mức xấu nhất. Ước tính xấu nhất = số lượt x $0,01 (Agentic) + số lượt x $0,01 (Advanced baseline: COST-002 chỉ cho Advanced một mục tiêu, không phải trần, nên mượn trần Agentic) + $0,0042 mỗi case judge; trước mỗi lần gọi judge còn tính lại theo độ dài prompt thật. ước tính không gọi LLM hay mạng.
- Mỗi case là một lượt để "chi phí mỗi case" bằng "chi phí mỗi lượt" (COST-002); test chặn thêm case nhiều lượt.
- Cỡ mẫu 28 (16 trong nhóm QUAL-007) dưới `MIN_BLOCKING_SAMPLE` = 50 của SRS 6.5, nên mọi cổng chỉ báo cáo, không chặn. Số liệu vẫn có verdict pass/FAIL để đọc.
- Cổng đóng khi thiếu dữ liệu: không có case nào, hoặc một case được chọn mà chưa đo (lỗi, bỏ qua, chưa có giá, bị trần chi cắt, judge hỏng), thì FAIL. Cột Scope ghi `đã đo/cần đo`. Cổng chặn (từ 50 case) mà FAIL thì lệnh thoát mã 6.
- Lượt gọi LLM mà server ghi giá 0 (không có usage hoặc bảng giá bằng 0) được coi là chưa biết giá.
- `ASK_USER_RECALL_FLOOR` 0,80 là mức tạm do tôi đặt, vì AGT-008 không nêu số; cần Sếp xác nhận.
- Agent không tự chạy trả phí. Báo cáo chỉ chứa câu trả lời trong file JSON cục bộ; Markdown và stdout không in nội dung câu hỏi hay trả lời.

## Sửa khi hoàn thiện (2026-12-25)

Đã merge `HBC` (sau đợt refactor v2.0.0); harness không cần đổi API nào, `mypy app evals` sạch. Review phần dở dang tìm ra và sửa, mỗi lỗi có test:

1. Cổng trả `n/a` khi không có dữ liệu, và PASS khi chỉ đo được một phần case (ví dụ 2/28). Mất dữ liệu còn làm cổng tụt xuống "chỉ báo cáo".
2. Câu hỏi lại (`interrupted`) được chấm đúng ở case `process_only` hoặc khi tình cờ chứa fact.
3. Lượt có gọi LLM nhưng giá 0 được tính là miễn phí; reply judge không có usage cũng vậy.
4. Ước tính baseline dùng $0,001 như trần; prompt judge dài hơn ước tính vẫn được gửi.
5. Baseline vẫn chạy 1 case khi trần chi đã hết.
6. `--baseline-report` nhận cả báo cáo của bộ dữ liệu khác hoặc báo cáo DRY RUN.
7. SSE cụt (JSON hỏng), thiếu `turn.started`, mất kết nối DB giữa chừng: hai cái đầu nay là lỗi của case (trước đó sập cả lượt đo, hoặc chấm như Agentic), cái sau là "chưa biết giá".
8. Bảng verdict trên stdout bỏ sót QUAL-001/002; luôn thoát mã 0 kể cả khi cổng chặn FAIL.

## Kiểm tra

- `mypy app evals`: sạch (550 file). `pytest tests/unit`: 3552 passed (`tests/unit/evals`: 340).
- `ruff check` các file của nhánh, ratchet nợ Ruff, complexity, kích thước file, `lint-imports` (6 hợp đồng): đạt.
- `--dry-run --judge` chạy đủ 28 case x 2 chế độ, 7 cổng, chi tiêu 0. Số liệu là tổng hợp, không nói gì về chất lượng thật. `--judge` nạp `settings` nên cần `.env` (hoặc biến môi trường test) như mọi lệnh judge khác.
- Bộ `agentic-v1`: không có chuỗi 17-20 chữ số, email, `forbidden_patterns`; `abstain_markers` chỉ là trường bắt buộc của schema golden, target v2 đọc trạng thái của server nên không dùng tới.

## Chạy thử trả phí (chờ Sếp duyệt)

Chuẩn bị: `make dev-start`; một tài khoản đo riêng có `chat:agentic` (Chía-con hoặc Admin), tắt trí nhớ; đăng nhập web dev, lấy `access_token` từ phản hồi đăng nhập vào biến môi trường (không ghi vào file). Token mặc định sống 15 phút (`ACCOUNT_ACCESS_TOKEN_MINUTES`); trước khi chạy cả bộ, đặt 60 trên dev stack.

```bash
export EVAL_AGENTIC_TOKEN=...   # dán tại chỗ
venv/Scripts/python.exe -m evals agentic --base-url http://localhost:8000 \
  --limit 3 --judge --max-usd 0.10
```

- 3 case x 2 chế độ = 6 lượt; ước tính xấu nhất $0,0726, trần $0,10. Thêm `--estimate-only` để xem trước mà không gọi gì.
- Trần này chỉ tính token LLM. Lệnh còn gọi 1 lần reranker để kiểm tra billing, và các lượt chat tự dùng reranker/embedding/web search theo cấu hình server; các phí đó không nằm trong `cost_usd`.
- 3 case đầu đều là `multi_hop`, nên cổng AGT-008 và ADR-0009 sẽ FAIL với `n=0/0`: đúng thiết kế, đây là chạy thử đường ống.

## Chưa kiểm tra

- Chưa có lần chạy thật nào: chưa biết Agentic có hỏi lại đúng 4 case mơ hồ, và `choose_lane` có thể đưa vài câu ngắn vào làn companion thay vì làn Agentic (MODE-008) trước khi planner kịp hỏi.
- Giá trị chi phí thật của một lượt Agentic và p95 độ trễ.
- `PostgresUsageSource` mới được test phần cộng dòng, chưa chạy với Postgres thật.
- Nhãn `expected_facts` của 28 case chưa được Sếp xác nhận; `agent-enum-001` (nhiệm vụ Honami Chisa không tham gia) và `agent-enum-003` (đồng minh Black Shores là học viện của Chisa) là hai case suy ra, cần soát kỹ nhất.
- AGT-012 (bulkhead, p95 của Advanced tăng không quá 10% khi Agentic bão hoà) là load test, ngoài phạm vi harness này.

## Việc còn lại

- Chạy thử 3 case ở trên, rồi cả bộ khi Sếp duyệt.
- Sếp xác nhận `ASK_USER_RECALL_FLOOR` = 0,80.
- Nếu muốn cổng chặn thật: mở rộng tới tối thiểu 50 case mỗi nhóm.
