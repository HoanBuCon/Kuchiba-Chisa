# Tier B: báo cáo sẵn sàng trước khi crawl (R5)

| | |
|---|---|
| Ngày đo | 03/12/2026 |
| Yêu cầu liên quan | CAP-004, ING-019, KNW-010, lộ trình R5 (SRS §10) |
| Phạm vi | Khảo sát chỉ đọc. Không bật Tier B trong config, không ghi Postgres, Qdrant hay `data/ingestion`, không tải ảnh, không gọi LLM hay embedding |
| Cách đo | Script tạm (ngoài repo) dùng lại `load_wiki_sync_config`, `FamilyCatalog.classify`, `infobox_image_files`, `HtmlCleaner`, `check_page`, `document_units`, `Chunker`, rồi gọi API công khai `wutheringwaves.fandom.com/api.php` với user_agent và nhịp 1 req/s của `sync.yaml`. Tổng khoảng 250 request, không gặp 429 hay maxlag |

Lý do không chạy `wiki_sync plan`: lệnh này đọc kho `wiki_inventory` ở Postgres và phải duyệt cả wiki (khoảng 10.264 bài, vài trăm request) nên không phù hợp cho một khảo sát; script tạm chỉ dùng `allpages`, `categorymembers`, `pageprops`, `imageinfo`, `parse`.

## 1. Số trang theo family (đo 03/12/2026)

Phân loại bằng đúng `families.yaml` với `enabled_tiers` đặt thành `[A, B]` trong bộ nhớ (thứ tự luật được giữ, nên trang thuộc Tier A không bị đếm vào B). Wiki hiện có 10.264 bài (`siteinfo`).

| Family | Trang | Ghi chú |
|---|---:|---|
| item | 1.343 | phần lớn nội dung chỉ là infobox |
| npc (Characters) | 866 | |
| quest | 504 | |
| location | 351 | |
| echo | 212 | 211 từ Category:Echoes |
| weapon | 129 | |
| event_story | 67 | 41 từ Event Stories, phần còn lại theo hậu tố `/Story` |
| sonata | 37 | |
| mail | 19 | qua subcategory của Mails |
| **Tier B tổng** | **3.528** | |

Đối chiếu Tier A cùng phương pháp: 1.127 trang, so với khoảng 1.054 lúc chốt R1 (31/10 và 04/11). Wiki đã tăng, nên mọi số Tier A dưới đây lệch nhẹ so với báo cáo cũ.

## 2. Ảnh thực thể (CAP-004, ING-019)

Cách chọn ảnh (`images.yaml`, `image_stage.py`, `entity_images.py`): chỉ ảnh trong `pageprops.infoboxes` của trang thuộc phạm vi text, bỏ video và `Site-logo.png`, gộp theo tên file, lấy `imageinfo` theo lô 50. Script đã dùng đúng hàm `infobox_image_files`. Chỉ đọc `size` từ imageinfo, không tải ảnh.

Hiệu chuẩn bằng Tier A (cùng script): 711 file, 1,04 GB, median 755 KB, p95 5,57 MB, lớn nhất 8,0 MB. Số cũ đo 31/10: 650 file, 0,94 GB, median 723 KB, p95 5,6 MB. Hai kết quả khớp, phần chênh do wiki tăng.

| Nhóm | File | Median | p95 | Lớn nhất | Tổng |
|---|---:|---:|---:|---:|---:|
| Tier A (đo lại) | 711 | 755 KB | 5,57 MB | 8,0 MB | 1,04 GB |
| Tier B (gồm file dùng chung với A) | 2.593 | 99 KB | 5,66 MB | 10,4 MB | 2,20 GB |
| **Chỉ Tier B (mới thực sự phải tải)** | **2.538** | **99 KB** | **5,66 MB** | **10,4 MB** | **2,15 GB** |
| Tier A + B | 3.249 | 124 KB | 5,62 MB | 10,4 MB | 3,19 GB |

Theo family (tổng GB): location 1,57 (344 file, median 4,9 MB), npc 0,39, item 0,20, echo 0,03, weapon 0,01, quest 0,003, sonata dưới 0,001, event_story 0,002 (chỉ 1 trang có ảnh infobox). Riêng `location` chiếm khoảng 73% dung lượng ảnh Tier B với chỉ 351 trang, và có ảnh lớn nhất (10,4 MB).

Cộng bản hiển thị WebP khoảng 10%: ảnh Tier B cần khoảng 2,4 GB trên đĩa; Tier A+B khoảng 3,5 GB. Tất cả dưới giới hạn 25 MB/ảnh và dưới `max_pixels` theo kích thước byte (chưa đo pixel vì không tải ảnh).

Rủi ro cổng ảnh: 29 file Tier B (và 1 file Tier A) được infobox tham chiếu nhưng `imageinfo` không trả về (ví dụ `Footprints in Huanglong I (Sigil) Sigil.png`, `Hsin's Fortuity Art.png`, `Astral Modulator Title (Female).png`), tức khoảng 1,1% trên 2.622 file. `ImageStage` ghi chúng là "missing on the wiki" và cổng cho phép `max_failure_ratio` 2%, nên còn lề rất ít. Cần xác nhận nguyên nhân (tên file có ký tự đặc biệt, ảnh đã xoá hay lỗi chuẩn hoá tên) trước khi chạy thật.

## 3. Khoảng trống cấu hình (mẫu 3 trang mỗi family)

Mẫu chọn ở vị trí 5%, 50%, 95% của danh sách theo tên, lấy bằng `action=parse`, lưu trong scratchpad, rồi chạy qua đúng `HtmlCleaner` + `check_page` + `document_units` + `Chunker` (tokenizer thật không có sẵn nên đổi ký tự sang token bằng tỉ lệ 3,67 ký tự/token đo trên gold `2026.11.04-1`). Cả 27 trang đều ra verdict `accept`, không có residue, không có text bị mất (`unexplained` 0, riêng "Abyss Luminary" 15 ký tự). Nghĩa là cleaner không vỡ, nhưng chất lượng đầu ra có các khoảng trống sau.

**Cleaner (`cleaning.yaml`, `known_markup.yaml`)**

1. Weapon: section "Ascensions and Stats" không khớp `skip_sections` (chỉ có "Ascension" khớp nguyên văn). Kết quả là rác UI: "Toggle Ascension Materials" và 5 khối "Ascension Cost (n → n+1)" thành unit rỗng nghĩa, 46 unit cho một trang chỉ có khoảng 600 token. Cần thêm `Ascensions and Stats` vào `skip_sections` và các class `ascension`, `ascension-stats`, `mw-customtoggle-toggle-ascension`, `wds-button` vào danh sách drop hoặc baseline.
2. Class chưa có trong `known_markup.yaml` (sẽ được báo là schema drift): `pi-theme-N`, `type-item`, `type-weapon`, `pi-horizontal-group-no-labels` (echo, item, weapon), `embedvideo-lazymedia` (quest, event_story), `alternatingN`, `ascension`, `ascension-stats`, `mw-customtoggle-toggle-ascension`, `wds-button` (weapon). Cần duyệt từng class rồi thêm vào baseline.
3. Quest, item, location: dòng dẫn như "There is 1 Item that can be crafted using X:" và "There are 10 NPCs located in X:" còn lại mà danh sách đi kèm đã bị drop (`cards`) hoặc chỉ còn tên rời. Đây là nhiễu truy hồi nhẹ; nên thêm vào `boilerplate_lines`, hoặc bỏ section "Craft Usage", "NPCs".
4. Location: section "NPCs" thành một khối prose chỉ gồm tên NPC cách nhau dòng trống; text thật của trang location chỉ khoảng 110 đến 190 ký tự (phần còn lại là khối UI 5.964 ký tự bị drop). Giá trị truy hồi của text thấp; thông tin vị trí nằm ở `kb_location_edges` (cấu trúc), nên cân nhắc không tạo chunk cho family này.
5. Mail: khối `facts` mất giá trị ("Sender: ...\nDate\nAttachments", ô Date và Attachments không có giá trị) và khối `table` chỉ còn tiêu đề thư. Cần xem lại template mail, hoặc chấp nhận vì thân thư (`story`) vẫn đầy đủ.
6. Echo: nội dung gần như chỉ ở infobox (text sau cleaning 230 đến 330 ký tự), trong khi HTML gốc 150 đến 190 KB. Mô tả kỹ năng nằm trong infobox và vào chunk qua thẻ profile (`profile_unit`); cần kiểm thủ công rằng thẻ này đủ để trả lời câu hỏi về kỹ năng echo. Tên tiếng Hán trong ngoặc ("Chinese: 鸣钟之龟") nằm ngay trong câu mở đầu, cần xem `text_normalization`/alias có xử lý chưa.
7. Section có khả năng gây nhiễu nhưng không bị bỏ: "Shop Availability", "How to Obtain", "Craft Usage" (item); "Steps" (quest); "Echoes" (sonata, bảng No./Name/Cost/Class). Cần quyết định giữ hay bỏ theo giá trị truy hồi.

**Template (`templates.yaml`)**: chưa đối chiếu được từng template của Tier B với danh sách; mẫu dùng các template infobox và navbox đã khớp mẫu `Infobox`, `Navbox`. Mặc định "không liệt kê = content" là an toàn nhưng làm tăng lượng trang bị fetch lại khi template đổi; nên chạy `changed_templates` sau lần crawl đầu để phân loại.

**Gold (`gold.yaml`)**

8. `dedup.family_priority` thiếu `echo`, `weapon`, `sonata`, `mail`, `item` (có `event_story`, `quest`, `npc`, `location`). Code xử lý "không có trong danh sách" bằng xếp cuối nên không lỗi, nhưng thứ tự chủ sở hữu của đoạn trùng giữa các family mới này sẽ là ngẫu nhiên theo thứ tự ổn định; cần thêm tường minh.
9. Chunk theo `target 350 / min 120` không vấn đề với trang ngắn (weapon, sonata, echo ra 3 chunk, item 4, mail 1); nhưng các trang item chỉ có khoảng 125 token văn bản, chia thành 4 chunk rất nhỏ. Cần cân nhắc `tiny_chunk_tokens` (60) và có nên gộp item thành một chunk mỗi trang.

**Gates (`gates.yaml`, `cleaning.yaml: contracts`)**

10. `contracts` chỉ có `resonator`, `main_quest`, `faction`, `region`, `voicelines`. Tier B chưa có hợp đồng family nên không có cảnh báo `layout_changed`. Mẫu cho thấy có thể đặt `requires_infobox: true` cho `quest`, `npc`, `location`, `echo`, `weapon`, `sonata`, `item`, và `required_kinds: [dialogue]` cho `event_story`. Quest mẫu "Mountain Hunter II" chỉ có prose và list, không có thoại, nên không đặt yêu cầu thoại cho quest.
11. `max_chunk_change_ratio` 0,10 và `max_knowledge_change_ratio` 0,05 sẽ bị vượt ngay ở lần phát hành đầu có Tier B (chunk tăng khoảng 80%). Cần cơ chế ngoại lệ cho release mở rộng tier, hoặc tính ngưỡng riêng cho tier mới.
12. Golden retrieval: `min_cases: 100` và các canary hiện chỉ là `lore-*`; chưa có câu hỏi về quest phụ, NPC, echo, weapon. QUAL-008 và "golden v2 mở rộng" (R5) cần các câu hỏi này trước khi cổng retrieval có ý nghĩa với Tier B.

**Mã và cấu hình khác**

13. `sync.yaml: max_pages_per_run: 400` nghĩa là lần crawl đầu cần ít nhất 9 lần chạy (3.528 trang). Nên cho phép tham số ghi đè riêng cho lần nạp đầu.
14. `structured_stage` và `knowledge.QUEST_FAMILIES` đã có `quest`; chưa có xử lý riêng cho `npc`, `location`, `echo`, `weapon`, `sonata`, `mail` ở bước xây tri thức (chỉ vào `kb_entities` theo infobox). Cần xác định cách `get_entity` (KNW-010) chọn ảnh chính cho thực thể Tier B: hiện chọn theo tên file chứa tên thực thể và index chưa lưu thứ tự ảnh infobox (đã ghi ở handover `2026-11-17_r2-s7_anh-thuc-the.md`). Item và weapon có ảnh rất nhỏ (median 46 đến 71 KB), nhưng sigil/banner của item có nhiều ảnh mỗi trang.
15. Quyết định phạm vi: SRS R5 chỉ nêu quest phụ, NPC, event story. `families.yaml` còn bật thêm echo, weapon, sonata, mail, item. `item` là 38% số trang Tier B nhưng text chỉ khoảng 125 token mỗi trang; nên xin chủ dự án duyệt có đưa `item` vào corpus text hay chỉ giữ ở kho có cấu trúc.

## 4. Ước lượng cho lần chạy Tier B đầy đủ

Mọi số dưới đây là ước lượng từ 3 trang mỗi family, nên biên độ rộng, nhất là event_story (6, 26 và 116 chunk cho 3 trang mẫu).

| Hạng mục | Ước lượng | Cách tính |
|---|---|---|
| Fetch text | khoảng 59 phút | 3.528 request `parse` ở 1 req/s |
| Fetch ảnh | khoảng 43 phút | 2.538 tải + khoảng 51 request imageinfo, cùng nhịp 1 req/s |
| Tổng thời gian crawl | khoảng 1 giờ 45 phút, chưa tính 9 lần chạy do `max_pages_per_run` và reconcile | |
| Dữ liệu HTML thô | khoảng 480 MB chưa nén, khoảng 52 MB nén gzip | trung bình mẫu theo family nhân số trang; trang item 200 KB, echo 187 KB, event_story 254 KB, quest 141 KB, npc 31 KB |
| Số chunk | khoảng 17.500 (biên độ 11.000 đến 30.000) | chunk trên mỗi trang từ mẫu: item 4,0; quest 8,3; npc 2,7; location 3,0; echo 3,3; weapon 3,0; event_story 49; sonata 3,0; mail 1,0. Chưa trừ dedup (ING-011) và chưa tính lợi ích khi sửa lỗi weapon |
| Tier A so sánh | 9.872 chunk | gold 2026.11.04-1 |
| Thời gian embed local | khoảng 16 phút | `knw-006-embedding.md` ghi 9,3 phút để embed corpus với e5-small fp32 (kích thước corpus lúc đó không ghi, giả định khoảng 10.000 chunk, tức 0,056 giây mỗi chunk); cache theo nội dung nên chỉ chunk mới được embed |
| Đĩa, ảnh | khoảng 2,15 GB bản gốc + khoảng 0,2 GB hiển thị | mục 2 |
| Đĩa, text | khoảng 0,2 đến 0,5 GB | bronze nén 52 MB; silver, gold và vector ngoại suy từ Tier A (silver 83 MB, gold 52 MB, vectors 18 MB cho 9.872 chunk) nhân 1,8 |
| Qdrant | chưa đo | 384 chiều float32, khoảng 1,5 KB mỗi điểm, khoảng 27 MB vector thô cho 17.500 điểm, chưa tính payload và chỉ mục |

Không đo được: thời gian embed theo từng chunk trên máy hiện tại (không chạy embedding theo quy định); số token thật (dùng tỉ lệ ký tự); số chunk sau dedup; kích thước pixel thật của ảnh; kích thước silver và Qdrant cho Tier B; nguyên nhân 29 file ảnh thiếu.

## 5. Danh sách thay đổi cần làm trước khi bật Tier B

Cấu hình:
1. `cleaning.yaml`: thêm `Ascensions and Stats` (và các section tương tự như `Craft Usage`, `Shop Availability` nếu chủ dự án đồng ý) vào `skip_sections`; drop các class `ascension`, `ascension-stats`, `mw-customtoggle-toggle-ascension`, `wds-button`; thêm dòng dẫn "There (is|are) N ... :" vào `boilerplate_lines`; bump `cleaner_version`.
2. `known_markup.yaml`: duyệt rồi thêm `pi-theme-N`, `type-item`, `type-weapon`, `pi-horizontal-group-no-labels`, `embedvideo-lazymedia`, `alternatingN`.
3. `cleaning.yaml: contracts`: thêm hợp đồng cho các family Tier B (xem mục 3, điểm 10).
4. `gold.yaml`: thêm `echo`, `weapon`, `sonata`, `mail`, `item` vào `dedup.family_priority`; bump `assembler_version`; quyết định gộp chunk cho `item`.
5. `gates.yaml`: ngưỡng thay đổi chunk và tri thức cho release mở rộng tier; thêm canary và câu hỏi golden cho Tier B (QUAL-008).
6. `sync.yaml`: cho phép `max_pages_per_run` lớn hơn cho lần nạp đầu (hoặc chấp nhận 9 lần chạy).
7. `families.yaml`: chỉ đổi `enabled_tiers` sau khi các mục trên xong; cân nhắc tách bật theo family thay vì theo tier (ví dụ để `item` và `location` tắt riêng).
8. `images.yaml`: giữ nguyên, nhưng kiểm tra 29 file thiếu trước để cổng 2% không chặn.

Mã:
1. Lưu thứ tự ảnh infobox trong `images/index.json` để chọn ảnh chính cho NPC, location (KNW-010).
2. Hỗ trợ ngoại lệ ngưỡng gate cho release mở rộng tier (mục 3, điểm 11).
3. (Tuỳ chọn) tham số CLI cho ngân sách trang của lần nạp đầu.

Việc cho chủ dự án duyệt: có nạp `item` và `location` vào text hay chỉ vào kho có cấu trúc; có bật ảnh `location` (1,57 GB, 73% ảnh Tier B) hay không.

## 6. Nguồn

- API công khai Fandom MediaWiki (`allpages`, `categorymembers`, `pageprops`, `imageinfo`, `parse`), đo 03/12/2026.
- `app/config/ingestion/*.yaml`, `app/application/ingestion/image_stage.py`, `app/domain/ingestion/entity_images.py`, `families.py`, `page_checks.py`, `units.py`, `chunking.py`.
- `docs/SRS_Chisa_v2_Advanced_Agentic_RAG.md`: CAP-004, ING-019, KNW-010, lộ trình R5.
- `docs/ingestion/knw-006-embedding.md` (thời gian embed), `docs/handover/2026-11-17_r2-s7_anh-thuc-the.md` (chọn ảnh chính).
- Gold `2026.11.04-1` và `images/index.json` ở `data/ingestion` (chỉ đọc) cho số Tier A.
