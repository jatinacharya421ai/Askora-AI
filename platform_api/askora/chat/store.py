"""Owner-scoped conversation statements. Every lookup filters by user."""

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from askora.shared.database import (
    Clock,
    Database,
    new_id,
    retry_id_conflict,
    utc_now,
    violates_foreign_key,
)
from askora.shared.errors import not_found

from .models import Conversation, Document, Message, PendingCleanup
from .schemas import DocumentIn, MessageIn
from .service import DEFAULT_TITLE, automatic_title, thread_not_found

LIST_LIMIT = 200
HISTORY_LIMIT = 500


class ChatStore:
    def __init__(self, database: Database, clock: Clock = utc_now):
        self._db = database
        self._clock = clock

    async def ping(self) -> None:
        await self._db.ping()

    async def create(self, user_id: str, title: str) -> Conversation:
        async def run() -> Conversation:
            now = self._clock()
            statement = (
                insert(Conversation)
                .values(id=new_id(), user_id=user_id, title=title, created_at=now, updated_at=now)
                .returning(Conversation)
            )
            async with self._db.transaction() as session:
                return (await session.scalars(statement)).one()

        try:
            return await retry_id_conflict(run)
        except IntegrityError as exc:
            if violates_foreign_key(exc):
                raise not_found("User not found.") from None
            raise

    async def recent(self, user_id: str) -> list[tuple[Conversation, list[Document]]]:
        async with self._db.transaction() as session:
            conversations = (
                await session.scalars(
                    select(Conversation)
                    .where(Conversation.user_id == user_id)
                    .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
                    .limit(LIST_LIMIT)
                )
            ).all()
            documents = await _documents(session, user_id, [c.id for c in conversations])
        return [(c, documents[c.id]) for c in conversations]

    async def get(self, user_id: str, conversation_id: str) -> tuple[Conversation, list[Document]]:
        async with self._db.transaction() as session:
            conversation = await _owned(session, user_id, conversation_id)
            documents = await _documents(session, user_id, [conversation_id])
        return conversation, documents[conversation_id]

    async def rename(
        self, user_id: str, conversation_id: str, title: str
    ) -> tuple[Conversation, list[Document]]:
        async with self._db.transaction() as session:
            conversation = (
                await session.scalars(
                    update(Conversation)
                    .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
                    .values(title=title, updated_at=self._clock())
                    .returning(Conversation)
                )
            ).one_or_none()
            if conversation is None:
                raise thread_not_found()
            documents = await _documents(session, user_id, [conversation_id])
        return conversation, documents[conversation_id]

    async def delete(self, user_id: str, conversation_id: str) -> None:
        async with self._db.transaction() as session:
            deleted = await session.scalar(
                delete(Conversation)
                .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
                .returning(Conversation.id)
            )
            if deleted is None:
                raise thread_not_found()
            # Saved with the deletion, so a crash or outage cannot lose the cleanup.
            await session.execute(
                insert(PendingCleanup).values(
                    conversation_id=conversation_id, user_id=user_id, created_at=self._clock()
                )
            )

    async def pending_cleanups(self, limit: int) -> list[tuple[str, str]]:
        """The oldest (user, thread) pairs still waiting."""
        async with self._db.transaction() as session:
            rows = await session.execute(
                select(PendingCleanup.user_id, PendingCleanup.conversation_id)
                .order_by(PendingCleanup.created_at)
                .limit(limit)
            )
            return [(row.user_id, row.conversation_id) for row in rows]

    async def cleanup_done(self, conversation_id: str) -> None:
        async with self._db.transaction() as session:
            await session.execute(
                delete(PendingCleanup).where(PendingCleanup.conversation_id == conversation_id)
            )

    async def messages(self, user_id: str, conversation_id: str, limit: int) -> list[Message]:
        """The newest `limit` messages, returned oldest first."""
        async with self._db.transaction() as session:
            await _owned(session, user_id, conversation_id)
            newest = (
                await session.scalars(
                    select(Message)
                    .where(Message.user_id == user_id, Message.conversation_id == conversation_id)
                    .order_by(Message.created_at.desc(), Message.id.desc())
                    .limit(limit)
                )
            ).all()
        return list(reversed(newest))

    async def append(self, user_id: str, conversation_id: str, batch: list[MessageIn]) -> list[Message]:
        async def run() -> list[Message]:
            async with self._db.transaction() as session:
                # The row lock orders concurrent turns and protects a manual title.
                conversation = await _owned(session, user_id, conversation_id, lock=True)
                now = self._clock()
                rows = [
                    _message_row(user_id, conversation_id, message, now + timedelta(milliseconds=index))
                    for index, message in enumerate(batch)
                ]
                for row in rows:
                    await session.execute(insert(Message).values(**row))
                changes: dict[str, Any] = {"updated_at": now}
                if conversation.title == DEFAULT_TITLE and (title := automatic_title(batch)):
                    changes["title"] = title
                await session.execute(
                    update(Conversation).where(Conversation.id == conversation_id).values(**changes)
                )
            return [Message(**row) for row in rows]

        return await retry_id_conflict(run)

    async def add_document(self, user_id: str, conversation_id: str, document: DocumentIn) -> None:
        async with self._db.transaction() as session:
            await _owned(session, user_id, conversation_id, lock=True)
            now = self._clock()
            await session.execute(
                insert(Document).values(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    file_id=document.file_id,
                    name=_clean(document.name),
                    pages=document.pages,
                    chunks=document.chunks,
                    created_at=now,
                )
            )
            await session.execute(
                update(Conversation).where(Conversation.id == conversation_id).values(updated_at=now)
            )


async def _owned(
    session: AsyncSession, user_id: str, conversation_id: str, *, lock: bool = False
) -> Conversation:
    query = select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    conversation = await session.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        raise thread_not_found()
    return conversation


async def _documents(
    session: AsyncSession, user_id: str, conversation_ids: list[str]
) -> dict[str, list[Document]]:
    grouped: dict[str, list[Document]] = defaultdict(list)
    if conversation_ids:
        rows = await session.scalars(
            select(Document)
            .where(Document.user_id == user_id, Document.conversation_id.in_(conversation_ids))
            .order_by(Document.id)
        )
        for row in rows:
            grouped[row.conversation_id].append(row)
    return grouped


def _message_row(user_id: str, conversation_id: str, message: MessageIn, created_at) -> dict[str, Any]:
    wire = _clean(message.wire())
    for artifact in wire["artifacts"]:
        if artifact["createdAt"] is None:
            artifact["createdAt"] = created_at.isoformat().replace("+00:00", "Z")
    return {
        "id": new_id(),
        "user_id": user_id,
        "conversation_id": conversation_id,
        "role": wire["role"],
        "content": wire["content"],
        "agent": wire["agent"] or None,
        "artifacts": wire["artifacts"],
        "attachments": wire["attachments"],
        "images": wire["images"],
        "sources": wire["sources"],
        "created_at": created_at,
    }


def _clean(value: Any) -> Any:
    """PostgreSQL text and JSONB cannot store NUL characters."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value
