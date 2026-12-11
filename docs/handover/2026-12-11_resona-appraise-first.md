# RESONA: gán nhãn trước, rồi mới trả lời (`appraise-before-reply`)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Sonnet 5.5) |
| Nhánh / PR | `feat/resona-appraise-first` (từ nhánh `fix/emotion-eval-expectations`, tức HBC `49f1570` cộng `adf1a57`), chưa có PR, chưa push |
| Yêu cầu | EMO-002, EMO-003, EMO-009, PERF-002, STD-AI-001, MON-013, STD-DOC-007; SRS 2.8.0; ADR-0010 (ghi chú 2026-12-11) |

## 1. Thay đổi

Lỗi: prompt luôn dựng từ trạng thái đọc ở đầu lượt, còn nhãn của lượt chỉ được áp lúc commit, nên một lời xúc phạm chỉ đổi posture ở lượt sau. Nay bộ gán nhãn riêng, không persona, chạy ngay đầu lượt và được chờ có hạn trước Composer; prompt thấy trạng thái đã tính nhãn của chính lượt đó.

- **Lát 0:** histogram `chisa.resona.label.duration` (nhãn `lane`, `source` = `labeller` hoặc `fallback`), không nội dung (`emotion_labeller.py`, `observability.py`).
- **Lát 1:** `resona/turn_update.py` thêm `TurnFlags`, `read_state`, `apply_in_memory` (chuyển từ `evals/emotion/engines.py`, bản sao SQL của `apply_mutation`) và `appraised_view`. Bản xem trước giữ `updated_at` đã lưu, nên lời chào gặp lại sau từ 24 giờ vắng vẫn còn. `apply_sentiment` (đường không có commit) nay truyền `message`, nên nhận diện từ ngữ khủng hoảng không còn bị bỏ qua. `PersonalContext.stored_emotion` mang hàng DB thô cho bản xem trước.
- **Lát 2:** `LLMCallBudget.reserve(purpose)` và `side_taken`: `limit_remaining` (qua `narrow_to_companion`) không còn tính khe của nhãn chưa lấy vào phần được tiêu, nên nhãn không chiếm khe duy nhất của câu trả lời companion. Gateway truyền `prompt.purpose` khi giữ khe.
- **Lát 4:** Suite B gán nhãn trước Composer bằng đúng `labeller_prompt` và `appraisal_labels` của production; `prompt_inputs` dùng `appraised_view`; bản ghi thêm `label_seconds`, `reply_seconds`, `label_usd`; `estimate_usd` cộng lời gọi nhãn cho lượt không có nhãn kịch bản. Engine `resona_v2` dùng `LabelledCompanionContextBuilder`. Kịch bản mới `tier-bait-05` (nhãn affection cao bị dụ ở lượt 3, bậc K phải không nhảy).
- **Lát 3:** `app/application/turn_appraisal.py` (`TurnAppraisal`, `TurnLabelling`) nối vào `AdvancedTurnService`. Nhãn bắt đầu sau `_conversation`, chạy song song với tải personal, understander, retrieval, web và vòng agent. Tác vụ `personal` chờ nhãn tới hạn (`RESONA_LABEL_WAIT_SECONDS` tính từ đầu lượt) rồi trả `PersonalContext` có `emotion` là bản xem trước, nên `_compose`, `_companion` và `_community_prompt` (guild, Discord) không phải đổi. Quá hạn hoặc lỗi thì prompt dùng trạng thái đã lưu; nhãn đến muộn mà kịp trước khi lưu lượt vẫn được commit một lần. Phát lại `turn_id` không tốn lời gọi nhãn; huỷ lượt huỷ tác vụ nhãn. Chỉ câu trả lời hội thoại (`answered`, `companion`, không abstain) mang nhãn tới commit; abstain, danh sách, ranh giới an toàn và interrupt không đổi cảm xúc (EMO-005).
- **Lát 5:** xoá `RESONA_V3_SEPARATE_LABELLER`, `UserActCompanionContextBuilder`, `UserActGroundedContextBuilder`, `_UserActReply`, `PendingLabel`, `ComposedAnswer.pending_label`, nhánh kép trong `_deliver` (nay luôn lưu rồi stream), `labeller=` trong Composer. `RESONA_LABELLER_COMMIT_WAIT_SECONDS` thành `RESONA_LABEL_WAIT_SECONDS` (mặc định 1,0 giây, `.env.example` cập nhật). `_build_composer` chỉ còn hai nhánh: cũ hoặc Labelled. `RESONA_V3_APPRAISAL=false` là công tắc hoàn tác duy nhất (về schema bốn trường và gán nhãn trong câu trả lời).

## 2. Quyết định

- Trần chờ 1,0 giây cho làn companion (PERF-002, TTFT p95 ≤ 3 giây), tính từ đầu lượt chứ không từ lúc gọi Composer, nên trần là cận trên của phần thêm vào TTFT. Ở làn advanced và agentic nhãn thường xong trước retrieval hoặc vòng agent nên độ trễ thêm gần 0.
- Lượt xúc phạm đầu tiên ở T5 cho posture pout (ngưỡng posture không đổi).
- Không đổi câu chữ persona, chỉ thị hay prompt nhãn. Chỉ xoá lớp `UserAct*` trong `persona_v2.py` (đã duyệt) và sửa hai docstring của builder Labelled cho khỏi nhắc cờ đã xoá.
- Lượt abstain hoặc danh sách vẫn không commit nhãn (giữ hành vi cũ; câu hỏi mở 6.4 của nghiên cứu).
- `lane` trong histogram nhãn là làn của ngân sách lúc nhãn bắt đầu (advanced hoặc agentic), vì làn companion chỉ biết sau bước plan.
- Chi phí: thêm một lời gọi flash mỗi lượt có trả lời, khoảng 0,00008 USD.

## 3. Kiểm tra

- `tests/unit`: 3195 passed (test mới nằm ở `test_appraise_before_reply.py`, `test_resona_appraised_view.py`, `test_resona_label_latency.py`, `test_turn_budget.py`, `test_emotion_eval_fidelity.py`). `mypy app evals` sạch, `lint-imports` 5 kept, hook lint từng commit qua.
- Test trung thực harness: thứ tự gọi (nhãn trước, Composer sau), system prompt nhãn bằng `LABELLER_SYSTEM`, chỉ thị trong prompt harness bằng `pick_directive(appraised_view(...))`, và cùng chuỗi nhãn thì `family_used` của harness và của `AdvancedTurnService` trùng từng lượt.
- Chạy khô: `scenarios --engine resona_v2 --repeats 1 --only tier-drop-angry-03,troll-apology-02,confide-02,return-t5-3d --dry-run` rồi `score --dry-run` đều xong, không tốn tiền; `validate` khớp kế hoạch (37 kịch bản).
- Ước tính (`--estimate-only`, chưa chạy trả phí): 19 kịch bản mốc cộng `tier-bait-05`, 3 lần lặp, 1.074 lời gọi, xấu nhất 1,04 USD, kỳ vọng khoảng 0,21 USD (trước đó 516 lời gọi trả lời, 0,96 USD xấu nhất, nghiên cứu ước thêm phần nhãn khoảng 0,12 USD). Cả 37 kịch bản: 1.935 lời gọi, xấu nhất 1,88 USD, kỳ vọng 0,38 USD. Judge như lần trước; đặt `--max-usd 2`.

## 4. Chưa kiểm tra

- `tests/integration/test_resona_apply_in_memory.py` (so `apply_in_memory` với `SqlAlchemyEmotionRepository.apply_mutation` theo từng cột) cần Postgres/Docker nên **chưa chạy**; chạy bằng `make test-isolated`.
- Chưa đo độ trễ thật của nhãn (histogram mới sinh số khi chạy production hoặc Suite B trả phí) nên trần 1,0 giây chưa được kiểm chứng với PERF-002.
- Chưa chạy Suite B trả phí với engine mới; ý nghĩa `family_used` đã dịch đi một lượt so với `2026-12-11d`.
- Chưa chạy trên Discord thật; đường guild được phủ bằng test đơn vị (nhóm posture theo trạng thái người nói đã gồm lượt này, phòng chỉ đổi lúc commit).

## 5. Việc còn lại

- Chạy Suite B trả phí cho 19 kịch bản mốc và `tier-bait-05`, đối chiếu với `2026-12-11d`.
- Phương án C của nghiên cứu (chạy đầu cơ) chỉ khi histogram cho thấy PERF-002 bị vỡ ở làn companion.
- Quyết định có commit nhãn cho lượt abstain hoặc danh sách hay không (câu hỏi mở 6.4).
