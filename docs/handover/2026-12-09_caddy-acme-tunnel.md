# Caddy: email ACME không còn bắt buộc ở chế độ Tunnel

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 2026-12-09 |
| Người thực hiện | Claude (Opus 5.5) |
| Nhánh / PR | `fix/caddy-acme-tunnel` (từ `HBC`), chưa có PR, chưa push |
| Yêu cầu | STD-SEC-002, STD-DOC-007 (không đổi hành vi API) |

## 1. Thay đổi

- `docker-compose.yml`: `CHISA_ACME_EMAIL` của `web` đổi từ `${...:?...}` sang `${CHISA_ACME_EMAIL:-}`, nên chế độ Tunnel không còn bị compose chặn.
- `deploy/compose.tunnel.override.yml`: đặt `CHISA_ACME_EMAIL` mặc định là địa chỉ giữ chỗ `tunnel-mode-unused@example.invalid`, vì Caddyfile giữ `email {$CHISA_ACME_EMAIL}` và Caddy báo lỗi cú pháp khi giá trị rỗng. Ở chế độ `:80` Caddy phục vụ HTTP thuần, không xin chứng chỉ nên địa chỉ này không bao giờ được dùng.
- Chế độ HTTPS trực tiếp vẫn bắt buộc: biến rỗng làm Caddy không khởi động (fail fast, thông báo lỗi của Caddy). Caddyfile, HSTS và các header không đổi.
- Tài liệu: `docs/SECURITY_DEPLOYMENT.md`, `docs/DEPLOYMENT_RUNBOOK.md`, chú thích trong `.env.example` và đầu Caddyfile.

## 2. Quyết định

- Không bỏ yêu cầu bằng cách cho Caddyfile một giá trị mặc định: làm vậy sẽ mất fail-fast ở chế độ trực tiếp và có thể đăng ký ACME bằng email giả.
- Compose không cho phép bắt buộc theo chế độ trong một file, nên fail-fast chuyển từ compose sang Caddy.

## 3. Kiểm tra

- Unit: `test_production_deployment_config.py::test_acme_email_is_required_for_direct_https_but_optional_in_tunnel_mode`.
- Thật: `docker compose config` với file env không có email: chế độ Tunnel ra giá trị giữ chỗ, chế độ trực tiếp ra chuỗi rỗng. `caddy validate` (caddy:2.8-alpine, không kéo ảnh): hợp lệ với `:80` kèm giữ chỗ, hợp lệ với hostname kèm email thật, lỗi `email: wrong argument count` khi email rỗng.

## 4. Chưa kiểm tra

- Chưa chạy Caddy thật qua tunnel với Cloudflare.
