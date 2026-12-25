# Khảo sát lần 2 và refactor evals, ingestion, Alembic, auth: tổng kết và việc còn lại

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-25 |
| Người thực hiện | Claude (điều phối, review), các agent Sonnet (code), một agent Opus (khảo sát) |
| Nhánh | `chore/second-wave-closeout` (báo cáo này, baseline ratchet, knowledge-map) |
| PR | #193, #194 (harness), #195 (khảo sát), #196–#218 (đã merge vào HBC) |
| Khảo sát | [docs/reviews/2026-12-25_second-survey-evals-ingestion-db-auth.md](../reviews/2026-12-25_second-survey-evals-ingestion-db-auth.md) |
| Trước đó | [2026-12-25_refactor_tong-ket-refactor.md](2026-12-25_refactor_tong-ket-refactor.md) |

## 1. Thay đổi

**Harness:**
- **#193:** bộ đo trí nhớ QUAL-008, 17 kịch bản, có kênh Private. Bộ E9 entity linking.
- **#194:** harness Agentic: runner, metrics, gate fail closed.

**Đợt 1, giữ nguyên hành vi:**

| PR | Nội dung |
|---|---|
| #197 | Ghi báo cáo dùng chung `evals/reporting.py`, `evals/schema.py` |
| #200 | Một module chi phí `evals/cost.py`, `evals/gateway.py` |
| #201 | `HttpChatV2Target.send_turn` công khai |
| #203 | Fake dùng chung `tests/support/eval_fakes.py` |
| #198 | `app/infrastructure/ingestion/files.py` (ghi nguyên tử), CLI `wiki_sync` gọn hơn |
| #196 | Dòng `Reversibility:` cho mọi revision |
| #199 | Dọn auth |

**Đợt 2, đổi hành vi, chủ dự án duyệt, mỗi PR có test viết trước:**

| PR | Nội dung |
|---|---|
| #213, #216 | Gate golden, memory, E9 fail closed, lệnh thoát mã 6. Mẫu nhỏ hiện `advisory (n=...)`, không còn chữ "pass" |
| #211, #216 | `--max-usd` mặc định 0,50 USD cho `judge`, `persona`, `translate_queries`, `evals run`. Adapter DeepSeek nhận model qua tham số |
| #202 | Member là mọi principal không phải khách vãng lai web. Người dùng Discord bật lại và quản lý được trí nhớ qua v2 |
| #205 | `sub` và `tenant_id` của workload phải là ID Discord dạng số. Lệnh admin cả guild ký `sub=0` |
| #206 | Đăng ký, gửi lại email xác minh và quên mật khẩu trả 503 khi Redis sập |
| #204 | Quét an toàn báo đủ mọi luật. Đọc gold kiểm checksum, artifact có `schema_version` |

**Đợt 3 (schema và xoá):**

| PR | Nội dung |
|---|---|
| #209, #216 | Xoá bộ ngoại lệ an toàn theo mảnh, `inspect`, `CorpusSafetyDecision` |
| #210 | Revision `2034836386be`: xoá `discord_interactions.user_message`/`assistant_message`, thêm index `guild_id` |
| #212 | Test chạy ngược rồi chạy lại mọi revision không thuộc loại `restore-only` trên Postgres (CI) |
| #214 | Revision `5ae9214cd240`: bỏ vòng đời corpus release, 3 bảng `corpus_releases*` và 5 route admin release. ADR-0002 có ghi chú |
| #215 | 67 cột trong 29 bảng mang `info={"pii": True}`. `tests/unit/test_pii_column_coverage.py` |
| #218 | `/clear` cá nhân xoá tên Discord. `setup_by_user_id` về rỗng. `ingestion_sources` thay tham chiếu bằng `ERASED_SUBJECT` |

**SRS:**
- 2.8.4 (#208): IAM-004, IAM-009, MEM-001, MEM-007, MEM-008, ING-006, ING-007, ING-008, SEC-RAG-001.
- 2.8.5 (#217): chọn và lùi phiên bản corpus bằng `KNOWLEDGE_CORPUS_VERSION`.

**PR này:**
- Hạ baseline độ phức tạp từ 41 còn 39.
- Thêm vào knowledge-map mục 17 một dòng trỏ tới báo cáo này.

## 2. Quyết định của chủ dự án (25/12)

**Câu trả lời cho 9 câu hỏi của khảo sát:**

| Câu | Quyết định |
|---|---|
| Q1 | Gate fail closed |
| Q2 | Trần chi phí 0,50 USD |
| Q3 | Member là "không phải khách" |
| Q4 | ID dạng số; throttle email từ chối khi Redis sập |
| Q5 | Xoá bộ ngoại lệ theo mảnh |
| Q6 | Xoá hai cột Discord |
| Q7 | Bỏ vòng đời release, gỡ luôn 5 route admin |
| Q8 | Đánh dấu PII kèm test |
| Q9 | Xoá cài đặt ở guild thì **mọi phạm vi về mặc định bật** |

**Các quyết định khác:**
- Giữ việc kiểm checksum gold mỗi lần đọc (ING-007).
- Khi xoá người dùng, các bảng audit (`admin_audit_events`, `ingestion_source_audit_events`, `erasure_jobs`) được giữ lại.
- Hash mật khẩu, hash token và CSRF, secret TOTP, digest mã khôi phục không bao giờ được xuất.

## 3. Sự cố

**#203 và #205 vỡ nhau về ngữ nghĩa:**
- **Lỗi:** #203 xoá helper `_sse`, còn #205 lại thêm một test dùng nó. CI của từng PR đều xanh, nhưng sau khi merge, `HBC` có test lỗi `NameError` và một lỗi `F821`.
- **Sửa:** #207.
- **Cách làm từ đó:** khi nhiều PR cùng đụng một vùng, ghép thử tất cả rồi chạy `tests/unit` trước khi merge.

## 4. Kiểm tra

- **Ghép thử trước khi merge:**
  - #209, #210, #211, #213 cùng lúc: 3822 test xanh;
  - #214, #215, #216 cùng lúc: 3827 test xanh, 12 xfail cố ý.
  - mypy toàn bộ cây sạch.
- **CI:** mọi PR đủ 8 job xanh, gồm `isolated-verification`. Test chạy ngược và chạy lại migration chạy trên `HBC` sau #212.
- **Lệnh eval:** chỉ chạy dry-run hoặc ước tính chi phí, không có lượt nào trả phí.

## 5. Chưa kiểm tra

- Bộ trí nhớ QUAL-008 chưa từng chạy với server thật.
- E9 chưa chạy phần truy hồi trên Qdrant thật. `StagedRetriever` chưa có test.
- Downgrade của `2034836386be` và `5ae9214cd240` mới chạy trên CI, chưa chạy trên database thật.

## 6. Triển khai bản này

1. **Backup database có kiểm chứng.** Migration xoá nội dung tin nhắn Discord cũ và 3 bảng `corpus_releases*`. Không lấy lại được.
2. **Chạy `alembic upgrade head`.** Index `guild_id` không tạo `CONCURRENTLY`, nên bảng bị khoá ngắn.
3. **Triển khai Core trước, bot ngay sau.**
   - Bot cũ ký `sub` không phải số khi xoá cả guild, nên sẽ bị 401 (#205).
   - #218 cần Core mới thì bot mới thấy trạng thái `pending_retry`.
   - Lỗ hổng tên Discord và `setup_by_user_id` chỉ hết khi bot mới đã chạy.
4. **Lùi phiên bản corpus:** đặt lại `KNOWLEDGE_CORPUS_VERSION` cũ rồi khởi động lại.

## 7. Việc còn lại và đề xuất

### Quyền riêng tư (cần chủ dự án duyệt thiết kế)

- **P-1. Xoá tài khoản web:** chưa có. Không gì xoá các bảng `accounts`, `account_identities`, `account_tokens`, `auth_sessions`, `admin_mfa_factors`, `admin_recovery_codes`, `admin_sessions`, `role_assignments` (xfail trong `test_pii_column_coverage.py`).
- **P-2. Xuất dữ liệu (`data:export_self`):** SRS phụ lục A có nhưng chưa làm. Khi làm, trỏ test PII vào danh sách cột của chức năng xuất.
- **P-3.** `lore_parents.access_subject_id` và payload Qdrant tương ứng của nguồn riêng tư chưa được đánh dấu PII và chưa bị xoá. **Đề xuất:** gộp vào P-1.
- **P-4.** Lệnh admin xoá cả guild (`scope:all`, `nuke`) vẫn để lại `guild_settings.setup_by_user_id`.
- **P-5.** Curator web sau khi `/clear` mất quyền xem nguồn của chính mình; chỉ quyền `:any` còn thấy. Cần quyết định: `/clear` có phải là xoá người dùng không, hay cần một lệnh xoá tài khoản riêng (P-1).
- **P-6.** Cột `discord_users.last_cleared_at` không còn được ghi. **Đề xuất:** xoá bằng một revision.
- **P-7.** Ký ức community mà đường v1 lưu theo UUID của bot không còn khớp với `/clear` cá nhân. Lệnh xoá cả guild vẫn xoá được. Việc này hết khi gỡ v1.

### Đo lường (tốn phí, chờ duyệt)

- **M-1. Thử Agentic có phí:**
  - Lệnh: `venv/Scripts/python.exe -m evals agentic --base-url http://localhost:8000 --limit 3 --judge --max-usd 0.10`, khoảng 0,07 USD.
  - Cần một tài khoản Chía-con hoặc Admin đã tắt trí nhớ, và `ACCOUNT_ACCESS_TOKEN_MINUTES=60`.
  - Chủ dự án còn phải xác nhận nhãn của 28 câu và ngưỡng tạm `ASK_USER_RECALL_FLOOR = 0.80`.
- **M-2. Chạy đủ golden:** ước tính 2,15 USD vì mỗi lượt HTTP bị tính bằng trần 0,01 USD, nên cần `--max-usd` khoảng 2,5.
  - **Đề xuất:** cho API v2 trả số token thật của mỗi lượt, để eval tính đúng chi phí thay vì tính theo trần.
- **M-3. Chạy thật một lần:** bộ trí nhớ QUAL-008 với server thật, và phần truy hồi của E9 trên Qdrant thật.
- **M-4. Bộ dữ liệu quá nhỏ để chặn:** gate trí nhớ có tối đa 34 probe, gate golden theo từng nhóm đều dưới 50 câu, nên chưa gate nào trong số đó chặn được. **Đề xuất:** mở rộng bộ dữ liệu đến cỡ mẫu `MIN_BLOCKING_SAMPLE`.

### Code (không cần duyệt, làm khi rảnh)

- **C-1. `VectorStage.load` đọc knowledge muộn:** bước này chỉ đọc, tức chỉ kiểm, file knowledge sau khi đã upsert staging. Nên kiểm trước. Cổng dữ liệu cũng chỉ đọc manifest.
- **C-2. Chưa tiêm auth hết:** `security.py`, `rate_limiter.py` và composition root vẫn dùng singleton authenticator và đọc thẳng `settings` (S2-047 mới làm một phần).
- **C-3. Tài liệu migration:**
  - Ghi chú trong `upgrade()` của `3b24b1dd93b3` sai về `affection_logs` và `emotional_states`.
  - `docs/ingestion/design.md` §6.9 vẫn mô tả tự publish và rollback; ghi chú ADR-0002 đã thay nội dung đó.
- **C-4. Gold cũ đọc không được:** `2026.11.02-1` đến `-3` thiếu `entities` và file knowledge. Có từ trước, không ảnh hưởng corpus đang dùng.
- **C-5. Gọi có trần không thử lại:** `judge`, `persona score` và `translate_queries` giờ chỉ gọi một lần, nên lỗi tạm thời thành case lỗi. Report của golden v2.4 đến v2.6 cần `--dataset` trỏ về dataset cũ.
- **C-6. Hoãn từ khảo sát lần 2:**
  - S2-045, S2-049: chỉ là tài liệu.
  - S2-018, S2-019c: làm cùng việc gỡ cờ v1.

### Từ đợt refactor đầu (vẫn mở)

- R-007: generator lồng chỉ được đóng khi bộ thu gom rác chạy, nếu client đóng stream giữa lúc `yield`.
- Hoãn: R-061, R-055 (BL-004), R-069, R-059.
- Gỡ v1 (V-01…V-13) sau khoảng một tuần chạy ổn.
- Mở rộng dần mypy strict theo module. `llm_gateway.py` chỉ còn cách ngưỡng kích thước 4 dòng.
