"""Conversations, documents and messages."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)
ARRAYS = ("artifacts", "attachments", "images", "sources")


def _owned_thread(name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id", "conversation_id"],
        ["chat.conversations.user_id", "chat.conversations.id"],
        name=name,
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        sa.UniqueConstraint("user_id", "id", name="uq_conversations_user_id_id"),
        sa.ForeignKeyConstraint(["user_id"], ["auth.users.id"], name="fk_conversations_user_id"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{24}$'", name=op.f("ck_conversations_id_format")),
        sa.CheckConstraint("btrim(title) <> ''", name=op.f("ck_conversations_title_nonblank")),
        schema="chat",
    )
    op.create_index(
        "ix_conversations_user_updated",
        "conversations",
        ["user_id", sa.text("updated_at DESC")],
        schema="chat",
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("conversation_id", sa.Text, nullable=False),
        sa.Column("file_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("pages", sa.Integer, nullable=False),
        sa.Column("chunks", sa.Integer, nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        _owned_thread("fk_documents_conversation"),
        schema="chat",
    )
    op.create_index("ix_documents_conversation", "documents", ["conversation_id", "id"], schema="chat")
    op.create_table(
        "messages",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("conversation_id", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("agent", sa.Text, nullable=True),
        *(sa.Column(name, JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")) for name in ARRAYS),
        sa.Column("created_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        _owned_thread("fk_messages_conversation"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{24}$'", name=op.f("ck_messages_id_format")),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_messages_role_allowed")),
        sa.CheckConstraint("octet_length(content) <= 200000", name=op.f("ck_messages_content_size")),
        *(
            sa.CheckConstraint(f"jsonb_typeof({name}) = 'array'", name=op.f(f"ck_messages_{name}_is_array"))
            for name in ARRAYS
        ),
        schema="chat",
    )
    op.create_index(
        "ix_messages_thread_recent",
        "messages",
        ["user_id", "conversation_id", sa.text("created_at DESC"), sa.text("id DESC")],
        schema="chat",
    )


def downgrade() -> None:
    op.drop_table("messages", schema="chat")
    op.drop_table("documents", schema="chat")
    op.drop_table("conversations", schema="chat")
