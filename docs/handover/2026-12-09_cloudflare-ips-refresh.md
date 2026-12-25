# Lệnh làm mới dải IP Cloudflare

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `feat/cloudflare-ips-refresh` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | STD-SEC-002, STD-DOC-007 (không đổi hành vi API) |

## 1. Thay đổi

- **`scripts/refresh_cloudflare_ips.py`** (chỉ stdlib). Nguồn chính: `https://www.cloudflare.com/ips-v4` và `/ips-v6` (văn bản thuần, chính thức). Kiểm từng dòng bằng `ipaddress.ip_network(strict=True)`, bỏ trùng, rồi dựng lại `deploy/caddy/cloudflare_ips.caddy` đúng định dạng cũ (giữ `172.28.0.20/32` của `cloudflared`, thêm ngày tải vào chú thích đầu). Danh sách không đổi thì không ghi file, tránh nhiễu diff vì ngày.
- **Từ chối ghi** khi một danh sách rỗng, có dòng không hợp lệ, lỗi mạng, hoặc IPv4/IPv6 co lại quá một nửa so với file hiện tại. Mã thoát: 0 ổn, 1 `--check` thấy file cũ, 2 bị từ chối.
- **Chế độ**: `--check` (không ghi, thoát 1 nếu cũ), `--dry-run` (in diff, không ghi).
- **Makefile**: `make cloudflare-ips` (`ARGS="--dry-run"`) và `make cloudflare-ips-check`.
- **Tài liệu**: ghi chú làm mới trong `docs/SECURITY_DEPLOYMENT.md` và `docs/DEPLOYMENT_RUNBOOK.md`; gỡ ký hiệu xung đột merge (`<<<<<<<`, `=======`, `>>>>>>>`) còn sót trong `docs/SECURITY_DEPLOYMENT.md`, giữ cả hai mục (Cloudflare và Turnstile).

## 2. Quyết định

- Không in biến `TRUSTED_PROXY_CIDRS`: biến này chỉ chứa Caddy (`172.28.0.10/32`), không lặp dải Cloudflare, nên không cần.
- Dùng `urllib` thay `httpx` để script không phụ thuộc môi trường app; chỉ chấp nhận HTTPS.
- Không dùng JSON API `api.cloudflare.com/client/v4/ips`: hai file văn bản đủ và đơn giản hơn.

## 3. Kiểm tra

- Unit: `tests/unit/security/test_refresh_cloudflare_ips.py` (dựng định dạng, round-trip với file thật, dòng sai, danh sách rỗng, bỏ trùng, ngưỡng co, ghi, không đổi, `--check`, `--dry-run`, từ chối giữ nguyên file, lỗi mạng, HTTP thường), mạng được giả lập. `test_production_deployment_config.py` vẫn pass.
- Thật: `--dry-run` và `--check` với cloudflare.com cho kết quả "up to date" (danh sách hiện hành khớp file đã commit).

## 4. Việc còn lại

- Có thể gắn `make cloudflare-ips-check` vào cron hoặc CI định kỳ khi Sếp muốn.
