import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from askora.shared.clients import ServiceClient
from askora.shared.database import Database
from askora.shared.http import configure_logging, create_service_app, finish_app
from askora.shared.settings import BillingSettings
from askora.shared.trust import InternalTokenMiddleware, service_identity

from .razorpay import Razorpay
from .routes import router
from .service import BillingService
from .store import PaymentStore

log = logging.getLogger("askora.billing")


def create_app(settings: BillingSettings | None = None, transport: httpx.AsyncBaseTransport | None = None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or BillingSettings()
        configure_logging("billing", config.log_level)
        database = Database(config.database_url)
        async with httpx.AsyncClient(transport=transport) as http:
            identity = service_identity(config.service_auth, http)
            auth = ServiceClient(config.auth_service_url, http, config.internal_token, identity)
            razorpay = Razorpay(config.razorpay_key_id, config.razorpay_key_secret, http)
            if config.razorpay_key_id and not config.payments_enabled:
                log.error("payments are off: set the key secret, and the webhook secret for live keys")
            app.state.settings = config
            app.state.billing = BillingService(PaymentStore(database), razorpay, auth)
            try:
                yield
            finally:
                await database.close()

    app = create_service_app("billing", lifespan)
    app.include_router(router)
    app.add_middleware(InternalTokenMiddleware)
    return finish_app(app)


app = create_app()
