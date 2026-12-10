# Breaker LLM không mở vì lỗi nội dung; trả lời rỗng thành lượt hoàn tất

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-10 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/llm-empty-reply-breaker` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | REL-001, REL-007, ADV-009, MODE-008, MON-013 |

## 1. Lỗi

Bài đo cảm xúc (10/12) cho thấy khi người dùng xúc phạm Chisa ("Đồ ngốc, hỏi gì cũng không biết."), DeepSeek ở chế độ JSON (`response_format: json_object`) trả `content` chỉ có khoảng trắng. `validate_response` ném `LLMInvalidResponseError`; gateway tính đó là lỗi provider; sau 3 lần (`LLM_BREAKER_FAILURE_THRESHOLD`) breaker mở 15 giây và chặn lời gọi của **mọi** người dùng, kể cả lượt xin lỗi của chính người đó.

## 2. Thay đổi

- `llm_gateway.py`: tập lỗi mở breaker chỉ còn lỗi sức khoẻ provider (timeout, transport, 429, 5xx). `INVALID_RESPONSE`, `EMPTY_OUTPUT`, `TOKEN_OVERFLOW` không đếm; vẫn đếm trong telemetry (`LLM_PROVIDER_ERRORS` mang `failure_class`). Retry giữ nguyên cho lỗi nội dung (tập riêng `_RETRYABLE_FAILURES`).
- Lớp lỗi mới `LLMEmptyOutputError` (con của `LLMInvalidResponseError`) và `LLMFailureClass.EMPTY_OUTPUT`; adapter DeepSeek, Groq, Gemini ném nó khi nội dung rỗng hoặc toàn khoảng trắng. `CONTENT_LEVEL_FAILURES` ở `llm_provider.py` là tập lỗi nội dung.
- Gateway: hết ngân sách lời gọi thì báo đúng lỗi gốc, không còn đổi thành `deadline_exceeded` (lỗi này khiến lớp trên không phân biệt được lỗi nội dung).
- `composer.py`: lỗi nội dung của Composer (`compose`, `compose_companion`) thành trạng thái `empty_output` hoặc `invalid_output` thay vì làm hỏng lượt. Lỗi sức khoẻ provider vẫn ném như cũ.

## 3. Người dùng thấy gì ở lượt bị xúc phạm

- Làn companion: câu `TURN_FAILED` có sẵn ("Em đang gặp trục trặc nên chưa trả lời được, Senpai thử lại sau một lát nhé."), trạng thái `empty_output`, lượt **hoàn tất và được lưu**, quota không hoàn (trước đây là sự kiện `turn.failed` và hoàn quota). Không có sentiment nên cảm xúc không đổi, đúng như đường `invalid_output` sẵn có.
- Làn lore: câu `GROUNDED_ABSTENTION` có sẵn.
- Breaker không mở, người khác và lượt xin lỗi sau đó vẫn chạy.

## 4. Retry và ngân sách

Retry một lần có sẵn trong gateway nhưng bị ngân sách chặn đúng ADV-009: companion chỉ có 1 lời gọi; Advanced có 2 (hiểu câu hỏi + Composer), lượt thường đã dùng cả hai. Retry chỉ xảy ra khi còn lời gọi (ví dụ bước hiểu câu hỏi được bỏ qua do cache). Không tự cấp thêm lời gọi vì lệch ADV-009; nếu Sếp muốn, có thể thêm một phần mở rộng `retry` (+1 lời gọi, một lần mỗi lượt) trong `turn_budget.py`. Với kiểm duyệt nội dung thì retry cùng prompt nhiều khả năng vẫn rỗng, nên chưa đáng.

## 5. Về nguyên nhân phía DeepSeek (chỉ đọc mã và tài liệu, không gọi)

Chưa kiểm chứng bằng lời gọi. Mã cho thấy lỗi kiểm duyệt tường minh của adapter (`finish_reason` `content_filter`/`safety`) là nhánh riêng; nội dung rỗng với `finish_reason=stop` không đi qua nhánh đó. Giả thuyết hợp lý nhất: chế độ `json_object` của DeepSeek có thể trả nội dung rỗng khi mô hình không tạo được JSON (kể cả khi từ chối); hiện chưa có bằng chứng đó là kiểm duyệt. Lời gọi không được ghi `finish_reason` hay `output_tokens` của lượt rỗng. Việc cần làm: lượt đo có trả phí tiếp theo ghi `finish_reason` và `completion_tokens` của phản hồi rỗng. Không đổi prompt để né.

## 6. Kiểm tra

- `tests/unit/test_llm_content_failures.py` (mới): 3 lỗi nội dung không mở breaker (3 lớp lỗi), vẫn thành công sau đó; 3 timeout vẫn mở; `EMPTY_OUTPUT` được phân loại riêng; retry khi còn ngân sách và không retry khi hết; DeepSeek khoảng trắng thành `LLMEmptyOutputError`; companion rỗng ra `TURN_FAILED` không sentiment; lore rỗng abstain; outage vẫn ném.
- `tests/unit`: 2915 đạt (trước khi thêm sửa import). `mypy app evals` sạch; `make lint` đạt.

## 7. Cần Sếp duyệt

Câu `TURN_FAILED` nói "trục trặc", không hợp khi Chisa bị xúc phạm. Câu đề xuất (chưa thêm vào mã): "Em… không biết nên nói gì lúc này, Senpai cho em một chút thời gian nhé." Cần duyệt trước khi thêm vào `chisa_voice.py`.
