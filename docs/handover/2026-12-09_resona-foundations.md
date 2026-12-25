# Nền tảng RESONA v2: cột quan hệ, counter nhãn, kiểm tra số hữu hạn, SRS 2.7.0

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Sonnet 5.5) |
| Nhánh / PR | `feat/resona-foundations` (từ `HBC` 43cab99), chưa có PR, chưa push |
| Yêu cầu | EMO-001, EMO-002, EMO-008, EMO-009, PER-006, CON-001, STD-AI-005, MON-011, MON-013 |
| Thiết kế | [resona-v2-design.md](../research/resona-v2-design.md) mục 4.4, 4.8, 6, 7 (P0.4, P1.3, P2.1) |

## 1. Thay đổi

- **P2.1, 7 cột mới của `emotion_state`** (migration `c91e4b7a2d63`, có downgrade): `trust_peak`, `attachment_peak`, `bond_bucket_trust`, `bond_bucket_attachment`, `negative_ratio`, `mood_valence`, `last_directive`. Hàng có sẵn lấy trust và attachment hiện tại làm đỉnh, nên sàn vắng mặt không cao hơn mức người dùng đã đạt. Chưa có mã nào ghi các cột này ngoài repository.
  - `EmotionState` (entity) có thêm 7 trường; `EmotionMutation` có thêm 7 trường. Đỉnh là giá trị ứng viên, repository áp bằng `GREATEST` nên đỉnh chỉ tăng; bucket, tỷ lệ âm và mood là delta cộng, kẹp về [0,1] hoặc [-1,1]; `last_directive` ghi đè khi khác `None`. `apply_mutation` vẫn là một câu `UPDATE` nguyên tử.
- **P0.4, counter nhãn cảm xúc:** `chisa.resona.sentiment.label{field,value}` và `chisa.resona.sentiment.invalid{field}`, phát trong `PostgresTurnCommit.commit` đúng lúc lượt được lưu (không phát khi mất race idempotency). Logic nằm ở `app/domain/services/sentiment_telemetry.py`. Nhãn lạ, sai kiểu hoặc `intensity`/`variance` không hữu hạn đếm vào `invalid`, không mang giá trị. Exporter OTel gộp giá trị ngoài allowlist thành `other`. Catalog SRS §13.4 đã thêm hai dòng và hai nhãn `field`, `value`.
- **P1.3, từ chối số không hữu hạn:** `validate_structured_output` báo lỗi với NaN, Infinity, -Infinity (literal mà `json.loads` chấp nhận), kể cả khi schema không có `minimum`/`maximum`. Dạng chuỗi `"NaN"` vốn đã bị chặn vì sai kiểu `number`.
- **SRS 2.7.0:** EMO-001 và EMO-002 viết lại, thêm EMO-008 (nhịp gắn bó) và EMO-009 (decay khi đọc), PER-006 tách ranh giới cố định và thân mật, CON-001 ghi ngoại lệ có duyệt, sơ đồ 3.5.12, lịch sử thay đổi. **EMO-006 không đụng** (việc của lô khác).
- **ADR-0010** "Ranh giới persona linh động theo cảm xúc": bậc K0–K3 do code chọn, không cổng chính sách, giới hạn tuyệt đối ở mọi bậc, rủi ro còn lại đã ghi.

## 2. Quyết định

- Tên counter dùng tiền tố `chisa.resona.sentiment.*` thay vì `resona.sentiment.*` trong thiết kế, để theo quy tắc đặt tên §13.4 (`chisa.<miền>.<tên>`) và các counter hiện có.
- Mặc định cột đỉnh ở mô hình ORM là `trust_peak = 0.50`, `attachment_peak = 0.00`, khớp trạng thái khởi tạo; migration không để lại `server_default` (cùng quy ước với `b28e5c7d02a4`).
- Nhãn đo hiện chỉ gồm `reaction` và `user_stance` (hai enum đang dùng). Khi schema v2 (`user_act`, `strength`) vào code, thêm hai trường đó vào `LABEL_VALUES_BY_FIELD`; allowlist của exporter tự theo.
- Không sửa `persona_v2.py`, `state_manager.py`, `safety_boundaries.py`: phần thi hành ranh giới K0–K3 thuộc lô sau.

## 3. Sự cố

- `tests/unit/test_db01_schema_ownership.py` mã hoá head Alembic cứng; đã cập nhật sang `c91e4b7a2d63`.
- Chạy hai test tích hợp liên tiếp trong cùng process trên Windows báo `Event loop is closed` (engine toàn cục gắn với event loop đầu). Test cũ `test_rel07_turn_commit.py` cũng bị; chạy từng test riêng thì qua.

## 4. Kiểm tra

- Test mới: `tests/unit/test_sentiment_telemetry.py` (5), `tests/unit/security/test_structured_output_finite_numbers.py` (9), `tests/integration/test_resona_relationship_columns.py` (2).
- Migration: trên database tạm trong Postgres dev (đã xoá sau khi chạy): `upgrade head`, `alembic check` ("No new upgrade operations detected"), `downgrade -1`, `upgrade head` lại; hàng có sẵn (trust 0,8, attachment 0,4) có đỉnh 0,8 và 0,4 sau nâng cấp.
- Test tích hợp mới chạy riêng từng test với database tạm đã migrate: qua.
- `make lint` (ruff dòng thay đổi, nợ lint, import-linter 5 hợp đồng), mypy trên các file nguồn đã sửa: sạch.

## 5. Chưa kiểm tra

- Chưa chạy `make test-isolated`.
- `tests/test_health.py` (hai test) và các test gốc cần Qdrant, Redis, inference thật báo lỗi kết nối trong môi trường này; không liên quan thay đổi.

## 6. Việc còn lại

- P2.2 trở đi: module quan hệ thuần domain, tầng mood, appraisal, chỉ thị quan hệ mới (P4.1), guard nhận bậc K (ADR-0010).
- Câu chữ K0–K3 và ngưỡng cần duyệt cuối khi hiện thực (STD-AI-003).
