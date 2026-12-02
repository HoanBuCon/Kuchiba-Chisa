# Nghiên cứu: bài học Agentic RAG từ dự án Elden Ring (IndexBeast)

| Mục | Nội dung |
|---|---|
| Ngày | 01/12/2026 |
| Trạng thái | Nghiên cứu, **không phải yêu cầu**. Không đổi SRS, ADR, code hay nhãn golden |
| Liên quan | AGT-001..012, ADV-003/007/009, QUAL-001/002/004/006/007/009, COST-001/002, PERF-004/006, MODE-008, ASM-001, ADR-0005 |
| Nguồn | Repo `Elden-Ring` (chỉ đọc, không chạy, không đọc `.env`); repo này |

Ba nhãn: **[SỰ THẬT]** đọc trực tiếp từ file có đường dẫn kèm theo; **[TÍNH]** suy ra bằng phép tính từ số có sẵn; **[GIẢ ĐỊNH]** nhận định chưa có số đo. Đường dẫn Elden Ring viết tắt `ER:` = `D:\Hoc_Tap\Code\Du_An_Ca_Nhan\Elden-Ring\`.

Không lập chỉ mục GitNexus cho `Elden-Ring`: lệnh `gitnexus analyze` tạo thư mục `.gitnexus/` trong repo đó, trái với yêu cầu chỉ đọc. Mọi số liệu lấy bằng đọc file.

## Tóm tắt

1. "Bỏ Advanced RAG" ở Elden Ring thực chất là **thay một dây chuyền nhiều vai cố định (7,8 lời gọi LLM/câu) bằng một vòng lặp agent gọi công cụ**. Nó **không bỏ truy hồi**: hybrid + rerank vẫn là công cụ `search_corpus`, và Generator + Answer Guard vẫn viết và kiểm câu trả lời. Advanced của Chisa (DAG, tối đa 2 lời gọi LLM) là một thứ khác và đã gọn hơn nhiều.
2. Chưa có phép so A/B trước/sau trên cùng bộ câu, cùng người chấm. Phần "kết quả tốt hơn rõ" là nhận định định tính của họ; số định lượng chỉ khẳng định được: ít lời gọi hơn, đuôi độ trễ thấp hơn, tính toán build đúng hơn.
3. Khuyến nghị (mục 6): **giữ Advanced làm mặc định**; lấy thiết kế vòng lặp của Elden Ring cho Agentic (R4).

## 1. Sự thật về Elden Ring

### 1.1 Kiến trúc agent

- **[SỰ THẬT]** Một vòng lặp native tool-calling của DeepSeek qua LangChain (`ChatDeepSeek.bind_tools`, `tool_choice=auto`, thinking tắt, temperature 0). Nguồn: `ER:docs/adr/006-true-agent.md` mục "Quyết định"; `ER:backend/app/rag/true_agent.py` (621 dòng); prompt `ER:backend/app/rag/prompts/true_agent.md` (78 dòng).
- **[SỰ THẬT]** Công cụ (khoảng 9): `search_corpus`, `search_web`, `check_name`, `open_evidence`, `set_conditions`, `run_python`, `ask_user`, `reply`, `finish`. Kết thúc bằng `finish(evidence_ids, yêu cầu độc lập, intent, ngôn ngữ, gameplay_advice, needs_reasoning)`; **một Generator riêng viết câu trả lời** rồi Answer Guard kiểm trích dẫn (biến thể A của ADR-006).
- **[SỰ THẬT]** Phân vai: agent quyết định mọi thứ về ngữ nghĩa (ý định, ngôn ngữ, có tìm web không, tên có đúng không, bằng chứng nào đủ, có hỏi lại không). Server chỉ chạy công cụ, kiểm tất định (chính sách corpus, nguồn, sandbox, giá trị điều kiện phải chép đúng lời người dùng) và giữ ngân sách. Mọi lần từ chối trả lại cho agent như kết quả công cụ để nó tự sửa (`ER:docs/adr/006-true-agent.md` mục 3).
- **[SỰ THẬT]** Ngân sách **đếm lời gọi model, không đếm số công cụ trong một lượt**; agent được báo tổng lượt và được nhắc khi còn ≤ 3. Hết lượt hoặc hết giờ thì **lượt cuối chỉ cho công cụ `finish`** (`tool_choice="finish"`), nên agent luôn tự chọn bằng chứng và ghi kết quả đã có, thay vì mất hết (`ER:docs/handover/2026-11-23_s5-tv3_do-lai-chat-luong-va-thinking.md`; `ER:docs/adr/006-true-agent.md` hệ quả 23/11). Trước đó hết ngân sách là mất trắng: BL-05 không grounded (`ER:docs/testing/2026-11-23_do-lai-sau-run-python/README.md`, dòng 30). Sau sửa 10/10 grounded, p95 22,8 giây.
- **[SỰ THẬT]** Chống bịa: prompt cấm điền tên, số, địa điểm từ trí nhớ ("Facts about the game must come from tool results"); mọi nội dung công cụ trả về là dữ liệu không đáng tin; câu trả lời chỉ trích được bằng chứng agent đã chọn; `validate_answer` từ chối index nguồn không tồn tại hay trích sai, cho **sinh lại một lần** rồi mới trả lỗi (`ER:docs/testing/2026-11-24_golden-200-ablation/README.md`, mục IB-GS-300). Answer Guard chỉ sửa lỗi trình bày (lộ tên trường nội bộ), không thêm sự kiện (`ER:backend/app/rag/prompts/guard.md`).
- **[SỰ THẬT]** Kết quả công cụ bị rút gọn (8 kết quả, 320 ký tự mỗi kết quả) để chặn ngữ cảnh phình ra. Dù vậy token đầu vào của agent trung bình 23 nghìn/câu, câu build tới 42 nghìn, một số câu 76–92 nghìn; chi phí tăng gần bình phương theo số lượt vì mỗi lượt gửi lại toàn bộ lịch sử (`ER:docs/testing/2026-11-22_true-agent-gd2/README.md`; `ER:docs/testing/2026-11-23_do-lai-sau-run-python/README.md` dòng 84).
- **[SỰ THẬT]** Thinking có chọn lọc: bước viết chỉ "nghĩ" khi agent đặt `needs_reasoning=true` (nguồn mâu thuẫn, so sánh nhiều tiêu chí, quest nhiều bước). Đo 14 câu: bật mọi câu 17,4 giây, tắt hẳn 12,1 giây, theo agent 13,7 giây; **thinking cho chính agent chậm hơn** (19,8 và 33,6 giây), gây 3 lượt `finish` bắt buộc, một câu 45,2 giây vượt hạn 45 giây, không tăng grounded. Họ giữ agent thinking tắt.
- **[SỰ THẬT, liên quan ASM-001]** DeepSeek ở chế độ thinking + công cụ **bắt buộc gửi lại `reasoning_content`** của tin nhắn assistant, thiếu thì HTTP 400; `langchain_deepseek` 1.1.1 không tự làm nên họ vá adapter. `tool_choice` ép một hàm khi thinking bật chưa có trong tài liệu DeepSeek, nên lượt `finish` bắt buộc luôn tắt thinking (`ER:docs/handover/2026-11-23_s5-tv3_do-lai-chat-luong-va-thinking.md`).
- **[SỰ THẬT]** Agent tự tính bằng `run_python` (sandbox tập con Python, 134 dòng `ER:backend/app/rag/python_sandbox.py`), tự `assert` trước khi in bảng; server **bỏ hẳn calculator và mọi kiểm tra số build** ("đánh đổi có chủ đích", ADR-006 mục "Hệ quả"). Calculator cứng đạt 1/2 câu build, vòng lặp đạt 2/2 rồi 4/4 bảng đúng sau `run_python`.

### 1.2 Mô hình, chi phí, độ trễ

- **[SỰ THẬT]** Model `deepseek-flash` (`ER:docs/testing/2026-11-24_golden-200-ablation/README.md`, "Cách đo").
- **[SỰ THẬT]** Chi phí đo bằng chênh lệch số dư `GET /user/balance` mỗi lượt 200 câu: 0,22–0,28 USD cho cấu hình thường, 0,34–0,35 USD khi web luôn bật (token/câu 19–22 nghìn so với 34–35 nghìn). **[TÍNH]** khoảng 0,0011–0,0014 USD/câu (cấu hình mặc định ≈ 0,0012), 0,0017 USD/câu khi web always. Số này gồm cache của provider nên không ngoại suy được khi đổi bảng giá hoặc prompt. Họ chưa đối chiếu bảng giá hiện hành (`ER:docs/handover/2026-11-16_s5-tv3_load-test-chi-phi.md`).
- **[SỰ THẬT]** Độ trễ: trên 10 câu cố định, dây chuyền cũ p50/p95 = 17,6/36,4 giây, 7,8 lời gọi model/câu; vòng lặp 16,6/29,1 giây, 6,0 lời gọi; sau chỉnh ngân sách 16,1/22,8 giây. Trên golden 200, cấu hình mặc định p50/p95 = 6,6/15,1 giây (`ER:docs/testing/2026-11-24_golden-200-ablation/README.md`). Hai bộ câu khác nhau (bộ 10 câu thiên về build và so sánh), không cộng gộp được. Hạn của họ: 45 giây (JSON/Discord), 90 giây (web SSE); **không** có chỉ tiêu thời gian-tới-token-đầu như PERF-003.

### 1.3 Đo lường

- **[SỰ THẬT]** Rubric (`ER:docs/evaluation/s4-rubric.md`): độ đúng 0/1/2, độ bám nguồn 0/1/2, điểm lượt bổ sung 0/1/2, ca hành vi đạt/chưa đạt (ngoài phạm vi, mơ hồ), mẫu số tính cả ca lỗi; chỉ số truy hồi Recall@5, MRR@5 (và P@5) trên 5 trang khác nhau đầu tiên so với URL chuẩn hoá.
- **[SỰ THẬT]** Golden 200 câu (`ER:backend/eval/README.md`): IB-GS-101..300, **110 vi / 90 en**; dễ 60, vừa 90, khó 50; mỗi câu có `lang`, `difficulty`, `category`, `source_urls`, `expected_answer`. Phiếu duyệt riêng giữ quote nguyên văn, ID đoạn, URL và hash nguồn; validator `eval.validate_golden --require-reviewed` kiểm quote khớp corpus (183 ca dữ kiện, 11 lượt bổ sung). Nhãn `case_tags` về kiểu gõ: `typo` 37, `vi_no_diacritics` 10, `abbreviation` 5, `telex` 3, `casual_case` 3; 49 câu gõ nhầm; `variant_pair` nhóm các biến thể cùng ý để không chia rời khi tách tập. 17 ca hành vi (ngoài phạm vi, thiếu dữ kiện).
- **[SỰ THẬT]** Ablation 9 cấu hình trên 200 câu (retrieval × reranker × web), một lượt mỗi cấu hình, độ đúng hoàn toàn 95,1–97,8%; cấu hình tốt nhất và kém nhất cách nhau 5 câu trên 183 nên **phần lớn khác biệt nằm trong nhiễu** (chính báo cáo ghi vậy). Câu khó là nơi reranker có tác dụng rõ: 91,1% không rerank so với 93,3–97,8% có rerank. Web always tăng độ trễ gấp đôi và chi phí khoảng 50% mà không tăng độ đúng.
- **[SỰ THẬT]** Mức độ tin cậy của người chấm: Claude chấm 11 lượt; trên một lượt, Claude và judge `deepseek v4-pro` cũ khớp 181/183 câu. Bản chấm đầu có **lỗi của script chấm** (đánh số lại nguồn nên báo sai "trích nguồn không tồn tại" ở 11–37 câu mỗi lượt), phải sửa 175 câu và rút kết luận sai "web always làm tụt faithfulness" (`ER:docs/testing/2026-11-24_golden-200-ablation/README.md`, mục "Đính chính").

### 1.4 Vì sao không kết luận được "tốt hơn rõ rệt"

- **[SỰ THẬT]** Mốc trước: 14/11, 100 câu, Codex chấm, độ đúng 85,54% rồi 91,57% sau sửa agent (`ER:docs/testing/2026-11-14_s4-evaluation-100.md`, `...s4-retest-100.md`). Mốc sau: 24/11, 200 câu, Claude chấm, 95–98% (ablation).
- **[SỰ THẬT]** Giữa hai mốc đổi đồng thời: kiến trúc (22/11), reranker local L12 (24/11), prompt, **25 câu golden được viết lại** (23 câu đổi cách gõ, 2 sửa nội dung) và **người chấm**. Báo cáo duyệt ghi rõ "điểm trước 24/11 không so từng ca" (`ER:docs/evaluation/2026-11-24_golden-200-duyet.md`). Báo cáo GĐ2 22/11 cũng ghi "chưa chấm theo golden set" (`ER:docs/testing/2026-11-22_true-agent-gd2/README.md`, mục Hạn chế).
- **[SỰ THẬT]** Việc duyệt golden 200 do Claude làm thay, `human_direct_review=false` (`ER:docs/evaluation/2026-11-24_golden-200-duyet.md`).
- **[GIẢ ĐỊNH]** Phần lớn mức tăng 85,5% → 95–98% đến từ sửa lỗi tra tên, reranker, và việc bộ câu bão hoà (cấu hình dense không rerank, web off cũng đạt 95,6%), chứ không riêng việc đổi kiến trúc.

### 1.5 Điểm yếu đã lộ

- **[SỰ THẬT]** Câu mơ hồ: agent **đoán một giả thuyết thay vì hỏi lại**; 5 trong 6 câu thiếu dữ kiện fail ở 9–11 trong 11 lượt; behavior pass 70,6–76,5% bất kể đổi retrieval/reranker/web. Họ kết luận đây là việc của prompt hoặc agent (ablation, mục "Câu thiếu dữ kiện").
- **[SỰ THẬT]** `IB-GS-300` trả 502 ở cả hai lượt web always (model đưa index bằng chứng vượt quá danh sách context, chỉ sinh lại được một lần). Tỷ lệ `forced_finish` lên 18–22/200 khi bật web always.
- **[SỰ THẬT]** Câu build chậm sát hạn: 35–62 giây ở nhiều câu; trên 12 câu build/gameplay mới trung vị khoảng 23,8 giây (cao nhất 62,6 giây); chạm trần ngân sách khiến câu không grounded ở 3/5 câu chẩn đoán trước khi sửa lượt `finish` bắt buộc.
- **[SỰ THẬT]** Agent đôi khi xin "nghĩ" khi không cần, đôi khi tìm 8–10 lần cho câu chiến thuật (token 76–92 nghìn), và lộ tên trường nội bộ ở đường `reply` (AG-2).
- **[SỰ THẬT]** Server không kiểm lại số build sau khi bỏ calculator; độ đúng dựa vào `assert` do chính agent viết.
- **[SỰ THẬT]** Không có cổng nào kiểm tính đúng của bằng chứng ngoài "id có trong danh sách và quote khớp"; không có kiểm chứng claim kiểu cặp quote ↔ claim như mục [V] của Chisa.

## 2. Khác biệt ràng buộc giữa hai dự án

| | Elden Ring | Chisa v2 |
|---|---|---|
| Mục đích | Hỏi đáp wiki, đồ án môn học | Companion có persona + RAG, người dùng thật |
| Persona, cảm xúc, trí nhớ | Không (agent trung tính) | Có; Composer chung viết giọng Chisa (PER-001); planner không thấy persona (AGT-001) |
| Làn mặc định | Một vòng lặp cho mọi câu | `advanced` mặc định cho mọi người; `agentic` chỉ Chía-con (MODE-001, MODE-007) |
| Số lời gọi LLM | 3–6 trung bình, tối đa 8–12 | Advanced ≤ 2 (ADV-009); Agentic ≤ 6 (AGT-006) |
| Độ trễ mục tiêu | Hạn cứng 45 giây; p50 6,6 giây | Advanced TTFT p50 ≤ 1,8 giây, tổng p95 ≤ 8 giây (PERF-003/004); Agentic tổng p95 ≤ 30 giây (PERF-006) |
| Chi phí mục tiêu | Không có chỉ tiêu; đo thực ≈ 0,0012 USD/câu | Advanced ≤ 0,001; Agentic ≤ 0,01 USD/lượt (COST-002) |
| Ngôn ngữ | Corpus tiếng Anh; người dùng vi/en | Corpus tiếng Anh; người dùng chủ yếu tiếng Việt (127/165 ca golden) |
| Hạ tầng | Docker, GitLab, deploy staging/prod | VPS 4 vCPU / 8 GB, ưu tiên dịch vụ trả trước |
| Kiểm chứng đầu ra | Trích dẫn + quote + Guard trình bày | Kiểm chứng claim hai ngôn ngữ, guard ranh giới an toàn, abstain bằng giọng Chisa |
| Gọi LLM | Trực tiếp qua LangChain | Chỉ qua `LLMGateway` (STD-AI-001); công cụ chỉ đọc có kiểu (STD-AI-006) |
| Ngữ cảnh | Một miền, ít công cụ | Nhiều lớp tri thức (lore, dialogue, entity, quest) với ACL |

## 3. Nên áp dụng cho R4 Agentic của Chisa

Mỗi mục kèm ID SRS và cách kiểm. Tất cả là đề xuất, chưa thành yêu cầu.

1. **Ngân sách đếm lời gọi model, lượt cuối chỉ cho `finish`** (AGT-006, REL-002). Giữ AGT-006 (≤ 6 lời gọi, ≤ 8 công cụ, ≤ 30 giây) nhưng thêm: báo cho planner số lượt còn lại, và lượt cuối chỉ cho phép công cụ kết thúc để sổ bằng chứng luôn được chốt. Kiểm: test từng loại hết ngân sách (đã có trong AGT-006) có thêm ca "hết lượt vẫn trả lời có căn cứ". **[GIẢ ĐỊNH]** ép `tool_choice` một hàm hoạt động ở chế độ không thinking (ER đã kiểm), cần kiểm riêng ở thinking (ASM-001).
2. **Từ chối trả về planner như kết quả công cụ có kiểu** (AGT-002, AGT-004). Khi tham số sai, nguồn không có trong sổ, hay vượt chính sách, trả lỗi có lý do cho planner tự sửa thay vì ném lỗi hoặc dùng fallback phía server. Cũng xử lý `invalid_tool_calls` (JSON tham số hỏng) bằng cách trả lời lời gọi đó, vì ER gặp HTTP 400 khi bỏ qua nó (spike 22/11).
3. **Rút gọn kết quả công cụ trước khi vào ngữ cảnh planner** (AGT-004, COST-002). Giới hạn số kết quả và độ dài mỗi kết quả (ER: 8 × 320 ký tự); chỉ mở toàn văn qua một công cụ `open_evidence`. Đây là biện pháp chính chống chi phí tăng bình phương theo số lượt. Kiểm: đo token vào theo số lượt trên golden đa bước.
4. **Tách lập kế hoạch khỏi viết câu trả lời** (đã đúng với AGT-001 và PER-001). ER thử cho agent tự viết (biến thể B): token vào gấp 2,3 lần, 6/10 câu phải viết lại vì sai trích dẫn. Xác nhận lại lựa chọn của Chisa: planner chỉ trả `finish(evidence_ids, …)`, Composer chung viết.
5. **Thinking chọn lọc theo tín hiệu của planner, không theo intent** (ASM-001, COST-002). Planner đặt cờ `needs_reasoning` (nguồn mâu thuẫn, so sánh nhiều tiêu chí, quest nhiều bước); chỉ bật thinking cho Composer khi có cờ; planner luôn không thinking. Thinking ở planner chậm hơn gần gấp đôi, chạm trần và không tăng grounded (số liệu 1.1).
6. **Khi thinking + công cụ, gửi lại `reasoning_content`** vào `LLMGateway` (STD-AI-001, ASM-001). Đây là bẫy đã đo: thiếu thì HTTP 400. Cần kiểm trong gateway của Chisa trước khi bật thinking ở R4.
7. **Planner tự đánh giá "đủ" nhưng server giữ sàn tất định** (AGT-005 a/b). ER bỏ gần hết kiểm tra phía server và chấp nhận rủi ro; Chisa có yêu cầu mạnh hơn (QUAL-001 ≥ 0,90, QUAL-002 ≥ 0,95), nên giữ điều kiện (a): mỗi thực thể trong kế hoạch phải có bằng chứng vượt ngưỡng; điều kiện (b) của planner chỉ rút ngắn, không bỏ qua (a). **[GIẢ ĐỊNH]** cách này giữ được chất lượng, ER chưa chứng minh phương án nào tốt hơn.
8. **Hỏi lại khi tham chiếu mơ hồ** (AGT-008, QUAL-004). Đây đúng là điểm ER chưa giải được (behavior pass 70–76%). Nên có chỉ tiêu và ca golden riêng cho "tham chiếu mơ hồ → hỏi lại hoặc liệt kê khả năng có điều kiện", đo riêng và chấm đạt/không đạt như rubric ER.
9. **Cho agent tự viết truy vấn tiếng Anh và tự chọn ngôn ngữ trả lời** (ADV-010 tương đương). ER bỏ hàm đoán ngôn ngữ theo dấu; câu không dấu như "Lam sao de vao duoc Haligtree?" được trả lời tiếng Việt, hàm cũ sẽ chọn tiếng Anh (`ER:docs/testing/2026-11-22_true-agent-gd2/README.md`). Trong Chisa việc này đã thuộc bước hiểu câu hỏi (ADV-002/003); chỉ cần bảo đảm planner nhận câu hỏi độc lập bằng tiếng Anh và ngôn ngữ gốc.
10. **Chỉ số vận hành mỗi lượt** (MODE-006, COST-001): lưu số lời gọi model, token vào theo lượt, `forced_finish`, số công cụ, thời gian từng node. ER làm việc này muộn (22/11) nên baseline không có token để so chi phí.

## 4. Nên tránh, và lý do

| Tránh | Lý do (nguồn mục 1) |
|---|---|
| Bỏ hết kiểm tra tất định phía server | ER đánh đổi có chủ đích và không đo hậu quả; Chisa có ngưỡng QUAL-001/002 và claim verification, nên giữ sàn tất định (AGT-004, AGT-005) |
| Agent tự viết câu trả lời cuối | Token vào ×2,3, 6/10 câu viết lại vì trích dẫn; ngoài ra phá PER-001 (persona do Composer chung giữ) |
| Thinking cho planner | Chậm, vượt hạn, không tăng grounded |
| Web "luôn bật" (tìm web ở mọi câu) | Độ trễ gấp đôi, chi phí +50%, không tăng độ đúng, sinh lỗi 502. Không có nghĩa là bỏ `web_search`: ở Chisa nó vẫn là công cụ Agentic gọi theo nhu cầu, tắt cho lore (Phụ lục D), tính vào ngân sách AGT-006 |
| Kết luận từ khác biệt vài câu | 5 câu trên 183 là nhiễu; một lượt mỗi cấu hình; cần so cặp theo từng case, nhiều lần chạy (đúng với bẫy "golden dao động" trong `docs/knowledge-map.md` mục 16) |
| Đổi nhãn và người chấm cùng lúc với đổi kiến trúc | Làm mất khả năng so trước/sau (mục 1.4) |
| Người chấm tự động không có kiểm tra chéo | Script chấm sai làm 175 điểm phải sửa; luôn đối chiếu một lượt chấm mẫu và kiểm tra cách script đánh số nguồn |
| Dùng LangChain `bind_tools` trực tiếp | Chisa phải qua `LLMGateway` (STD-AI-001) |
| `run_python` do agent viết, không kiểm | Chisa chưa có nhu cầu tính toán; nếu BL-001/002 (theorycrafter) cần thì phải qua sandbox có kiểm riêng, ngoài phạm vi R4 |
| Để câu build/lore dài chạm hạn 45 giây | Chisa Agentic có hạn 30 giây (AGT-006, PERF-006), chặt hơn ER; cần nhắc agent "tìm gọn" như prompt build của ER |

## 5. Ý tưởng cho golden của Chisa

Hiện trạng **[SỰ THẬT]**: `data/evaluations/golden_v2/golden_v2.yaml` là `golden-v2.6`, 165 ca (đều `verified: true`): `lore_single_hop` 104, `out_of_scope` 21, `dialogue_detail` 11, `persona` 10, `multi_hop` 9, `enumeration` 6, `memory` 4; ngôn ngữ vi 127, en 24, `vi_no_diacritics` 9, teencode 5; holdout 34 ca. Không có trường độ khó. Nhãn do chủ dự án duyệt; chỉ sửa khi chủ duyệt và phải nâng `dataset_version`.

Ràng buộc: **không sửa nhãn hiện có**. Mọi ý dưới đây chỉ thêm tệp phụ hoặc thêm ca mới ở phiên bản sau, ca mới ở trạng thái chưa xác minh cho tới khi chủ dự án duyệt (đúng quy tắc trong header golden).

| Ý tưởng | Học từ ER | Cách gắn vào golden v2.x |
|---|---|---|
| **Tệp phụ siêu dữ liệu** `golden_v2.meta.yaml` ánh xạ `case_id → difficulty, tags` | ER có `difficulty` và `case_tags` | Không động vào `golden_v2.yaml`. Tính độ khó từ trường sẵn có: 1 trang tham chiếu và một bước = dễ; liệt kê, thoại, nhiều trang = vừa; `multi_hop` = khó. Cho báo cáo chia theo độ khó × ngôn ngữ như bảng ER mà không đổi nhãn |
| **Báo cáo chia theo độ khó × ngôn ngữ × kiểu gõ** | ER: câu khó là nơi reranker và agent khác biệt; mọi thứ khác bão hoà ở 95–98% | Thêm bảng vào báo cáo eval hiện có; **[GIẢ ĐỊNH]** Advanced đạt lore một bước 0,97–0,975 nên cũng bão hoà, giá trị của agent sẽ nằm ở nhóm khó |
| **Nâng số ca multi-hop** từ 9 lên ít nhất khoảng 40 | QUAL-007 đòi chênh ≥ 15 điểm % ở nhóm nhiều bước; ER dùng 50 ca khó trên 200 | **[TÍNH]** với 9 ca, khoảng tin cậy 95% của một tỷ lệ gần 0,44 rộng khoảng ±30 điểm, nên không kiểm được ngưỡng 15 điểm. Đề xuất là ca mới trong `golden-v2.7` (cần chủ duyệt), kèm câu trả lời tham chiếu có `relevant_pages` |
| **Ca "tham chiếu mơ hồ → hỏi lại hoặc liệt kê khả năng"** | ER: 6 câu fail 9–11/11 lượt, pass 70–76% | Nhóm ca hành vi chấm đạt/không đạt, tách khỏi `out_of_scope`; dùng cho QUAL-004 và kiểm AGT-008. Đã có `memory` và `out_of_scope` để làm mẫu |
| **Cặp biến thể cùng ý** (`variant_pair`): chuẩn / không dấu / teencode / gõ nhầm tên | ER giữ cặp trong cùng tập, 49 câu gõ nhầm, ghi nhãn từng kiểu | Chisa đã có 4 loại `language`; thêm tệp phụ nhóm các ca cùng ý. Quy tắc: các ca cùng cặp phải ở cùng split (đừng để một ca ở holdout, ca kia ở dev, vì sẽ rò rỉ). Đo hiệu số giữa bản chuẩn và bản nhiễu cho QUAL-009 |
| **Phiếu duyệt có quote + hash nguồn và validator** | ER: `validate_golden --require-reviewed` | Chisa dùng `pageid` tham chiếu; có thể thêm kiểm tự động `expected_facts` có xuất hiện trong trang tham chiếu của snapshot (không đổi nhãn, chỉ báo lỗi). **[GIẢ ĐỊNH]** có thể đã có tương tự, cần đối chiếu `evals/` trước khi làm |
| **Chấm hai tầng, kiểm chéo mẫu** | ER: 181/183 khớp giữa hai người chấm, và vẫn có lỗi script | Giữ bộ chấm hiện tại; thêm chấm mẫu lệch người chấm (ví dụ 10–20% ca) và so từng case; ghi rõ người chấm, phiên bản prompt chấm |
| **Ghi sổ nhiều lượt chạy, so cặp theo ca** | ER chỉ chạy một lượt/cấu hình, báo cáo tự nhận phần lớn khác biệt là nhiễu | Chạy lặp ≥ 3 lần cho so sánh Advanced ↔ Agentic; báo khoảng tin cậy (đã có trong QUAL-004) |

## 6. "Bỏ Advanced hoàn toàn" có hợp với Chisa không?

**Khuyến nghị (không phải quyết định): không bỏ Advanced.** Giữ Advanced làm mặc định cho mọi người, dùng thiết kế vòng lặp của ER cho Agentic (R4), và coi "agent-first cho Chía-con" là một thử nghiệm đo được sau R4.

Lý do:

1. **Điều ER bỏ không phải thứ Chisa có.** ER bỏ dây chuyền nhiều vai 7,8 lời gọi, mỗi vai một prompt. Advanced của Chisa là DAG tất định tối đa 2 lời gọi (bước hiểu câu hỏi nhỏ có cache, rồi Composer), khoảng một phần tư số lời gọi của dây chuyền cũ ER (7,8) và một phần ba của vòng lặp mới ER (6,0 lời gọi/câu).
2. **Chỉ tiêu độ trễ và chi phí không chứa nổi vòng lặp cho mọi người.** Phép so **[TÍNH]** (từ số ER và SRS):

   | | Advanced (SRS) | Vòng lặp kiểu ER (đo ở ER) | Agentic (SRS) |
   |---|---|---|---|
   | Lời gọi LLM/lượt | ≤ 2 | 3–6 trung bình, tối đa 8–12 | ≤ 6 |
   | Tổng thời gian | p95 ≤ 8 giây | p50 6,6 giây, p95 15,1 giây (golden); câu build 23–62 giây | p95 ≤ 30 giây |
   | Chi phí/lượt | ≤ 0,001 USD | ≈ 0,0012 USD (đo trên golden, đã gồm cache) | ≤ 0,01 USD |

   p95 15 giây của ER vượt PERF-004 (≤ 8 giây) gần gấp đôi, ở chưa có persona và cảm xúc nên Composer của Chisa sẽ thêm thời gian. Chi phí 0,0012 USD đã vượt COST-002 cho Advanced (≤ 0,001) ngay khi chưa tính persona; **[GIẢ ĐỊNH]** nằm trong COST-002 của Agentic nhưng dư địa phụ thuộc bảng giá và tỷ lệ cache chưa kiểm.
3. **Phần mạnh của vòng lặp nằm ở nhóm khó, không phải câu một bước.** Ablation ER cho thấy mọi cấu hình đạt 95–98%, kể cả dense không rerank, web off. Advanced của Chisa đạt lore một bước 0,97–0,975 (`docs/handover/2026-11-04_r2-s7_*`) nhưng nhiều bước 0,444. Chênh lệch có ý nghĩa chỉ ở nhóm nhiều bước, và đó chính là QUAL-007 (Agentic cải thiện ≥ 15 điểm).
4. **Ràng buộc kiến trúc.** MODE-001/007 đặt Advanced mặc định và Agentic gắn với quyền; AGT-007 cho phép agent gọi `advanced_rag` như một công cụ, nên Advanced vẫn là khối xây dựng của Agentic; ADR-0005 chủ đích giữ đường đi thường ngày không phụ thuộc framework agent.
5. **Rủi ro của agent cho mọi người.** ER cho thấy agent đoán thay vì hỏi lại (70–76% hành vi), tiêu token tăng theo bình phương số lượt, và có đuôi dài (45 giây) với câu khó. Với người dùng miễn phí, những điều này ảnh hưởng chi phí trả trước và quota (MODE-007).

Đánh đổi nếu vẫn bỏ Advanced: dễ hơn về cấu trúc (một đường code), nhưng mọi lượt trả giá độ trễ ≥ 2 lần và chi phí ≥ 1,5 lần so với mục tiêu SRS, phải soạn lại QUAL-006/MODE-008 (triage sang làn rẻ), và bỏ cơ chế abstain tất định không tốn LLM của ADV-007.

Phương án trung gian đáng đo, **[GIẢ ĐỊNH]** chưa có số: dùng Advanced làm công cụ đầu tiên của Agentic (AGT-007, QUAL-006: câu một bước kết thúc ≤ 2 lời gọi ở ≥ 70%). Nếu tỷ lệ này đạt, Chía-con thực tế luôn trả giá lời gọi thấp cho câu đơn giản và chỉ dùng toàn bộ vòng lặp cho câu khó, giống phần "nhanh" của ER (câu tra cứu 3 lượt agent + viết).

Số cần có để đổi quyết định (sau R4): QUAL-007 trên golden nhiều bước đã mở rộng; tỷ lệ câu một bước đạt QUAL-006; p50/p95 và chi phí Agentic trên VPS thật (PERF-003 hiện là nợ, `docs/knowledge-map.md` mục 17).

## 7. Việc không làm trong tài liệu này

- Không sửa SRS, ADR, code, prompt persona, hay nhãn golden.
- Không chạy bất kỳ thứ gì trong repo Elden Ring, không cài đặt, không đọc `.env`.
- Số liệu ER là số của họ, dùng DeepSeek flash và corpus khác; mọi so sánh với Chisa chỉ có giá trị tham khảo cho tới khi đo lại trên golden của Chisa.

## 8. Tổng hợp: nên học, không nên học và trạng thái áp dụng

Cập nhật 03/12/2026, sau khi merge vòng lặp Agentic R4 (#124). Cột "Trạng thái" đối chiếu với code trên `HBC`.

### 8.1 Nên học

| # | Bài học | ID SRS | Trạng thái |
|---|---|---|---|
| 1 | Ngân sách đếm lời gọi model; báo planner số lượt còn lại; lượt cuối chỉ cho `finish` | AGT-006 | **Đã áp dụng** (`agent_runtime/session.py`, `scratchpad.py`) |
| 2 | Lỗi công cụ, tham số hỏng, vượt ngân sách trả về planner như kết quả có kiểu để tự sửa | AGT-002, AGT-004 | **Đã áp dụng** (`_accept_or_reject`, `render_error`) |
| 3 | Rút gọn kết quả công cụ trước khi vào ngữ cảnh planner | AGT-004, COST-002 | **Đã áp dụng** (số kết quả và số ký tự mỗi kết quả theo `AgentLimits`) |
| 4 | Công cụ mở toàn văn bằng chứng khi cần (`open_evidence` của ER) | AGT-004 | Chưa làm: công cụ `expand_context` |
| 5 | Tách planner trung tính khỏi Composer viết câu trả lời | AGT-001, PER-001 | **Đã áp dụng** |
| 6 | Server giữ sàn tất định "đủ bằng chứng", planner chỉ rút ngắn | AGT-005 | **Đã áp dụng** (`is_sufficient`) |
| 7 | Planner không thinking; thinking cho Composer chỉ khi planner đặt cờ `needs_reasoning` | ASM-001, COST-002 | Một nửa: planner đã tắt thinking; cờ `needs_reasoning` chưa có |
| 8 | Thinking cùng công cụ phải gửi lại `reasoning_content`, thiếu thì DeepSeek trả HTTP 400 | ASM-001, STD-AI-001 | Chưa kiểm: cần một lượt chạy thật (tốn phí, chờ chủ dự án duyệt) |
| 9 | Hỏi lại khi tham chiếu mơ hồ, có ca golden riêng chấm đạt/không đạt | AGT-008, QUAL-004 | Chưa làm: interrupt và resume |
| 10 | Chỉ số mỗi lượt: số lời gọi, token, `forced_finish`, thời gian từng node | MODE-006, COST-001 | Chưa làm: metric `chisa.agent.*` |
| 11 | Trần chi phí mỗi lượt | AGT-006, COST-002 | Chưa làm |
| 12 | Golden: độ khó, cặp biến thể cùng split, thêm ca nhiều bước, chạy lặp và so theo từng ca | QUAL-007, QUAL-009 | Chờ chủ dự án duyệt golden-v2.7 |

### 8.2 Không nên học

| Không làm | Lý do ngắn |
|---|---|
| Bỏ Advanced, cho mọi câu chạy vòng lặp agent | Vượt PERF-004 và COST-002 của Advanced; lợi ích chỉ ở câu nhiều bước (mục 6) |
| Bỏ kiểm tra tất định phía server | Chisa có ngưỡng QUAL-001/002 và kiểm chứng claim |
| Để agent tự viết câu trả lời cuối | Token gấp 2,3 lần, sai trích dẫn nhiều hơn, phá persona của Composer |
| Thinking cho planner | Chậm gần gấp đôi, chạm trần, không tăng độ có căn cứ |
| Tìm web ở mọi câu | Trễ gấp đôi, chi phí tăng 50%, không tăng độ đúng. `web_search` vẫn giữ là công cụ Agentic gọi theo nhu cầu, tắt cho lore |
| Gọi LangChain `bind_tools` trực tiếp | Mọi lời gọi LLM phải qua `LLMGateway` (STD-AI-001) |
| `run_python` do agent tự viết, không có kiểm tra | Chưa có nhu cầu tính toán trong R4 |
| Kết luận từ chênh lệch vài câu, đổi nhãn và người chấm cùng lúc với đổi kiến trúc | Mất khả năng so trước và sau; chênh lệch trong khoảng tin cậy 95% là nhiễu |

## 9. Reranker chạy local thay cho Jina

Cập nhật 03/12/2026, theo yêu cầu của chủ dự án.

**[SỰ THẬT] Elden Ring:** model `Xenova/ms-marco-MiniLM-L-12-v2` (L12), chạy CPU qua FastEmbed, 2 luồng, tối đa 20 ứng viên, cắt mỗi đoạn 600 ký tự, batch 8, timeout 3 giây và rơi về thứ tự RRF khi quá hạn (`ER:.env.example` dòng 154–171). Họ chuyển sang L12 vì key Jina hết token. Trên golden 200: Recall@5 từ 83,1% lên 86,6%, MRR từ 0,706 lên 0,739; độ đúng cả luồng tăng 1–2 điểm; p50 chậm thêm khoảng 1,5 giây. Không chạy song song nhiều bản vì tranh CPU (`ER:docs/testing/2026-11-24_golden-200-ablation/README.md`).

**[SỰ THẬT] Chisa:** đã có adapter `app/infrastructure/rag/fastembed_cross_encoder_reranker.py` (`RERANKER_PROVIDER=local`, không tải model lúc chạy, `local_files_only`). Mặc định đang là `disabled`; R2 đo bằng Jina. PERF-009 đã có chỉ tiêu cho local: ≤ 1 giây cho 15 ứng viên.

**Đề xuất (chưa đo trên Chisa):**

| Việc | Ghi chú |
|---|---|
| Thêm L12 vào danh sách model local được duyệt, tải sẵn khi build image | Không tải lúc chạy, giữ `local_files_only` |
| Thứ tự dự phòng: Jina → L12 local → thứ tự RRF | Hết tiền (402/403 `AUTHZ_INSUFFICIENT_BALANCE`) hoặc timeout thì chuyển L12 ngay; preflight của `evals` (#116) cho phép chọn L12 thay vì dừng |
| Giới hạn: 15 ứng viên, 600 ký tự mỗi đoạn, 2 luồng, timeout 1 giây | Theo PERF-009 và CAP-001 (VPS 4 vCPU / 8 GB); không chạy song song nhiều bản |
| Đo một lần: Hit@5/MRR trên holdout, Jina so với L12 | Chỉ khi chủ dự án cho đo; đây cũng là cách gỡ nợ "cổng R2" mà không phụ thuộc số dư Jina |

**[GIẢ ĐỊNH] Rủi ro:**
- L12 là model tiếng Anh. Chisa rerank bằng truy vấn tiếng Anh đã viết lại ở bước hiểu câu hỏi (ADV-010), nên phù hợp. Câu hỏi không qua bước viết lại có thể bị chấm thấp.
- Thêm khoảng 1–1,5 giây trên CPU sẽ ăn vào PERF-003 (TTFT p50 ≤ 1,8 giây). Có thể chỉ bật L12 cho làn Advanced lore và Agentic, không bật cho companion.
- RAM thêm khoảng 130 MB cho model (ước tính từ kích thước ONNX), phải kiểm lại trên VPS.

## 10. Công cụ khác của Elden Ring: nên học gì

**[SỰ THẬT]** Bộ công cụ của Elden Ring: `search_corpus`, `search_web`, `check_name`, `open_evidence`, `set_conditions`, `run_python`, `ask_user`, `reply`, `finish` (mục 1.1).

| Công cụ ER | Tương đương ở Chisa | Đề xuất |
|---|---|---|
| `search_corpus` | `search_lore`, `search_dialogue`, `advanced_rag` | Đã có |
| `search_web` | `web_search` | Đang làm (KNW-008), gọi theo nhu cầu, tắt cho lore |
| `check_name` | `get_entity` và entity linking | Đã có |
| `open_evidence` | `expand_context` | Đã có (#127) |
| `ask_user` | AGT-008 interrupt | Đang làm |
| `finish(evidence_ids, …)` | `finish` | Đã có |
| `reply` (trả lời không cần tra cứu) | Làn companion | Không cần: triage đã tách |
| `set_conditions`: ghi lại điều kiện người dùng nêu (cấp độ, nhân vật, vũ khí…), chép nguyên lời, giả định phải đánh dấu `assumption` | Chưa có | **Nên học** khi Chisa trả lời câu hỏi build/đội hình Wuthering Waves: một công cụ ghi điều kiện có kiểu, chỉ tồn tại trong lượt (hoặc thread), để Composer nêu rõ "với điều kiện Senpai nói…" và không tự bịa điều kiện. Gắn với BL-001/BL-002 |
| `run_python`: sandbox tập con Python (kiểm AST, không import, tiến trình riêng `-I`, môi trường rỗng, timeout 3 giây, output ≤ 4000 ký tự) | Chưa có | **Học có điều kiện:** chỉ khi có nhu cầu tính toán thật (sát thương, so sánh chỉ số, quy đổi tài nguyên) trong BL-001/002. Nếu làm: chạy trong container không mạng, filesystem chỉ đọc (ER tự nhận sandbox của họ chỉ ở mức ngôn ngữ); số liệu đầu vào phải lấy từ bằng chứng trong sổ, server kiểm lại kết quả thay vì tin `assert` của agent (điểm yếu ER ở mục 1.5) |
| Bảng so sánh do agent tính rồi in | Composer viết bảng Markdown | **Nên học một phần:** cho Composer một khuôn bảng có kiểu (cột, hàng lấy từ bằng chứng) khi câu hỏi là so sánh hoặc liệt kê; web hiển thị Markdown, Discord embed cần bản rút gọn vì giới hạn ký tự. Không cần sandbox cho việc này |

**Kế hoạch:** `set_conditions` và khuôn bảng đưa vào backlog cùng BL-001/002 (theorycrafter), làm sau R4. `run_python` chỉ làm khi BL-001/002 được duyệt và có ADR về sandbox. Không làm trong R4.
