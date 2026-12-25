# Thiết kế hệ thống trace cho pipeline AI v2

| Mục | Nội dung |
|---|---|
| Ngày | 07/12/2026 |
| Trạng thái | Đã chọn (ADR-0007) |
| Yêu cầu SRS | MON-010, MON-012, MON-013, MON-014, MON-015, MON-016, STD-OBS-001…003, §13.5 |
| Phạm vi | Core (Advanced, Agentic, job nền), bot Discord (chỉ truyền `traceparent`), dev stack |

## 1. Yêu cầu

### Chức năng

1. **Một lượt chat là một trace.** Trace phủ mọi bước của v2:
   - chuẩn bị đầu vào;
   - hiểu câu hỏi và chọn lane;
   - truy hồi, rerank;
   - dựng câu trả lời, grounding;
   - lưu, giao câu trả lời.
2. **Agentic theo đúng GenAI semantic conventions:**
   - `invoke_agent` cho cả vòng lặp;
   - một span cho mỗi node LangGraph (plan, validate, act, check);
   - `execute_tool` cho mỗi công cụ;
   - `chat` cho mỗi lời gọi LLM.
3. **Job nền gắn ngược về lượt chat** đã sinh ra nó: trích trí nhớ, tóm tắt, tóm tắt community.
4. **Xuyên suốt từ bot Discord tới Core** bằng W3C `traceparent` (MON-016).
5. **Log JSON có `trace_id`, `span_id`, `turn_id`** (MON-015).
6. **Dev xem được cây span trên máy.**

### Phi chức năng

- **Không có nội dung trong telemetry** (MON-013): không prompt, câu trả lời, tham số công cụ, memory, email, token.
- **Nhãn bị giới hạn** (MON-012): mọi giá trị nhãn thuộc allowlist; giá trị lạ thành `other`. ID chỉ là thuộc tính span, không bao giờ là nhãn metric.
- **Chi phí thấp:**
  - overhead dưới 5% CPU (MON-001);
  - span là thao tác trong bộ nhớ, xuất theo lô;
  - exporter lỗi không bao giờ làm hỏng lượt chat.
- **Lấy mẫu theo §13.5:** SDK gửi 100%, collector `tail_sampling` quyết định giữ hay bỏ.
- **Không phụ thuộc nhà cung cấp:** chỉ dùng OTLP; backend nằm sau collector.

### Ràng buộc

- Luật lớp (§3.5.3): `domain` không import gì ngoài domain. Cổng `IOperationalTelemetry` nằm ở domain, adapter OTel nằm ở infrastructure.
- Một người làm, chưa có VPS. Ở M0 trên VPS chỉ chạy collector (MON-002).

### Mục tiêu mở rộng (lý do chính của thiết kế)

Pipeline AI sẽ còn đổi: thêm hoặc bỏ bước, thêm chế độ, thêm node LangGraph, thêm công cụ. Chi phí telemetry cho mỗi loại thay đổi phải gần bằng 0:

| Thay đổi pipeline | Việc phải làm cho trace |
|---|---|
| Thêm node LangGraph | Không làm gì: node được bọc span khi dựng graph |
| Thêm công cụ Agentic | Không làm gì: tên công cụ lấy từ registry công cụ |
| Thêm bước trong Advanced | Khai báo một hằng `PipelineStep` và bọc bằng `telemetry.step(...)` |
| Thêm chế độ hoặc lane | Thêm một giá trị enum; allowlist suy ra từ enum |
| Đổi backend trace | Chỉ đổi cấu hình collector |

## 2. Thiết kế tổng thể

```
Discord bot ──traceparent──▶ HTTP middleware (http.request, extract traceparent)
                                  │
                                  ▼
                          chat.turn  {chisa.mode, chisa.lane, chisa.turn_id}
             ┌──────────────┬──────┴───────┬─────────────────┬──────────────┐
         ai.step        ai.step         ai.step           ai.step       ai.step
         prepare        understand      retrieve          compose       persist
                            │              │                 │
                          chat         rag.rerank          chat
                       (LLM call)                        rag.grounding

  Agentic lane:  chat.turn ─▶ invoke_agent
                                 ├─ agent.node plan ─▶ chat
                                 ├─ agent.node validate
                                 ├─ agent.node act ─▶ execute_tool {gen_ai.tool.name} ─▶ ...
                                 └─ agent.node check

  persist ─(job payload: traceparent)─▶ worker.job  ──link──▶ chat.turn
```

**Luồng dữ liệu:**
1. Code gọi cổng domain `IOperationalTelemetry`.
2. Adapter `OpenTelemetryOperationalTelemetry` chuẩn hoá nhãn qua allowlist rồi tạo span OTel.
3. `BatchSpanProcessor` gom span thành lô.
4. Span được xuất qua OTLP/HTTP:
   - dev: tới Jaeger;
   - production: tới collector, collector lọc, che thông tin, chạy `tail_sampling`, rồi chuyển tiếp tới backend hosted.

## 3. Thiết kế chi tiết

### 3.1 Danh mục bước (step catalog): nguồn sự thật duy nhất

Danh mục đặt tại `app/domain/observability/steps.py` (domain, thuần dữ liệu):

```python
class StepKind(StrEnum):          # loại bước ổn định, dùng để lọc và vẽ dashboard
    PREPARE, ROUTE, RETRIEVE, RERANK, GENERATE, GUARD, PERSIST, DELIVER, PLAN, ACT, CHECK, TOOL

@dataclass(frozen=True, slots=True)
class PipelineStep:
    name: str                      # snake_case, ≤ 40 ký tự, khớp ^[a-z][a-z0-9_]*$
    kind: StepKind

def register_step(name: str, kind: StepKind) -> PipelineStep: ...   # đăng ký lúc import, tên trùng thì báo lỗi
def registered_step_names() -> frozenset[str]: ...
```

- Các bước của Advanced được khai báo là hằng trong chính module dùng chúng (ví dụ `RETRIEVE = register_step("retrieve", StepKind.RETRIEVE)`), nên bước nằm cạnh code của nó.
- Adapter suy allowlist của nhãn `chisa.step` từ `registered_step_names()`, thay cho bảng `_STAGES` viết tay.
- Có hai lớp chặn tên bước sai:
  - tên bị bỏ (không đăng ký) thì adapter ghi `other`;
  - test hợp đồng sẽ đỏ nếu có tên bước chưa đăng ký.
- **Node LangGraph:** `langgraph_runtime` bọc mọi node ở `add_node` bằng `telemetry.span(AGENT_NODE, node=<tên>)` và đăng ký tên node lúc dựng graph. Thêm node mới là tự có span.
- **Công cụ:** allowlist của `gen_ai.tool.name` và `chisa.tool` lấy từ `ToolSpec` trong registry công cụ, đăng ký lúc lắp ráp ứng dụng (composition root).

### 3.2 Mở rộng cổng `IOperationalTelemetry` (tương thích ngược)

- **`TraceOperation` thêm:**
  - `CHAT_TURN = "chat.turn"`;
  - `AI_STEP = "ai.step"`;
  - `INVOKE_AGENT = "invoke_agent"`;
  - `AGENT_NODE = "agent.node"`;
  - `EXECUTE_TOOL = "execute_tool"`.
- **Tên span `chat` cho lời gọi LLM:** `LLM_PROVIDER` giữ enum cũ, nhưng adapter đặt tên span là `chat` và thêm `gen_ai.operation.name=chat`. Tên metric không đổi.
- **`TelemetryDimensions` thêm 6 trường:** `mode`, `lane`, `step`, `step_kind`, `tool`, `node`. Mỗi trường đều có allowlist; `step`, `tool`, `node` lấy từ registry.
- **`step(step: PipelineStep) -> AbstractContextManager[SpanHandle]`:** tiện ích bọc `span(AI_STEP, TelemetryDimensions(step=..., step_kind=...))`. Đây là cách duy nhất code ứng dụng dùng để đánh dấu bước.
- **`SpanHandle.set_turn(turn_id: UUID)`:**
  - ghi `chisa.turn_id` là **thuộc tính span**, không phải nhãn metric (§13.5);
  - chỉ nhận kiểu `UUID`, nên không thể lọt nội dung vào.
- **Lan truyền giữa các tiến trình:**
  - `current_traceparent() -> str | None` trả `traceparent` W3C của span hiện tại;
  - `span(..., link: str | None = None)` để job nền tạo **span link** về lượt chat, không phải quan hệ cha-con, vì job chạy sau và có thể chạy lại.
- **`NoopOperationalTelemetry` cài đủ API mới,** nên test và môi trường tắt OTel không cần đổi gì.

### 3.3 Thuộc tính GenAI (ghim phiên bản)

- Ghim theo `opentelemetry-semantic-conventions==0.66b2` (đã có trong requirements).
- **Span `chat` ghi:**
  - `gen_ai.operation.name`;
  - `gen_ai.system` (lấy từ allowlist provider);
  - `gen_ai.request.model` (lấy từ allowlist model profile);
  - `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` (số đếm, không phải nội dung).
- **Span `execute_tool` ghi:** `gen_ai.tool.name`.
- **Content capture luôn tắt.** Không có thuộc tính `gen_ai.prompt`, `gen_ai.completion`, `gen_ai.tool.call.arguments`.
- Ngoài allowlist của `_DimensionLimiter`, adapter **không bao giờ** nhận chuỗi tuỳ ý. Đây là lớp chặn MON-013 ở phía SDK; collector có lớp `attributes/redact` thứ hai.

### 3.4 Job nền và bot

- **Job nền:**
  - `PostgresTurnCommit` ghi `current_traceparent()` vào trường `trace_id` có sẵn của job;
  - worker mở `worker.job` với `link=` trỏ về lượt chat;
  - giá trị không đúng định dạng W3C thì bỏ qua, không lỗi.
- **Bot Discord, chưa cần OTel JS SDK:**
  - mỗi tin nhắn sinh một `traceparent` ngẫu nhiên (`00-<32 hex>-<16 hex>-01`) và gửi theo request tới Core;
  - Core đã extract header này ở middleware;
  - kết quả: mọi span phía Core của một tin nhắn Discord chung một trace id;
  - log của bot ghi trace id đó để tra chéo;
  - span phía bot để sau (xem mục 6).

### 3.5 Lấy mẫu và môi trường

| Môi trường | SDK | Đích | Xem ở đâu |
|---|---|---|---|
| Dev | 100% (`OTEL_TRACE_SAMPLE_RATIO=1.0`) | Jaeger all-in-one trong `docker-compose.dev.yml` (OTLP HTTP 4318) | http://localhost:16686 |
| Production M0 | 100% | Collector: `tail_sampling` giữ lỗi, chậm, Agentic, Admin; giữ 10% phần còn lại | Backend hosted |

- **Đổi mặc định `OTEL_TRACE_SAMPLE_RATIO` từ 0.05 thành 1.0** để đúng §13.5. Với 5% ở SDK, 95% trace lỗi bị bỏ trước khi tới collector.
- **`dev_stack` tự đặt** `OTEL_ENABLED=true`, endpoint Jaeger và ratio 1.0 cho tiến trình dev; không cần sửa `.env`.
- **Jaeger chỉ có ở compose dev** (MON-004).
- **Chọn Jaeger thay vì Phoenix cho dev:** Jaeger nhẹ (khoảng 70 MB) và hiển thị cây span chung tốt. Phoenix hiểu GenAI sâu hơn nhưng nặng hơn nhiều. Vì span đã theo GenAI conventions, có thể đổi sang Phoenix sau mà không đổi code.

### 3.6 Bỏ `llm_logger`

- `app/infrastructure/logging/llm_logger.py` là file log JSON riêng cho từng lời gọi LLM, có từ thời v1.
- Span `chat` và metric `chisa.llm.*` đã có model, token, độ trễ, lỗi, nên file này thừa. Nó còn phụ thuộc các biến ngữ cảnh của v1.
- Gỡ lời gọi trong adapter LLM và xoá module. Phía v1 (`llm_generation_stage`, `routes/chat.py`, `dependencies.py`) chỉ bỏ import, không đổi hành vi.

### 3.7 Lỗi và độ bền

- **Exporter lỗi hoặc chậm:** `BatchSpanProcessor` bỏ span khi đầy hàng đợi; lượt chat không bị ảnh hưởng.
- **Lỗi trong một bước:** span của bước ghi `chisa.status=error` cùng `failure_class` (allowlist), rồi exception được ném tiếp, không bị nuốt.
- **Huỷ (client ngắt):** `status=cancelled`.
- **Generator bất đồng bộ của lượt chat:** span gốc `chat.turn` phải mở và đóng trong cùng một task. Bước nào `yield` sự kiện ra ngoài thì chỉ đặt span quanh phần `await`, không bọc qua `yield`, để không rò context giữa các lần resume.

## 4. Kiểm thử (định nghĩa xong)

1. **Hợp đồng danh mục:** mọi tên `PipelineStep`, node LangGraph và tên công cụ đều đã đăng ký và nằm trong allowlist của adapter.
2. **Cây span** (dùng `InMemorySpanExporter` của OTel SDK, chạy với service giả):
   - lượt Advanced có `chat.turn` chứa đủ các `ai.step` theo thứ tự;
   - lượt Agentic có `invoke_agent`, các `agent.node` và `execute_tool`;
   - span `chat` nằm dưới đúng bước gọi nó.
3. **Quét nội dung (MON-013):** gửi câu hỏi chứa chuỗi canary và email giả; xuất toàn bộ span ra rồi khẳng định không có canary nào.
4. **Liên kết job:** job do lượt chat sinh ra có span link trỏ đúng trace id của lượt.
5. **Lan truyền từ bot:** request v2 của bot mang header `traceparent` hợp lệ.
6. **Không có node nào trốn span:** dựng graph thật rồi đối chiếu tập node đã bọc với tập node của graph.

## 5. Đánh đổi

| Quyết định | Được | Mất | Đã cân nhắc |
|---|---|---|---|
| Cổng telemetry riêng ở domain, không gọi OTel API trực tiếp | Luật lớp, test không cần OTel, đổi SDK dễ | Phải mở rộng cổng khi cần tính năng OTel mới | Gọi `opentelemetry.trace` khắp nơi: vi phạm §3.5.3 |
| Danh mục bước đăng ký lúc import | Thêm bước chỉ tốn 1 dòng; allowlist tự cập nhật | Trạng thái toàn cục; tên trùng phải báo lỗi | Bảng `_STAGES` viết tay: đúng thứ đang làm trôi theo thời gian |
| Một loại span chung `ai.step` cộng thuộc tính `chisa.step` | Pipeline đổi không phải đổi enum | Tên span ít mô tả hơn | Mỗi bước một `TraceOperation`: phải sửa enum cho mỗi thay đổi |
| Bọc node ở `add_node` | Node mới tự có span | Phụ thuộc cách dựng graph của LangGraph | Callback của LangChain: kéo thêm phụ thuộc, khó chặn nội dung |
| Span link cho job | Đúng ngữ nghĩa khi chạy lại hoặc chạy trễ | Một số UI hiển thị link kém hơn quan hệ cha-con | Dùng quan hệ cha-con: trace của lượt chat bị kéo dài theo hàng đợi |
| Bot chỉ sinh `traceparent` | Rẻ, đạt MON-016 về tương quan | Chưa thấy thời gian xử lý phía bot | OTel JS SDK đầy đủ: thêm phụ thuộc và RAM cho bot |
| Lấy mẫu 100% ở SDK | Đúng §13.5; collector thấy mọi lỗi | Lưu lượng mạng tới collector lớn hơn | Giữ 5%: mất trace lỗi |

## 6. Xem lại khi hệ thống lớn lên

- **Span phía bot** (OTel JS) khi bot chạy trên VPS và cần đo TTFT đầu-cuối.
- **Tự động instrument SQLAlchemy, Redis, httpx** (MON-010 "có chọn lọc"): chỉ bật sau khi đo overhead (MON-001).
- **Phoenix cho dev** khi cần đánh giá chất lượng LLM trên trace.
- **Hạn mức free tier của backend hosted** (MON-061): giảm tỉ lệ giữ "baseline" ở collector trước, không giảm ở SDK.
- **Gỡ `CHAT_PIPELINE`, `PIPELINE_STAGE` và `_STAGES` v1** cùng R6-06b.
