import hmac
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from qdrant_client import AsyncQdrantClient
from redis.asyncio import Redis

from .api import chat, files, keepalive
from .clients import AuthClient, ChatClient, ServiceClient
from .config import Settings
from .errors import AgentError, internal
from .gcp import MetadataTokens
from .graph.context import Deps
from .graph.graph import build_graph
from .limits import Limiter
from .llm import Models
from .logs import RequestLogMiddleware, configure_logging
from .memory import Memory
from .rag import DocumentIndex, GeminiEmbedder
from .storage import build_storage

log = logging.getLogger("app.http")
# The scheduler authenticates through Cloud Run IAM and has no shared token.
OPEN_PATHS = frozenset({"/healthz", "/internal/keepalive"})


class InternalTokenMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in OPEN_PATHS:
            return await self.app(scope, receive, send)
        expected = scope["app"].state.settings.internal_token.encode()
        supplied = dict(scope["headers"]).get(b"x-internal-token", b"")
        if hmac.compare_digest(supplied, expected):
            return await self.app(scope, receive, send)
        denied = JSONResponse({"code": "unauthorized", "message": "This service is private."}, 401)
        await denied(scope, receive, send)


def create_app(
    settings: Settings | None = None,
    *,
    redis: Redis | None = None,
    qdrant: AsyncQdrantClient | None = None,
    models=None,
    embedder=None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Keyword arguments replace real dependencies in tests only."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or Settings()
        configure_logging()
        cache = redis or Redis.from_url(
            config.redis_url, socket_connect_timeout=5, socket_timeout=5, decode_responses=True
        )
        vectors = qdrant or AsyncQdrantClient(
            url=config.qdrant_url,
            api_key=config.qdrant_api_key or None,
            timeout=30,
            check_compatibility=False,
        )
        timeout = httpx.Timeout(30, connect=5)
        async with httpx.AsyncClient(transport=transport, timeout=timeout) as http:
            tokens = MetadataTokens(http)
            caller_tokens = tokens if config.service_auth == "google" else None

            def service(url: str) -> ServiceClient:
                return ServiceClient(url, http, config.internal_token, caller_tokens)

            chat_client = ChatClient(service(config.chat_service_url))
            embeddings = embedder or GeminiEmbedder(
                config.google_api_key, config.embedding_model, config.embedding_dim
            )
            app.state.settings = config
            app.state.redis = cache
            app.state.deps = Deps(
                settings=config,
                http=http,
                models=models or Models(config),
                auth=AuthClient(service(config.auth_service_url)),
                chat=chat_client,
                limiter=Limiter(cache, config.daily_request_cap),
                memory=Memory(cache, chat_client),
                storage=build_storage(config, http, tokens),
                index=DocumentIndex(vectors, embeddings, config.qdrant_collection, config.embedding_dim),
            )
            try:
                yield
            finally:
                if redis is None:
                    await cache.aclose()
                if qdrant is None:
                    await vectors.close()

    app = FastAPI(title="Askora AI agent", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.graph = build_graph()

    @app.exception_handler(AgentError)
    async def _agent_error(_: Request, exc: AgentError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        return JSONResponse(internal().body(), status_code=500)

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"status": "ok"}

    app.include_router(chat.router)
    app.include_router(files.router)
    app.include_router(keepalive.router)
    app.add_middleware(InternalTokenMiddleware)
    app.add_middleware(RequestLogMiddleware)
    return app


app = create_app()
