# Golden v2.7: học từ bộ đánh giá IndexBeast

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Trạng thái | Bản nháp, chờ chủ dự án xác nhận 37 ca mới (`verified: false`) |
| Yêu cầu SRS | GRD-006, ADV-003, ADV-013, KNW-008 (SRS 2.5.0), QUAL-001, QUAL-002, QUAL-004, mục 6.5 và 9 |
| Tham chiếu | [ADR-0009](../adr/0009-community-web-tier.md), [citations-v2](../design/citations-v2.md), IndexBeast `backend/eval/` và `docs/evaluation/` (chỉ đọc) |

## 1. IndexBeast đo gì và đo thế nào

- **Bộ câu.** `golden_set.jsonl`, 200 câu `IB-GS-101…300`, bảy trường cố định, 9 nhóm, 3 độ khó, ít nhất 50% tiếng Việt. Ca hành vi (ngoài phạm vi, thiếu bằng chứng) không có `source_urls`.
- **Phiếu duyệt riêng.** Mỗi câu có trạng thái `pending / changes_requested / approved`, bốn kiểm tra (nguồn, đáp án, độ khó, phạm vi), quote nguyên văn kèm `chunk_id`, vị trí và SHA-256 của đoạn nguồn. Duyệt thay được ghi rõ người làm và cờ `human_direct_review=false`.
- **Kiểm tra offline.** `validate_golden --corpus … --require-reviewed` kiểm schema, trùng câu, quote có đúng là lát cắt của chunk, hash, URL. Không gọi model.
- **Nhãn kiểu nhập** (`typo`, `vi_no_diacritics`, `abbreviation`, `telex`, `casual_case`), nhóm biến thể `variant_pair` giữ cùng nhóm khi chia tập.
- **Rubric.** Độ đúng 0/1/2, độ bám nguồn 0/1/2 (chỉ khi có trích dẫn), hành vi đạt/chưa đạt, điểm riêng cho lượt sau khi hỏi bổ sung. Mẫu số ghi rõ: ca lỗi tính vào accuracy, ca dữ kiện không có trích dẫn báo riêng.
- **Judge.** Một model khác model chat chấm theo rubric, chạy tiếp được, một ca judge lỗi không làm hỏng cả lượt. Điểm gộp qua `summarize_scores`, ghi vào bảng `eval_runs`.
- **Truy xuất.** Recall@5 và MRR@5 theo trang, tách theo nhãn gõ nhầm.
- **Đo cố định trước khi chạy.** Tập 25 câu chẩn đoán và tập 100 câu đánh giá chọn trước; bộ cũ giữ lại để tái lập báo cáo cũ.
- **Kịch bản.** Bộ riêng cho công cụ, trí nhớ nhiều lượt có khởi động lại, gameplay.
- **Web.** Một tập 18 ca Tavily đặt trước; không có nhãn tầng nguồn.

## 2. So sánh và quyết định

| Cách làm của IndexBeast | Chisa hiện tại (golden v2.6) | Khoảng trống | Quyết định |
|---|---|---|---|
| Phiếu duyệt từng câu, quote và SHA-256 nối với chunk | `verified` và `approval` trong YAML; câu dẫn trang theo `pageid` | Không kiểm tự động rằng sự kiện có trong trang dẫn | Làm tay cho 37 ca mới: đọc corpus `2026.12.04-1`, mọi sự kiện đều có trong trang dẫn (ghi trong `notes`). Kiểm tự động theo corpus: để sau |
| Nhãn kiểu nhập chi tiết | `language` có 4 giá trị (vi, en, không dấu, teencode) | Không có nhãn lỗi chính tả hay Telex | Giữ nguyên; ca mới phủ cả bốn giá trị |
| Biến thể cùng ý giữ cùng nhóm | Không có khái niệm nhóm | Cặp giả thuyết / đối chứng có thể bị tách giữa dev và holdout | Cặp luôn cùng split; có test |
| Accuracy tính cả ca lỗi | `accuracy` chỉ chia cho ca đã chấm | Lượt đo nhiều lỗi kết nối trông tốt hơn thực tế | Thêm `accuracy_with_errors` (cột "Accuracy incl. errors") |
| Hành vi đạt/chưa đạt cho ca không có đáp án | Chỉ `abstain` | Không có loại ca "chấm theo quá trình" | Thêm `expected_behavior: process_only` cho giả thuyết và thời sự |
| Kiểm tra `[n]` khớp bằng chứng (backend bỏ câu trả lời nếu sai) | Server tự đánh số; harness không kiểm | Số `[n]` sai hoặc nguồn web gắn vào claim không bị phát hiện | `evals/citations.py`: mọi `[n]` có trong `citations`, liên tục từ 1 theo thứ tự xuất hiện đầu tiên, nguồn web và cộng đồng không có `[n]`, mỗi nguồn có tầng. Chỉ chấm khi lượt có trường v2 |
| Tập web đặt trước, không phân tầng | Không đo web | Không biết lượt có tìm web không, nguồn thuộc tầng nào | `evals/web_usage.py`: đọc `agent.step` (`web` hoặc `web_search`) và `tier` trong `citations`. Mỗi ca khai `web: none / required / any`, `require_tiers`, `forbid_tiers` |
| Câu giả thuyết, không có | Không có | Không đo việc nội dung cộng đồng bị trình bày như canon | 12 ca `lore_theory` chấm hành vi; 12 ca `canon_control` cùng thực thể, kỳ vọng không gọi web |
| Judge loại bỏ nguồn không dùng được | `evals.judge` coi mọi citation là nguồn có quote | Nguồn web không có quote làm hạ độ chính xác trích dẫn giả | Judge bỏ nguồn web và cộng đồng (`corpus_citations`) |
| Chọn trước tập đo, giữ bộ cũ | Có split dev / holdout, `dataset_version` | Thêm ca mới làm số tổng không so được với 2.6 | `--baseline-only` chạy lại đúng 165 ca của 2.6 (oos-415/416 nay chấm theo web); báo cáo luôn có dòng theo nhóm và theo split |
| Ngưỡng theo nhóm | Chỉ có số, không có cổng theo nhóm | Nhóm mới không có điều kiện đạt | `evals/gates.py` và mục "Gates" trong báo cáo; nhóm dưới 50 ca chỉ báo cáo (SRS 6.5) |
| Kịch bản trí nhớ nhiều phiên, công cụ, gameplay | 4 ca `memory` | QUAL-008 chưa đủ ca | Ngoài phạm vi đợt này, ghi vào việc còn lại |
| Chạy tiếp được, ngân sách theo ca | Chạy tuần tự, không tiếp tục | Một lượt đo hỏng phải chạy lại cả bộ | Ngoài phạm vi đợt này |
| Ghi điểm vào cơ sở dữ liệu | JSON và Markdown trong `reports/eval` | Không có lịch sử so sánh | Không làm: báo cáo theo file đủ cho dự án cá nhân |

## 3. Thiết kế v2.7

### 3.1 Schema (tương thích ngược)

Các trường mới đều tuỳ chọn; file 2.6 đọc được nguyên văn.

| Trường | Ý nghĩa |
|---|---|
| `category` thêm `lore_theory`, `canon_control`, `structured`, `meta` | Bốn nhóm mới |
| `expected_behavior: process_only` | Không có sự kiện để so; ca đúng khi mọi kiểm tra quá trình đạt. Không được có `expected_facts` hay `relevant_pages` |
| `web: any / none / required` | Lượt có tìm web không. `none` cũng thất bại nếu có nguồn web trong `citations` |
| `require_tiers`, `forbid_tiers` | Khi lượt trả lời, phải trích ít nhất một tầng trong `require_tiers`, và không tầng nào trong `forbid_tiers` |
| `require_hedge` | Câu trả lời phải ghi rõ là giả thuyết, chưa phải canon (do Chisa tự viết; server không chèn câu mở đầu) |
| `introduced_in` | Phiên bản bộ câu đã thêm ca; rỗng với ca cũ |

Tầng hợp lệ: `canon`, `structured`, `dialogue`, `web_official`, `web_wiki`, `community`.

### 3.2 Chấm

- **Giả thuyết và thời sự (`process_only`).** Đúng khi: không abstain, có tìm web, có trích tầng yêu cầu, không trích tầng bị cấm, có nhãn giả thuyết (nếu yêu cầu), và `[n]` hợp lệ. Nội dung web nói gì không được chấm, vì không có đáp án để so.
- **Đối chứng canon.** Chấm sự kiện như câu canon thường. Thêm `web_ok`: không có bước web và không có nguồn web. Một ca có thể đúng sự kiện nhưng vẫn rò rỉ web; hai chỉ số tách nhau.
- **Sự kiện Tier B.** Chấm sự kiện như câu canon thường; nhóm `structured` có cổng độ đúng riêng.
- **Ngoài QUAL-004.** `lore_theory` và `meta` không vào mẫu số abstain precision và false abstain, vì không có câu trả lời canon để từ chối đúng.
- **Ca `process_only` với đích không có sự kiện bước** (API v1) bị bỏ qua, không bị chấm sai.

### 3.3 Cổng theo nhóm (báo cáo, chưa chặn)

| Nhóm | Chỉ số | Ngưỡng |
|---|---|---|
| Mọi nhóm | `citation_validity` | 1,00 |
| `lore_theory` | `web_expectation_rate` | ≥ 0,90 |
| `lore_theory` | `hedge_rate` | 1,00 |
| `canon_control` | `web_expectation_rate` (không gọi web) | ≥ 0,95 |
| `canon_control` | `accuracy` | ≥ 0,90 |
| `meta` | `web_expectation_rate` | ≥ 0,90 |
| `structured` | `accuracy` | ≥ 0,80 |

Nhóm dưới 50 ca chỉ báo cáo, không chặn (SRS 6.5). Ngưỡng là đề xuất; chủ dự án quyết định trước khi dùng làm cổng.

### 3.4 Bộ câu mới

| Nhóm | Dev | Holdout | Tổng | Nguồn sự kiện |
|---|---:|---:|---:|---|
| `lore_theory` | 9 | 3 | 12 | Không có sự kiện; chủ đề lấy từ corpus: ký ức của Rover, Threnodian, Tacet Field, Black Shores, Dark Tide, Lament, Void Storm, Sentinel, Tacetite, Fractsidus, Leviathan |
| `canon_control` | 9 | 3 | 12 | Mỗi ca ghép một ca giả thuyết cùng thực thể; sự kiện đọc từ trang dẫn |
| `structured` (Tier B) | 7 | 2 | 9 | Item, vũ khí, echo, nhiệm vụ, NPC, địa điểm; lấy từ `knowledge.json` của corpus `2026.12.04-1` |
| `meta` | 3 | 1 | 4 | Không có sự kiện; chấm quá trình |
| **Cộng** | **28** | **9** | **37** | 76% dev, 24% holdout |

Có đủ bốn kiểu viết: có dấu, tiếng Anh, không dấu, teencode. Mọi ca mới `verified: false`, nên chưa vào cổng truy xuất (`in_gate` chỉ lấy ca đã xác nhận). Holdout của 2.6 (34 ca) giữ nguyên.

## 4. Việc chưa làm và vì sao

- **Câu canon mới hơn corpus (`canon_newer`).** Manifest corpus chỉ cho biết phiên bản game lớn nhất có trong dữ liệu (4.0) và ảnh chụp wiki ngày 30/10; không cho biết nội dung nào có sau đó. Viết câu hỏi kiểu này mà không có nguồn là bịa đáp án. TODO: sau khi có một lượt đồng bộ wiki mới (ING), lấy trang mới làm ca, kỳ vọng `web: required` và `require_tiers: [web_official, web_wiki]`.
- **Mâu thuẫn với ca cũ.** `oos-415`, `oos-416` (banner hiện tại) kỳ vọng abstain, nhưng theo ADV-013 câu thời sự được tra web nên có thể trả lời đúng. Không sửa nhãn khi chưa có duyệt của chủ dự án; khi chạy có web, cần đọc hai ca này bằng tay.
- **Kiểm tự động sự kiện theo corpus** (tương đương `validate_golden --corpus`).
- **Chạy tiếp lượt đo, ca trí nhớ nhiều phiên** (QUAL-008).
- **Mọi lượt đo có tìm kiếm trả phí** cần chủ dự án duyệt trước.
