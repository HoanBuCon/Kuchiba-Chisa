# Chisa AI: the single entry point for development, checks and operations.
# Works with GNU make + Git Bash on Windows and with sh on Linux/macOS: `make help`.

.DEFAULT_GOAL := help
.PHONY: help install env dev-start dev-restart dev-stop dev-status dev-logs dev-check dev-smoke \
	dev-migrate dev-bootstrap dev-backfill-lore-acl test test-isolated lint openapi-check evals-validate \
	cloudflare-ips cloudflare-ips-check \
	migrate migrate-new worker docker-up docker-down docker-logs clean

# Interpreter, detected once: project venv first (Windows, then POSIX layout), else PATH.
PY := $(firstword $(wildcard venv/Scripts/python.exe venv/bin/python .venv/Scripts/python.exe .venv/bin/python) python)

# Optional extra arguments for the dev stack, tests and ingestion (see `make help`).
ARGS ?=
DEV_STACK = $(PY) -m scripts.dev_stack

help:                          ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*##"}; {printf "  %-22s %s\n", $$1, $$2}'
	@echo ""
	@echo "  Extra arguments: make dev-start ARGS=\"--discord\" | make test ARGS=\"tests/unit/test_x.py -k name\""

install:                       ## Install all dependencies into the venv
	$(PY) -m pip install -r requirements-dev.txt

env:                           ## Sync .env files with .env.example: plan, then confirm (ARGS="--dry-run --yes --generate-secrets --only discord")
	$(PY) -m scripts.sync_env $(ARGS)

# ── Local development stack (Docker infra + host apps; never deletes data) ───

dev-start:                     ## Start infra, migrate, run backend/worker/frontend (ARGS="--discord --no-frontend")
	$(DEV_STACK) start $(ARGS)

dev-restart:                   ## Stop the apps, then start again (ARGS as dev-start)
	$(DEV_STACK) restart $(ARGS)

dev-stop:                      ## Stop the apps (ARGS="--infra" also stops Postgres/Redis/Qdrant, data kept)
	$(DEV_STACK) stop $(ARGS)

dev-status:                    ## Show infra, migrations and app state (starts nothing)
	$(DEV_STACK) status

dev-logs:                      ## Scrubbed service logs (SERVICE=backend ARGS="-n 50 -f")
	$(DEV_STACK) logs $(SERVICE) $(ARGS)

dev-check:                     ## Validate the development environment only (ARGS="--discord")
	$(DEV_STACK) check $(ARGS)

dev-smoke:                     ## Smoke test against the running dev stack
	$(DEV_STACK) test

dev-migrate:                   ## Start infra if needed and run Alembic through the dev stack
	$(DEV_STACK) migrate $(ARGS)

dev-bootstrap:                 ## Create the Qdrant aliases the runtime needs
	$(DEV_STACK) bootstrap

dev-backfill-lore-acl:         ## One-off: mark legacy dev lore access_scope=public
	$(DEV_STACK) backfill-lore-acl

# ── Quality gates ────────────────────────────────────────────────────────────

test:                          ## Unit tests, no Docker needed (ARGS="path -k expr")
	$(PY) -m pytest -q --ignore=tests/integration $(ARGS)

test-isolated:                 ## Full gates against disposable Docker services
	@set -e; \
		cleanup() { docker compose -p kuchiba-chisa-test -f docker-compose.test.yml down --volumes --remove-orphans; }; \
		trap cleanup EXIT; \
		docker compose -p kuchiba-chisa-test -f docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from test

lint:                          ## Ruff changed lines + ratchets (debt, complexity, file size) + import-linter
	$(PY) scripts/ruff_changed_lines.py
	$(PY) scripts/ruff_debt_ratchet.py
	$(PY) -m scripts.ci.check_code_ratchets
	$(PY) -c "import sys; from importlinter.cli import lint_imports_command; sys.exit(lint_imports_command())"

openapi-check:                 ## Fail if docs/api/openapi.json drifted from the app
	$(PY) -m scripts.ci.export_openapi --check

evals-validate:                ## Validate the golden eval sets
	$(PY) -m evals validate

cloudflare-ips:                ## Refresh deploy/caddy/cloudflare_ips.caddy from Cloudflare (ARGS="--dry-run")
	$(PY) -m scripts.refresh_cloudflare_ips $(ARGS)

cloudflare-ips-check:          ## Fail if cloudflare_ips.caddy is outdated; writes nothing
	$(PY) -m scripts.refresh_cloudflare_ips --check

# ── Database, worker, ingestion ──────────────────────────────────────────────

migrate:                       ## Run Alembic migrations to head
	$(PY) -m alembic upgrade head

migrate-new:                   ## New Alembic revision (make migrate-new MSG="add users table")
	$(PY) -m alembic revision --autogenerate -m "$(MSG)"

worker:                        ## Run the durable PostgreSQL background worker
	$(PY) -m app.worker

# ── Docker and housekeeping ──────────────────────────────────────────────────

docker-up:                     ## Start the production-shaped Docker services
	docker compose up -d

docker-down:                   ## Stop the Docker services
	docker compose down

docker-logs:                   ## Follow logs from all Docker services
	docker compose logs -f

clean:                         ## Remove Python caches and test artifacts (venv, node_modules, .git untouched)
	find . \( -name venv -o -name .venv -o -name node_modules -o -name .git \) -prune -o \
		\( -type d -name __pycache__ -o -type d -name .pytest_cache -o -type d -name .mypy_cache -o -type d -name .ruff_cache \) -prune -exec rm -rf {} +
	rm -rf htmlcov .coverage
