# Trích dẫn v2: phần backend (GRD-001, GRD-005, ADV-013)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-08 |
| Người thực hiện | Claude (subagent) |
| Nhánh / PR | `feat/cit-backend` (nhánh từ `feat/citations-v2`), chưa có PR |
| Thiết kế | [citations-v2.md](../design/citations-v2.md), mục 3.1, 3.2, 5, 6 |

## Thay đổi

- **Cờ `CHAT_CITATIONS_V2`** (mặc định tắt) điều khiển toàn bộ phần dưới. Cờ tắt thì hành vi cũ giữ nguyên.
- **Đánh số `[n]` ở server.**
  - `BilingualOutputAssembler(numbered=True)` chèn ` [n]` vào cuối mỗi câu claim, trước dấu câu cuối. Câu mở đầu và câu kết không có số.
  - Số đánh theo thứ tự trích dẫn đầu tiên, liên tục từ 1, cùng nguồn thì dùng lại số.
  - Câu trả lời trích nguyên văn (extractive) cũng có số theo từng đoạn trích.
  - Logic chèn nằm trong `guardrails/citation_markers.py`.
- **`CitationSnapshot`** thêm trường tuỳ chọn `index`, `title`, `url`, `section`, `tier`, `image`; trường cũ giữ nguyên nên lịch sử cũ vẫn đọc được. Tầng lấy từ collection: `lore_dialogue` là `dialogue`, `kb_*` là `structured`, còn lại là `canon`.
- **Ảnh thực thể.** `AdvancedTurnService` gắn `image` cho citation thuộc `kb_entities` bằng `EntityImageService.for_entity`.
- **Nguồn web có cấu trúc.** Cờ bật thì nguồn web thành phần tử của `citations` (`source_kind="web"`, không trích đoạn, `index` tiếp sau các nguồn đã trích) và không còn khối "Nguồn trên mạng" trong văn bản. Vẫn bỏ qua khi từ chối hoặc abstain.
- **Tầng domain web.** Cấu hình mới `ADV_WEB_OFFICIAL_DOMAINS`, `ADV_WEB_WIKI_DOMAINS`, `ADV_WEB_COMMUNITY_SOURCES`; `WebSource.tier` nhận `web_official`, `web_wiki`, `community`. Nguồn cộng đồng khai theo `host/tiền-tố-đường-dẫn`, lọc theo từng đoạn đường dẫn, không phân biệt hoa thường.

## Quyết định

- Nếu `ADV_WEB_ALLOWED_DOMAINS` bị đổi khỏi mặc định thì nó thay hai danh sách tầng host: các host trong đó là tầng wiki, trừ host trùng danh sách chính thức.
- Nội dung cộng đồng trong khối web không tin cậy có nhãn `[community post, unverified]`. Mặc định danh sách cộng đồng rỗng và không đổi chính sách định tuyến (KNW-008).
- `lore_answer_cache` thuộc luồng v1 và không dùng `CitationSnapshot`, nên không đổi. Thread store lưu citation dạng dict qua `asdict` nên các trường mới tự đi theo.
- OpenAPI không mô tả cấu trúc phần tử `citations` (chỉ `object`), nên `docs/api/openapi.json` không đổi.
- Provider tìm kiếm hiện không nhận `include_domains`; việc lọc theo host và tiền tố vẫn là hậu lọc trong `WebContext`.

## Kiểm tra

- `tests/unit/security/test_citation_markers.py` và `tests/unit/knowledge/test_citations_v2.py` (24 test) đều qua: thứ tự và dùng lại số, vị trí dấu câu, extractive, cờ tắt, tính liên tục của `[n]`, round trip snapshot, nguồn web thành citation, lọc tiền tố cộng đồng, allowlist cũ, ảnh chỉ cho thực thể.
- `make test`: 2283 qua; 2 test `tests/test_health.py` và các test cần dịch vụ ngoài lỗi do môi trường (event loop, thiếu Qdrant/Postgres), không liên quan thay đổi này.
- `make lint`: ruff changed-lines, debt ratchet (giảm từ 1890 xuống 1886) và import-linter đều qua.

## Chưa kiểm tra

- `make openapi-check` không chạy được trong worktree vì thiếu biến môi trường bắt buộc của settings.
- Chưa chạy với Tavily và Qdrant thật.
- URL ảnh ký có hạn dùng được lưu trong citation; lịch sử cũ có thể hết hạn link ảnh.

## Việc còn lại

- Frontend và Discord đọc các trường mới và hiển thị nguồn web từ `citations`.
- Truyền `include_domains` xuống provider nếu cần giảm lượng kết quả bị lọc bỏ.
- Chính sách dùng nguồn cộng đồng cho lore vẫn chờ chủ dự án duyệt (ADR-0009).
