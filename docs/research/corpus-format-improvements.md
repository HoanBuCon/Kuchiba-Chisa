# Nghiên cứu: cải thiện định dạng corpus (đề xuất "corpus gold-3")

| Mục | Nội dung |
|---|---|
| Ngày | 09/12/2026 |
| Trạng thái | Nghiên cứu, **không phải yêu cầu**. Không đổi SRS, ADR, code, cấu hình hay nhãn golden |
| Liên quan | ING-003, ING-004, ING-005, ING-007, ING-008, ING-011, KNW-003, KNW-004, KNW-005, KNW-006, ADV-005, ADV-011, STD-AI-001, STD-AI-002, STD-AI-008, ADR-0002, SRS mục 15 (E1, E4, E6) |
| Corpus đo | `data/ingestion/gold/2026.12.04-1/` (`chunks.jsonl.gz`, `knowledge.json.gz`), `assembler_version: gold-2` |

Nhãn: **[SỰ THẬT]** đọc trực tiếp từ file/nguồn có dẫn kèm; **[TÍNH]** suy ra bằng phép tính từ số có sẵn; **[GIẢ ĐỊNH]** nhận định chưa có số đo; **[ĐỀ XUẤT]** việc nên làm, cần duyệt. Nguồn ngoài đánh số `[Nx]`, xem mục 6. Số liệu corpus đếm lại bằng Python ngày 09/12 (cột `tokens` là token e5-small).

## 1. Tóm tắt

1. **[ĐỀ XUẤT]** Làm trước các bước **offline, không LLM** (pha G3-1..G3-3): bỏ `mail`, gắn cờ `developer_archive`, giữ voicelines là canon (quyết định của Sếp 2026-12-09), chặn bảng gameplay và bảng mạng xã hội, gộp trang nhỏ thành một chunk, đưa **thẻ quest tất định** (Description + Steps + lời dẫn `dt`) vào `lore_canon`. Ước tính giảm chunk vụn canon từ 4.835 xuống khoảng 1.236 (mục 3.2).
2. **[ĐỀ XUẤT]** Thay "contextual retrieval bằng LLM" [N1] bằng **header ngữ cảnh tất định** trước (family, quest/chương, bước, người nói, quốc gia lấy từ kho cấu trúc). Chỉ dùng LLM nếu đo thấy chưa đủ.
3. **[ĐỀ XUẤT]** Tóm tắt cốt truyện bằng LLM (cảnh → quest/chương, kiểu RAPTOR hai tầng [N2]) là pha riêng **cần chủ dự án duyệt**: chi phí ước tính khoảng 0,7–1,4 USD một lần với DeepSeek Flash [N9], nhưng cần sửa SRS (tầng tin cậy mới "suy diễn", ADV-011/KNW-003) và giữ provenance tới evidence id.
4. **[ĐỀ XUẤT]** Bật small-to-big đã có trong SRS (ADV-011) bằng `parent_id` thật và gom theo trang (Qdrant `group_by` [N7]) thay vì tạo chunk lớn hơn.
5. **[SỰ THẬT → kết luận]** Late chunking [N3] **không áp dụng** được với e5-small (giới hạn 512 token [N5]); chỉ xét lại nếu đổi sang model ngữ cảnh dài như bge-m3 (8.192 token [N6]).
6. **[ĐỀ XUẤT]** Đổi model embedding: **đo trước, không đổi trước** (KNW-006). Ứng viên e5-base (768 chiều), e5-large (1.024), bge-m3 (1.024, dense + sparse); phải đo RAM/độ trễ trên CPU 4 vCPU / 8 GB.
7. **[ĐỀ XUẤT]** Thêm chỉ số **fact-hit@k ở mức chunk** (khớp `expected_facts` trong văn bản top-k, không LLM) vì Hit@5 hiện tính theo trang, không thấy được cải tiến trong nội bộ một trang.

## 2. Hiện trạng

**[SỰ THẬT]** Chính sách chunk (`app/config/ingestion/gold.yaml`, `app/domain/ingestion/chunking.py`, `units.py`): target 350 / max 450 / min 120 token; unit chỉ gộp trong cùng `group` (= section path); thoại cắt ở mốc cảnh, overlap 1 lượt; `embedding_text = "passage: " + title + section path + text`.

| Family | Chunk / trang | Trung vị token | < 60 token | Kind chính | Ghi chú |
|---|---|---|---|---|---|
| quest | 5.264 / 499 | 183 | 1.171 | dialogue 64%, prose 17% | |
| main_quest | 4.194 / 82 | 313 | 138 | dialogue 86% | 1,11 triệu token, lớn nhất corpus |
| npc | 3.092 / 865 | 53 | 1.630 | prose, dialogue, profile | 788 chunk `Profile` và 649 chunk lead < 60 token |
| terminology | 2.769 / 571 | 93 | 1.050 | prose 55%, table 27% | 329 chunk bảng ở section `List` |
| event_story | 1.260 / 59 | 288 | 101 | dialogue 89% | |
| resonator_backstory | 1.193 / 57 | 300 | 51 | story 58% | |
| region | 514 / 57 | 73 | 244 | list 55% | `Areas`, `Quests`, `Notable Features > ...` |
| voicelines | 403 / 58 | 307 | 0 | story 100% | đúng: voiceline là canon, giữ `lore_canon` (Sếp, 2026-12-09) |
| developer_archive | 46 / 13 | 295 | 2 | prose, story | `*/Archive` của 13 nhân vật bản đầu (Aalto, Baizhi, ..., Rover) |
| mail | 19 / 19 | 150 | 0 | story | "Dear Rovers, ... gifts ..." |

- **[SỰ THẬT]** Tổng 20.970 chunk, 4,09 triệu token; dialogue của quest + main_quest + event_story: 8.092 chunk, 2,18 triệu token trên 498 trang (trung vị 1.411, p90 13.740, max 51.045 token/trang).
- **[SỰ THẬT]** Kho cấu trúc (`knowledge.json.gz`): 551 thẻ quest, chỉ **83 có `summary`**, **502 có `narration`** (lời dẫn `dt`), có `steps`, `speakers`, `description`. Thẻ quest chưa nằm trong vector.
- **[SỰ THẬT]** Bảng đã được tuyến tính hoá theo hàng (`Name: ...; Purchase: ...`). Ví dụ trang "Wuthering Waves" có chunk bảng `Language: English; Links: Website, Facebook, ...`.
- **[SỰ THẬT]** `tier_of()` trong `app/domain/services/knowledge/context_packer.py` xếp tầng theo **collection**: `lore_dialogue` → DIALOGUE, còn lại → CANON. Packer đã có mở rộng parent nhưng **tắt mặc định** (`ADV_PARENT_EXPANSION=false`, `max_parent_tokens: 900`) và chunk gold-2 **không có trường `parent_id`**.
- **[SỰ THẬT]** ADV-005: Advanced mặc định không tìm `lore_dialogue`; mục 15 E6 chỉ nới cho câu loại "quest" khi thẻ quest thiếu Summary.
- **[SỰ THẬT]** `evals/retrieval.py` chấm Hit@5 và MRR trên **page_id phân biệt** của top kết quả, mode `runtime_local` không tốn tiền. Golden v2.7: `lore_single_hop` 104, `dialogue_detail` 11, `multi_hop` 9, `enumeration` 6, `structured` 9, `canon_control` 12, `lore_theory` 12.

## 3. Phương án theo vấn đề

### 3.1 Cốt truyện nằm trong thoại (vấn đề 1)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. **Thẻ quest tất định vào `lore_canon`** (`kind=quest_card`: Description + Steps + `narration` + speakers + chương) | Chữ là chữ wiki, không LLM; 502/551 quest có lời dẫn; Advanced tìm thấy mà không phá ADV-005 | Lời dẫn `dt` chỉ là khung, thiếu "ai làm gì vì sao" | Offline | SRS E6, ING-005/KNW-004 |
| B. Header thoại có người nói và bước (`Quest > Step 3 \| Speakers: Chisa, Rover`) trong `embedding_text` | Truy vấn "Chisa nói gì ở ..." khớp tốt hơn; tất định | Không tạo thêm tóm tắt cốt truyện | Offline | [N1] (ý tưởng ngữ cảnh chunk) |
| C. **Tóm tắt LLM hai tầng**: cảnh (≈ 1.500 token thoại) → quest/chương, giống RAPTOR nhưng theo cấu trúc sẵn có, không phân cụm | Trả lời được "chương X kể gì"; RAPTOR báo +20 điểm tuyệt đối trên QuALITY [N2]; plot trong kịch bản nằm rải rác qua lời thoại [N10] | Bịa: RAPTOR ghi khoảng 4% tóm tắt có ảo giác nhẹ [N2]; cần tầng tin cậy mới; phụ thuộc prompt/model | ~0,7 USD off-peak, ~1,4 USD peak (tính bên dưới) | [N2], [N9], [N10] |
| D. RAPTOR đầy đủ (GMM + UMAP, cây nhiều tầng) | Gom chủ đề xuyên trang | Nặng, khó tái lập, khó truy vết; cấu trúc quest/chương đã có sẵn nên không cần phân cụm | Cao hơn C | [N2] |
| E. Nới ADV-005 cho mọi câu cốt truyện | Không đổi corpus | Thoại mật độ dữ kiện thấp, tốn ngân sách ngữ cảnh | Không | SRS ADV-005 |

- **[TÍNH]** Chi phí C với `deepseek-flash` (giá cache miss 0,15/0,30 USD/1M input, output 0,6/1,2 USD/1M, off-peak/peak [N9]): input khoảng 2,18M token thoại + ~1.450 lời gọi × 500 token chỉ dẫn ≈ 2,9M; output ~1.450 tóm tắt cảnh × 150 + ~640 tóm tắt quest × 300 ≈ 0,41M; tầng quest đọc lại 0,22M token tóm tắt cảnh. Tổng ≈ 0,47 + 0,25 ≈ **0,7 USD off-peak, 1,4 USD peak**. Số lời gọi và độ dài là giả định thiết kế, cần ghi lại `usage` thật khi chạy.
- **[ĐỀ XUẤT]** Làm A + B ngay (offline). C chỉ làm sau khi đo A + B trên `dialogue_detail` và các ca hỏi cốt truyện, và khi chủ dự án duyệt. Quy tắc bắt buộc nếu làm C:
  - Gọi qua LLM gateway với `purpose` riêng (STD-AI-001), prompt có id + version (STD-AI-002), output JSON Schema (STD-AI-005).
  - Lưu ở collection hoặc payload riêng: `source_kind=derived_summary`, `derived_from=[evidence_id...]`, `generator={model, prompt_version}`; tầng tin cậy mới **"suy diễn" thấp hơn canon** trong ADV-011; Composer không được trích như lời wiki, chỉ dùng để tìm rồi trích evidence gốc (STD-AI-008).
  - Bronze không đổi; tóm tắt là artifact có version, cache theo `(hash input, prompt_version, model)` (ING-007) để build lại Gold không gọi lại LLM. **[GIẢ ĐỊNH]** Điều này nới nguyên tắc "Gold build lại từ Bronze" của ADR-0002, nên cần ghi vào ADR mới.
  - Kiểm tất định: mọi tên riêng trong tóm tắt phải xuất hiện trong thoại nguồn hoặc registry thực thể, sai thì loại tóm tắt đó.

### 3.2 Chunk vụn ở NPC và các family nhỏ (vấn đề 2)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. **Gộp cả trang khi tổng ≤ `max_tokens`** (profile + lead + section, giữ tiêu đề section trong chữ) | 2.134 trang canon thoả; bớt 3.574 chunk; chunk canon < 60 token: 4.835 → ~1.236 | Trái câu chữ ING-004 ("cùng section path") → cần sửa SRS; đổi evidence id của các chunk gộp | Offline | SRS ING-004; [N4] (đơn vị truy hồi ảnh hưởng chất lượng) |
| B. Gộp láng giềng: section dưới `min_tokens` gộp vào section anh em kế tiếp cùng trang | Giữ ranh giới tốt hơn A ở trang lớn | Phức tạp hơn; vẫn cần sửa ING-004 | Offline | LlamaIndex fill-gaps [N8] |
| C. Small-to-big: ghi `parent_id` (section hoặc trang) và bật `ADV_PARENT_EXPANSION` | Đã có trong SRS (ADV-011) và code packer; không đổi chunk | Không sửa việc chunk vụn chiếm chỗ top-k | Offline | LangChain ParentDocumentRetriever [N7b], LlamaIndex AutoMerging (ngưỡng 0,5) [N8] |
| D. Qdrant `group_by: page_id`, `group_size` 2–3 | Một trang không chiếm hết top-k; có `with_lookup` lấy thẻ trang | Chỉ hỗ trợ payload keyword/integer, không phân trang [N7]; cần index trường | Thấp | [N7] |
| E. Mệnh đề (proposition) nhỏ | Báo cáo tốt hơn passage ở dense retrieval [N4] | Ngược hướng (càng vụn); cần LLM tách mệnh đề | Cao | [N4] |

- **[ĐỀ XUẤT]** A + C + D. A là thay đổi lớn nhất về số liệu; C và D chỉ là cấu hình và payload. `is_stub` (KNW-003, E11) giữ nguyên để giảm trọng số trang stub.

### 3.3 Bảng và danh sách ở terminology/region (vấn đề 3)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. Phân loại bảng theo section/header bằng luật version hoá trong `cleaning.yaml`: **lore** (giữ), **gameplay/stat** (Skills, List of Enemies, Ascension Materials, Nodes, Trophies, Echoes, sonata stats) → kho cấu trúc hoặc bỏ, **boilerplate** (Links, mạng xã hội) → bỏ | Tất định, đúng ING-003/E4; ~570 chunk bảng/list gameplay ở terminology/sonata | Luật cần bảo trì; phải xem lại `structured` (9 ca golden) | Offline | SRS ING-003, E4; TableRAG [N11] |
| B. Giữ hàng tuyến tính hoá nhưng thêm câu dẫn tất định ("Bảng X trong mục Y của trang Z liệt kê: ...") và lặp header (ING-004) | Tăng ngữ nghĩa cho embedding | Không bớt rác | Offline | [N12] (retriever cần hiểu ngữ cảnh bảng) |
| C. Tóm tắt bảng bằng LLM | Câu tự nhiên | Bảng lore ít; rủi ro bịa số | LLM | [N11] |
| D. List vùng (`Areas`, `Quests`, `Notable Features`) → quan hệ trong kho cấu trúc (đồ thị Location → Region), giữ một chunk tóm lược tất định "Region X gồm các khu: ..." | Câu "vùng X có gì" trả bằng `structured`; bớt list vụn (244 chunk < 60 ở region) | Cần khớp với `locations` hiện có (KNW-004) | Offline | SRS KNW-004 |

- **[ĐỀ XUẤT]** A + B + D. TableRAG [N11] ủng hộ việc chỉ đưa phần bảng liên quan cho model thay vì cả bảng; với Chisa, phần "liên quan" là bảng lore, còn bảng số liệu thuộc về kho cấu trúc.

### 3.4 `mail` và `developer_archive` (vấn đề 4)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. `mail`: bỏ khỏi `enabled_families` hoặc `structured_only: true` | 19 chunk thư cảm ơn/đền bù, không lore | Mất câu hỏi meta hiếm | Cấu hình | `families.yaml` |
| B. `developer_archive`: giữ, thêm payload `canon_status: archive_beta`, mặc định **lọc** ở Advanced, chỉ mở khi truy vấn nhắc "beta", "CBT", "archive" | Không mất nguồn; tránh mâu thuẫn canon hiện tại | Thêm trường KNW-003, luật router | Offline | SRS KNW-003 |
| C. Hạ hạng `developer_archive` trong `dedup.family_priority` | Đơn giản | Hiện nó **đứng thứ 4** (trên main_quest), nghĩa là thắng khi trùng đoạn; hạ hạng chỉ ảnh hưởng dedup, không ảnh hưởng truy hồi | Cấu hình | `gold.yaml` |

- **[ĐỀ XUẤT]** A cho `mail`; B + C cho `developer_archive`. Tầng trích dẫn ghi rõ "tư liệu bản thử nghiệm".

### 3.5 Voicelines xếp là `story` canon (vấn đề 5: đã quyết giữ nguyên)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. Chuyển sang `lore_dialogue` | Đúng bản chất lời nói | ADV-005 tắt dialogue mặc định → voicelines biến khỏi Advanced | Offline | SRS ADV-005 |
| B. **Giữ `lore_canon`, đổi `kind=voiceline`, packer xếp tầng theo `kind`** (nhãn "nhân vật nói", như thoại) | Vẫn tìm được; Composer không coi là sự thật khách quan | Sửa `tier_of()` (đang theo collection) và test | Offline | `context_packer.py`, ADV-011 |
| C. Giữ nguyên | Không tốn | Lời tự nhận của nhân vật bị coi là canon | — | |

- **[ĐÃ QUYẾT — Sếp, 2026-12-09]** C. Voiceline là một dạng canon; giữ `lore_canon`, không đổi nhãn và không xếp chung với hội thoại. Phương án A/B bị loại. Giữ `variant` giới tính Rover (E5).

### 3.6 Định dạng chung và model embedding (vấn đề 6)

| Phương án | Ưu | Nhược | Chi phí | Nguồn |
|---|---|---|---|---|
| A. Header ngữ cảnh **tất định** (family, nation, quest/chương, bước, speakers, entity chính) | Tinh thần contextual retrieval [N1] không tốn LLM | Kém LLM ở chunk mơ hồ | Offline | [N1] |
| B. Contextual retrieval bằng LLM (50–100 token/chunk) | [N1]: giảm 35% lỗi truy hồi top-20 (embedding), 49% (+BM25), 67% (+rerank) | 20.970 lời gọi; ngữ cảnh cả trang có trang 58k token | Ước tính bên dưới | [N1], [N9], [N13] |
| C. Late chunking | Ngữ cảnh toàn văn trong embedding chunk [N3] | Cần model ngữ cảnh dài; e5 cắt 512 token [N5] và chunk đã ≤ 450 → không còn ngữ cảnh bên ngoài để tận dụng | Đổi model | [N3], [N5] |
| D. Đổi model: e5-base (12 lớp, 768 chiều), e5-large (24 lớp, 1.024 chiều), bge-m3 (1.024 chiều, 8.192 token, dense + sparse + multi-vector) | Mr. TyDi MRR@10 trung bình: small 64,4, base 65,9, large 70,5 [N5b] | Embed lại lore **và** trí nhớ (KNW-006); RAM/độ trễ CPU chưa đo; Qdrant lớn hơn 2–2,7 lần theo số chiều | Thời gian CPU | [N5], [N5b], [N6] |

- **[TÍNH]** B với `deepseek-flash` [N9], prefix trang dùng cache tự động theo prefix [N13]: tổng token trang lặp cho mỗi chunk = 200,3M. Nếu cache trúng: 200M × 0,003 + 4,1M miss × 0,15 + 1,7M output × 0,6 ≈ **2,2 USD off-peak** (4,4 peak). Cache là best-effort [N13]: nếu trượt hết là ≈ 31 USD off-peak. Giới hạn ngữ cảnh ≤ 2.000 token/chunk (lead + section) đưa trường hợp xấu nhất về ≈ 7 USD.
- **[ĐỀ XUẤT]** A trước; B chỉ khi A không đủ. C bỏ. D làm thành một đợt "embedding bake-off" riêng sau G3-3, trên cùng corpus gold-3 để không lẫn hai thay đổi.
- **[GIẢ ĐỊNH]** Header dài ăn vào 512 token của e5; với max 450 cần giữ header ≤ ~40 token hoặc trừ vào ngân sách chunk.

## 4. Kế hoạch "corpus gold-3"

Mỗi pha là một release Gold riêng (`assembler_version` tăng), đo bằng `python -m evals.retrieval --version <ver> --mode runtime_local` (không LLM, không tốn tiền) so với baseline. Rollback: giữ release trước, đổi alias Qdrant (ING-008, D-ING-2), revert cấu hình.

### 4.1 Pha offline (không LLM)

| Pha | Việc | File / cấu hình | ID SRS | Đo | Ca golden bị ảnh hưởng |
|---|---|---|---|---|---|
| G3-0 | Baseline gold-2; thêm **fact-hit@k mức chunk** (khớp `expected_facts` trong text top-k) vào báo cáo | `evals/retrieval.py`, `evals/metrics.py` | QUAL-*, ING-008 | Hit@5, MRR, fact-hit@5 theo category | tất cả |
| G3-1 | Lọc nhiễu: bỏ `mail`; `canon_status` cho `developer_archive` + lọc mặc định; luật bảng gameplay/boilerplate | `families.yaml`, `cleaning.yaml`, `html_cleaner.py`, `units.py`, `context_packer.py` (`tier_of`), `gold.yaml` | ING-003, E4, KNW-003, ADV-011 | Hit@5/MRR không tụt; số chunk bảng gameplay = 0 | `lore_single_hop`, `canon_control`, `structured` |
| G3-2 | Gộp trang ≤ 450 token; gộp láng giềng dưới `min_tokens`; header tất định (family, quest, bước, speakers) | `chunking.py`, `units.py`, `gold.yaml` (`page_merge_max_tokens`, `header_max_tokens`) | ING-004 (**cần sửa**), KNW-005 | Tỷ lệ chunk < 60 token (cổng dữ liệu); Hit@5/MRR; fact-hit@5 | `lore_single_hop`, `dialogue_detail`, `enumeration` |
| G3-3 | Thẻ quest tất định vào `lore_canon`; `parent_id` trong payload; thử bật `ADV_PARENT_EXPANSION`; `group_by: page_id` | `units.py` (hoặc stage riêng từ `knowledge.json`), `vector_stage`, adapter Qdrant, `.env.example` | ING-005, KNW-003, KNW-004, ADV-005 (E6), ADV-011 | Hit@5/MRR các ca quest; ablation có/không parent expansion (ADV-011 yêu cầu) | `multi_hop`, `dialogue_detail`, ca quest trong `lore_single_hop` |

### 4.2 Pha cần LLM hoặc tốn tài nguyên (cần chủ dự án duyệt)

| Pha | Việc | Điều kiện trước | ID SRS | Đo | Chi phí |
|---|---|---|---|---|---|
| G3-4 | Tóm tắt cảnh → quest/chương (mục 3.1 C), collection/payload `derived_summary` | ADR mới + sửa ADV-011/KNW-003 (tầng "suy diễn"); prompt có version; duyệt chi phí | STD-AI-001/002/005/008, ING-007 | Retrieval miễn phí; **cổng sinh câu (ING-008 lớp 3) tốn tiền**, chỉ chạy khi được cho phép | ~0,7–1,4 USD sinh + phí đo |
| G3-5 | Contextual header bằng LLM (mục 3.6 B) | G3-2 đo chưa đủ | STD-AI-001 | Hit@5/MRR so với G3-2 | ~2,2–7 USD |
| G3-6 | Embedding bake-off: e5-small / e5-base / bge-m3 trên gold-3 | Đo RAM thật của inference service (KNW-006, CON-003) | KNW-005, KNW-006, KNW-007 | Hit@5/MRR theo ngôn ngữ; p95 embed truy vấn; RAM | Thời gian CPU, không tiền |

## 5. Rủi ro và việc chủ dự án cần quyết

| # | Rủi ro / quyết định | Ghi chú |
|---|---|---|
| Q1 | **Sửa ING-004** cho phép gộp xuyên section trong một trang khi tổng ≤ `max_tokens` | Không sửa thì G3-2 chỉ làm được phương án C/D |
| Q2 | **Có đưa văn bản do LLM sinh vào corpus không** (G3-4, G3-5) | Cần tầng tin cậy "suy diễn" mới trong ADV-011, trường KNW-003 và một ADR về ngoại lệ "Gold build lại từ Bronze" |
| Q3 | Duyệt chi phí sinh (≤ ~1,5 USD cho G3-4) và chi phí cổng sinh câu khi đo | Theo quy tắc đo trả phí |
| Q4 | `mail` bỏ hẳn hay `structured_only` | Đề xuất `structured_only` để vẫn tra được tên thư |
| Q5 | `developer_archive` lọc mặc định | Câu hỏi "bản beta" vẫn mở được bằng từ khoá |
| Q6 | **Đã quyết (2026-12-09):** voiceline là canon; giữ `lore_canon`, không đổi nhãn "nhân vật nói", không xếp chung với hội thoại. Bỏ phương án A/B ở mục voicelines | Câu chữ hiển thị tầng nguồn là hằng số (STD-AI-004); không đụng prompt persona (CON-001) |

**Quyết định của Sếp (2026-12-09):** Q1–Q5 duyệt theo đề xuất. Q1 sửa ING-004 (kèm ánh xạ evidence-id); Q2 có điều kiện, làm sau G3-0..G3-3; Q3 chưa chi; Q4 `mail` → `structured_only`; Q5 lọc `developer_archive` mặc định.

- **[GIẢ ĐỊNH]** Gộp trang đổi evidence id (ING-015) của khoảng 5.700 chunk: trích dẫn cũ trong trí nhớ/thread trỏ tới id không còn; cần kiểm luồng giải id cũ.
- **[GIẢ ĐỊNH]** Hit@5 tính theo trang nên G3-2/G3-3 có thể không đổi số dù chunk tốt hơn; vì vậy G3-0 thêm fact-hit@k. `dialogue_detail` chỉ có 11 ca: khác biệt 1–2 ca nằm trong nhiễu (khoảng tin cậy Wilson đã có trong báo cáo).
- **[GIẢ ĐỊNH]** Thẻ quest trong canon có thể chen vào top-k của câu không về quest; theo dõi `lore_single_hop` và dùng `group_by` để chặn.
- **[SỰ THẬT]** Tóm tắt LLM có tỷ lệ ảo giác khác 0 (khoảng 4% ở RAPTOR [N2]); vì thế tầng "suy diễn" không được làm bằng chứng trích dẫn.

## 6. Nguồn tham khảo

| # | Nguồn | Dùng cho |
|---|---|---|
| N1 | Anthropic, "Introducing Contextual Retrieval": <https://www.anthropic.com/news/contextual-retrieval> | Ngữ cảnh 50–100 token/chunk; giảm 35% / 49% / 67% lỗi top-20; 1,02 USD/1M token tài liệu với prompt caching |
| N2 | Sarthi và cs., "RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval", ICLR 2024: <https://arxiv.org/abs/2401.18059> (HTML <https://arxiv.org/html/2401.18059>) | Lá 100 token, GMM + UMAP, gpt-3.5-turbo tóm tắt, collapsed tree tốt hơn, nén 72%, ~4% tóm tắt có ảo giác nhẹ, +20 điểm QuALITY |
| N3 | Günther và cs., "Late Chunking": <https://arxiv.org/abs/2409.04701> (HTML <https://arxiv.org/html/2409.04701>) | Chunk sau transformer, trước mean pooling; cần model ngữ cảnh dài (jina-embeddings-v2-small 8.192) |
| N4 | Chen và cs., "Dense X Retrieval: What Retrieval Granularity Should We Use?": <https://arxiv.org/abs/2312.06648> | Đơn vị truy hồi ảnh hưởng chất lượng; mệnh đề tốt hơn passage |
| N5 | Model card `intfloat/multilingual-e5-small`: <https://huggingface.co/intfloat/multilingual-e5-small> | 12 lớp, 384 chiều, cắt 512 token, bắt buộc `query:`/`passage:` |
| N5b | Model card `intfloat/multilingual-e5-base` và `-large`: <https://huggingface.co/intfloat/multilingual-e5-base>, <https://huggingface.co/intfloat/multilingual-e5-large> | 768 / 1.024 chiều, 12 / 24 lớp; bảng Mr. TyDi MRR@10 |
| N6 | Model card `BAAI/bge-m3`: <https://huggingface.co/BAAI/bge-m3> | 1.024 chiều, 8.192 token, dense + sparse + multi-vector, > 100 ngôn ngữ |
| N7 | Qdrant docs, Search groups: <https://qdrant.tech/documentation/search/search/> | `group_by`, `group_size`, `with_lookup`; chỉ keyword/integer; không phân trang |
| N7b | LangChain `ParentDocumentRetriever` (nhánh v0.3): <https://github.com/langchain-ai/langchain/blob/v0.3/libs/langchain/langchain/retrievers/parent_document_retriever.py> | Tìm chunk con, trả tài liệu cha qua `id_key` + docstore |
| N8 | LlamaIndex `AutoMergingRetriever`: <https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/retrievers/auto_merging_retriever.py> | Gộp lên cha khi tỷ lệ con trúng > `simple_ratio_thresh` (mặc định 0,5); lấp khoảng trống giữa node kề |
| N9 | DeepSeek API, Models & Pricing (xem 09/12/2026): <https://api-docs.deepseek.com/quick_start/pricing> | `deepseek-flash`: input cache hit 0,003/0,006, miss 0,15/0,30, output 0,6/1,2 USD/1M (off-peak/peak); tên cũ `deepseek-v4-flash` vẫn nhận, tính giá Flash |
| N10 | Chen và cs., "SummScreen: A Dataset for Abstractive Screenplay Summarization": <https://arxiv.org/abs/2104.07091> | Cốt truyện ẩn trong lời thoại, rải khắp kịch bản |
| N11 | Chen và cs., "TableRAG: Million-Token Table Understanding with Language Models": <https://arxiv.org/abs/2410.04739> | Chỉ đưa schema/ô liên quan thay vì cả bảng |
| N12 | Herzig và cs., "Open Domain Question Answering over Tables via Dense Retrieval": <https://arxiv.org/abs/2103.12011> | Retriever hiểu ngữ cảnh bảng: Recall@10 72,0 → 81,1 |
| N13 | DeepSeek API, Context Caching: <https://api-docs.deepseek.com/guides/kv_cache> | Cache tự động theo prefix, best-effort, `prompt_cache_hit_tokens` trong `usage` |
