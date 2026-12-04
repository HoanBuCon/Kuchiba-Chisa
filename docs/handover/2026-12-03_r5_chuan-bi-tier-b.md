# Chuẩn bị mã và cấu hình để bật Tier B (CAP-004, ING-019, KNW-010)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r5-tier-b-prep` (từ `docs/r5-tier-b-readiness`), chưa push, chưa có PR |
| Căn cứ | `docs/research/tier-b-readiness.md`, quyết định của chủ dự án 03/12/2026 |

Chưa crawl, chưa sync, `enabled_tiers: [A]` giữ nguyên. Không gọi mạng, LLM hay embedding.

## Thay đổi

- **Bật theo family** (`families.yaml`, `families.py`, `wiki_sync_config.py`): thêm `enabled_families` (mặc định rỗng) và cờ `structured_only` cho từng family. `item` và `location` mang `structured_only: true`: khớp luật thì `classify` trả `None`, trang không vào phạm vi text (không fetch, không chunk, không vector) nhưng vẫn vào `StructuredStage` vì stage này lấy mọi trang đang hoạt động ngoài phạm vi text.
- **Cleaner `silver-14` -> `silver-15`** (`cleaning.yaml`, `known_markup.yaml`):
  - `skip_sections` thêm `Ascensions and Stats`; drop các class `ascension`, `ascension-stats`, `mw-customtoggle-toggle-ascension`, `wds-button`.
  - `known_markup.yaml` thêm `alternatingN`, `ascension`, `ascension-stats`, `embedvideo-lazymedia`, `mw-customtoggle-toggle-ascension`, `pi-horizontal-group-no-labels`, `pi-theme-N`, `type-item`, `type-weapon`, `wds-button`.
  - `boilerplate_lines` thêm `^There (is|are) \d+ [^:]{1,80}:$` (dòng dẫn "There are 10 NPCs located in X:" và tương tự).
  - Mail: khoá mới `card_fact_labels` (mặc định rỗng, đặt `^Attachments$`). Ở hàng có `th` khớp, các thẻ `card-container` không bị drop mà thành "Tên xN" trong khối `facts`. Ô `Date` vốn đã giữ giá trị; trang mail mẫu `9216` có ô Date trống ngay trong nguồn.
- **Hợp đồng family** (`cleaning.yaml: contracts`): `requires_infobox` cho `quest`, `npc`, `echo`, `weapon`, `sonata`; `event_story` đòi `dialogue`. Không đặt cho `item`, `location` (không bao giờ qua cleaner) và `mail` (khảo sát không đề xuất).
- **Gold `gold-1` -> `gold-2`**: `dedup.family_priority` thêm `echo`, `weapon`, `sonata`, `mail` (sau `region`, trước `lore`). `item` không thêm vì không có chunk; test kiểm mọi family text đều có trong danh sách.
- **Ảnh**:
  - `ImageRecord.positions` (song song với `entities`) lưu hạng của file trong infobox của từng thực thể, ghi vào `images/index.json`. Index cũ không có khoá này vẫn nạp được (`()`).
  - `EntityImageService.for_entity` chọn: tên file chứa tên thực thể, rồi hạng trong infobox, rồi tên file. Hành vi cũ giữ nguyên khi không có hạng.
  - `images.yaml: excluded_families: [location]`: không tải ảnh location (1,57 GB).
- **Ngân sách trang**: `max_pages_per_run` đã có trong `sync.yaml` nhưng chỉ sửa được bằng config. Thêm `--max-pages N` cho `plan` và `sync` (chỉ thay `budget` của lần chạy đó).

## Quyết định

- `structured_only` làm `classify` trả `None` thay vì thêm trạng thái mới vào `PageState`: không đụng schema Postgres hay inventory.
- Hệ quả đã biết: `ImageStage` chỉ đọc trang trong phạm vi text, nên ảnh `item` (khoảng 0,20 GB) cũng không được tải, giống `location`. Ảnh `item` chưa nằm trong quyết định của chủ dự án; cần hỏi nếu muốn có.
- Lát cắt `card_fact_labels` hạn chế theo nhãn để không đổi đầu ra Tier A (thẻ ở hàng `th`+`td` khác vẫn bị drop).

## Cách bật và chạy Tier B (làm sau, từng bước)

1. Dòng config bật cả tier, trong `app/config/ingestion/families.yaml`:
   `enabled_tiers: [A, B]`
   Hoặc bật một phần: giữ `enabled_tiers: [A]` và thêm `enabled_families: [npc, quest, event_story]`.
2. Xin chủ dự án duyệt ngoại lệ gate (mục dưới) trước khi chạy `gate`.
3. Xem trước: `python -m app.interface.cli.wiki_sync plan --max-pages 4000` (đọc Postgres inventory, gọi API wiki, không ghi).
4. Nạp bronze: `python -m app.interface.cli.wiki_sync sync --max-pages 4000` (khoảng 1 giờ ở 1 req/s; lặp lại tới khi `planned_by_reason` rỗng).
5. `... clean`, rồi `... structured`, `... assemble`, `... embed`, `... load`, `... images`, `... report --previous <active>`, `... gate --previous <active>`. `structured` chạy trước `assemble` để cache chỉ còn trang ngoài phạm vi text; `assemble` cũng tự bỏ trang trùng nên thứ tự sai không còn gây trùng khoá `pk_kb_entities`.
6. Chạy `images` sau `sync` (ảnh lấy từ bronze); báo cáo ảnh phải đạt cổng 2%.

## Gate sẽ vướng ở lần phát hành Tier B đầu (không đổi ngưỡng, không thêm ngoại lệ)

Ước tính theo mẫu 3 trang mỗi family của khảo sát, bỏ `item` và `location`: khoảng 11.000 chunk mới (khoảng 17.500 trừ 5.400 của item và 1.050 của location, chưa trừ dedup và lợi ích sửa weapon) trên nền 9.872 chunk Tier A.

| Gate | Giới hạn | Dự kiến | Cần ngoại lệ gì |
|---|---|---|---|
| `chunk_change:chunks` | ±10% | khoảng +100% (biên độ +60% đến +180%) | Chắc chắn vượt. Cần chủ dự án duyệt một trong hai: chạy `gate` không có `--previous` cho lần đầu (cổng coi như release đầu, không so sánh), hoặc ngưỡng riêng cho release mở rộng tier. Hiện không có đường ngoại lệ trong mã |
| `knowledge_change:<khoá>` | ±5% | rất có thể vượt ở `quests`, `glossary`, các khoá sinh từ chunk/link | Cùng cách xử lý như trên. Chưa đo được khoá nào, vì không dựng gold |
| `unresolved_safety_pages` | 0 | khả năng có (Tier A có 3 ngoại lệ trên khoảng 1.050 trang; Tier B khoảng 2.100 trang text, thoại NPC và event story dễ dính `sensitive_disclosure`) | Mỗi trang cần một mục trong `safety_exceptions.json` do chủ dự án duyệt, kèm `content_sha256`. Không tự thêm |
| `pages_quarantined_ratio` | 2% | chưa rõ; mẫu 27 trang đều `accept`, nhưng hợp đồng mới (`dialogue` cho event_story, infobox cho quest/npc/echo/weapon/sonata) có thể quarantine trang sai layout | Nếu vượt, xem từng trang bị `layout_changed` trước khi xin gì |
| Cổng ảnh `max_failure_ratio` | 2% | khảo sát đo 29 file thiếu trên 2.622 (1,1%); nay bỏ location và item nên mẫu số nhỏ hơn, tỉ lệ có thể tăng | Xác nhận nguyên nhân 29 file thiếu trước khi chạy `images` |
| Retrieval: `hit_at_5_vs_active`, `mrr_at_10_vs_active` | giảm tối đa 0,02 | có thể tụt do loãng khi thêm 11.000 chunk | Chưa có câu hỏi golden cho quest, NPC, echo, weapon (QUAL-008); cổng pass cũng chưa chứng minh gì về Tier B |

## Kiểm tra

- Test mới (trong 1.897 test đơn vị, toàn bộ pass): phân loại theo `enabled_families` và `structured_only` (domain và YAML thật), config commit vẫn `[A]`, các class và boilerplate mới, mail attachments, hợp đồng family, `family_priority` đủ, hạng infobox lưu và nạp index cũ, bỏ ảnh `location`, chọn ảnh chính theo hạng, `--max-pages`.
- Chạy cleaner mới trên 3 mẫu mail, weapon và NPC đã lưu từ khảo sát (đọc cục bộ): weapon `Verdant Summit` còn 2 block (trước khảo sát: 46 unit), `Attachments` có "Voucher of Reciprocal Tides x1", không còn class lạ.
- `ruff check` trên file đổi: sạch. `lint-imports`: 5 contract giữ. `ruff_debt_ratchet`: 2144 so với nền 2162.

## Chưa kiểm tra

- Chưa chạy `plan` hay `sync` thật, nên số trang Tier B sau `structured_only` chưa xác nhận trên inventory.
- Chưa dựng gold Tier B nên số chunk, số trang quarantine và gate vướng ở trên là ước tính.
- Chưa đo tác động `silver-15` lên Tier A (đầu ra có thể đổi ở trang dùng các class vừa drop); lần `clean` kế tiếp sẽ clean lại toàn bộ do version đổi.
- Chưa kiểm hợp đồng `event_story` trên trang thật (mẫu khảo sát: 6, 26, 116 chunk nên thoại có, nhưng chưa chạy `check_page`).

## Việc còn lại

- Chủ dự án duyệt ngoại lệ gate và danh sách trang an toàn trước khi phát hành Tier B.
- Có tải ảnh `item` hay không.
- Golden v2 cho quest, NPC, echo, weapon (QUAL-008); chọn có gộp chunk `item` không còn cần nữa vì `item` không có text.
