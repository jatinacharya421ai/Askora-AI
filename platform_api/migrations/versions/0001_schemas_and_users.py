"""Schemas and users."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    for schema in ("auth", "chat", "billing"):
        op.execute(f"CREATE SCHEMA {schema}")
    op.create_table(
        "users",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("firebase_uid", sa.Text, nullable=False),
        sa.Column("email", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("avatar", sa.Text, nullable=False),
        sa.Column("provider", sa.Text, nullable=False),
        sa.Column("plan", sa.Text, nullable=False, server_default="free"),
        sa.Column("credits", sa.BigInteger, nullable=False),
        sa.Column("total_credits", sa.BigInteger, nullable=False),
        sa.Column("plan_expires_at", TIME, nullable=True),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("firebase_uid", name="uq_users_firebase_uid"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{24}$'", name=op.f("ck_users_id_format")),
        sa.CheckConstraint("credits >= 0", name=op.f("ck_users_credits_nonnegative")),
        sa.CheckConstraint("total_credits >= 0", name=op.f("ck_users_total_credits_nonnegative")),
        schema="auth",
    )


def downgrade() -> None:
    op.drop_table("users", schema="auth")
    for schema in ("billing", "chat", "auth"):
        op.execute(f"DROP SCHEMA {schema}")
