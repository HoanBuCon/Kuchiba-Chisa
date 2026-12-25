# ADR-0006: Một kho tin nhắn duy nhất, giữ `thread_turns` và gỡ `messages`/`conversations` của v1

- Trạng thái: **Accepted**
- Ngày: 2026-12-07
- Người quyết định: chủ dự án (uỷ quyền chọn phương án tối ưu)
- Liên quan: **CONV-006** (mới, SRS v2.3.3), CONV-001, CONV-002, CONV-004, REL-003, REL-007, SEC-DATA-002, SEC-DATA-004, MON-013, STD-DATA-001, STD-DATA-004, STD-OPS-002; kế hoạch R6 mục G10 (R6-10…R6-12) trong `docs/design/r6-v1-removal-plan.md` (đang ở nhánh `chore/r5-followups-v2`)

## Bối cảnh

Hiện có hai kho lưu nội dung hội thoại cùng tồn tại (đối chiếu model và grep ngày 07/12/2026):

| | `messages` + `conversations` (v1) | `thread_turns` + `threads` (v2) |
|---|---|---|
| Đơn vị | một dòng một tin (`role`, `content`) | một dòng một lượt (`question`, `answer`) |
| Chủ sở hữu | `user_id` NOT NULL, FK `users` (CASCADE) | `threads.owner_principal` (chuỗi, không FK `users`) |
| Khoá | `conversation_id` FK `conversations` (CASCADE) | `thread_id` FK `threads` (CASCADE), `turn_id` |
| Idempotency | không có | `UNIQUE(thread_id, turn_id)` (REL-003) |
| Dữ liệu cấp lượt | `is_success`, `token_count`, `rewritten_content`, `media_metadata` | `mode_requested/effective`, `lane`, `status`, `downgrade_reason`, `llm_calls`, `tool_calls`, token, `cost_usd`, `citations`, `degraded` (MODE-006, COST-001) |
| Index | `conversation_id`, `user_id`, `created_at` | `(thread_id, created_at)` |
| Tóm tắt | cột trong `conversations` | bảng `thread_summaries`, CASCADE theo thread |
| Ghi | v1 (`chat`, `community`, pipeline cũ) | `chat_v2.py`, `turn_commit` qua `thread_store.py` |
| Đọc | `job_handlers.BackgroundTurnSourceReader`, `memory_policy`/`clear_user_memory` qua `IConversationRepository`, `memory_metadata.source_message_id` (FK `messages`, SET NULL) | `thread_store.py`, `thread_memory_handler.py`, `thread_summary_handler.py`, `chat_v2.py` |
| Xoá/erasure | `delete_all_for_user` (theo `user_id`) | `delete_threads(principal)` rồi CASCADE sang `thread_turns` và `thread_summaries` (CONV-004) |

Các sự thật quyết định lựa chọn:

1. `thread_turns` được tạo tách riêng vì vãng lai không có dòng `users` (xem docstring `models/thread.py`); `messages.user_id NOT NULL` không chứa được vãng lai, trong khi CONV-001 và MEM-007 yêu cầu vãng lai có thread.
2. Mọi yêu cầu v2 đã dựa vào dòng một lượt: idempotency (REL-003), giao dịch lưu lượt + cảm xúc + outbox (REL-007), MODE-006, COST-001, tóm tắt `covered_turn_id`. Cửa sổ ngắn hạn theo token (CONV-002) đã chạy trên `thread_turns` và có test.
3. Chủ dự án xác nhận dữ liệu trước v2 là rác và đã xoá; không có dữ liệu `messages` nào cần giữ. Chỉ `memory_metadata.source_message_id` còn tham chiếu `messages`, và với dữ liệu v2 nó không được điền.
4. Người đọc `Message`/`Conversation` còn lại đều thuộc v1 hoặc chết cùng v1 (G1/G5 của kế hoạch R6).

Kế hoạch R6 (G10) đề xuất hướng ngược lại: nâng `messages` thành bảng tin theo thread rồi chuyển dữ liệu vào. ADR này đánh giá lại hướng đó với các sự thật trên.

## Quyết định

**Giữ `thread_turns` làm kho nội dung hội thoại duy nhất; gỡ `messages` và `conversations`.** "Gộp" nghĩa là chỉ còn một kho, không phải dồn dữ liệu v2 sang bảng v1. Tên `thread_turns` giữ nguyên (đổi tên chỉ tốn migration và đụng mọi truy vấn mà không đổi hành vi).

### Hình dạng bảng đích

`thread_turns` giữ nguyên các cột hiện có. Không thêm cột trong ADR này, trừ ngoại lệ ở dưới.

| Thành phần | Giá trị đích |
|---|---|
| Khoá | `id` uuid PK; `thread_id` FK `threads` ON DELETE CASCADE NOT NULL; `turn_id` uuid NOT NULL |
| Ràng buộc | `UNIQUE(thread_id, turn_id)` (`uq_thread_turns_turn`, REL-003) |
| Index | `ix_thread_turns_thread_created (thread_id, created_at)` phục vụ cửa sổ ngắn hạn và phân trang; không thêm index khác |
| Cột nội dung | `question`, `answer` (dữ liệu cá nhân, STD-DATA-004) |
| Cột cấp lượt | `mode_requested`, `mode_effective`, `lane`, `status`, `downgrade_reason`, `llm_calls`, `tool_calls`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `cost_usd`, `citations`, `degraded`, `created_at` |
| Chủ sở hữu | gián tiếp qua `threads.owner_principal`; không có `user_id` trên bảng lượt |

Ngoại lệ có điều kiện: nếu tiên quyết P1 của kế hoạch R6 quyết định giữ ảnh/ephemeral trên v2, thêm **một** cột nullable `media_metadata JSONB` vào `thread_turns` bằng migration cộng thêm riêng. Các cột `rewritten_content`, `is_success`, `token_count` của v1 không được mang sang: lượt lỗi có `status`, câu viết lại thuộc vết quan sát chứ không phải nội dung hội thoại, và token đếm lúc đọc theo CONV-002.

`memory_metadata.source_message_id` (FK `messages`) được thay bằng `source_turn_id` nullable, FK `thread_turns.id` ON DELETE SET NULL, rồi cột cũ bị bỏ ở bước contract.

## Các bước (expand → migrate → contract, STD-DATA-001)

Tương thích app trước (STD-OPS-002) ở mọi bước trừ bước contract. Vì không có dữ liệu v1 cần giữ và `thread_turns` đã là kho đang ghi, các bước dual-write và backfill của kế hoạch R6 suy biến thành kiểm tra; chúng được giữ trong bảng để R6 vẫn có đúng ba PR.

| PR R6 | Bước | Việc làm | Lùi |
|---|---|---|---|
| R6-10 | Expand | Migration cộng thêm: `memory_metadata.source_turn_id` nullable + FK + index; nới `messages.user_id` và `messages.conversation_id` nullable nếu v1 còn ghi lúc đó. **Dual-write: không cần**, vì v2 chỉ đọc `thread_turns` và v1 sắp bị xoá. Chuyển người đọc `memory_metadata`/`BackgroundTurnSourceReader` sang `thread_turns` (v2 dùng `thread_memory_handler`) | Đảo được: `alembic downgrade` hoặc image trước |
| R6-11 | Backfill + chuyển đọc | **Backfill: không có** (dữ liệu trước v2 đã xoá). Việc thật là đối chiếu: không còn truy vấn `messages`/`conversations` trong `app/` ngoài v1 đã bị xoá; `source_turn_id` điền cho dữ liệu mới; đọc sau cờ rồi soak. Chạy `conv01`, `rel07`, `mem05`, erasure | Đặt cờ về đường cũ; đảo được |
| R6-12 | Contract | Migration riêng (không gộp với G5): `DROP messages`, `DROP conversations`, `DROP memory_metadata.source_message_id`, bỏ `message_role_enum` nếu không còn dùng; cập nhật erasure | **Restore-only**: chỉ lùi bằng backup đã kiểm chứng khôi phục (diễn tập rollback 2), downgrade phải từ chối |

Điều kiện vào R6-12: không còn module v1 import `Message`/`Conversation`; soak R6-11 đạt; backup khôi phục được và có RTO/RPO đo được (SEC-DATA-004). Đây là migration xoá dữ liệu nên phải phân loại *restore-only* trong `DATABASE_MIGRATIONS.md` trước khi chạy.

## Quy tắc dữ liệu

- **Erasure (SEC-DATA-002, CONV-004):** xoá thread hoặc xoá dữ liệu người dùng đi qua `delete_threads(principal)`; FK CASCADE xoá `thread_turns` và `thread_summaries`. Cascade này là cơ chế duy nhất sau R6-12; `delete_all_for_user` của v1 bị gỡ cùng `messages`. Test erasure phải khẳng định không còn dòng `thread_turns` của principal, và cũng không còn dòng `messages` trước R6-12. Ảnh gắn với lượt (nếu P1 giữ) phải được liệt kê trước khi xoá dòng, như `get_image_ids_for_user` đang làm.
- **Retention (SEC-DATA-003):** thread vãng lai 30 ngày; job dọn xoá `threads` quá hạn và cascade sang lượt. Không có job riêng trên `thread_turns`. Hiện chưa thấy job này trong `app/`; việc thêm nó thuộc SEC-DATA-003, không thuộc ADR này.
- **PII (STD-DATA-004):** `question` và `answer` là dữ liệu cá nhân, đã nằm trong workflow xoá qua `threads`. Thêm cột PII về sau phải cập nhật erasure và test.
- **Telemetry (MON-013, STD-OBS-003):** migration, tác vụ đối chiếu và log chỉ ghi số đếm, id và băm; không ghi `question`/`answer`. Đối chiếu bằng số dòng, không in nội dung.
- **Backup (STD-DATA-009):** không thêm kho mới, nên runbook backup không đổi; R6-12 chỉ cập nhật danh sách bảng.

## Rollback

| Bước | Loại | Cách lùi |
|---|---|---|
| R6-10 | Reversible | `alembic downgrade`, hoặc chạy lại image trước R6 trên schema đã expand |
| R6-11 | Reversible | Đặt cờ đọc về đường cũ; không có thay đổi schema |
| R6-12 | **Restore-only** | Khôi phục từ backup đã kiểm chứng; không có downgrade tự động |

## Hệ quả

- Rủi ro dữ liệu thấp nhất: không di chuyển nội dung người dùng, không có hai nguồn chân lý trong lúc chuyển, không đụng REL-003/REL-007.
- Trạng thái cuối đơn giản: một kho theo thread, chủ sở hữu ở `threads`, vãng lai và member xử lý như nhau. Không cần `user_id` hay `conversations`.
- Trả giá: tên `thread_turns` không còn là "messages", và một lượt là một dòng chứ không phải hai tin. Người cần danh sách tin phẳng (ví dụ xuất dữ liệu, bản ghi cộng đồng CONV-005) tự dựng hai tin từ một lượt khi đọc. Nếu CONV-005 chọn giữ, nó phải dùng cùng cách đọc này.
- Mất `rewritten_content`, `is_success`, `token_count`, `media_metadata` của v1 (chỉ `media_metadata` có thể quay lại qua P1).
- Kế hoạch R6 mục G10 và bảng R6-10…R6-12 cần cập nhật theo ADR này (bỏ dual-write và backfill, thêm `source_turn_id`); phần đó nằm ở nhánh `chore/r5-followups-v2`, ngoài PR này.

## Phương án đã cân nhắc

| Phương án | Vì sao không chọn |
|---|---|
| A. **Giữ `thread_turns`, gỡ `messages`/`conversations`** | **Chọn.** Không di chuyển dữ liệu, không đổi mô hình đã có test, một migration xoá ở cuối |
| B. Nâng `messages` thành bảng theo thread (đề xuất ban đầu của R6 G10): thêm `thread_id`, `turn_id`, cột cấp lượt; hai dòng mỗi lượt, `UNIQUE(thread_id, turn_id, role)`; backfill từ `thread_turns` rồi bỏ `thread_turns` | Phải dual-write, backfill idempotent và chuyển đọc, trong khi dữ liệu cần giữ chỉ là thread v2. Dòng assistant mang toàn bộ dữ liệu cấp lượt còn dòng user thì rỗng; REL-003 và REL-007 phải viết lại thành hai dòng. `user_id`/`conversation_id` phải nới nullable rồi bỏ. Lợi ích duy nhất là danh sách tin phẳng, dựng được lúc đọc |
| C. Bảng mới (ví dụ `thread_messages`) rồi bỏ cả hai | Thêm một migration dữ liệu từ `thread_turns`, đổi tên mọi truy vấn, không có lợi ích nào hơn A |
| D. Giữ cả hai bảng, chỉ xoá `conversations` | Còn hai kho nội dung, `messages.user_id` vẫn không chứa được vãng lai; trái CONV-006 |

## Ghi chú thay đổi

- 2026-12-25: refactor (PR #177) tách `routes/chat_v2.py` thành `app/interface/api/routes/v2/` (`turns`, `threads`, `preferences`, `memory`, `channels`, `images`). Quyết định không đổi; các nhắc tới `chat_v2.py` ở trên nay ứng với các module đó.
