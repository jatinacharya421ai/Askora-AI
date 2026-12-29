from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from askora.auth import models as _auth_models  # noqa: F401 - resolves the auth.users foreign key
from askora.shared.database import Base, CreatedAt, Timestamps, id_check


def _owned_thread(name: str) -> ForeignKeyConstraint:
    """Children carry the owner, so a cross-owner child cannot be stored."""
    return ForeignKeyConstraint(
        ["user_id", "conversation_id"],
        ["chat.conversations.user_id", "chat.conversations.id"],
        name=name,
        ondelete="CASCADE",
    )


class Conversation(Timestamps, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        id_check(),
        CheckConstraint("btrim(title) <> ''", name="title_nonblank"),
        UniqueConstraint("user_id", "id", name="uq_conversations_user_id_id"),
        Index("ix_conversations_user_updated", "user_id", text("updated_at DESC")),
        {"schema": "chat"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("auth.users.id"))
    title: Mapped[str] = mapped_column(String(100))


class Document(CreatedAt, Base):
    __tablename__ = "documents"
    __table_args__ = (
        _owned_thread("fk_documents_conversation"),
        Index("ix_documents_conversation", "conversation_id", "id"),
        {"schema": "chat"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[str] = mapped_column(Text)
    conversation_id: Mapped[str] = mapped_column(Text)
    file_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    pages: Mapped[int] = mapped_column(Integer)
    chunks: Mapped[int] = mapped_column(Integer)


class PendingCleanup(CreatedAt, Base):
    """A deleted thread whose files and vectors may still exist."""

    __tablename__ = "pending_cleanups"
    __table_args__ = (Index("ix_pending_cleanups_created", "created_at"), {"schema": "chat"})

    conversation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text)


def _array(column: str) -> CheckConstraint:
    return CheckConstraint(f"jsonb_typeof({column}) = 'array'", name=f"{column}_is_array")


class Message(CreatedAt, Base):
    __tablename__ = "messages"
    __table_args__ = (
        id_check(),
        _owned_thread("fk_messages_conversation"),
        CheckConstraint("role IN ('user', 'assistant')", name="role_allowed"),
        CheckConstraint("octet_length(content) <= 200000", name="content_size"),
        _array("artifacts"),
        _array("attachments"),
        _array("images"),
        _array("sources"),
        Index(
            "ix_messages_thread_recent",
            "user_id",
            "conversation_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        {"schema": "chat"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text)
    conversation_id: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    agent: Mapped[str | None] = mapped_column(Text)
    artifacts: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    attachments: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    images: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    sources: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
