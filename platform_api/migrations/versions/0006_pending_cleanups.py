"""Deleted threads whose files still need removing."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pending_cleanups",
        sa.Column("conversation_id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("conversation_id", name="pk_pending_cleanups"),
        schema="chat",
    )
    op.create_index("ix_pending_cleanups_created", "pending_cleanups", ["created_at"], schema="chat")


def downgrade() -> None:
    op.drop_table("pending_cleanups", schema="chat")
