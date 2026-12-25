# Bộ đo QUAL-008 (trí nhớ nhiều phiên) và E9 (entity linking có/không Hán-Việt)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Sonnet 5.5); rà soát và cập nhật 25/12: Claude (Sonnet 5.6) |
| Nhánh / PR | `feat/eval-memory-e9` (từ `7864254`, đã merge `HBC` v2.0.0), PR vào `HBC` |
| Yêu cầu | QUAL-008, MEM-001, MEM-004, MEM-005, MEM-007, MEM-008, KNW-009 (E9), IAM-009, STD-AI-001 |

## 1. Thay đổi

Cả hai bộ nằm trong khung `evals/` có sẵn, thêm hai lệnh con vào `python -m evals`; chỉ sửa thêm ba chỗ ở module dùng chung (`__main__.py` đăng ký lệnh và `validate`, `gates.py` thêm hàm cổng, không đổi gì cũ).

**A. Trí nhớ nhiều phiên** (`evals/memory/`, dữ liệu `data/evaluations/memory_qual008/memory_scenarios.yaml`, 17 kịch bản, 34 mục chấm, tất cả `verified: false`).

- Kịch bản là chuỗi bước có thứ tự: `say` (lượt không chấm), `probe` (lượt chấm: `must_include`, `must_exclude`, `rubric` cho judge, `requires` trỏ về probe đối chứng), `clear`, `set_memory`, `check_preferences`, `check_extraction`. Nhóm: recall (4), update (3), forget (4), isolation (4), guest (1), default_on (1).
- Phiên thật: thành viên là principal Discord (workload JWT ký như bot, khoá `(guild, Discord ID)`); phiên N là kênh N của guild, tức một thread riêng. `guild: DM` là tin nhắn riêng: token không có tenant, đúng như bot gửi. `private: <nhãn>` là kênh Private: một kênh cố định, token mang claim `memory_scope` (SRS 2.8.3); hai kịch bản mới kiểm ký ức guild không lộ sang kênh Private (`mem-isolation-004`) và kênh Private chưa chọn gì kế thừa lệnh tắt ở guild (`mem-forget-004`). Khách là phiên ẩn danh, mỗi phiên một thread. Id sinh lúc chạy (`ev` + băm), nên không có danh tính thật và không lẫn giữa kịch bản.
- Chờ trích xuất: tín hiệu thật là dòng outbox `durable_background_jobs` khoá `thread-memory:<thread>:<turn>` (tạo cùng giao dịch lưu lượt). `evals/memory/jobs.py` đọc chỉ-đọc cho đến khi mọi dòng đã `succeeded`/`dead_letter` và hàng đợi của người đó trống hai lần liên tiếp (job con như consolidation); dòng không xuất hiện sau 3 giây nghĩa là không có job (khách, tắt trí nhớ). Hết 180 giây là lỗi (thường do worker không chạy). Không sleep đoán. Trước mỗi probe, `clear` và `set_memory`, runner chờ mọi actor.
- Quên: `clear` gọi `DELETE /api/v2/me/channel-memory` (đường `/clear` Discord; 202 thì thử lại 5 lần); `set_memory` gọi `PUT /api/v2/me/preferences {memory_enabled:false}`.
- Chấm: kiểm tất định trước (bỏ dấu, không phân biệt hoa thường), rồi judge qua gateway dự án (`deepseek-v4-flash`, nhiệt độ 0) với rubric tường minh. Probe tất định đã trượt thì không gọi judge. Probe âm tính (quên, cô lập) có `requires`: nếu probe đối chứng không đạt thì kết quả là `inconclusive`, không bao giờ tính là đạt. Lỗi và inconclusive tính vào mẫu số như trượt; `skipped` (hết ngân sách, không judge được) thì loại.
- Cổng (`gates.py`, `evaluate_memory_gates`): QUAL-008 tỷ lệ đạt ≥ 0,85 và quên 100% theo SRS; thêm ba ngưỡng 100% do bộ này đặt: cô lập (MEM-008), khách (MEM-007), mặc định bật (MEM-001). Chặn khi nhóm có ít nhất 50 mục (SRS 6.5), nên bộ 34 mục hiện chỉ báo cáo.
- CLI: `python -m evals memory [--estimate-only] [--dry-run] [--no-judge] [--max-usd N] [--category C] [--split S] [--limit N] [--verified-only] [--scenarios P] [--output D] --base-url URL`. `--max-usd` mặc định 2: ước tính xấu nhất phải dưới trần mới chạy, và mỗi lượt chat bị trừ giá xấu nhất trước khi gửi, vượt trần thì dừng, các kịch bản còn lại ghi `skipped`, thoát mã 2. Bộ tự ký token bot nên chỉ chạy với `localhost`, `127.0.0.1`, `[::1]` (xem mục 4); thiếu điều kiện thì thoát mã 5.

**B. E9 entity linking có/không Hán-Việt** (`evals/entity_link/`, dữ liệu `data/evaluations/entity_link_e9/entity_link_e9.yaml`, 360 truy vấn sinh tự động, `verified: false`).

- Bộ truy vấn sinh từ kho thực thể bằng `python -m evals entity-link build --corpus-version V --ingestion-dir D`: đọc tên Trung đã lưu (`other_language`), đổi sang âm Hán-Việt bằng đúng hàm của app (`han_viet_reading`, dữ liệu Unihan), bỏ âm trùng giữa nhiều thực thể, lấy mẫu xoay vòng theo loại thực thể (xác định). Mỗi thực thể ra 2 biến thể (có dấu, không dấu) và 1 đối chứng bằng tên chuẩn. Khung câu hỏi (3 mẫu) không chứa tên nào; không có danh sách alias viết tay.
- Đo (`python -m evals entity-link run`, miễn phí, không LLM): trên cùng câu hỏi, linker cờ tắt và cờ bật. Chỉ số: tỷ lệ link đúng thực thể (biến thể, đối chứng), và **link sai mới** do cờ thêm vào (thực thể có thêm khi bật mà không phải thực thể câu hỏi nói tới). Đối chứng thứ ba là 202 câu golden v2.7 (thực thể hợp lệ là trang `relevant_pages` của case). Kho corpus `2026.12.04-1` chưa có alias Hán-Việt (build trước KNW-009), nên bộ đo dẫn alias từ tên Trung đã lưu như một lần build KNW-009 sẽ làm.
- `--retrieval` (cần Qdrant dev có corpus đã stage và FastEmbed cục bộ, vẫn miễn phí): xếp hạng trang bằng đường `linked` của `evals/retrieval.py`, mỗi câu hai lần (cờ tắt/bật); Hit@5, Recall@5 (số trang của thực thể tìm thấy trong top 5 trên min(5, tổng)), MRR@10, số câu bị tụt hạng.
- Cổng theo KNW-009 ("chỉ dùng sau khi eval chứng minh không tăng nhầm lẫn"): tỷ lệ câu không có link sai mới = 100%, và (nếu đo truy hồi) không câu nào tụt hạng; kết luận `APPROVE_ON` chỉ khi qua cổng và có lợi (link đúng tăng trên câu biến thể), ngược lại `KEEP_OFF` kèm lý do.

## 2. Kết quả đo E9 (link, miễn phí, chạy thật trên `2026.12.04-1`)

| Nhóm | Câu | Link đúng, cờ tắt | cờ bật | Link thay đổi | Link sai mới |
|---|---|---|---|---|---|
| biến thể Hán-Việt | 240 | 0,000 | 1,000 | 240 | 0 |
| đối chứng tên chuẩn | 120 | 0,992 | 0,992 | 0 | 0 |
| golden v2.7 | 202 | n/a | n/a | 21 | 21 (10,4%) |

Verdict **KEEP_OFF**: cổng "không link sai mới" đạt 0,963 (< 1,0, chặn vì n ≥ 50). Lợi ích rất lớn (0 → 100% câu viết tên theo âm Hán-Việt), nhưng 21/202 câu golden bị thêm link ngoài ý muốn. Nhiều ca là âm Hán-Việt trùng từ tiếng Việt thường: "vũ khí" → Weapon, "hiện tượng" → Projector, "quốc gia" → Nation, "Anh buồn ngủ quá…" → Marvin (câu trò chuyện, nhầm thật). Một số ca (vũ khí → Weapon) có thể chấp nhận về ngữ nghĩa, nhưng bộ chấm bảo thủ vì trang đó không nằm trong `relevant_pages`.

Hai giới hạn khi đọc số: (1) biến thể sinh từ chính kho nên 100% chứng minh dây nối đúng, chưa chứng minh người dùng thật viết tên như thế; (2) chưa đo truy hồi (cần Qdrant dev).

## 3. Quyết định

- Giữ `ENTITY_LINK_HAN_VIET` như hiện tại trong code; số đo cho thấy bật mặc định (ADR-0010) chưa được eval E9 chứng minh. Hướng cấu trúc để cân nhắc, không hardcode: chỉ cho alias Hán-Việt khớp khi âm không phải từ phổ thông (loại theo tần suất trong chính corpus, như `_common_words` đã làm với alias suy luận), hoặc curator duyệt từng alias. Việc đó ngoài phạm vi báo cáo này.
- Probe và kiểm tra của bộ trí nhớ dùng principal Discord vì thành viên web cần xác minh email (SMTP chưa có ở dev), và API xem/xoá item/fact (`/me/memory/items|facts`) chỉ dành cho tài khoản web. Hệ quả: không đo được đường "xoá item" của web, chỉ `/clear` Discord và rút consent.
- `gap_seconds` trong kịch bản là khoảng cách khai báo, được ghi vào báo cáo nhưng không sleep và không giả lập đồng hồ server; cổng thật là extraction đã xong.
- Không sửa code app, không đổi hợp đồng API.

## 4. Bảo mật của việc ký token (`evals/memory/credentials.py`)

- Signer chỉ tạo được cho đích `localhost`, `127.0.0.1`, `[::1]` (bỏ hậu tố `.localhost`/`.test` trước đây), phân tích URL bằng chính bộ phân tích của `httpx`; backend kiểm lại `base_url` của client. Trước đây chỉ CLI kiểm.
- Secret chỉ đọc từ biến môi trường `DISCORD_WORKLOAD_JWT_SECRET` (không lấy từ file `.env` qua settings), phải `export` cùng giá trị Core dùng. Secret bị loại khỏi `repr`, không vào log hay báo cáo.
- Client gửi token không theo biến proxy (`trust_env=False`) và không theo redirect (mặc định của `httpx`); judge dùng client riêng.

## 5. Kiểm tra

- Test: `tests/unit/evals/test_memory_*.py` (dataset, jobs, credentials, runner, scoring/gates, backend/judge/CLI) và `test_entity_link_e9.py`; tất cả offline, dùng fake (outbox giả có đồng hồ tiêm, `httpx.MockTransport`, gateway giả, kho giả). `python -m evals validate` liệt kê hai bộ mới. `python -m evals memory --dry-run` chạy hết 15 kịch bản không tốn gì (điểm vô nghĩa, đánh dấu `dry_run`).
- 25/12, trên `HBC` mới: `build` E9 sinh lại file trùng từng dòng với file đã commit; `run` phần link cho đúng số ở mục 2. Đường `--retrieval` chạy được với retriever giả (test). Token do bộ này ký được `JwtAuthenticator` của Core xác thực và cho cùng khoá chủ sở hữu (guild, kênh Private, DM).
- Chạy thật: chỉ E9 phần link. Bộ trí nhớ **chưa chạy với server thật**.
- CLI `memory` và `entity-link` cần cấu hình app (biến môi trường bắt buộc), kể cả khi `--dry-run`.

## 6. Chưa kiểm tra

- Bộ trí nhớ với stack dev thật: cần `make dev-start --discord`-tương đương với API v2, worker chạy và Postgres truy cập được từ máy chạy eval (probe đọc `DATABASE_URL`). Giả định chưa xác nhận: job extraction được ghi cùng giao dịch lưu lượt (nếu ghi muộn hơn, 3 giây ân hạn có thể không đủ và job bị coi là không có), `turn_id` UUID gửi lên được giữ nguyên làm khoá idempotency, `/clear` rồi chat tiếp vẫn giữ trí nhớ mặc định bật (kịch bản forget-003 sẽ phát hiện nếu không).
- Truy hồi E9 (`--retrieval`) chưa chạy với Qdrant thật: cần Qdrant dev có corpus đã stage và FastEmbed cục bộ (miễn phí, không cần quyết định thiết kế). `StagedRetriever` chưa có test riêng. Cho đến khi có số này, gate "không tụt hạng" chưa được đánh giá và kết luận chỉ dựa trên gate link.
- Dry-run của bộ trí nhớ không mô phỏng kế thừa consent hay phạm vi ký ức; điểm của nó vô nghĩa.
- Chi phí lượt chat thật chỉ là ước tính (4 lời gọi, 4000 token vào mỗi lời gọi); số thật sẽ có sau lần chạy thử.

## 7. Việc còn lại

- Chủ dự án đọc và duyệt (`verified: true`) bộ kịch bản trí nhớ và bộ E9; chạy thử trả phí nhỏ.
- Quyết định có bật tiếp `ENTITY_LINK_HAN_VIET` hay không sau khi xem số E9 và truy hồi.
- Mở rộng bộ trí nhớ lên ≥ 50 mục mỗi nhóm nếu muốn cổng chặn được; thêm đường web (xoá item) khi có SMTP dev.
