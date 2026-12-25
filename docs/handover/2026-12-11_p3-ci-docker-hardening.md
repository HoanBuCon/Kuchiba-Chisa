# P3: siết CI và Docker (SEC-8, SEC-9)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/p3-ci-docker-hardening` (từ `49f1570`), chưa có PR, chưa push |
| Yêu cầu | STD-SEC-006, MON-006 |

## 1. Thay đổi

- `.github/workflows/ci.yml`: `permissions: contents: read` ở cấp workflow; mọi action ghim theo SHA đầy đủ kèm tag ở comment cuối dòng (gitleaks dùng SHA commit đã bóc từ tag chú thích `v2`); job mới `node-dependency-audit` chạy `npm ci` rồi `npm audit --omit=dev --audit-level=high` cho `frontend/` và `discord/` (matrix). Các dòng `--ignore-vuln` orjson giữ nguyên.
- `docker-compose.yml`:
  - `app`, `worker`, `discord`, `web`: `cap_drop: [ALL]` và `no-new-privileges:true`; `web` thêm lại `NET_BIND_SERVICE` cho Caddy.
  - `otel-collector`: bỏ `user: "0:0"` và mount `/:/hostfs:ro`; chạy `10001:${OTEL_LOG_GID:-10001}`, `cap_drop: [ALL]`, `read_only`, chỉ mount `/proc` và `/sys` (đọc-chỉ) dưới `/hostfs` cùng thư mục log Docker.
  - Mạng mới `chisa_telemetry` (internal) cho app, worker và collector; collector rời `chisa_data` (không cần Postgres/Redis).
- Test: `tests/unit/security/test_deployment_security.py` thêm hai test chính sách compose.

## 2. Quyết định

- Log JSON của Docker mặc định `root:root 0640`; collector non-root cần host cấp quyền đọc (ví dụ ACL cho gid `OTEL_LOG_GID`). Không có quyền, receiver `filelog` chỉ báo lỗi permission, metric và trace vẫn chạy.
- Chưa ghim image theo digest (nằm ngoài phạm vi lần này).

## 4. Kiểm tra

- `tests/unit/security`: 593 passed. `scripts/ci/check_ram_budget.py`: PASS (6440M / 6656M). Docker CLI có sẵn nhưng `compose config -q` dừng vì thiếu biến bắt buộc; YAML parse bằng PyYAML qua.

## 5. Chưa kiểm tra

- Chưa chạy collector thật: hostmetrics `filesystem` với `/hostfs` chỉ có `/proc` và `/sys` có thể bỏ qua một số mount; cần xem trên VPS.
- Quyền đọc log Docker của uid 10001 trên host thật.

## 6. Việc còn lại

- Ghim image theo digest; lịch nhắc review ngoại lệ orjson.
