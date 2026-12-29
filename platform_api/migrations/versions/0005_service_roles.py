"""Give each runtime role its own schema.

The roles are created outside migrations (see deploy/postgres/init-roles.sh)
because they carry passwords. A database without them, such as a disposable test
database, simply skips the matching grant."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMAS = ("auth", "chat", "billing")


def _for_role(schema: str, statements: str) -> str:
    return f"""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'askora_{schema}') THEN
        {statements}
      END IF;
    END $$"""


def upgrade() -> None:
    for schema in SCHEMAS:
        role = f"askora_{schema}"
        op.execute(
            _for_role(
                schema,
                f"""
        GRANT USAGE ON SCHEMA {schema} TO {role};
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role};
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {role};
        ALTER DEFAULT PRIVILEGES IN SCHEMA {schema}
          GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role};
        ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT USAGE, SELECT ON SEQUENCES TO {role};""",
            )
        )


def downgrade() -> None:
    for schema in SCHEMAS:
        role = f"askora_{schema}"
        op.execute(
            _for_role(
                schema,
                f"""
        ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON TABLES FROM {role};
        ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON SEQUENCES FROM {role};
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA {schema} FROM {role};
        REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM {role};
        REVOKE ALL ON SCHEMA {schema} FROM {role};""",
            )
        )
