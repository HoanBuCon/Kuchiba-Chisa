# Bộ B: checkpoint "đã hồi phục" thay cho danh sách họ (EMO-002, ADR-0010)

| Ngày | Người thực hiện | Nhánh và PR |
|---|---|---|
| 2026-12-11 | Claude (agent) | `fix/emotion-eval-recovered`, chưa có PR, chưa merge |

## Thay đổi

- `evals/emotion/scenarios.py`: bảng `FAMILY_PULLS_DOWN` nói họ nào nghĩa là chính Chisa đang bị kéo xuống (`defensive`, `pout`, `sad`; `empathic` là Chisa an ủi Senpai nên không tính). `FAMILIES` suy ra từ bảng này, `HOSTILE_FAMILIES` bị bỏ.
- Checkpoint có thuộc tính mới `recovered: true`: đạt khi `family_after` không bị kéo xuống. Chỉ số `recovery_turns` dùng cùng hàm `pulled_down`, nên chỉ có một định nghĩa.
- `scenarios.yaml`: năm checkpoint cuối vòng thuộc loại hồi phục (confide-01, confide-02, vent-other-01, vent-other-02, guild-sad-member-02) đổi từ `family: [warm]` sang `recovered: true`. Các checkpoint mà tư thế chính là điểm cần kiểm giữ nguyên `family`.

## Quyết định

- Họ mới chỉ cần khai báo "có kéo xuống không" một lần trong bảng; kịch bản không phải sửa. Rung mới vào họ có sẵn không cần sửa gì ngoài `_FAMILY_BY_RUNG` (đã có test ép).
- `sad` tính là bị kéo xuống nên chỉ số hồi phục giờ cũng không coi `sad` là đã hồi phục (số liệu hai lần chạy cũ không đổi).
- Không đụng confide-03, vent-other-03, troll-apology-01/03: tư thế (vui lây, tha thứ, dỗi nhẹ) chính là điểm cần kiểm.
- `recovery_turns` không lệch một lượt dưới appraise-first; đã ghi lý do vào docstring (xem Kiểm tra).

## Kiểm tra

- Tính điểm lại offline (`score_states`, không gọi LLM) trên bản ghi có sẵn: 2026-12-11e `failed_checks` 19 thành 6, `direction_accuracy` 0.935 thành 0.979; 2026-12-11d 22 thành 19 (ba lỗi giảm thuộc yaml đã sửa từ trước nhánh này). Còn lại ở lần e: label-noise-01 (pout, 3 lần) và week-avg-01 (trust, 3 lần), không thuộc việc này.
- `recovery_turns_mean` 1.5 (d) lên 2.0 (e) hoàn toàn do troll-apology-01 (1 thành 2 ở cả 3 lần); tier-drop-angry-03 vẫn 2, troll-apology-02 vẫn không hồi phục. Ở d lượt 5 bị nhãn nhầm `chitchat` nên cơn giận đã nguội trước lời xin lỗi (irritation 0.64); ở e lượt 5 gán đúng `rude` (0.80, trust 0.47), lượt 6 (xin lỗi) vẫn `pout`, lượt 7 mới `warm`. Đó là phản ứng chậm hơn thật của engine với nhãn đúng, không phải lệch thước đo.
- Test `tests/unit/evals`, mypy, lint-imports, `validate` và dry-run `scenarios` xem kết quả trong báo cáo commit.

## Chưa kiểm tra

- Chưa chạy lại có trả phí; điểm mới chỉ là tính lại từ bản ghi cũ.

## Việc còn lại

- label-noise-01 lượt 10 vẫn `pout` ở cả ba lần: cần xem là lỗi engine hay kỳ vọng.
