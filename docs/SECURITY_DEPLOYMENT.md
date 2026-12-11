# Production deployment security baseline

This document operationalizes `SEC-07`, `SEC-DATA-003`, `SEC-DATA-004`, and `TD-021` for the supplied Compose deployment.

## Secrets and rotation

Provision `POSTGRES_PASSWORD_FILE`, `REDIS_PASSWORD_FILE`, and `QDRANT_API_KEY` from the deployment secret manager. The two file variables must reference files outside version control; `secrets/` is intentionally ignored. Never place production values in `.env`, a Compose file, logs, or a database URL committed to source.

The Discord bot connects as the dedicated `chisa_bot` Postgres role, whose password is the `CHISA_BOT_PASSWORD_FILE` secret and which holds table-level grants on the four adapter tables only (SEC-2). Alembic revision `c5e7a9b1d3f6` creates the role (idempotent, `NOLOGIN`, no secret access); `python -m app.ops.ensure_db_roles` then sets the login password from the secret on every `migrate` run, so rotating it is a secret change plus a `migrate` rerun. The `chisa` owner password is never mounted into the bot.

The bot-to-Postgres hop stays plaintext on the internal `chisa_data` network (`DATABASE_SSL_MODE=disable`); outside that network use `verify-full` with `DATABASE_SSL_CA_FILE`. Unverified TLS is not supported.

Rotate a credential by creating a new secret version, applying it to the dependent service, verifying its health, then revoking the previous version. PostgreSQL and Redis rotation must be coordinated with their clients to avoid partial availability. Qdrant clients use `QDRANT_API_KEY`; rotate it through the deployment secret manager and redeploy Qdrant plus the application as one controlled change.

## Network and transport

`chisa_data` is an internal Compose network. PostgreSQL, Redis, and Qdrant have no host-published ports. The application is bound only to loopback by default; deploy a managed ingress/reverse proxy in front of it.

The ingress MUST terminate TLS 1.2 or later, validate certificates, redirect HTTP to HTTPS, and set HSTS. Use TLS or mTLS for any service traffic that leaves the private deployment network. Do not expose database, cache, vector-store, or object-store ports through the ingress.

## Persistence and encryption at rest

PostgreSQL, Redis AOF, Qdrant storage, object storage, and backups MUST use encrypted volumes/buckets with KMS-managed keys. Test restore procedures at least quarterly. Redis persists AOF with `everysec`; its ACL disables the default user and grants the application account only after a password is loaded from the runtime secret mount.

## Deployment checks

Before release, verify that the secret files are provisioned, `QDRANT_API_KEY` is supplied, no data service has a host port, ingress TLS is valid, encrypted storage and backup retention are configured, and logs contain no secret values.

## Cloudflare (free plan)

Cloudflare can sit in front of Caddy without changing the application. Two things make that safe: Caddy reads the real client address only from trusted proxies (`deploy/caddy/cloudflare_ips.caddy`), and every streamed response sends an SSE comment heartbeat (`SSE_HEARTBEAT_SECONDS`, default 15 s) because the free plan returns 524 after 100 s without a byte.

### Real client address

Caddy trusts `CF-Connecting-IP` and `X-Forwarded-For` only from the Cloudflare ranges listed in `deploy/caddy/cloudflare_ips.caddy` and from the `cloudflared` container (`172.28.0.20`). It then sends the API a single `X-Forwarded-For` holding the validated address and drops `CF-Connecting-IP`. A client that reaches the origin directly cannot spoof either header: Caddy ignores them from any other peer, so rate limits and quotas key on the real address, with or without Cloudflare. The API still trusts only Caddy (`TRUSTED_PROXY_CIDRS=172.28.0.10/32`). Nothing is downloaded at runtime. When Cloudflare announces new ranges, run `make cloudflare-ips` (add `ARGS="--dry-run"` to preview the diff), review it, commit, and redeploy `web`; `make cloudflare-ips-check` exits non-zero when the file is outdated and writes nothing, so it can back a cron or CI job. The command reads https://www.cloudflare.com/ips-v4 and https://www.cloudflare.com/ips-v6, validates every entry as a strict CIDR, keeps the `cloudflared` peer, and refuses to write when a list is empty, invalid, or loses more than half of its entries. `TRUSTED_PROXY_CIDRS` lists only Caddy, so it never needs these ranges.

### Deploy mode A: Cloudflare Tunnel (recommended)

The origin makes an outbound connection only, so ports 80 and 443 can stay closed.

1. In Zero Trust, create a tunnel and a public hostname pointing to `http://web:80`. Put the tunnel token in `.env` as `CLOUDFLARE_TUNNEL_TOKEN` (never commit it).
2. Set `CHISA_SITE_ADDRESS=:80` in `.env` (Cloudflare terminates TLS; `CHISA_DOMAIN` must still be set; `CHISA_ACME_EMAIL` is optional because Caddy serves plain HTTP and requests no certificates; in direct HTTPS mode it stays required and an empty value stops Caddy at startup).
3. Start with the profile and the override that removes the published ports (needs Docker Compose v2.24 or newer for `!reset`; on older versions delete the `ports` of `web` by hand):

```bash
docker compose -f docker-compose.yml -f deploy/compose.tunnel.override.yml --profile tunnel up -d
```

### Deploy mode B: proxied DNS

Keep direct HTTPS (`CHISA_SITE_ADDRESS` empty). Proxy the DNS record, set SSL/TLS to Full (strict), and let the host firewall accept 80/443 only from the Cloudflare ranges so nobody can bypass the proxy and its rules.

### Owner dashboard checklist

- DNS: the record is proxied (orange cloud).
- SSL/TLS: mode Full (strict); Always Use HTTPS on; minimum TLS version 1.2. Leave HSTS to Caddy (it already sends it); do not enable it a second time.
- Security: Free Managed Ruleset on. The single free rate-limiting rule goes on `/api/v1/auth/*`. A custom WAF rule blocks `/docs`, `/redoc` and `/openapi.json` (Caddy already answers 404; this stops them at the edge).
- Bot Fight Mode stays off until tested: the free plan cannot exempt paths and it may challenge `fetch` and SSE requests.
- Caching, Cache Rules: cache `/assets/*` only; bypass cache for `/api/*`, `/health` and `/ready`.
- Speed: turn off Rocket Loader, Auto Minify and Email Obfuscation. They inject or rewrite scripts and break the CSP (`script-src 'self'`).
- Zero Trust: put Cloudflare Access in front of observability or any admin surface if it is ever exposed; none is public today.
- R2 for vision uploads: set `VISION_STORAGE_BACKEND=r2` with the `VISION_S3_*` settings (bucket, endpoint `https://<account_id>.r2.cloudflarestorage.com`, keys), so images do not depend on the VPS disk. Keep the bucket private.
- Email Routing only receives mail; transactional mail still goes through the SMTP settings.

## Bot protection (Cloudflare Turnstile)

Turnstile guards the endpoints bots abuse: register, login, forgot-password, resend-verification, and a guest's first chat turn (`POST /api/v2/chat/turns` with no earlier turn in the thread). It is off by default (`TURNSTILE_ENABLED=false`), so development and tests need no keys.

Owner steps in the Cloudflare dashboard (not automated):

1. Open Turnstile, then Add widget. Choose widget mode **Managed** and list the production hostnames (for example `chisa.example.com`).
2. Copy the site key and secret key into `.env`: `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`. Keep the secret out of version control and logs.
3. Set `TURNSTILE_ENABLED=true` and redeploy. In production the app refuses to start if either key is missing or still a template value.

How it behaves:

- The web client reads `turnstile_site_key` from `GET /api/v1/auth/capabilities` (null while disabled), loads `api.js` lazily only then, and sends the widget token in the `X-Turnstile-Token` request header.
- The server verifies the token against Cloudflare `siteverify` with the client address from the trusted-proxy logic (`TRUSTED_PROXY_CIDRS`). A missing, invalid, or expired token returns `403` with header `X-Error-Code: human_check_failed`.
- Policy: **fail closed**. If Cloudflare is unreachable or times out (`TURNSTILE_TIMEOUT_SECONDS`), the request is rejected, because the guarded routes send e-mail or spend LLM budget. Turn the flag off to restore service during a prolonged Cloudflare outage.
- Logs carry only the outcome (`passed`, `failed`, `verify_unreachable`), never the token or secret. The Caddy CSP allows `https://challenges.cloudflare.com` for scripts, frames, and connections.
