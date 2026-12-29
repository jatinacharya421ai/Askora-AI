"""PDF parsing, chunking, embeddings and owner-scoped retrieval."""

import asyncio
import io
import uuid
from dataclasses import dataclass
from typing import Protocol

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from qdrant_client import AsyncQdrantClient, models

from .errors import AgentError, not_configured

MAX_PAGES = 300
CHUNK_CHARS = 1000
CHUNK_OVERLAP = 150
MIN_CHUNK_CHARS = 20
EMBED_BATCH = 100
UPSERT_BATCH = 256
TOP_K = 6
MIN_SCORE = 0.35


@dataclass(frozen=True)
class Chunk:
    page: int
    text: str


@dataclass(frozen=True)
class Hit:
    file_id: str
    name: str
    page: int
    text: str
    score: float


@dataclass(frozen=True)
class Indexed:
    pages: int
    chunks: int


class Embedder(Protocol):
    async def documents(self, texts: list[str]) -> list[list[float]]: ...

    async def query(self, text: str) -> list[float]: ...


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dimension: int):
        self._api_key = api_key
        self._model = model
        self._dimension = dimension
        self._client = None

    async def documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "RETRIEVAL_DOCUMENT")

    async def query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]

    async def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        if not self._api_key:
            raise not_configured("Reading documents")
        from google import genai
        from google.genai import types

        if self._client is None:
            options = types.HttpOptions(timeout=60_000)
            self._client = genai.Client(api_key=self._api_key, http_options=options)
        config = types.EmbedContentConfig(task_type=task, output_dimensionality=self._dimension)
        reply = await self._client.aio.models.embed_content(model=self._model, contents=texts, config=config)
        return [list(item.values) for item in reply.embeddings or []]


def bad_pdf(message: str) -> AgentError:
    return AgentError(400, "bad_pdf", "This PDF could not be read", message)


def read_pages(data: bytes) -> list[str]:
    """Trimmed text per page. Blocking, so call it in a thread."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise bad_pdf("It is password protected. Upload an unlocked copy.")
        if len(reader.pages) > MAX_PAGES:
            raise bad_pdf(f"It has more than {MAX_PAGES} pages.")
        return [(page.extract_text() or "").replace("\x00", "").strip() for page in reader.pages]
    except AgentError:
        raise
    except Exception as exc:  # pypdf raises many types for damaged files
        raise bad_pdf("The file looks damaged. Try exporting it again.") from exc


def chunk_pages(pages: list[str]) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_CHARS, chunk_overlap=CHUNK_OVERLAP)
    return [
        Chunk(number, piece.strip())
        for number, text in enumerate(pages, start=1)
        for piece in splitter.split_text(text)
        if len(piece.strip()) > MIN_CHUNK_CHARS
    ]


class DocumentIndex:
    def __init__(self, qdrant: AsyncQdrantClient, embedder: Embedder, collection: str, dimension: int):
        self._qdrant = qdrant
        self._embedder = embedder
        self._collection = collection
        self._dimension = dimension
        self._ready = False
        self._lock = asyncio.Lock()

    async def ingest(
        self, user_id: str, conversation_id: str, file_id: str, name: str, data: bytes
    ) -> Indexed:
        pages = await asyncio.to_thread(read_pages, data)
        chunks = await asyncio.to_thread(chunk_pages, pages)
        if not chunks:
            raise AgentError(
                400,
                "no_text",
                "No readable text",
                "This PDF has no text to read. Scanned pages are not supported.",
            )
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH):
            vectors += await self._embedder.documents([c.text for c in chunks[start : start + EMBED_BATCH]])
        if len(vectors) != len(chunks):
            raise RuntimeError("embedding count does not match the chunks")
        await self._ensure_collection()
        points = [
            models.PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "file_id": file_id,
                    "name": name,
                    "page": chunk.page,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        for start in range(0, len(points), UPSERT_BATCH):
            await self._qdrant.upsert(self._collection, points[start : start + UPSERT_BATCH], wait=True)
        return Indexed(len(pages), len(chunks))

    async def search(self, user_id: str, conversation_id: str, question: str) -> list[Hit]:
        vector = await self._embedder.query(question)
        await self._ensure_collection()
        found = await self._qdrant.query_points(
            self._collection, query=vector, query_filter=_scope(user_id, conversation_id), limit=TOP_K
        )
        return [
            Hit(p.payload["file_id"], p.payload["name"], p.payload["page"], p.payload["text"], p.score)
            for p in found.points
            if p.score >= MIN_SCORE
        ]

    async def delete(self, user_id: str, conversation_id: str) -> None:
        await self._ensure_collection()
        selector = models.FilterSelector(filter=_scope(user_id, conversation_id))
        await self._qdrant.delete(self._collection, points_selector=selector, wait=True)

    async def ping(self) -> None:
        await self._qdrant.get_collections()

    async def _ensure_collection(self) -> None:
        async with self._lock:
            if self._ready:
                return
            if not await self._qdrant.collection_exists(self._collection):
                size = models.VectorParams(size=self._dimension, distance=models.Distance.COSINE)
                await self._qdrant.create_collection(self._collection, vectors_config=size)
                for field in ("user_id", "conversation_id", "file_id"):
                    await self._qdrant.create_payload_index(
                        self._collection, field, models.PayloadSchemaType.KEYWORD
                    )
            else:
                info = await self._qdrant.get_collection(self._collection)
                if info.config.params.vectors.size != self._dimension:
                    raise RuntimeError("EMBEDDING_DIM does not match the existing collection")
            self._ready = True


def _scope(user_id: str, conversation_id: str) -> models.Filter:
    """Both conditions, always: one alone could mix private documents."""
    return models.Filter(
        must=[
            models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id)),
            models.FieldCondition(key="conversation_id", match=models.MatchValue(value=conversation_id)),
        ]
    )
