# Inference service lỗi thì lượt chat suy giảm thay vì thất bại

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/inference-degrade` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | REL-005, ADV-006, ADV-009, STD-OBS-005, MON-013 |

## 1. Thay đổi

- **Lỗi miền mới** `EmbeddingUnavailableError` (`app/domain/interfaces/embedding_provider.py`). `EmbeddingGenerationError` của hạ tầng nay kế thừa nó, nên mọi lỗi mạng của `InferenceEmbeddingClient` (`ReadError`, `ConnectError`, timeout, 5xx) tới tầng miền đúng một kiểu, không import ngược hạ tầng. Thân phản hồi không phải JSON cũng được ánh xạ (embed và rerank).
- **Tìm lore** (`LoreSearchService`): embedding lỗi thì vector rỗng, ghi `embedding_unavailable` vào `degraded`. `QdrantLoreIndex` gặp vector rỗng chỉ chạy kênh lexical (bỏ các kênh dense), nên truy hồi là sparse-only thay vì lỗi 500.
- **Tìm thoại** (`DialogueSearch`): cùng cách, sparse-only.
- **Trí nhớ cá nhân** (`PostgresPersonalContext`): embedding lỗi thì bỏ phần nhớ lại, ghi `memory_embedding_unavailable`; `recall` trả rỗng. Core memory vẫn dùng.
- **Reranker**: đã suy giảm sẵn (giữ thứ tự RRF, `rerank_skipped`); chỉ bổ sung ánh xạ thân JSON hỏng thành `RerankerUnavailableError`.
- **Log**: `ChatTurnService._record` ghi đúng một `warning` mỗi lượt khi có `degraded`, chỉ mã lý do và lane, không có nội dung. Mã `degraded` đi tiếp vào bản ghi lượt và span `degraded` như trước.

## 2. Quyết định

- Dùng danh sách `degraded` sẵn có thay vì metric mới: nó đã nối tới span, bản ghi lượt và thông báo ADV-009. Counter `chisa.rerank.fallbacks` trong SRS chưa có trong code, không thêm ở đây.
- Kế thừa thay vì bọc lại lỗi: giữ nguyên chỗ `main.py` và inference service bắt `EmbeddingGenerationError`.
- Gói context vẫn bắt mọi lỗi embedding như cũ (`packer_embedding_failed`).

## 3. Kiểm tra

- Test mới: client (ReadError và thân hỏng cho embed và rerank), `LoreSearchService` (sparse-only, cùng lúc mất embedding và reranker), `DialogueSearch`, kênh Qdrant với vector rỗng, trí nhớ cá nhân.
- `tests/unit`: 2530 đạt; `make lint` (Ruff changed-lines, ratchet, import-linter 5 hợp đồng) và mypy trên file đổi đạt.
- `make test` đủ có 2 fail và 25 error ở `tests/test_health.py` và test e2e cần Redis, Qdrant sống (không liên quan, môi trường).

## 4. Chưa kiểm tra

- Chưa thử với inference service thật bị tắt giữa lượt, và chưa kiểm tra Qdrant thật chỉ với một prefetch lexical (kiểm tra bằng test cấu hình kênh).
- Chưa chạy `make test-isolated`.

## 5. Việc còn lại

- Thêm counter metric cho embedding fallback nếu Sếp muốn cảnh báo riêng (hiện chỉ có `degraded`).
