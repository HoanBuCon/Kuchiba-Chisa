# Cổng đánh giá fail closed và mã thoát (WP2-08)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-25 |
| Người thực hiện | Agent (Claude Code) |
| Nhánh, PR | `fix/eval-gates-fail-closed` vào `HBC`, chưa merge |
| Refs | S2-001, S2-002, S2-003, S2-004, S2-015 |

## Thay đổi

Cổng golden, trí nhớ và entity-link dùng chung `bounded_gate` với bộ agentic (quyết định Q1 của Sếp).

| Dữ liệu của cổng | Trước | Sau |
|---|---|---|
| Không có ca nào | golden, E9: n/a; trí nhớ, nhóm golden vắng mặt: không có cổng | FAIL |
| Thiếu một phần (ca lỗi, ca bị bỏ qua, probe chưa chạy) | chấm trên phần còn lại, có thể pass | FAIL, giữ cỡ mẫu đầy đủ |
| Đủ dữ liệu | pass hoặc FAIL theo sàn | như cũ |

- Mẫu dưới `MIN_BLOCKING_SAMPLE` (50) vẫn chỉ để báo cáo. Cỡ mẫu tính theo mẫu số của chính chỉ số, không theo cả lượt chạy.
- Cổng accuracy đọc `accuracy_with_errors` (lỗi tính là trượt); báo cáo vẫn hiện cả hai.
- E9 chỉ `APPROVE_ON` khi mọi cổng pass và đủ mẫu chặn.
- `run`, `memory`, `entity-link run` thoát mã 6 khi một cổng chặn không pass. `run` và `entity-link run` thoát mã 2 khi bộ lọc không còn ca nào. Lượt `memory` dừng vì hết ngân sách vẫn thoát mã 2.
- `wilson_interval` chỉ còn một bản; không có quan sát thì trả `(0, 1)`.

## Quyết định

- Một ca lỗi trong lượt golden đầy đủ làm cổng trích dẫn tổng (cổng chặn) FAIL: câu trả lời đó chưa được kiểm.
- `--no-judge` bỏ qua các probe cần judge, nên các cổng trí nhớ tương ứng FAIL.
- Lượt golden có lọc (`--category`) vẫn hiện cổng của nhóm không chạy là FAIL, ở dạng chỉ báo cáo.
- Dựng lại báo cáo cũ có thể ra FAIL ở chỗ trước đây là n/a.

## Sự cố

`test_v2_target.py` trên `HBC` từng gọi hàm `_sse` không còn tồn tại và chặn hook ratchet; PR #207 đã sửa, nhánh này rebase lên đó.

## Chưa kiểm tra

Không chạy lượt đo trả phí hay lượt nối dev stack. `entity-link run` offline trên kho gold thật (không `--retrieval`): trước thoát 0, sau thoát 6; verdict vẫn `KEEP_OFF` vì cổng "không thêm link sai" đạt 0,963 so với sàn 1,00.

## Việc còn lại

- Mẫu nhỏ đạt sàn vẫn hiện `pass | report only (n=…)`; đổi chữ này phải sửa `evals/reporting.py` (ngoài phạm vi gói).
- Với bộ dữ liệu hiện tại, mọi cổng trí nhớ (tối đa 34 probe) và cổng theo nhóm của golden đều dưới 50 nên không chặn.
- `evals/agentic/cli.py` còn tự tính mã thoát thay vì gọi `exit_code_for`; `evals/retrieval.py` còn tự trả `(0, 0)` khi không có ca.
