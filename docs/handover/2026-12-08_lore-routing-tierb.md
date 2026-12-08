# Sửa định tuyến lore, giả thuyết, tin tức và trang item/location (Tier B)

| Ngày | Người thực hiện | Nhánh / PR |
|---|---|---|
| 2026-12-08 | Claude (subagent) | `fix/lore-routing-tierb` (từ `origin/HBC`), chưa có PR |

Tham chiếu: ADV-002, ADV-003, ADV-013, KNW-001, ADR-0009. Nguồn: lượt chạy golden v2.7 dev (tierb-001/002/007, theory-001/004, meta-003). Không gọi LLM hay web trả phí; chẩn đoán bằng mã, test đơn vị và `knowledge.json` của corpus `2026.12.04-1`.

## Nguyên nhân và cách sửa

| Ca | Nguyên nhân | Sửa |
|---|---|---|
| tierb-002 | `choose_lane` thấy chữ "I" trong "Where can **I** get...", coi là xưng hô và gửi vào lane companion; không có truy xuất, model bịa địa điểm | Thêm cue "mua/lấy/kiếm/farm ở đâu", "where ... get/buy/find", "how do I unlock/farm", "location of", "vị trí", "cách lấy" (EN và VI có/không dấu) vào `lane_router`; đi trước kiểm tra xưng hô. LLM hiểu câu hỏi cũng không được kéo câu này về companion (`_asks_world`) |
| tierb-001, tierb-007 | 5.7k trang item/location là `structured` (không có chunk văn bản), bị loại khỏi `EntityLinker` (đúng, để kênh thực thể không trả rỗng), nhưng cũng không có đường nào khác tới thẻ cấu trúc của chúng; tìm kiếm vector không thấy, nên `hit_at_5` sai và abstain | `QuestionRouter` nhận ra tên (và alias tin cậy) của trang structured-only trong câu hỏi; `AdvancedRetrieval` thêm thẻ vào đầu bằng chứng và coi là đủ để trả lời khi tìm kiếm yếu, hoặc khi câu hỏi hỏi nơi lấy vật phẩm. Tìm kiếm mạnh thì bằng chứng giữ nguyên (không đổi các ca canon) |
| theory-001 | "đang đoán" không khớp cue nào ("cộng đồng đoán" phải liền nhau) | Cue mới: đoán/đồn (theo dấu, vì "đoạn" cũng gập thành "doan"), suy đoán, tin đồn, fan theory, headcanon, speculate, "người chơi/cộng đồng ... nghĩ/tin/cho rằng/bàn luận"; truy vấn web của câu giả thuyết luôn có từ "theories" để provider không xếp wiki lên trên bài diễn đàn |
| theory-004 | Có cue "giả thuyết" và `web_attempted` đúng, nhưng web không trả nguồn nào dùng được nên câu trả lời chỉ từ canon (xem câu hỏi mở) | Thêm "theories" vào truy vấn web; không đổi luồng composer |
| meta-003 | "sắp tới" gập thành "sap toi", bị `_ADDRESSING` đọc là "tôi", đi lane companion nên không có web. Ngoài ra không có luật nào nhận META_CURRENT, chỉ có LLM | `cues.asks_current` (cue thời gian + cue chủ đề, hoặc cue tự đủ như "patch notes"); `choose_lane` cho đi Advanced; `with_current_rule` đặt `META_CURRENT`, `web_need=required`; `search_ready` đổi "wuwa"/"ww" thành "Wuthering Waves" cho truy vấn web. oos-415/416, meta-001/002/004 đều nhận đúng |

Các cue nằm trong module mới `app/domain/services/knowledge/cues.py` (domain thuần), để `lane_router` và `understanding` cùng dùng mà không vòng import.

## Kiểm tra

- `tests/unit/knowledge/test_lore_routing.py`, `tests/unit/knowledge/test_named_cards.py` (test hồi quy mỗi lỗi); `test_advanced_web.py` sửa kỳ vọng truy vấn theory có thêm "theories".
- Chạy thử bộ router với `knowledge.json` thật: tierb-001/002/007 nhận đúng thẻ; không câu canon nào thêm thẻ khi tìm kiếm mạnh.
- `pytest tests/unit`, `make lint`, `mypy app evals` đạt.

## Cần tái nạp (re-ingest)?

Không. Dữ liệu đã có đủ: `Goldenback Frog`, `Pecok Flower`, `The Grand Library` nằm trong `knowledge.json` với trường `type`, `source1..3`, `location`. Chỉ thiếu đường truy cập, nay đã có trong mã.

## Sửa sau review

- Tin tức: bỏ các từ thời gian chung (khi nào, bao giờ, kết thúc, now, next, coming); "sự kiện" chỉ tính khi đi với từ thời gian mạnh. Luật chỉ ghi đè None/OUT_OF_CORPUS, và LORE_CANON khi LLM đã đặt `web_need` khác none.
- Giả thuyết: "đoán/đồn", dạng không dấu và "fan/người chơi ... nói/nghĩ" cần mỏ neo lore (thực thể khác Chisa, hoặc lore/cốt truyện/story/wuwa/game). Cue cụ thể (giả thuyết, theory, headcanon, speculat, giải mã, tin đồn) vẫn tự đủ.
- Nơi lấy: động từ tiếng Việt khớp trên văn bản giữ dấu; dạng không dấu chỉ khi có cặp "o dau"; "vị trí" cần "của"; tiếng Anh loại tân ngữ là người (Chisa, her, me...).
- Thẻ có tên chỉ đủ để trả lời khi câu hỏi là nơi lấy hoặc thẻ là chủ thể duy nhất (không có thực thể khác Chisa); ngược lại chỉ là ngữ cảnh.
- Router thẻ: dữ liệu không có trường loại phân biệt được item/địa điểm, nên dùng trường infobox (`source*`, `map`, `location`, `area`, `region`, `packCategory`) cộng bộ lọc tên chỉ gồm từ thông dụng.
- `search_ready` bỏ qua khi truy vấn đã có "Wuthering Waves".

## Câu hỏi mở

- theory-001/004: web được gọi nhưng không có nguồn lọt qua bộ lọc tầng. Chưa chứng minh được nguyên nhân (timeout 2,5 giây ở chế độ rộng, provider không trả bài reddit, hay snippet bị guard chặn) vì không gọi web trả phí. Cần một lượt đo có log `web_timeout`/số kết quả.
- Trang structured chỉ một từ (ví dụ "Havoc") cố ý không được nhận ra qua router, vì quá dễ trùng từ thường; muốn hỏi region/attribute một từ phải qua đường khác.
