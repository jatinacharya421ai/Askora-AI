"""Credit reservations and grants."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "credit_reservations",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("amount", sa.BigInteger, nullable=False),
        sa.Column("reason", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_credit_reservations"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["auth.users.id"], name="fk_credit_reservations_user_id", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("id ~ '^[0-9a-f]{24}$'", name=op.f("ck_credit_reservations_id_format")),
        sa.CheckConstraint("amount BETWEEN 1 AND 1000", name=op.f("ck_credit_reservations_amount_range")),
        sa.CheckConstraint(
            "status IN ('reserved', 'committed', 'refunded')",
            name=op.f("ck_credit_reservations_status_allowed"),
        ),
        schema="auth",
    )
    op.create_index(
        "ix_credit_reservations_user_created",
        "credit_reservations",
        ["user_id", sa.text("created_at DESC")],
        schema="auth",
    )
    op.create_table(
        "credit_grants",
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("grant_key", sa.Text, nullable=False),
        sa.Column("amount", sa.BigInteger, nullable=False),
        sa.Column("plan", sa.Text, nullable=False),
        sa.Column("applied", sa.Boolean, nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("user_id", "grant_key", name="pk_credit_grants"),
        sa.ForeignKeyConstraint(["user_id"], ["auth.users.id"], name="fk_credit_grants_user_id"),
        sa.CheckConstraint("amount > 0", name=op.f("ck_credit_grants_amount_positive")),
        schema="auth",
    )
    op.create_index("ix_credit_grants_grant_key", "credit_grants", ["grant_key"], schema="auth")


def downgrade() -> None:
    op.drop_table("credit_grants", schema="auth")
    op.drop_table("credit_reservations", schema="auth")
