# Tổng kết refactor 25/12: release v2.0.0 và 3 đợt theo khảo sát (STD-PY-011, STD-PY-013)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-25 |
| Người thực hiện | Claude (điều phối, review), các agent Sonnet (code), một agent Opus (khảo sát) |
| Nhánh | `chore/refactor-wave-closeout` (báo cáo này, baseline ratchet, tài liệu) |
| PR | #162, #163 (release), #164–#191 (đã merge vào HBC) |
| Khảo sát | [docs/reviews/2026-12-25_pre-refactor-survey.md](../reviews/2026-12-25_pre-refactor-survey.md) |

## 1. Thay đổi

**Release:** v2.0.0 lên `main` (#163), có tag, GitHub Release và `CHANGELOG.md`.

**Đợt 1 (#164–#176):**
- Helper dùng chung:
  - `resona/bounds.py`;
  - `guardrails/fencing.py`;
  - `memory/proposal_parsing.py`;
  - `cache/redis/community_keys.py`;
  - `value_objects/persona_identity.py`;
  - `frontend/src/config.js`.
- Logger một chỗ ở `app/shared/logging.py`.
- Xoá dead code và setting thừa.
- Lỗi HTTP dùng chung `dependencies/errors.py`.
- `LLMErrorCode`, và một bậc phân loại lỗi trạng thái ở `adapters/status_errors.py`.
- Ratchet độ phức tạp và kích thước file (`scripts/ci/check_code_ratchets.py`).

**Đợt 2 (#177–#187):**
- `routes/chat_v2.py` được tách thành `routes/v2/` (`turns`, `threads`, `preferences`, `memory`, `channels`, `images`).
- `qdrant_service.py` từ 1372 còn 102 dòng, là façade trên `qdrant_{aliases,provisioning,lore,memories,collections,base}.py`.
- `chat_turns.py` từ 1697 còn 574 dòng; các bước nằm ở `app/application/turns/`.
- `ResonaFlags` được dựng một lần ở composition root.

**Đợt 3 (#188–#191):**
- Cảm xúc chỉ được ghi qua commit nguyên tử của lượt chat (`apply_sentiment` đã bỏ).
- Thêm `ADV_TURN_DEADLINE_SECONDS` (mặc định 30).
- Bỏ `upsert_lore` và `delete_lore_by_page`.
- `EmotionEngine.update` từ độ phức tạp 47 còn 5.
- `DirectiveKey` có kiểu thay cho regex `mood.directive_key`.
- Test double dùng chung ở `tests/support/fakes.py`.
- `commit` thành tham số bắt buộc.
- Gateway: `execute` và `stream` dùng chung một vòng thử.
- mypy strict theo module cho 4 module đầu tiên.

**Sửa lỗi, mỗi lỗi một PR kèm test tái hiện:**
- hoàn quota khi lượt chat lỗi (#169);
- đọc ảnh không chặn event loop (#170);
- phân loại lỗi LLM theo kiểu exception (#175);
- R-007 (#182);
- cổng an toàn corpus quét văn bản cuối cùng được lưu (#180, SRS 2.8.2);
- kênh Discord Private có phạm vi ký ức riêng (#181, SRS 2.8.3).

**Đóng đợt (PR này):**
- hạ baseline ratchet: độ phức tạp từ 44 còn 41 hàm, kích thước từ 8 còn 5 file;
- sửa knowledge-map;
- thêm ghi chú vào ADR-0006 và kế hoạch R6;
- `frontend/src/auth.js` lấy base v1 từ `config.js`.

## 2. Quyết định

- **Phạm vi:** refactor giữ hành vi. Lỗi logic đi PR riêng, có test tái hiện. Không đổi API công khai, schema hay số đo eval, trừ migration của #181 mà chủ dự án đã duyệt.
- **Persona:** chuỗi persona giữ nguyên từng byte. `tests/unit/test_state_manager_strings_frozen.py` khoá chuỗi của `state_manager`. `context_builder.py` và `persona_loader.py` không bị đụng tới.
- **Kênh Private:**
  - Tenant vẫn là guild. Ký ức đi theo claim `memory_scope`, với owner `discord:{guild}:ch:{channel}:{user}`.
  - Consent: kênh chưa có lựa chọn riêng thì theo lựa chọn ở guild, đọc qua `users.consent_parent_id`.
  - Dữ liệu Private cũ giữ nguyên dưới owner guild.
- **Ambient mood:** đi theo guild, không theo kênh. Điều này sửa lại handover 11/12.
- **Ngoại lệ pip-audit:** pillow GHSA-rr9w-vmjp-9cg9 được bỏ qua đến 2027-01-25, do chủ dự án duyệt.
- **Logger:** log của lượt chat nay mang tên `app.application.turns.*`. Bộ lọc log nào dùng tên `app.application.chat_turns` cần đổi theo.
- **Đổi tên:** `mood.directive_key` đã bỏ, thay bằng `DirectiveKey` trong `resona/posture.py` và `pick_directive_key`. Handover 09/12 và 11/12 là bản ghi lịch sử, giữ nguyên.

## 3. Sự cố

- **#179 đỏ ở mypy:** `evals/emotion/engines.py` còn import `TurnFlags`, vì agent chỉ chạy mypy trên các file đã sửa. Từ đó mọi agent phải chạy `mypy app evals` trên toàn cây và Grep tên cũ trước khi nộp.
- **#163 đỏ ở changed-lines-lint:** do `main` cũ hơn 750 commit. Chủ dự án duyệt merge.
- **#190 conflict với #188** ở `test_resona_v3_wiring.py`: đã gộp tay; 3526 test xanh.

## 4. Kiểm tra

- Mỗi PR: `mypy app evals` sạch, lint-imports giữ 6 contract, OpenAPI không đổi, ratchet đạt. CI đủ 8 job xanh, gồm `isolated-verification` (test tích hợp với Postgres, Redis, Qdrant).
- **Ghép thử trước khi merge:**
  - WP-11 với HBC: 3455 test unit;
  - #181 sau khi merge HBC: 3485;
  - WP-17 với WP-18: 3527 (unit + sim).
- **Hành vi giữ nguyên:**
  - `EmotionEngine.update` cũ và mới so trên 400.000 đầu vào có seed: giống hệt. Snapshot commit 3000 lượt.
  - Hai đường ghi cảm xúc so trên 10 trường hợp: giống hệt.

## 5. Chưa kiểm tra

- `make test-isolated` không chạy ở máy, vì không đủ RAM. CI chạy cùng bộ cổng trên từng PR.
- Không đo trả phí lại golden hay emotion eval. Chỉ chạy `evals.emotion --dry-run` với gateway giả.
- Chưa cài `node_modules` ở worktree này, nên `citationsV2.test.js` không chạy được. Test của `auth` xanh.

## 6. Việc còn lại

- **Triển khai #181:** chạy `alembic upgrade head` (revision `d8f2a4c6e1b3`), rồi khởi động Core, rồi mới cập nhật bot.
- **Khảo sát Opus lần 2** cho evals, nội bộ ingestion, Alembic và auth, sau khi `feat/eval-agentic-harness` và `feat/eval-memory-e9` được review và merge.
- **Bộ ngoại lệ an toàn theo mảnh** (`ApprovedCorpusSafetyException`, `CorpusSafetyProvenance`) giờ chỉ test và `inspect` dùng; đưa vào khảo sát lần 2.
- **Xoá v1 (V-01…V-13)** sau khoảng một tuần chạy ổn. Gồm cả các guard `CHANNEL_` cũ ở `initialization_stage.py`, `rag/pipeline.py`, `memory_extractor.py`.
- **R-007 còn một nhánh:** khi client đóng stream lúc generator đang dừng ở `yield`, generator lồng chỉ được đóng khi bộ thu gom rác chạy. Lock và slot bulkhead vì thế có thể nhả muộn.
- **`/me/preferences`** trả 403 cho workload token, nên với chat v2 bot không bật lại được ký ức trong kênh Private khi guild đã tắt.
- **Hoãn từ khảo sát:** R-061, R-055 (BL-004 trong SRS), R-069, R-059. Fake `apply_sentiment` thừa trong `tests/unit/evals/test_emotion_eval_fidelity.py` (vùng eval).
- **mypy strict:** mở rộng dần theo từng module. `llm_gateway.py` chỉ còn cách ngưỡng kích thước 4 dòng.
