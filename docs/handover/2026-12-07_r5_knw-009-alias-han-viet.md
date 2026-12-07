# Alias Hán-Việt cho entity linking (KNW-009)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-07 |
| Người thực hiện | Claude (subagent) |
| Nhánh / PR | `feat/knw-009-han-viet-aliases`, chưa có PR, chưa push |

## Thay đổi

- `scripts/build_han_viet_map.py` dựng bảng chữ Hán sang âm Hán-Việt từ trường `kVietnamese` của Unihan, chỉ cho các chữ có trong tên tiếng Trung của corpus (1344 chữ). Đọc thẳng member `Unihan_Readings.txt` trong zip, không giải nén. Kết quả: `app/domain/ingestion/han_viet_data.py` (Unicode 18.0.0, SHA256 của zip ghi ở đầu file, kèm ghi công Unicode License v3).
- `app/domain/ingestion/han_viet.py`: `han_viet_reading(name)` đọc nguyên tên hoặc không đọc gì.
- `build_knowledge` sinh alias `kind="han_viet"`, `confidence="unverified"` từ tên `Chinese (T)` rồi `Chinese (S)` trong bảng Other Languages. `evidence` giữ ngôn ngữ và tên gốc. Lưu qua `kb_aliases` sẵn có, không cần migration.
- `EntityLinker.from_knowledge(..., use_han_viet=False)`: mặc định bỏ qua. Bật bằng `ENTITY_LINK_HAN_VIET=true` (runtime v2 và `evals/retrieval.py`). Khớp dùng `fold_for_matching` như mọi alias khác nên "hac hai" và "Hắc Hải" đều khớp.

## Quyết định

- Chữ đa âm (nhiều reading trong Unihan) bị bỏ khỏi bảng; tên chứa chữ không có trong bảng bị bỏ cả tên. Chọn thiếu hơn đoán.
- Tên dưới 2 âm tiết bị bỏ (một âm như "thiên" là từ tiếng Việt thường).
- Âm trùng giữa hai trang khác nhau không sinh alias nào; trang con dùng tên trang gốc để khỏi nhân bản.
- Khi trùng tên thật hoặc alias `high`, tên thật thắng (alias Hán-Việt được thêm sau cùng; `setdefault`).
- Chỉ lấy khối CJK Unified cơ bản (U+4E00 đến U+9FFF) vì các khối mở rộng của `kVietnamese` hầu hết là chữ Nôm.

## Giới hạn chất lượng đã biết

`kVietnamese` không phải từ điển Hán-Việt thuần: có chữ trả âm Nôm (鐘 ra "chuông", không phải "chung"; 岸 ra "ngàn", không phải "ngạn"), nhiều chữ thiếu (鳴, 钟 giản thể). Trên corpus hiện tại: 2491/6360 tên `Chinese (T)` và 1045/6440 tên `Chinese (S)` đọc được trọn vẹn, nhưng một phần đọc ra âm Nôm. Vì vậy alias giữ cờ `unverified` và mặc định tắt, đúng yêu cầu E9 phải có eval.

## Kiểm tra

- `tests/unit/ingestion/test_han_viet.py` (mới) cùng `test_entity_linking.py`, `test_knowledge.py`, `tests/unit/knowledge`: 141 passed.
- ruff check các file đã sửa, `lint-imports` (5 contract kept), mypy `han_viet.py`, `knowledge.py`, `entity_linking.py`: sạch.

## Chưa kiểm tra

- Chưa dựng lại corpus, chưa chạy eval entity linking có/không alias. Chưa đo tỉ lệ nhầm lẫn thật.

## Việc còn lại (để bật)

1. Dựng lại gold knowledge cho một version corpus mới bằng lệnh build knowledge sẵn có của ingestion (không cần embed lại vì alias chỉ nằm ở bảng `kb_aliases`; không đổi chunk).
2. Nạp lại `kb_aliases` cho version đó vào Postgres.
3. Chạy eval entity linking hai lần: `ENTITY_LINK_HAN_VIET=false` và `true`; so theo từng case (E9).
4. Chỉ khi không tăng nhầm lẫn mới đặt `ENTITY_LINK_HAN_VIET=true` ở runtime. Có thể thêm bước curator duyệt từng alias, hoặc bảng ghi đè cho các chữ trả âm Nôm.
5. Khi corpus có thêm chữ Hán mới (Tier B), chạy lại: `python -I scripts/build_han_viet_map.py --unihan-zip <Unihan.zip> --silver data/ingestion/silver`.
