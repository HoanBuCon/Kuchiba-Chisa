# Database migration operations

## Ownership boundary

Alembic is the only owner of the production PostgreSQL schema. FastAPI and the
Discord adapter may read and write application rows, but they must never create,
repair, alter, or drop schema at startup. FastAPI readiness checks the current
`alembic_version` against the repository head and fails closed in production when
they differ.

## Forward migration procedure

1. Confirm the target release, database endpoint, maintenance window, and operator
   authorization. Never run a migration against an endpoint inferred from client
   input.
2. Review every migration between the deployed revision and the target head.
3. Take and verify a restorable PostgreSQL backup. A backup is mandatory before
   any destructive, data-rewriting, long-locking, or otherwise irreversible
   migration.
4. Stop or drain application writers when the reviewed migration requires it.
5. Record the starting revision with `python -m alembic current`.
6. Run `python -m alembic upgrade head` as a dedicated deployment step, before
   starting FastAPI or Discord.
7. Verify `python -m alembic current` reports the expected head and run
   `python -m alembic check` to detect ORM/migration drift.
8. Start services and verify readiness. A revision mismatch is a deployment
   failure; do not repair it from application startup.

## Expand and contract for bot-owned columns

The Discord bot is deployed separately from the schema, so a column it writes is retired in
two releases: the expand release stops writing it and relaxes constraints (`b4d6f8a0c2e5` made
`discord_interactions.user_message` nullable), and a later contract release drops it
(`2034836386be`). Never drop the column in the same release that stops writing it.

## Database roles

Revision `c5e7a9b1d3f6` creates the `chisa_bot` role as `NOLOGIN` with its table grants; migrations
read no secrets. `python -m app.ops.ensure_db_roles` runs after `alembic upgrade head` on every
`migrate` run and, when the file named by `CHISA_BOT_DB_PASSWORD_FILE` (Docker secret
`chisa_bot_password`) is present and non-empty, issues `ALTER ROLE chisa_bot LOGIN PASSWORD` with a
server-quoted literal. Without the secret the role stays `NOLOGIN` and a warning is logged, so fresh
development and test databases still migrate. Rotation is: change the secret, rerun `migrate`. The
statement reaches the server, so do not enable `log_statement=all` while it runs.

## Rollback and downgrade limitations

An Alembic downgrade is not automatically safe. Every revision docstring carries one
`Reversibility: <class> - <effect>` line, and a new revision must add it before release
together with any expected lock effects:

| Class | Meaning of `alembic downgrade -1` |
|---|---|
| `reversible` | Restores the previous schema; anything discarded is rebuilt by a later sync, ingestion or `migrate` run |
| `conditional` | Runs, but discards data that is not rebuilt or leaves part of the upgrade in place; read the effect and take a backup first |
| `restore-only` | Refuses, fails, or leaves a database that cannot be upgraded again; restore the verified backup |

`reversible` and `conditional` revisions must survive `upgrade`, `downgrade -1`, `upgrade` on an
empty database. `tests/integration/test_alembic_roundtrip.py` runs that for each of them on a scratch
database.

Generate revision ids with `make migrate-new MSG="..."` (`alembic revision`); never pick them by
hand, because look-alike ids are easy to confuse. Existing ids are not renamed.

Restore-only revisions:

- `f4eea57ac3c7`: the downgrade does not drop the enum types, so the next upgrade cannot create them.
- `3b24b1dd93b3`: the downgrade recreates `affection_logs` and `emotional_states`, which still exist.
- `7a8c9d0e1f2b`: the downgrade raises on purpose, as described below.

Migration `7a8c9d0e1f2b` adopts pre-existing Discord tables without deleting rows.
Its automatic downgrade deliberately refuses to drop those tables because their
ownership and data may predate Alembic. Roll back that release by restoring the
verified pre-migration backup or by applying a separately reviewed, explicitly
authorized forward repair/ownership migration. Do not bypass the guard with an
ad-hoc `DROP TABLE`.

For any failed migration:

1. Keep application writers stopped.
2. Capture the failure and current revision for the audit record.
3. If the migration transaction rolled back cleanly, correct it in a new reviewed
   deployment artifact and retry.
4. If data or schema was partially changed, restore the verified backup or follow
   the migration-specific recovery plan.
5. Run `alembic current`, `alembic check`, integrity checks, and application smoke
   tests before reopening traffic.

## CI drift gate

The isolated Compose verification upgrades an ephemeral PostgreSQL database to
head and then runs `python -m alembic check`. Any new model/schema drift blocks the
gate. The runtime revision check complements this CI test; it does not replace it
and never performs DDL.
