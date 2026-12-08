# Production deployment security baseline

This document operationalizes `SEC-07`, `SEC-DATA-003`, `SEC-DATA-004`, and `TD-021` for the supplied Compose deployment.

## Secrets and rotation

Provision `POSTGRES_PASSWORD_FILE`, `REDIS_PASSWORD_FILE`, and `QDRANT_API_KEY` from the deployment secret manager. The two file variables must reference files outside version control; `secrets/` is intentionally ignored. Never place production values in `.env`, a Compose file, logs, or a database URL committed to source.

Rotate a credential by creating a new secret version, applying it to the dependent service, verifying its health, then revoking the previous version. PostgreSQL and Redis rotation must be coordinated with their clients to avoid partial availability. Qdrant clients use `QDRANT_API_KEY`; rotate it through the deployment secret manager and redeploy Qdrant plus the application as one controlled change.

## Network and transport

`chisa_data` is an internal Compose network. PostgreSQL, Redis, and Qdrant have no host-published ports. The application is bound only to loopback by default; deploy a managed ingress/reverse proxy in front of it.

The ingress MUST terminate TLS 1.2 or later, validate certificates, redirect HTTP to HTTPS, and set HSTS. Use TLS or mTLS for any service traffic that leaves the private deployment network. Do not expose database, cache, vector-store, or object-store ports through the ingress.

## Persistence and encryption at rest

PostgreSQL, Redis AOF, Qdrant storage, object storage, and backups MUST use encrypted volumes/buckets with KMS-managed keys. Test restore procedures at least quarterly. Redis persists AOF with `everysec`; its ACL disables the default user and grants the application account only after a password is loaded from the runtime secret mount.

## Deployment checks

Before release, verify that the secret files are provisioned, `QDRANT_API_KEY` is supplied, no data service has a host port, ingress TLS is valid, encrypted storage and backup retention are configured, and logs contain no secret values.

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
