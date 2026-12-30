"""Where document vectors live: Qdrant, or PostgreSQL with the pgvector extension."""

import uuid
from dataclasses import dataclass
from typing import Protocol

from psycopg_pool import AsyncConnectionPool
from qdrant_client import AsyncQdrantClient, models

from .config import Settings


@dataclass(frozen=True)
class Row:
    user_id: str
    conversation_id: str
    file_id: str
    name: str
    page: int
    text: str
    vector: list[float]


@dataclass(frozen=True)
class Hit:
    file_id: str
    name: str
    page: int
    text: str
    score: float


class VectorStore(Protocol):
    """Reads and deletes always take both owner IDs: one alone could mix private documents."""

    async def prepare(self) -> None: ...

    async def add(self, rows: list[Row]) -> None: ...

    async def search(
        self, user_id: str, conversation_id: str, vector: list[float], limit: int
    ) -> list[Hit]: ...

    async def delete(self, user_id: str, conversation_id: str) -> None: ...

    async def ping(self) -> None: ...

    async def close(self) -> None: ...


class QdrantStore:
    def __init__(self, client: AsyncQdrantClient, collection: str, dimension: int):
        self._client = client
        self._collection = collection
        self._dimension = dimension

    async def prepare(self) -> None:
        if not await self._client.collection_exists(self._collection):
            size = models.VectorParams(size=self._dimension, distance=models.Distance.COSINE)
            await self._client.create_collection(self._collection, vectors_config=size)
            for field in ("user_id", "conversation_id", "file_id"):
                await self._client.create_payload_index(
                    self._collection, field, models.PayloadSchemaType.KEYWORD
                )
            return
        info = await self._client.get_collection(self._collection)
        if info.config.params.vectors.size != self._dimension:
            raise RuntimeError("EMBEDDING_DIM does not match the existing collection")

    async def add(self, rows: list[Row]) -> None:
        points = [
            models.PointStruct(
                id=str(uuid.uuid4()),
                vector=row.vector,
                payload={
                    "user_id": row.user_id,
                    "conversation_id": row.conversation_id,
                    "file_id": row.file_id,
                    "name": row.name,
                    "page": row.page,
                    "text": row.text,
                },
            )
            for row in rows
        ]
        await self._client.upsert(self._collection, points, wait=True)

    async def search(self, user_id: str, conversation_id: str, vector: list[float], limit: int) -> list[Hit]:
        found = await self._client.query_points(
            self._collection, query=vector, query_filter=_scope(user_id, conversation_id), limit=limit
        )
        return [
            Hit(p.payload["file_id"], p.payload["name"], p.payload["page"], p.payload["text"], p.score)
            for p in found.points
        ]

    async def delete(self, user_id: str, conversation_id: str) -> None:
        selector = models.FilterSelector(filter=_scope(user_id, conversation_id))
        await self._client.delete(self._collection, points_selector=selector, wait=True)

    async def ping(self) -> None:
        await self._client.get_collections()

    async def close(self) -> None:
        await self._client.close()


def _scope(user_id: str, conversation_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id)),
            models.FieldCondition(key="conversation_id", match=models.MatchValue(value=conversation_id)),
        ]
    )


class PostgresStore:
    """Uses the "documents" schema, which the agent's own login owns (deploy/postgres/cloud.sql).

    Every search is limited to one conversation, so it compares that conversation's rows
    exactly and needs no approximate index."""

    def __init__(self, url: str, dimension: int):
        self._dimension = dimension
        # No idle connections, so a serverless database can go to sleep.
        self._pool = AsyncConnectionPool(
            url.replace("postgresql+psycopg://", "postgresql://", 1),
            min_size=0,
            max_size=4,
            max_idle=60,
            timeout=30,
            check=AsyncConnectionPool.check_connection,
            open=False,
        )

    async def prepare(self) -> None:
        async with await self._connection() as connection:
            # Two instances may start together, and IF NOT EXISTS alone can still collide.
            await connection.execute("SELECT pg_advisory_xact_lock(hashtext('documents.chunks'))")
            await connection.execute(
                f"""CREATE TABLE IF NOT EXISTS documents.chunks (
                      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                      user_id text NOT NULL,
                      conversation_id text NOT NULL,
                      file_id text NOT NULL,
                      name text NOT NULL,
                      page integer NOT NULL,
                      text text NOT NULL,
                      embedding vector({self._dimension:d}) NOT NULL
                    )"""
            )
            await connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_chunks_owner ON documents.chunks (user_id, conversation_id)"
            )
            found = await connection.execute(
                "SELECT atttypmod FROM pg_attribute"
                " WHERE attrelid = 'documents.chunks'::regclass AND attname = 'embedding'"
            )
            if (await found.fetchone())[0] != self._dimension:
                raise RuntimeError("EMBEDDING_DIM does not match the existing table")

    async def add(self, rows: list[Row]) -> None:
        async with await self._connection() as connection, connection.cursor() as cursor:
            await cursor.executemany(
                "INSERT INTO documents.chunks"
                " (user_id, conversation_id, file_id, name, page, text, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s::vector)",
                [
                    (r.user_id, r.conversation_id, r.file_id, r.name, r.page, r.text, _literal(r.vector))
                    for r in rows
                ],
            )

    async def search(self, user_id: str, conversation_id: str, vector: list[float], limit: int) -> list[Hit]:
        async with await self._connection() as connection:
            found = await connection.execute(
                "SELECT file_id, name, page, text, 1 - (embedding <=> %(vector)s::vector) AS score"
                " FROM documents.chunks"
                " WHERE user_id = %(user)s AND conversation_id = %(conversation)s"
                " ORDER BY embedding <=> %(vector)s::vector LIMIT %(limit)s",
                {
                    "vector": _literal(vector),
                    "user": user_id,
                    "conversation": conversation_id,
                    "limit": limit,
                },
            )
            return [Hit(*row) for row in await found.fetchall()]

    async def delete(self, user_id: str, conversation_id: str) -> None:
        async with await self._connection() as connection:
            await connection.execute(
                "DELETE FROM documents.chunks WHERE user_id = %s AND conversation_id = %s",
                (user_id, conversation_id),
            )

    async def ping(self) -> None:
        async with await self._connection() as connection:
            await connection.execute("SELECT 1")

    async def close(self) -> None:
        await self._pool.close()

    async def _connection(self):
        """A pooled connection. Leaving its block commits, or rolls back after an error."""
        await self._pool.open()
        return self._pool.connection()


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(map(repr, map(float, vector))) + "]"


def build_vectors(config: Settings) -> VectorStore:
    if config.agent_database_url:
        return PostgresStore(config.agent_database_url, config.embedding_dim)
    client = AsyncQdrantClient(
        url=config.qdrant_url,
        api_key=config.qdrant_api_key or None,
        timeout=30,
        check_compatibility=False,
    )
    return QdrantStore(client, config.qdrant_collection, config.embedding_dim)
