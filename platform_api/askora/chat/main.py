import asyncio
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from askora.shared.clients import ServiceClient
from askora.shared.database import Database
from askora.shared.http import configure_logging, create_service_app, finish_app
from askora.shared.settings import ChatSettings
from askora.shared.trust import InternalTokenMiddleware, service_identity

from .cleanup import AssetCleaner
from .routes import private, public
from .store import ChatStore


def create_app(settings: ChatSettings | None = None, transport: httpx.AsyncBaseTransport | None = None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or ChatSettings()
        configure_logging("chat", config.log_level)
        database = Database(config.database_url)
        async with httpx.AsyncClient(transport=transport) as http:
            agent = None
            if config.agent_service_url:
                identity = service_identity(config.service_auth, http)
                agent = ServiceClient(config.agent_service_url, http, config.internal_token, identity)
            app.state.settings = config
            app.state.store = ChatStore(database)
            app.state.cleaner = AssetCleaner(agent, app.state.store)
            retries = asyncio.create_task(app.state.cleaner.retry_forever())
            try:
                yield
            finally:
                retries.cancel()
                await database.close()

    app = create_service_app("chat", lifespan)
    app.include_router(public)
    app.include_router(private)
    app.add_middleware(InternalTokenMiddleware)
    return finish_app(app)


app = create_app()
