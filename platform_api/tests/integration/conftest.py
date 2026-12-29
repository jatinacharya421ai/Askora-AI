import pytest
from sqlalchemy import text

from askora.auth.firebase import Identity
from askora.auth.store import AccountStore
from askora.billing.store import PaymentStore
from askora.chat.store import ChatStore
from askora.shared.database import Database, utc_now

pytestmark = pytest.mark.integration


class FakeClock:
    """Real time by default; tests may pin or move it."""

    def __init__(self):
        self.value = None

    def __call__(self):
        return self.value or utc_now()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
async def db(clean_url):
    database = Database(clean_url)
    yield database
    await database.close()


@pytest.fixture
def accounts(db, clock):
    return AccountStore(db, 50, clock)


@pytest.fixture
def chats(db, clock):
    return ChatStore(db, clock)


@pytest.fixture
def payments(db, clock):
    return PaymentStore(db, clock)


@pytest.fixture
async def user(accounts):
    return await accounts.upsert_login(Identity("uid-1", "a@example.com", "A"))


@pytest.fixture
async def other(accounts):
    return await accounts.upsert_login(Identity("uid-2", "b@example.com", "B"))


@pytest.fixture
def sql(db):
    async def run(statement, **params):
        async with db.transaction() as session:
            result = await session.execute(text(statement), params)
            return result.all() if result.returns_rows else None

    return run
