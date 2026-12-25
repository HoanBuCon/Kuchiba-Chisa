# Thiết kế: xoá tài khoản web, xuất dữ liệu và các lỗ hổng dữ liệu cá nhân còn lại (P-1…P-7)

Trạng thái: **đề xuất, chờ chủ dự án duyệt** (mục 8). Chưa sửa code, chưa sửa SRS.
Nguồn việc: [bàn giao khảo sát lần 2, mục 7](../handover/2026-12-25_refactor_khao-sat-lan-2.md).
Đối chiếu code trên `HBC` tại `e744f66` (26/12/2026). Mọi trích dẫn `file:dòng` theo commit đó.

## 1. Bối cảnh và yêu cầu SRS liên quan

| Mã | Nội dung (tóm tắt) | Dòng trong [SRS](../SRS_Chisa_v2_Advanced_Agentic_RAG.md) |
|---|---|---|
| SEC-DATA-002 | Erasure phủ Postgres, Redis, Qdrant, ảnh, checkpoint, summary, core memory, facts, trace | 1181 |
| SEC-DATA-003 | Retention: audit Admin ≥ 1 năm; checkpoint 7 ngày | 1182 |
| SEC-DATA-004 | Backup mã hoá, RPO ≤ 24 giờ | 1183 |
| MEM-008 | Người dùng xem, sửa, xoá trí nhớ; xoá lan đến Qdrant/Postgres/cache | 1047 |
| IAM-003 | Thu hồi có hiệu lực ≤ 60 giây qua `authz_ver` | 891 |
| IAM-006 | Không huỷ được phương thức đăng nhập cuối | 894 |
| IAM-009 | Danh tính Discord chỉ giải về tài khoản qua liên kết OAuth | 897 |
| IAM-010 | Trạng thái `active`, `suspended`, `deleted` (đang xoá) | 898 |
| SEC-ADM-006 | Step-up MFA ≤ 5 phút cho thao tác Admin nhạy cảm | 1146 |
| SEC-ADM-011 | Truy cập dữ liệu người dùng chỉ qua luồng xuất/xoá do chính họ yêu cầu | 1151 |
| MON-013 | Telemetry không chứa nội dung, email, token | 1676 |
| STD-DATA-004 | Cột PII đánh dấu trong model và nằm trong workflow xoá | 1782 |
| STD-DATA-006 | Mọi key Redis có TTL, không PII trong key | 1784 |
| Phụ lục A | `data:export_self`, `data:erase_self`: member, Chía-con, Admin; khách chỉ "xoá thread" | 1940 |

**Hiện trạng code (đã kiểm):**

- Xoá ký ức có sẵn và đồng bộ: `ClearUserMemoryUseCase` (`app/application/usecases/clear_user_memory.py:51-116`) xoá Redis, Qdrant `memories`/`image_memories`, ảnh v1, thread, core memory, facts, memory text, dòng `users` (kéo theo cascade), và ghi `erasure_jobs` bằng `subject_hash` (SHA-256 của owner). Nó cũng gọi `forget_source_references` (dòng 94), tức là `/clear` đang được coi là xoá người dùng (#218).
- Job bền có sẵn: `durable_background_jobs` có `available_at` (`app/infrastructure/database/models/background_job.py:47`), retry, dead-letter. Mẫu xoá theo guild (`request_guild_clear.py:28-72`, `guild_clear_handler.py:42-68`) dùng một dòng `users` hệ thống làm chủ job (`guild_clear_jobs.py:39-45`), vì `principal_id` có FK `ON DELETE CASCADE` sang `users` (`background_job.py:37-42`).
- Tài khoản: `accounts.is_active` là cách duy nhất biểu diễn trạng thái; `_status_of` coi `is_active=false` là `suspended` (`authz_repository.py:121-123`). Enum đã có `AccountStatus.DELETED` (`app/domain/models/rbac.py:31-34`) nhưng không có cột nào sinh ra nó. `effective_permissions` trả rỗng cho mọi trạng thái khác `active` (`rbac.py:166-176`).
- Mọi bảng định danh có FK `accounts.id ON DELETE CASCADE`: `account_identities`, `account_tokens`, `auth_sessions`, `admin_mfa_factors`, `admin_recovery_codes`, `admin_sessions`, `admin_step_ups`, `role_assignments`. Xoá một dòng `accounts` là đủ cho cả 8 bảng trong `KNOWN_GAPS` (`tests/unit/test_pii_column_coverage.py:55-64`).
- Ngoại lệ: `role_assignments.granted_by`/`revoked_by` ở **dòng của người khác** vẫn giữ ID của Admin đã cấp; cascade không chạm tới.
- `refresh` xoay token trên **cùng** dòng `auth_sessions` (`accounts.py:276-298`), nên `auth_sessions.created_at` là thời điểm đăng nhập thật. Có thể dùng nó làm "đã xác thực gần đây".
- Email: `SmtpEmailSender` và `AccountEmailDispatcher` có sẵn (`app/application/security/account_email.py:70-110`), nhưng chỉ có 4 loại thư (`app/domain/models/account.py:122`). Tắt khi `SMTP_HOST` rỗng.
- Tờ thông báo cho tester hiện ghi rằng muốn xoá tài khoản thì phải nhắn người vận hành ([PRIVACY_NOTICE_TESTERS.md](../PRIVACY_NOTICE_TESTERS.md) dòng 75).

**Phát hiện mới trong lúc khảo sát:**

- **N-1. `/clear` trên web đang hỏng.**
  - Frontend gọi `DELETE /api/v1/chat/clear/{id}` (`frontend/src/App.jsx:820`), kể cả khi `CHAT_V2` bật.
  - Route đó chỉ được gắn khi `V1_CHAT_ROUTES_MOUNTED`, mà cờ này mặc định `False` (`app/main.py:50`, `177-179`). `docs/api/openapi.json` không còn đường `/api/v1/chat/*`.
  - Kết quả: người dùng web gõ `/clear` sẽ nhận 404. Việc này liên quan trực tiếp tới P-5.
- **N-2. Checkpoint Agentic không bị xoá.**
  - Checkpoint nằm ở Redis, key theo `thread_id` (`agent_checkpoint_store.py:17-21`), TTL 7 ngày.
  - Erasure xoá thread nhưng không gọi `discard` (`agent_checkpoint_store.py:81`), nên checkpoint chỉ mất khi hết hạn.
  - SEC-DATA-002 có nêu checkpoint trong phạm vi xoá.
- **N-3. `/clear` không xoá `guild_memories`.**
  - `ClearUserMemoryUseCase` chỉ xoá `memories` và `image_memories` (`clear_user_memory.py:73-74`).
  - Khi tắt trí nhớ thì có xoá thêm `guild_memories` (`app/application/privacy/memory_policy.py:76`). Hai đường đang lệch nhau.

## 2. P-1: xoá tài khoản web

### 2.1 Nguyên tắc

1. **Một hệ erasure:** dùng lại `ClearUserMemoryUseCase` cho mọi dữ liệu ký ức, `erasure_jobs` làm bằng chứng và hàng đợi bền làm cơ chế retry. Phần mới chỉ là một use case bọc ngoài: `EraseAccountUseCase`.
2. **Ranh giới rõ ràng giữa hai lệnh** (quyết định P-5, mục 4):
   - `/clear` xoá ký ức và hội thoại.
   - Xoá tài khoản xoá ký ức, hội thoại, danh tính, quyền và tham chiếu quản trị (nguồn ingestion).
3. **Fail-closed từ lúc yêu cầu:** ngay khi người dùng gửi yêu cầu, tài khoản thành `deleted`. Không đăng nhập, không chat, không còn quyền (IAM-010). Mọi phiên bị thu hồi.
4. **Idempotent:** mỗi bước an toàn khi chạy lại. Job chạy lại chỉ làm phần còn thiếu. Dòng `accounts` bị xoá **sau cùng**, nên một lượt chạy dở vẫn còn đủ tay nắm để thử lại.

### 2.2 Luồng

```
SPA "Xoá tài khoản" ──► POST /api/v2/me/account/deletion   (bearer, Idempotency-Key)
     │  kiểm: member web (không phải khách, không phải workload)
     │  kiểm: xác thực gần đây (2.3), không giữ vai trò admin (2.6)
     ▼  một giao dịch:
     accounts.deletion_requested_at = now, deletion_ticket = uuid4()
     bump authz_ver; revoke mọi auth_sessions + admin_sessions
     enqueue ACCOUNT_ERASURE {ticket}, available_at = now + max(grace, lease)
     ──► 202 {status:"scheduled", erase_after}   + email "đã nhận yêu cầu" (nếu có email đã xác minh)
     sau commit: xoá authz snapshot cache của account (IAM-003)

worker (khi available_at tới) ──► AccountErasureJobHandler
     tra account theo deletion_ticket; không thấy hoặc ticket đã huỷ ──► xong (no-op)
     EraseAccountUseCase.execute(account_id):
       1. Redis: checkpoint các thread (N-2), state/summary (đã có), authz snapshot
       2. ClearUserMemoryUseCase(owner = str(account_id))      ← tái sử dụng nguyên vẹn
       3. Qdrant: điểm lore phạm vi `user` của chủ này (P-3)
       4. File export của account (P-2)
       5. Postgres, một giao dịch:
            ingestion_sources: forget_subject (owner/subject/approved_by → ERASED_SUBJECT),
                               nguồn access.subject = account → status `disabled`
            lore_parents: DELETE phạm vi `user` của account (P-3)
            role_assignments của người khác: granted_by/revoked_by = ERASED_SUBJECT
            DELETE accounts WHERE id = account_id  ──► cascade 8 bảng định danh
       6. erasure_jobs.finish(COMPLETED, store_results)   (subject_hash, không có ID thô)
     bước lỗi ──► erasure_jobs RETRY_REQUIRED + raise ──► hàng đợi retry (backoff)
     hết lượt ──► DEAD_LETTER ──► cảnh báo chisa-job-lag ──► Admin replay
```

- **Chủ của job:** dùng một dòng `users` hệ thống cố định, `system:account-erasure`, theo đúng mẫu `ensure_owner` của guild clear (`guild_clear_jobs.py:39-45`), `is_active=false`. Lý do: bước 2 xoá dòng `users` của người dùng, nên nếu job thuộc về chính người đó thì nó sẽ tự xoá mình qua cascade.
- **Payload chỉ chứa `deletion_ticket`** (UUID ngẫu nhiên). Sau khi xoá xong, dòng job còn lại không trỏ được tới ai. Không có account ID, email hay Discord ID trong payload.
- **`idempotency_key = account-erasure:{ticket}`:** gửi lại yêu cầu (double-click, mạng lỗi) chỉ nối vào job đang chạy. Route trả lại đúng `erase_after` cũ.
- **`max_attempts = 10`** (trần của hàng đợi), vì xoá dở mà dừng thì tệ hơn chạy thêm. Hàng đợi đã có sẵn backoff.
- **Ghi muộn từ lượt đang chạy:** `available_at` không bao giờ sớm hơn thời gian lease tối đa của worker (khoảng 5 phút), nên các job ký ức đã lấy trước đó kịp kết thúc. Job mới không thể ghi, vì trạng thái `deleted` làm `effective_permissions` rỗng (thiếu `memory:long_term`). Job ký ức còn chờ thì mất theo cascade khi dòng `users` bị xoá ở bước 2.
- **Sau khi khôi phục backup:** `erasure_jobs.subject_hash` = SHA-256 của account ID. Script đối chiếu sau restore (WP-8) băm từng `accounts.id` và xoá lại những tài khoản khớp. Cách này không cần lưu ID thô, và đóng lỗ "dữ liệu đã xoá sống lại khi restore" (SEC-DATA-004).

### 2.3 Xác thực lại

Thao tác này không đảo ngược được sau khi hết thời gian chờ, nên cần một bằng chứng mới, độc lập với access token (vì token có thể bị đánh cắp):

- **Có mật khẩu:** body gửi `current_password`, kiểm bằng `PasswordHasher.verify`, giống `change_password` (`accounts.py:245-273`).
- **Chỉ có OAuth (Google/Discord):** phiên hiện tại phải được tạo trong 10 phút gần nhất (`auth_sessions.created_at`, lấy theo `session_id` trong access token). Nếu không, server trả 401 `reauth_required` và SPA đưa người dùng qua đăng nhập OAuth lại rồi gửi lại yêu cầu.
- **Xác nhận ý định:** body có `confirm: "delete my account"` (chuỗi cố định do SPA gửi sau khi người dùng gõ email hoặc tick xác nhận). Mục đích là chặn gọi nhầm, không phải để bảo mật.
- **Step-up MFA (SEC-ADM-006) không áp dụng:** nó chỉ dành cho phiên Admin, mà tài khoản Admin bị chặn xoá (2.6).

### 2.4 Thời gian chờ và huỷ

Cấu hình `ACCOUNT_DELETION_GRACE_DAYS`, đề xuất mặc định **7**. Đặt `0` nghĩa là xoá ngay, nhưng vẫn chờ lease ở trên. Quyết định cuối ở câu hỏi Q1.

- **Trong thời gian chờ:** trạng thái là `deleted`. Đăng nhập bằng mật khẩu hoặc OAuth vẫn được **xác thực**, nhưng server không cấp phiên mà trả 409 `account_pending_deletion` kèm `cancel_token`. Token này là một dòng `account_tokens` mới với `purpose='deletion_cancel'`, dùng một lần, sống 10 phút, chỉ lưu SHA-256 như các token khác.
- **Huỷ:** gọi `POST /api/v1/auth/deletion/cancel {cancel_token}`. Server xoá `deletion_requested_at` và `deletion_ticket`, bump `authz_ver`, rồi cấp phiên mới. Job đã xếp hàng tự thành no-op vì ticket không còn khớp. Không cần sửa hàng đợi.
- **Luồng OAuth:** callback chuyển hướng về SPA bằng fragment `#auth_error=account_pending_deletion&cancel_token=…`, theo cơ chế fragment đang có (`consumeOAuthRedirect`). Token không đi qua query string.
- **Không có email "huỷ bằng link":** tài khoản Discord không có email đã xác minh sẽ không dùng được cách đó. Một cách huỷ duy nhất (đăng nhập lại) đơn giản hơn và chịu được việc mất email.

### 2.5 Giữ lại gì

Giữ lại theo quyết định đã chốt:

| Dữ liệu | Lý do |
|---|---|
| `admin_audit_events` | Append-only, hash chain; DB không cho UPDATE/DELETE (SEC-ADM-007) |
| `ingestion_source_audit_events` | Audit quản trị nguồn |
| `erasure_jobs` | Bằng chứng giả danh (`subject_hash`) |
| Dòng `ingestion_sources` do người này đăng ký mà phạm vi `public`/`tenant` | Nội dung là của wiki/tenant; chỉ thay tham chiếu tới người bằng `ERASED_SUBJECT` |
| Dòng job hệ thống `ACCOUNT_ERASURE` đã xong | Payload chỉ có ticket ngẫu nhiên |

### 2.6 Bảo vệ Admin và vai trò

- **Tài khoản đang giữ vai trò `admin`:** bị từ chối, 409 `admin_role_active`. Admin chỉ cấp và thu hồi được qua CLI máy chủ (SEC-ADM-001, `app/ops/admin_role_cli.py`). Muốn xoá thì vận hành viên thu hồi bằng CLI trước. Như vậy luồng web không bao giờ xoá được Admin cuối, và không cần thêm logic "Admin cuối" vào API.
- **Chía-con:** được xoá. `role_assignments` của chính người đó mất theo cascade.
- **Admin xoá tài khoản người khác:** không làm trong v2 (SEC-ADM-011). Yêu cầu pháp lý thì vận hành viên chạy CLI `app.ops.account_erasure_cli --account-id … --reason …`. CLI này gọi đúng `EraseAccountUseCase` (grace = 0) và ghi một sự kiện `admin_audit_events` với `actor = cli_actor()` (`admin_role_cli.py:44-45`). Xem Q4.

### 2.7 Danh tính Discord đã liên kết

- Dòng `account_identities(provider='discord')` mất theo cascade. Từ lượt kế tiếp, bot coi người đó là Discord chưa liên kết: quyền giống `guest` của Discord, còn ký ức vẫn như member (IAM-009). Snapshot quyền hết hạn trong 30 giây (`rbac.py`, `SNAPSHOT_TTL_SECONDS`), nên đạt IAM-003.
- **Ký ức Discord không thuộc tài khoản.** Nó được lưu theo `discord:{guild}:{user}` và theo DM (`app/application/security/memory_subject.py:126-136`), và tồn tại cả khi chưa từng liên kết.
- Đề xuất: xoá tài khoản **không** xoá ký ức Discord. Màn hình xác nhận ghi rõ: "Ký ức trên Discord giữ nguyên; dùng `/clear` trong từng máy chủ và trong tin nhắn riêng để xoá."
- Lý do:
  - Các bảng `discord_users` và `discord_interactions` do adapter Node ghi.
  - Bất biến "giữ mapping cho tới khi Core xoá xong" nằm trong bot (`discord/src/security/guildErasure.js:101-112`, `selfErasure.js:14-23`).
  - Nếu Core tự xoá các bảng đó thì có hai nơi cùng sở hữu một vòng đời.
- Phương án lan sang Discord nằm ở Q3.

### 2.8 API (đều khai báo permission, RFC 9457, có trong `_ROUTES` của OTEL)

| Method và đường dẫn | Quyền | Kết quả |
|---|---|---|
| `POST /api/v2/me/account/deletion` | `data:erase_self`, phiên web account | 202 `{status, erase_after}`; 401 `reauth_required`; 409 `admin_role_active`; 409 `deletion_pending` (đã có yêu cầu; trả lại `erase_after`) |
| `GET /api/v2/me/account/deletion` | như trên | Không dùng được sau khi yêu cầu vì phiên đã bị thu hồi. **Bỏ**; SPA biết trạng thái qua 409 khi đăng nhập |
| `POST /api/v1/auth/deletion/cancel` | công khai, chỉ cần `cancel_token`; rate limit như login | 200 + phiên mới; 400 token sai hoặc hết hạn |
| `POST /api/v1/auth/login`, OAuth callback | như cũ | Thêm nhánh 409 `account_pending_deletion` + `cancel_token` |

Endpoint huỷ để ở `/api/v1/auth` vì toàn bộ luồng đăng nhập đang ở đó. Endpoint yêu cầu để ở `/api/v2/me/…` cạnh các route quyền riêng tư khác.

### 2.9 Giao diện web (React, `frontend/src/AccountPanels.jsx`)

- Mục "Quyền riêng tư" trong bảng tài khoản có hai nút: **Tải dữ liệu của em về** (P-2) và **Xoá tài khoản**.
- Hộp xác nhận nêu:
  - những gì bị xoá;
  - những gì giữ lại (audit, ký ức Discord);
  - ngày sẽ xoá hẳn;
  - cách huỷ (đăng nhập lại trong N ngày).
- Hộp có ô mật khẩu nếu tài khoản có mật khẩu. Nếu không, nút "Đăng nhập lại để xác nhận" chạy OAuth với `intent=reauth`.
- Gợi ý "Tải dữ liệu trước khi xoá" hiện trong cùng hộp.
- Sau khi gửi: SPA xoá phiên cục bộ và hiện trang "Đã lên lịch xoá".
- Khi đăng nhập nhận 409 `account_pending_deletion`: hiện hộp "Tài khoản đang chờ xoá vào ngày X. Huỷ xoá?".
- Lời thoại do người viết UX duyệt; không chạm persona.

### 2.10 Email

Chỉ gửi khi có email đã xác minh và SMTP bật. Thêm hai loại vào `OutboundAccountEmail.kind`:

- `deletion_scheduled`: gửi khi nhận yêu cầu. Nêu ngày xoá và cách huỷ bằng cách đăng nhập lại, không chứa link có token.
- `deletion_completed`: gửi sau khi giao dịch cuối commit. Handler giữ email trong bộ nhớ từ đầu lượt chạy. Gửi lỗi thì bỏ qua, không thử lại, vì không được lưu email để thử lại.

Hai thư này không tính vào hạn mức gửi thư hằng ngày của chính tài khoản. Chúng vẫn qua `ACCOUNT_EMAIL_DAILY_LIMIT` toàn cục.

## 3. P-2: xuất dữ liệu (`data:export_self`)

### 3.1 Quyết định thiết kế

- **Bất đồng bộ** qua hàng đợi bền, job `DATA_EXPORT`, `max_attempts=3`.
  - Lý do: lịch sử thread và snapshot trích dẫn lớn dần theo thời gian.
  - Request đồng bộ sẽ chiếm worker API (4 vCPU) và có thể vượt timeout 100 giây của Cloudflare Tunnel.
- **Không thêm bảng.** Dòng job chính là bản ghi export, theo mẫu `GuildClearJobView`:
  - id job = id export;
  - trạng thái lấy từ trạng thái job;
  - hạn tải = `completed_at + DATA_EXPORT_TTL_HOURS`;
  - `principal_id` = `memory_subject_uuid` của người dùng, nên khi xoá tài khoản thì job export mất theo cascade.
- **Lưu tạm trên đĩa:**
  - Volume mới `exports_data`, gắn `rw` ở `worker` và `ro` ở `app` (`docker-compose.yml:222-224` hiện chỉ có `uploads_data` ở `app`; `worker` chưa có volume nào).
  - File: `exports/<export_id>.zip`.
  - **Không đưa vào backup** (ghi rõ trong runbook, STD-DATA-009), vì backup giữ lâu hơn hạn tải.
- **Định dạng:** ZIP (`ZIP_DEFLATED`) gồm:
  - `manifest.json`: `schema_version`, `generated_at` ISO 8601 Z, danh sách phần kèm số dòng, danh sách cột bị loại kèm lý do lấy từ model;
  - `README.txt` tiếng Việt giải thích từng tệp;
  - mỗi phần một tệp JSON, thread thì mỗi thread một tệp `threads/<id>.json`.
- **Đọc theo trang** (keyset, 500 dòng) và ghi thẳng vào ZIP, nên RAM không phụ thuộc kích thước dữ liệu. Worker có trần 700 MB.
- **Trần kích thước:** `DATA_EXPORT_MAX_BYTES` mặc định 100 MB (chưa nén). Vượt trần thì job lỗi với mã `export_too_large`, ghi số liệu vào log không kèm nội dung, và vận hành viên xử lý tay. Với quy mô hiện tại khó chạm trần.
- **Hạn mức:** một export mỗi 24 giờ cho mỗi tài khoản. Server đếm job `DATA_EXPORT` của principal trong 24 giờ; vượt thì 429 kèm `Retry-After` (STD-API-009). Đang có job chạy thì trả lại job đó.
- **Giao file:** `GET /api/v2/me/exports/{id}/download` với bearer và kiểm chủ sở hữu, theo SEC-IAM-004. Id của người khác trả 404, như `GuildClearJobView.get`. SPA tải bằng `fetch` thành blob.
  - **Không dùng URL ký sẵn:** đường tải luôn cần phiên, nên không có link sống ngoài phiên.
  - Email `export_ready` (nếu bật) chỉ báo "đăng nhập để tải", không kèm link có token.
- **Dọn file hết hạn:** một `GuestRetentionSweeper` nữa với purger xoá file và trả số file (`guest_retention.py:62`, cách nối giống `worker.py:209-219`). Xoá tài khoản thì xoá file ngay (bước 4 ở 2.2).
- **Audit:**
  - Đây là hành động của chính người dùng, không phải của Admin, nên không ghi `admin_audit_events`.
  - Dòng job là bằng chứng.
  - Log có cấu trúc `data_export.completed` gồm id, số dòng theo phần và số byte, không kèm nội dung hay email (MON-013).

### 3.2 Nội dung: suy từ đánh dấu PII, không có danh sách song song

- Model là nơi khai báo **duy nhất**:
  - `info={"pii": True}` như hiện nay;
  - thêm `info["export"] = False` cùng `info["export_reason"]` cho cột không bao giờ xuất;
  - thêm `Table.info["export"] = "<lý do>"` cho bảng không xuất.
- Hằng `NOT_EXPORTED` trong test (`test_pii_column_coverage.py:66-74`) chuyển vào model. Test đọc từ model, còn service xuất bỏ đúng các cột đó. Không file nào chép tay lại danh sách.
- `ExportPersonalDataUseCase` gồm các **phần**. Mỗi phần là một câu `SELECT` của repository, chọn đúng dòng của người dùng.
- Cột xuất = mọi cột của bảng trừ cột có `export=False`, kể cả cột không phải PII như thời điểm hay trạng thái, để người dùng hiểu ngữ cảnh.

| Phần | Bảng (điều kiện chọn) | Loại trừ |
|---|---|---|
| Tài khoản | `accounts` (id), `account_identities`, `auth_sessions`, `account_tokens`, `role_assignments` (account_id) | `password_hash`, `token_hash` (quyết định đã chốt); `role_assignments.granted_by/revoked_by` (ID của người khác) |
| Admin (nếu có) | `admin_mfa_factors`, `admin_recovery_codes` (chỉ số lượng và thời điểm), `admin_sessions`, `admin_step_ups` | `secret_sealed`, `code_digest`, `token_hash`, `csrf_hash` (đã chốt) |
| Quyền riêng tư | `user_privacy_preferences`, `privacy_policy_audit_events`, `user_stats` (users.id = UUID owner) | — |
| Hội thoại | `threads` (owner_principal), `thread_turns`, `thread_summaries` | — |
| Trí nhớ | `core_memory`, `core_memory_consolidation`, `memory_facts`, `memory_metadata` | Vector Qdrant (dẫn xuất; nội dung đã có trong `memory_metadata.content`) |
| Cảm xúc | `emotion_state`; v1 `emotional_states`, `affection_logs` | — |
| v1 (tới R6-12) | `conversations`, `messages`, `users` | — |
| Nguồn | `ingestion_sources` (owner_id/subject_id/approved_by), `lore_parents` phạm vi `user` (P-3) | — |
| Discord (chỉ khi đã liên kết) | `discord_users`, `discord_interactions` (discord_user_id), `guild_settings` (setup_by_user_id); thread, trí nhớ và cảm xúc của mọi owner Discord suy từ `discord_users` (DM + `guild_member_key`) | — |

Không xuất cả bảng, mỗi bảng có lý do trong `Table.info`:

- `admin_audit_events`, `ingestion_source_audit_events`: hồ sơ vận hành, có ID của người khác.
- `erasure_jobs`: chỉ có hash.
- `durable_background_jobs`: hàng đợi nội bộ, payload v2 chỉ có ID.

Q5 hỏi lại điểm này.

**Dữ liệu Discord khi xuất:** Core chỉ **đọc** các bảng của adapter, như `GuildMemberRepository` đang làm (`guild_member_repository.py:19-36`). Đọc không làm đổi ai là chủ sở hữu.

**Người dùng Discord chưa liên kết:** chưa xuất được ở đợt này. Có thể làm lệnh `/export` sau (Q6).

### 3.3 API

| Method và đường dẫn | Quyền | Kết quả |
|---|---|---|
| `POST /api/v2/me/exports` | `data:export_self`, account web | 202 `{id, status}`; 429 kèm `Retry-After` |
| `GET /api/v2/me/exports` | như trên | Các export còn hạn: `id`, `status`, `created_at`, `expires_at`, `size_bytes` |
| `GET /api/v2/me/exports/{id}/download` | như trên, chủ sở hữu | `application/zip`; 404 khi không có, không thuộc mình hoặc hết hạn; 409 khi chưa xong |

`Permission` thêm `DATA_EXPORT_SELF` và `DATA_ERASE_SELF` vào `_MEMBER`, và tăng `PERMISSIONS_VERSION` lên 3 (`rbac.py:18-29`, `38`). Test ma trận vai trò–quyền đối chiếu phụ lục A.

## 4. P-3…P-7

### P-3: `lore_parents.access_subject_id` và payload Qdrant

- **Hiện trạng:**
  - Ingestion v2 chỉ ghi lore `public` (`app/application/ingestion/vector_stage.py:24`).
  - `LoreParentRepository.save_parent` (`lore_parent.py:36`) không có nơi gọi trong `app/`.
  - Nhưng registry nguồn đã cho đăng ký nguồn phạm vi `user` (`app/domain/models/ingestion_source.py:50-51`), và bộ lọc truy hồi đã đọc `access_subject_id` (`qdrant_lore.py:44-54`). Lỗ hổng chưa có dữ liệu thật, nhưng đường dẫn đã mở.
- **Sửa:**
  1. Đánh dấu `lore_parents.access_subject_id` là `pii` (model, không đổi DDL). Test bao phủ sẽ đỏ cho tới khi bước 2 xong. Đó là hành vi mong muốn.
  2. Trong bước Postgres của `EraseAccountUseCase`: `DELETE FROM lore_parents WHERE access_scope='user' AND access_subject_id=:owner`, và đổi trạng thái nguồn có `access.subject_id = owner` sang `disabled`. Nội dung riêng của một người đã xoá không còn ai đọc được, nên xoá hẳn chứ không thay bằng `ERASED_SUBJECT`.
  3. Thêm vào `IVectorStore` phương thức `delete_user_scoped_lore(subject_id)`, xoá bằng filter `access_scope='user' ∧ access_subject_id=subject` trên **mọi** collection `lore_canon__*` và `lore_dialogue__*` còn tồn tại, không chỉ alias active. Lý do: corpus cũ vẫn lùi về được bằng `KNOWLEDGE_CORPUS_VERSION`. Filter dùng payload index đã khai báo (`qdrant_provisioning.py:149`).
- **Chỉ thuộc xoá tài khoản**, không thuộc `/clear`, vì nguồn là tài sản của tài khoản curator (P-5).

### P-4: lệnh xoá cả guild để lại `guild_settings.setup_by_user_id`

- Trong `eraseGuildMembers`, nhánh `complete` (`discord/src/security/guildErasure.js:101-112`), thêm `UPDATE guild_settings SET setup_by_user_id = NULL, updated_at = NOW() WHERE discord_guild_id = $1`. Đặt cạnh hai câu `DELETE` hiện có để cùng điều kiện "Core đã xoá xong".
- Cấu hình kênh (`chisa_channel_id`, `mode`) giữ nguyên, vì đó là thiết lập của máy chủ, không phải dữ liệu cá nhân.
- **Test:** `test_guild_erasure_removes_the_adapter_tables` dùng `_adapter_cleared_columns` với cột chọn `discord_guild_id`, rồi khẳng định `guild_settings.setup_by_user_id` nằm trong tập bị xoá. Cần mở rộng hàm đó để nhận tên cột điều kiện làm tham số; hiện nó chỉ nhận cột bị xoá hoặc `core_user_id` (`test_pii_column_coverage.py:131-139`).

### P-5: curator chạy `/clear` thì mất quyền xem nguồn của mình

- **Quyết định đề xuất:** `/clear` (web và Discord) và việc tắt trí nhớ **chỉ** xoá ký ức, hội thoại và cảm xúc. Danh tính, vai trò và nguồn ingestion là dữ liệu cấp tài khoản, chỉ mất khi xoá tài khoản. Q2.
- **Sửa:**
  1. Bỏ `forget_source_references` khỏi `ClearUserMemoryUseCase` (`clear_user_memory.py:94`) và chuyển vào `EraseAccountUseCase`. Không ảnh hưởng Discord: chỉ curator web mới đăng ký được nguồn (`source_governance.py:134-136`), nên owner Discord không bao giờ sở hữu nguồn.
  2. Sửa N-1: thêm `DELETE /api/v2/me/memory` cho member web. Route gọi `ClearUserMemoryUseCase` với `owner_of(principal)`, trả 204, hoặc 202 `pending_retry` giống `/me/channel-memory` (`app/interface/api/routes/v2/memory.py:43-61`). Frontend `handleClearMemory` gọi route này thay cho v1.
  3. Sửa N-2 và N-3 trong cùng use case:
     - `delete_threads` trả về danh sách `thread_id` đã xoá, và use case gọi `checkpoint_store.discard` cho từng thread;
     - thêm `guild_memories` vào danh sách collection, để `/clear` và việc tắt trí nhớ xoá cùng một tập.
- **Hệ quả cho test bao phủ:** cột của `ingestion_sources` (và `lore_parents`) được phủ bởi đường xoá tài khoản, không còn bởi đường `/clear`. Mục 7, WP-3 mô tả cách test đọc cả hai đường.

### P-6: `discord_users.last_cleared_at` không còn được ghi

- Đã kiểm: không còn nơi nào đọc hoặc ghi cột này trong `app/`, `discord/src/`, `frontend/` hay `scripts/`. Chỉ còn khai báo ở `owned_schema.py:107` và hai migration cũ.
- Bản bot cuối cùng còn ghi cột là v2.0.0. Commit dừng ghi là `61c7e1d`, nằm sau tag v2.0.0.
- **Sửa:** một revision contract riêng, `drop discord_users.last_cleared_at`, theo mẫu `2034836386be`. Chỉ chạy sau khi mọi bot đã lên bản chứa `61c7e1d`. Bỏ cột khỏi `owned_schema.py` trong cùng PR.

### P-7: ký ức community v1 lưu theo UUID của bot không khớp `/clear` cá nhân

**Đã hết rủi ro mới, xác nhận:**

- Route v1 `/api/v1/community/chat` không được gắn (`app/main.py:50`, `177-179`; OpenAPI không có đường này), nên không còn điểm nào được ghi mới theo UUID của bot.
- Điểm cũ (nếu có trên môi trường dev từ trước 11/12) nằm trong `guild_memories`, xoá được bằng lệnh xoá cả guild (`ClearCommunityMemoryUseCase` với `scope="all"`).
- Gỡ hẳn khi làm R6-08 (P2 community) theo [kế hoạch gỡ v1](r6-v1-removal-plan.md), dòng 71: nếu bỏ tính năng thì xoá `guild_memories` theo workflow erasure, không để mồ côi.
- Không cần code riêng. Chỉ ghi vào handover khi đóng P-7.

## 5. Thay đổi schema (Alembic)

Theo [DATABASE_MIGRATIONS.md](../DATABASE_MIGRATIONS.md): mỗi revision có dòng `Reversibility:` và thay đổi phá vỡ thì đi theo expand → contract (STD-DATA-001).

| Revision | Nội dung | Reversibility |
|---|---|---|
| R-A (expand) | `accounts` thêm `deletion_requested_at timestamptz NULL` và `deletion_ticket uuid NULL UNIQUE`; check constraint `ck_account_tokens_purpose` thêm `'deletion_cancel'` | `Reversibility: conditional - downgrade drops both columns and the purpose value; a pending deletion is cancelled and its cancel tokens are deleted.` |
| R-B (contract, sau khi bot lên bản chứa `61c7e1d`) | `discord_users` bỏ `last_cleared_at` | `Reversibility: conditional - downgrade re-adds the column nullable; old timestamps are not restored.` |

- Không cần revision cho các cờ `info` của model (`pii`, `export`): chúng không đổi DDL. `alembic check` vẫn sạch.
- Không cần bảng export hay bảng cho yêu cầu xoá: dùng lại `durable_background_jobs` và `erasure_jobs`.
- Trạng thái tài khoản vẫn suy từ hai cột thay vì thêm cột `status` như SRS 7.1 (dòng 1284):
  - `deletion_requested_at` khác NULL → `deleted`;
  - `is_active = false` → `suspended`;
  - còn lại → `active`.
- Lý do: tránh một migration dữ liệu cho `is_active`. Nếu chủ dự án muốn đúng hình dạng trong SRS thì làm sau, theo expand → contract.

## 6. Cần sửa SRS (đề xuất, chưa sửa)

| Mã | Đề xuất câu chữ |
|---|---|
| IAM-010 | "…`deleted` (đang xoá: đã có yêu cầu xoá, chờ hết thời gian chờ `ACCOUNT_DELETION_GRACE_DAYS`, mặc định 7 ngày). Tài khoản `deleted` không đăng nhập, không chat, mất quyền hiệu lực; đăng nhập lại trong thời gian chờ chỉ để huỷ yêu cầu." |
| IAM-012 (mới) | "Người dùng web PHẢI tự xoá được tài khoản (`data:erase_self`) sau khi xác thực lại (mật khẩu, hoặc đăng nhập OAuth trong 10 phút). Xoá bao phủ mọi dữ liệu của SEC-DATA-002 gắn với tài khoản, danh tính liên kết, phiên, MFA, vai trò, tham chiếu nguồn ingestion và lore phạm vi `user`; tài khoản giữ vai trò Admin bị từ chối cho tới khi thu hồi bằng CLI. Ký ức Discord (theo ID Discord, IAM-009) không thuộc tài khoản và xoá bằng `/clear`." Kiểm: test bao phủ PII không còn xfail; test tích hợp yêu cầu → job → không còn dòng. |
| IAM-013 (mới) | "Người dùng web PHẢI tải được bản xuất dữ liệu của mình (`data:export_self`): ZIP gồm JSON, tạo bất đồng bộ, tối đa một lần mỗi 24 giờ, tải bằng phiên đã đăng nhập, hết hạn sau 48 giờ, không đưa vào backup. Không xuất mã băm thông tin đăng nhập, bí mật TOTP, mã khôi phục, ID của người khác và hồ sơ audit." |
| MEM-008 | Thêm: "`/clear` và tắt trí nhớ chỉ xoá ký ức, hội thoại, cảm xúc và checkpoint; không xoá danh tính, vai trò hay nguồn ingestion (xem IAM-012)." |
| SEC-DATA-002 | Thêm: "Xoá tài khoản chạy trên hàng đợi bền, retry tới khi xong, ghi `erasure_jobs`; sau khi khôi phục backup PHẢI đối chiếu lại các tài khoản đã xoá theo `subject_hash`." |
| SEC-DATA-003 | Thêm: "Tệp export 48 giờ; dòng job hệ thống xoá tài khoản chỉ chứa ticket ngẫu nhiên." |
| STD-DATA-004 | Thêm: "Cột không được xuất đánh dấu `info['export']=False` kèm lý do; bảng không xuất đánh dấu ở `Table.info`; test bao phủ đọc các dấu này, không có danh sách song song." |
| Phụ lục A | Giữ nguyên các dòng. Thêm chú thích: "`data:erase_self` của member gồm xoá tài khoản; Admin cần thu hồi vai trò bằng CLI trước." |
| 7.1 | `accounts (+)`: "status suy ra từ `is_active` và `deletion_requested_at` (thêm `deletion_ticket`)" thay cho cột `status`, nếu chủ dự án chọn như mục 5 |

Đồng thời sửa [tờ thông báo cho tester](../PRIVACY_NOTICE_TESTERS.md) dòng 75: thay "nhắn người vận hành" bằng nút xoá tài khoản.

## 7. Gói việc cho agent Sonnet

Mỗi gói test trước, một PR, chỉ sửa đúng các file liệt kê. Thứ tự merge là thứ tự bảng.

| WP | Nội dung | File sở hữu | Test viết trước |
|---|---|---|---|
| WP-1 | P-5 phần Core, N-2, N-3: bỏ `forget_source_references` khỏi `/clear`; xoá checkpoint theo thread; thêm `guild_memories`; thêm `DELETE /api/v2/me/memory` | `clear_user_memory.py`, `core_memory_store.py` (`delete_threads` trả id), `routes/v2/memory.py`, `dependencies.py` (truyền checkpoint store), `otel.py` `_ROUTES`, `docs/api/openapi.json` | `test_clear_user_memory_*` (checkpoint, guild_memories, nguồn còn nguyên sau `/clear`); test route 204/202/403 khách. Test bao phủ: `ingestion_sources` thành xfail tạm (lý do: P-1, WP-3) |
| WP-2 | Revision R-A; `AccountStatus.DELETED` suy từ cột; `Permission.DATA_EXPORT_SELF/DATA_ERASE_SELF`, `PERMISSIONS_VERSION=3` | `alembic_migrations/versions/<new>.py`, `models/account.py`, `authz_repository.py`, `rbac.py`, `tests/unit/test_db01_schema_ownership.py` (head mới) | test `_status_of` ba trạng thái; ma trận quyền; test up/down revision |
| WP-3 | `EraseAccountUseCase` + port `IAccountErasure` + `delete_user_scoped_lore` (P-3); đánh dấu `lore_parents.access_subject_id`; sửa test bao phủ: `_recorded_writes(run)` dùng chung, đường xoá tài khoản và đường member cùng ghi lại, bỏ `KNOWN_GAPS` và `_with_gap_marks`, thêm `test_account_erasure_is_scoped_to_the_account` (tham số ràng buộc ⊆ {account_id, owner, `ERASED_SUBJECT`}) | `app/application/usecases/erase_account.py` (mới), `app/domain/interfaces/account_erasure.py` (mới), `app/infrastructure/database/repositories/account_erasure.py` (mới), `ingestion_source.py`, `vector_store.py`, `qdrant_memories.py` hoặc `qdrant_lore.py`, `models/lore_parent.py`, `tests/unit/test_pii_column_coverage.py` | 8 xfail cũ thành pass; cấm bỏ `strict=True` ở chỗ còn lại |
| WP-4 | Yêu cầu, huỷ, job: `BackgroundJobType.ACCOUNT_ERASURE`, `BackgroundJobSubmission.available_at`, handler, `RequestAccountDeletionUseCase`, nhánh 409 ở login và OAuth, `cancel_token`, email `deletion_scheduled/completed`, setting `ACCOUNT_DELETION_GRACE_DAYS` (+ `.env.example`), CLI vận hành | `request_account_deletion.py` (mới), `account_erasure_handler.py` (mới), `worker.py`, `background_job.py` (domain), `durable_queue` repo (nhận `available_at`), `accounts.py`, `routes/auth.py`, `routes/v2/account.py` (mới), `account_email.py`, `settings.py`, `.env.example`, `app/ops/account_erasure_cli.py` (mới), `openapi.json`, `otel.py` | Idempotency (gửi hai lần cùng job); ticket bị huỷ thì no-op; xoá dở thì retry chỉ làm phần còn thiếu; Admin bị 409; reauth 401; IAM-003 (phiên cũ bị 401) |
| WP-5 | Export: `ExportPersonalDataUseCase`, job `DATA_EXPORT`, routes, sweeper, cờ `info["export"]` trên model, `Table.info`; test export đọc các câu `SELECT` (như test erasure đọc `DELETE`) và bỏ xfail | `app/application/usecases/export_personal_data.py` (mới), `app/infrastructure/database/repositories/personal_data_export.py` (mới), `export_handler.py` (mới), `export_retention.py` (mới), `worker.py`, `routes/v2/exports.py` (mới), các model có cột hoặc bảng bị loại, `docker-compose.yml` (volume), `settings.py`, `.env.example`, `test_pii_column_coverage.py` (phần export), `scripts/ci/check_ram_budget.py` nếu đổi trần | `test_export_covers_every_pii_column` pass; test phạm vi (mọi tham số `SELECT` thuộc người dùng); 429; 404 chéo người dùng; ZIP có manifest |
| WP-6 | Frontend: bảng Quyền riêng tư, hộp xác nhận, luồng reauth, 409 lúc đăng nhập, tải export, `/clear` sang v2 | `frontend/src/AccountPanels.jsx`, `auth.js`, `App.jsx` (`handleClearMemory`), `memoryApi.js`, `frontend/src/privacyApi.js` (mới) và test `node --test` | Test hàm thuần (`privacyApi`, phân tích 409, đường `/clear` mới) |
| WP-7 | Discord P-4 và test; sau đó revision R-B (P-6) trong một PR riêng | `discord/src/security/guildErasure.js`, test Node tương ứng, `test_pii_column_coverage.py` (`test_guild_erasure_*`); PR sau: `alembic_migrations/versions/<new>.py`, `owned_schema.py` | Test Node: nhánh `complete` có UPDATE; nhánh lỗi thì không |
| WP-8 | Tài liệu và vận hành: SRS (sau khi chủ dự án duyệt mục 6), tờ thông báo cho tester, `DATA_GOVERNANCE.md`, runbook đối chiếu sau restore và script `scripts/ops/replay_account_erasures.py`, handover | `docs/**`, `scripts/ops/…` | Test script trên dữ liệu giả |

- **Có thể chạy song song:** WP-1 và WP-2; WP-6 (sau khi WP-4 và WP-5 có OpenAPI); WP-7 (độc lập hoàn toàn).
- **Phụ thuộc:** WP-3 cần WP-1 và WP-2; WP-4 cần WP-3; WP-5 cần WP-2. Có thể làm sau WP-4 để dùng chung `available_at`, nhưng không bắt buộc.

**Thứ tự triển khai:**

1. Chạy migration R-A. Đây là bước expand: app cũ chạy được vì cột mới cho phép NULL.
2. Triển khai Core (app và worker) với WP-1…WP-5.
3. Triển khai frontend (WP-6). Nút chỉ hiện khi `/auth/capabilities` báo `account_deletion: true`, nên frontend lên trước Core cũng không gây lỗi.
4. Triển khai bot (WP-7, P-4).
5. Sau khi bot chạy ổn, chạy R-B (P-6).

## 8. Câu hỏi cho chủ dự án

> **Đã duyệt 2026-12-26:** chủ dự án chọn đúng đề xuất ở cả 9 câu: (1a) chờ 7 ngày, (2a) `/clear` chỉ xoá ký ức, (3a) chỉ huỷ liên kết Discord, (4a) chỉ CLI vận hành, (5a) không xuất audit, (6a) export Discord chưa liên kết vào backlog, (7a) tải trong phiên, (8) 48 giờ / 100 MB / 1 lần mỗi 24 giờ, (9a) không thêm cột `status`. Các đề xuất sửa SRS ở mục 6 theo đó được áp dụng.

1. **Thời gian chờ trước khi xoá hẳn.**
   - (a) 7 ngày, huỷ bằng cách đăng nhập lại;
   - (b) 30 ngày;
   - (c) xoá ngay (vẫn chờ khoảng 5 phút lease).
   - **Đề xuất (a):** chống xoá nhầm và chống chiếm phiên mà không giữ dữ liệu quá lâu. Có thể đổi bằng `ACCOUNT_DELETION_GRACE_DAYS`, đặt `0` thì thành (c).
2. **Ý nghĩa của `/clear` (P-5).**
   - (a) `/clear` chỉ xoá ký ức, hội thoại và cảm xúc; xoá tài khoản là lệnh riêng;
   - (b) `/clear` của curator web cũng xoá tham chiếu nguồn, như hiện nay.
   - **Đề xuất (a):** sửa luôn lỗi curator mất nguồn, và làm hai lệnh có ranh giới rõ.
3. **Xoá tài khoản có lan sang ký ức Discord đã liên kết không.**
   - (a) Không: chỉ huỷ liên kết, và UI hướng dẫn dùng `/clear` trên Discord;
   - (b) Có: Core xoá mọi owner Discord suy từ `discord_users`, và bot dọn mapping khi người đó xuất hiện lại.
   - **Đề xuất (a):** ký ức Discord không thuộc tài khoản (IAM-009). Phương án (b) bắt Core phải sở hữu cả vòng đời bảng của adapter.
4. **Admin có được xoá tài khoản người khác không.**
   - (a) Không có API; chỉ có CLI vận hành, ghi audit, dành cho yêu cầu pháp lý;
   - (b) Thêm vào Admin Console, có step-up.
   - **Đề xuất (a)**, theo SEC-ADM-011 và SEC-ADM-001.
5. **Có xuất audit mà người dùng là actor không** (`admin_audit_events` khi người dùng là Admin, `ingestion_source_audit_events` khi là curator).
   - (a) Không xuất (hồ sơ vận hành, có ID của người khác);
   - (b) Xuất các dòng có actor là chính họ, đã che `target`.
   - **Đề xuất (a)** cho đợt này. Ghi lý do vào `Table.info` để đổi sau dễ dàng.
6. **Xuất dữ liệu cho người dùng Discord chưa liên kết.**
   - (a) Để sau (backlog): lệnh `/export` gửi file qua DM;
   - (b) Làm cùng đợt.
   - **Đề xuất (a):** đợt này chỉ làm web. Tài khoản đã liên kết Discord thì có cả phần Discord trong file.
7. **Giao file export.**
   - (a) Tải trong phiên đăng nhập; email chỉ báo "đã sẵn sàng";
   - (b) Gửi link ký sẵn qua email.
   - **Đề xuất (a):** link trong email là thông tin đăng nhập đi kèm dữ liệu.
8. **Hạn file export và trần kích thước.**
   - Đề xuất: 48 giờ, 100 MB chưa nén, một lần mỗi 24 giờ.
9. **Trạng thái tài khoản trong schema.**
   - (a) Suy từ `is_active` và `deletion_requested_at` như mục 5;
   - (b) Thêm cột `status` đúng như SRS 7.1, kèm migration dữ liệu.
   - **Đề xuất (a)**, và sửa câu chữ SRS 7.1 cho khớp.

## 9. Rủi ro và phần chưa kiểm

**Rủi ro:**

- **Ghi muộn sau khi xoá.** Một job ký ức đã lấy lease trước khi có yêu cầu xoá có thể ghi lại dữ liệu. Cách giảm:
  - `available_at` ≥ lease tối đa;
  - trạng thái `deleted` chặn ghi mới.
  Nếu lease thực tế dài hơn cấu hình thì vẫn còn khe hở. Bước 2 chạy lại ở lần retry nên khe hở nhỏ, nhưng không bằng 0.
- **Dead-letter:** xoá tài khoản thất bại 10 lần thì nằm ở DLQ và cần người replay. Cảnh báo `chisa-job-lag` đã có. Runbook cần thêm một mục cho loại job này (WP-8).
- **Backup:** dữ liệu đã xoá còn trong backup cho tới khi bản backup hết hạn. Script đối chiếu sau restore là cách duy nhất ngăn chúng sống lại. Nếu quên chạy sau restore thì dữ liệu hồi sinh.
- **Qdrant nhiều phiên bản corpus:** P-3 phải xoá trên mọi collection lore. Collection được tạo sau khi xoá thì không chứa người đó, vì ingestion chỉ ghi `public`.
- **Volume export mới:** thêm đĩa ghi. Ổ VPS đầy thì job export lỗi, còn chat không bị ảnh hưởng. Cảnh báo `chisa-disk-*` đã phủ.
- **Đổi hành vi `/clear` (P-5):** curator đang trông vào việc `/clear` xoá tham chiếu nguồn sẽ thấy khác đi. Hiện không có curator thật, rủi ro thấp.

**Chưa kiểm hoặc chưa làm được trong thiết kế:**

- Chưa đo thời gian xoá và export trên dữ liệu thật hay trên VPS (chưa có VPS).
- Chưa kiểm luồng OAuth `intent=reauth` với Google và Discord thật, vì Discord OAuth đang tắt chờ tên miền.
- Chưa thiết kế xoá dữ liệu trong trace của backend telemetry. Telemetry không có nội dung (MON-013), và giữ theo SEC-DATA-003 (14 ngày) rồi tự hết.
- Không xử lý guest. Khách đã có "xoá thread" và retention 30 ngày.
- Ký ức Discord của người chưa liên kết vẫn chỉ xoá được bằng `/clear` trên Discord (Q3, Q6).
