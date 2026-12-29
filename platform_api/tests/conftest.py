import asyncio
import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "internal-test-token"


def pytest_asyncio_loop_factories(config, item):
    # psycopg's async driver needs a selector loop, which is not the Windows default.
    return {"loop": asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop}


@pytest.fixture(scope="session")
def database_url():
    """A private database for this test process, dropped afterwards."""
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        if os.environ.get("CI"):
            pytest.fail("TEST_DATABASE_URL is required in CI")
        pytest.skip("set TEST_DATABASE_URL to run integration tests")
    url = make_url(base)
    name = f"askora_test_{uuid.uuid4().hex[:12]}"
    admin = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{name}"')
    try:
        yield url.set(database=name).render_as_string(hide_password=False)
    finally:
        with psycopg.connect(admin, autocommit=True) as connection:
            connection.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


def migrate(url: str, action, revision: str) -> None:
    engine = create_engine(url)
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["configure_logger"] = False
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        action(config, revision)
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_url(database_url):
    migrate(database_url, command.upgrade, "head")
    return database_url


@pytest.fixture
def clean_url(migrated_url):
    engine = create_engine(migrated_url)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE auth.users CASCADE"))
    engine.dispose()
    return migrated_url


@asynccontextmanager
async def serve(app, headers=None, base_url="http://test"):
    """Run an app with its lifespan and return a client for it."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=base_url, headers=headers) as client:
            yield client


class HostRouter(httpx.AsyncBaseTransport):
    """Sends each request to the in-process app or transport registered for its host."""

    def __init__(self, routes):
        self.routes = routes

    async def handle_async_request(self, request):
        target = self.routes[request.url.host]
        if not isinstance(target, httpx.AsyncBaseTransport):
            target = httpx.ASGITransport(app=target, raise_app_exceptions=False)
        return await target.handle_async_request(request)
