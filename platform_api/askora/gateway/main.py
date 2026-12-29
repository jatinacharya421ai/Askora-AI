from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from redis.asyncio import Redis

from askora.shared.clients import ServiceClient
from askora.shared.http import configure_logging, create_service_app, finish_app
from askora.shared.settings import GatewaySettings
from askora.shared.trust import service_identity

from .limits import RateLimiter
from .routes import router
from .sessions import Sessions
from .static import StaticSite

SECURITY_HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"strict-origin-when-cross-origin",
    b"permissions-policy": b"microphone=(self), camera=(), geolocation=()",
}
HSTS = b"max-age=31536000"


class ResponseHeadersMiddleware:
    """Browser protections everywhere, and no caching of API replies."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        extra = dict(SECURITY_HEADERS)
        if scope["app"].state.settings.cookie_secure:
            extra[b"strict-transport-security"] = HSTS
        if scope["path"].startswith("/api/"):
            extra[b"cache-control"] = b"no-store"

        async def send_wrapped(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                headers += [(name, value) for name, value in extra.items() if name not in present]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_wrapped)


def create_app(
    settings: GatewaySettings | None = None,
    redis: Redis | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or GatewaySettings()
        configure_logging("gateway", config.log_level)
        store = redis or Redis.from_url(
            config.redis_url, socket_connect_timeout=5, socket_timeout=5, health_check_interval=30
        )
        # Each open stream holds a connection, so allow more than the default.
        limits = httpx.Limits(max_connections=500, max_keepalive_connections=50)
        async with httpx.AsyncClient(transport=transport, limits=limits, trust_env=False) as http:
            identity = service_identity(config.service_auth, http)

            def client(url: str) -> ServiceClient:
                return ServiceClient(url, http, config.internal_token, identity)

            app.state.settings = config
            app.state.auth = client(config.auth_service_url)
            app.state.chat = client(config.chat_service_url)
            app.state.billing = client(config.billing_service_url)
            app.state.agent = client(config.agent_service_url)
            app.state.sessions = Sessions(store, config.session_ttl, config.cookie_secure)
            app.state.limiter = RateLimiter(store)
            app.state.static = StaticSite(config.static_dir) if config.static_dir else None
            try:
                yield
            finally:
                if redis is None:
                    await store.aclose()

    app = create_service_app("gateway", lifespan, trust_request_id=False)
    app.include_router(router)
    app.add_middleware(ResponseHeadersMiddleware)
    return finish_app(app)


app = create_app()
