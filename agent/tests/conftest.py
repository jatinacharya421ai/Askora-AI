"""Fakes for providers and private services. They live only in tests."""

import asyncio
import io
import json
import sys
from contextlib import asynccontextmanager

import fakeredis
import httpx
import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from pypdf import PdfWriter
from qdrant_client import AsyncQdrantClient
from reportlab.pdfgen import canvas

from app.config import Settings
from app.main import create_app
from app.vectors import QdrantStore

TOKEN = "internal-test-token"
USER = "a" * 24
OTHER = "b" * 24
THREAD = "c" * 24
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def pytest_asyncio_loop_factories(config, item):
    # psycopg's async driver needs a selector loop, which is not the Windows default.
    return {"loop": asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop}


class FakeModel:
    """Streams the given pieces. An exception in the list is raised at that point."""

    def __init__(self, owner, name, pieces):
        self.owner, self.name, self.pieces = owner, name, pieces

    async def astream(self, messages):
        self.owner.calls.append((self.name, messages))
        for piece in self.pieces:
            await asyncio.sleep(0)
            if isinstance(piece, Exception):
                raise piece
            if isinstance(piece, asyncio.Event):
                await piece.wait()
                continue
            yield AIMessageChunk(content=piece)

    async def ainvoke(self, messages):
        self.owner.calls.append((self.name, messages))
        value = self.pieces
        if isinstance(value, list) and self.name.startswith("structured"):
            value = value.pop(0) if len(value) > 1 else value[0]
        if isinstance(value, Exception):
            raise value
        return AIMessage("".join(value)) if self.name.startswith("chat") else value


class FakeModels:
    def __init__(self):
        self.calls = []
        self.text = ["Hel", "lo!"]
        self.vision = ["A cat."]
        self.structured_results = {}

    def chat(self, spec, temperature, max_tokens=4096):
        return FakeModel(self, f"chat:{temperature}:{max_tokens}", self.text)

    def with_images(self, spec, temperature):
        return FakeModel(self, f"raw:{temperature}", self.vision)

    def structured(self, spec, schema, temperature, max_tokens):
        results = self.structured_results.get(schema.__name__, [RuntimeError("no classifier")])
        return FakeModel(self, f"structured:{schema.__name__}", results)


class FakeEmbedder:
    """One axis per known word, so similarity is easy to predict."""

    WORDS = ("budget", "holiday", "engine", "garden")

    def __init__(self):
        self.batches = []

    def _vector(self, text):
        return [1.0 if word in text.lower() else 0.0 for word in self.WORDS] + [0.05]

    async def documents(self, texts):
        self.batches.append(len(texts))
        return [self._vector(t) for t in texts]

    async def query(self, text):
        return self._vector(text)


class Services:
    """In-memory auth and chat services, plus the outside providers."""

    def __init__(self):
        self.credits = 50
        self.reservations = {}
        self.messages = []
        self.documents = []
        self.fail = set()
        self.tavily = httpx.Response(200, json={"results": [], "images": []})
        self.image = httpx.Response(200, content=JPEG)
        self.requests = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        body = await request.aread()
        path = request.url.path
        self.requests.append((request, body))
        host = request.url.host
        if host == "api.tavily.com":
            return self._outcome(self.tavily)
        if host == "images":
            return self._outcome(self.image)
        assert request.headers["x-internal-token"] == TOKEN
        if host == "auth":
            return self._auth(path, body)
        return self._chat(request, path, body)

    @staticmethod
    def _outcome(value):
        if isinstance(value, Exception):
            raise value
        return value

    def _auth(self, path, body):
        if path == f"/internal/users/{USER}":
            return httpx.Response(200, json={"user": {"credits": self.credits}})
        action = path.rsplit("/", 1)[-1]
        if f"{action} once" in self.fail:
            self.fail.remove(f"{action} once")
            raise httpx.ReadTimeout("lost reply")
        if action in self.fail:
            return httpx.Response(500, json={"code": "internal", "message": "x"})
        if action == "reserve":
            amount = json.loads(body)["amount"]
            if self.credits < amount:
                error = {
                    "code": "insufficient_credits",
                    "message": "Add credits",
                    "title": "Not enough credits",
                }
                return httpx.Response(402, json=error)
            self.credits -= amount
            identifier = f"r{len(self.reservations)}"
            self.reservations[identifier] = ["reserved", amount]
            return httpx.Response(200, json={"reservationId": identifier, "credits": self.credits})
        entry = self.reservations[path.split("/")[-2]]
        assert entry[0] == "reserved", "settled twice"
        entry[0] = {"commit": "committed", "refund": "refunded"}[action]
        if action == "refund":
            self.credits += entry[1]
            return httpx.Response(200, json={"ok": True, "credits": self.credits})
        return httpx.Response(200, json={"ok": True})

    def _chat(self, request, path, body):
        if path == "/internal/keepalive":
            return httpx.Response(500 if "keepalive" in self.fail else 200, json={"mongodb": "ok"})
        if not path.startswith(f"/internal/users/{USER}/conversations/{THREAD}"):
            return httpx.Response(404, json={"code": "not_found", "message": "Conversation not found."})
        if path.endswith("/documents"):
            self.documents.append(json.loads(body))
            return httpx.Response(201, json={"ok": True})
        if path.endswith("/messages"):
            if request.method == "GET":
                return httpx.Response(200, json=self.messages[-int(request.url.params["limit"]) :])
            if "append" in self.fail:
                return httpx.Response(500, json={"code": "internal", "message": "x"})
            saved = [
                {**m, "_id": f"{len(self.messages) + i:024x}"}
                for i, m in enumerate(json.loads(body)["messages"])
            ]
            self.messages += saved
            return httpx.Response(201, json=saved)
        return httpx.Response(200, json={"_id": THREAD, "documents": self.documents})

    @property
    def outcomes(self):
        return [status for status, _ in self.reservations.values()]


class Harness:
    def __init__(self, app, client, services, models, redis, embedder):
        self.app, self.client, self.services = app, client, services
        self.models, self.redis, self.embedder = models, redis, embedder

    async def turn(self, prompt="hi", agent="auto", file=None, user=USER, thread=THREAD):
        response = await self.post(prompt, agent, file, user, thread)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        return parse_events(response.content)

    async def post(self, prompt="hi", agent="auto", file=None, user=USER, thread=THREAD):
        return await self.client.post(
            "/chat",
            data={"conversationId": thread, "prompt": prompt, "agent": agent},
            files={"file": file} if file else None,
            headers={"X-User-Id": user},
        )


def parse_events(raw: bytes):
    assert b"\r" not in raw
    events = []
    for block in raw.decode().split("\n\n")[:-1]:
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def names(events):
    return [name for name, _ in events]


def text(events):
    return "".join(data["text"] for name, data in events if name == "token")


def make_pdf(*pages, password=None):
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    for content in pages:
        for index, line in enumerate(content.split("\n")):
            page.drawString(40, 780 - 14 * index, line)
        page.showPage()
    page.save()
    if password is None:
        return buffer.getvalue()
    writer = PdfWriter(clone_from=io.BytesIO(buffer.getvalue()))
    writer.encrypt(password, algorithm="RC4-128")
    locked = io.BytesIO()
    writer.write(locked)
    return locked.getvalue()


def make_settings(tmp_path, **overrides):
    values = {
        "internal_token": TOKEN,
        "auth_service_url": "http://auth",
        "chat_service_url": "http://chat",
        "redis_url": "redis://unused",
        "storage_dir": tmp_path / "files",
        "tavily_api_key": "tavily",
        "embedding_dim": 5,
        "image_api_url": "http://images/prompt/{prompt}?model=flux",
    }
    return Settings(_env_file=None, **{**values, **overrides})


@pytest.fixture
def make_harness(tmp_path):
    @asynccontextmanager
    async def build(**overrides):
        services, models, embedder = Services(), FakeModels(), FakeEmbedder()
        redis = fakeredis.FakeAsyncRedis(decode_responses=True)
        app = create_app(
            make_settings(tmp_path, **overrides),
            redis=redis,
            vectors=QdrantStore(AsyncQdrantClient(":memory:"), "documents", 5),
            models=models,
            embedder=embedder,
            transport=httpx.MockTransport(services),
        )
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            headers = {"X-Internal-Token": TOKEN}
            async with httpx.AsyncClient(
                transport=transport, base_url="http://agent", headers=headers
            ) as client:
                yield Harness(app, client, services, models, redis, embedder)

    return build


@pytest.fixture
async def h(make_harness):
    async with make_harness() as harness:
        yield harness
