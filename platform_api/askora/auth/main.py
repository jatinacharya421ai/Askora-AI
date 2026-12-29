from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from askora.shared.database import Database
from askora.shared.http import configure_logging, create_service_app, finish_app
from askora.shared.settings import AuthSettings
from askora.shared.trust import InternalTokenMiddleware

from .firebase import FirebaseVerifier
from .routes import router
from .store import AccountStore


def create_app(settings: AuthSettings | None = None, verifier=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or AuthSettings()
        configure_logging("auth", config.log_level)
        database = Database(config.database_url)
        async with httpx.AsyncClient() as http:
            app.state.settings = config
            app.state.store = AccountStore(database, config.starting_credits)
            app.state.verifier = verifier or FirebaseVerifier(config.firebase_project_id, http)
            try:
                yield
            finally:
                await database.close()

    app = create_service_app("auth", lifespan)
    app.include_router(router)
    app.add_middleware(InternalTokenMiddleware)
    return finish_app(app)


app = create_app()
