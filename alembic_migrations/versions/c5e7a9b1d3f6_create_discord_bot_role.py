"""Create the least-privilege Postgres role for the Discord bot (SEC-2).

The bot only touches four adapter tables, so it gets table-level grants on exactly those and nothing
else. The role is NOLOGIN here: migrations read no secrets, and `python -m app.ops.ensure_db_roles`
sets the login password from the Docker secret on every `migrate` run.

Reversibility: reversible - no data is touched; `migrate` restores the grants and the login.
Revision ID: c5e7a9b1d3f6
Revises: b4d6f8a0c2e5
Create Date: 2026-12-11
"""

from alembic import op

revision = "c5e7a9b1d3f6"
down_revision = "b4d6f8a0c2e5"
branch_labels = None
depends_on = None

BOT_ROLE = "chisa_bot"

# Exactly what discord/src/{repositories,security} reads and writes; a test keeps this list honest.
BOT_TABLE_PRIVILEGES = {
    "discord_users": "SELECT, INSERT, UPDATE, DELETE",
    "guild_settings": "SELECT, INSERT, UPDATE, DELETE",
    "guild_clear_cutoffs": "SELECT, INSERT, UPDATE",
    "discord_interactions": "SELECT, INSERT, UPDATE, DELETE",
}

CREATE_ROLE_IF_ABSENT = f"""
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{BOT_ROLE}') THEN
        CREATE ROLE {BOT_ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
    END IF;
END $$
"""

# BIGSERIAL ids need USAGE on their sequences for INSERT ... DEFAULT.
GRANT_SEQUENCE_USAGE = f"""
DO $$
DECLARE
    seq text;
BEGIN
    FOR seq IN
        SELECT pg_get_serial_sequence(t, 'id')
        FROM unnest(ARRAY['discord_users', 'guild_settings', 'discord_interactions']) AS t
    LOOP
        EXECUTE format('GRANT USAGE ON SEQUENCE %s TO {BOT_ROLE}', seq);
    END LOOP;
END $$
"""


def table_grant_statements() -> list[str]:
    """Reset then grant, so rerunning converges on the declared privileges."""
    tables = ", ".join(BOT_TABLE_PRIVILEGES)
    statements = [f"REVOKE ALL ON {tables} FROM {BOT_ROLE}"]
    statements += [
        f"GRANT {privileges} ON {table} TO {BOT_ROLE}"
        for table, privileges in BOT_TABLE_PRIVILEGES.items()
    ]
    return statements


def upgrade() -> None:
    op.execute(CREATE_ROLE_IF_ABSENT)
    for statement in table_grant_statements():
        op.execute(statement)
    op.execute(GRANT_SEQUENCE_USAGE)


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON {', '.join(BOT_TABLE_PRIVILEGES)} FROM {BOT_ROLE}")
    op.execute(f"ALTER ROLE {BOT_ROLE} NOLOGIN")
