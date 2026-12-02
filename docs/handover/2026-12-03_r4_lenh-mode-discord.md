# Lệnh /mode của bot Discord và trần chế độ theo kênh (R4)

| | |
|---|---|
| Ngày | 03/12/2026 |
| Người thực hiện | Claude |
| Nhánh | `feat/r4-discord-mode` (từ `HBC`), chưa có PR |
| Yêu cầu | MODE-009, liên quan MODE-001..008, IAM-009 |

## Thay đổi

- **Đặt chế độ cho thread của kênh:** `PUT /api/v2/me/channel-mode` (chỉ token workload, scope `chat:write`, cần `chat:write` trong quyền hiệu lực). Thread là thread kênh sẵn có của (người dùng, guild, kênh) hoặc DM. `agentic` cần quyền `chat:agentic`, nếu không trả 403 `{"code": "mode_not_entitled"}`; nếu kênh có trần `advanced` trả 403 `{"code": "mode_capped_by_channel"}`.
- **Trần theo kênh:** `PUT /api/v2/channels/mode-ceiling` (scope riêng `channel:mode:admin`, Core thêm scope này vào danh sách scope workload được phép). Bot chỉ xin scope này sau khi kiểm tra cờ `ManageGuild` do Discord xác thực (Administrator đã bao hàm). Core chỉ nhận khi token có `tenant_id` (guild) và `channel_id`, nên DM không có trần. Trần lưu ở bảng mới `channel_mode_ceilings` (khoá `guild_id`, `channel_id`), migration `a7d2e5c91b48` nối sau `f4c8a1d7b350`. Bảng chỉ mô tả kênh, không phải dữ liệu cá nhân nên xoá dữ liệu thành viên không đụng tới.
- **Chỉ thu hẹp (MODE-009):** `resolve_mode` nhận thêm `channel_ceiling`. Trần `advanced` hạ cả người có quyền Chía-con về Advanced với lý do mới `channel_ceiling` (kèm thông báo giọng Chisa); trần `agentic` không cấp thêm gì, quyền vẫn do vai trò quyết định. Thread đã ở Agentic từ trước cũng bị hạ khi kênh đặt trần. `create_turn` đọc trần cho request từ bot trong guild và truyền vào `TurnRequest.channel_ceiling`; web và DM không chạm kho trần.
- **Bot:** lệnh `/mode` có hai subcommand: `set` (advanced hoặc agentic) và `ceiling` (quản trị viên, đặt trần cho kênh hiện tại). Lệnh tự được nạp và đăng ký như các lệnh khác trong `discord/src/commands`. Trả lời ephemeral, tiếng Việt, xưng Chisa/Senpai như `/whoami`, không in id. Giới hạn tần suất theo người dùng.
- `CoreRagClient` có `setChannelMode` (scope `chat:write`) và `setChannelCeiling` (scope `channel:mode:admin`). OpenAPI đã xuất lại (2 route mới).

## Quyết định

- Trần là bảng nhỏ riêng, không dùng kho cài đặt sẵn có, vì repo chưa có kho cấu hình theo kênh và bảng này chỉ có một cột giá trị.
- Quyền đặt trần chỉ tính từ cờ Discord `ManageGuild`/`Administrator`, cố ý không dùng danh sách role moderator cấu hình của `/clear`, để đúng với yêu cầu.
- Core vẫn kiểm tra quyền ở cả hai route, nên bot sai cũng không cấp được quyền hơn vai trò. Bot ký token workload nên scope admin dựa vào việc bot kiểm tra đúng; rủi ro này cùng loại với `chat:clear:any`.

## Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| `pytest tests/unit --ignore=tests/integration` | 1771 test đạt (18 test mới trong `tests/unit/test_channel_mode.py`) |
| `ruff check` trên file đã sửa | Đạt |
| `scripts/ruff_debt_ratchet.py` | Đạt (2145, baseline 2162) |
| `lint-imports` | 5 hợp đồng giữ nguyên |
| `cd discord && npm test` | 54 test đạt (13 test mới trong `discord/test/modeCommand.test.js`) |
| Test chính | Thành viên không chọn được Agentic; Chía-con chọn được; trần `advanced` chặn cả Chía-con khi `/mode set` và khi chạy lượt; trần `agentic` không cấp thêm cho thành viên; trần kênh khác không áp dụng; không có scope admin thì không đặt được trần; bot từ chối người thiếu `ManageGuild` trước khi gọi Core; scope `channel:mode:admin` chỉ có ở request đặt trần |

## Chưa kiểm tra

- Chưa chạy migration `a7d2e5c91b48` và câu upsert trên Postgres thật.
- Chưa đăng ký lệnh lên Discord và chưa thử `/mode` bằng bot thật (cần token); chưa kiểm tra giao diện subcommand.
- `scripts/ci/export_openapi.py` cần biến môi trường; đã chạy với giá trị giả đặt riêng cho tiến trình, không ghi vào file.

## Việc còn lại

- `/whoami` chưa hiển thị trần của kênh hiện tại.
- Chưa có cách xem hoặc gỡ trần ngoài việc đặt lại thành `agentic`; chưa ghi audit cho thay đổi trần.
