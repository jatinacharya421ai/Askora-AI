"""Payments."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("order_id", sa.Text, nullable=False),
        sa.Column("payment_id", sa.Text, nullable=True),
        sa.Column("plan", sa.Text, nullable=False),
        sa.Column("amount", sa.BigInteger, nullable=False),
        sa.Column("currency", sa.Text, nullable=False),
        sa.Column("credits", sa.BigInteger, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_payments"),
        sa.UniqueConstraint("order_id", name="uq_payments_order_id"),
        sa.ForeignKeyConstraint(["user_id"], ["auth.users.id"], name="fk_payments_user_id"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{24}$'", name=op.f("ck_payments_id_format")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_amount_positive")),
        sa.CheckConstraint("credits > 0", name=op.f("ck_payments_credits_positive")),
        sa.CheckConstraint(
            "status IN ('created', 'paid', 'failed')", name=op.f("ck_payments_status_allowed")
        ),
        schema="billing",
    )
    op.create_index(
        "ix_payments_user_created", "payments", ["user_id", sa.text("created_at DESC")], schema="billing"
    )


def downgrade() -> None:
    op.drop_table("payments", schema="billing")
