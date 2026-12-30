"""Both vector stores must behave the same, above all in keeping owners apart."""

import os
import uuid

import psycopg
import pytest
from qdrant_client import AsyncQdrantClient

from app.vectors import PostgresStore, QdrantStore, Row, build_vectors

from .conftest import OTHER, THREAD, USER, make_settings


@pytest.fixture
def database_url():
    """A new database with the documents schema, dropped afterwards."""
    admin = os.environ.get("TEST_VECTOR_DATABASE_URL")
    if not admin:
        if os.environ.get("CI"):
            pytest.fail("TEST_VECTOR_DATABASE_URL is required in CI")
        pytest.skip("set TEST_VECTOR_DATABASE_URL to test the PostgreSQL store")
    name = f"vectors_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{name}"')
    url = psycopg.conninfo.make_conninfo(admin, dbname=name)
    with psycopg.connect(url) as connection:
        connection.execute("CREATE EXTENSION vector")
        connection.execute("CREATE SCHEMA documents")
    try:
        yield url
    finally:
        with psycopg.connect(admin, autocommit=True) as connection:
            connection.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture(params=["qdrant", "postgres"])
async def store(request):
    if request.param == "qdrant":
        made = QdrantStore(AsyncQdrantClient(":memory:"), "documents", 3)
    else:
        made = PostgresStore(request.getfixturevalue("database_url"), 3)
    await made.prepare()
    yield made
    await made.close()


def row(user, thread, file_id, vector, page=1):
    return Row(user, thread, file_id, "a.pdf", page, f"text of {file_id}", vector)


async def test_nearest_rows_come_first_with_cosine_scores(store):
    await store.add([row(USER, THREAD, "far", [0, 1, 0]), row(USER, THREAD, "near", [2, 0.0, 0], page=7)])
    first, second = await store.search(USER, THREAD, [1, 0, 0], 6)
    assert (first.file_id, first.name, first.page, first.text) == ("near", "a.pdf", 7, "text of near")
    assert (first.score, second.score) == (pytest.approx(1), pytest.approx(0))
    assert [hit.file_id for hit in await store.search(USER, THREAD, [1, 0, 0], 1)] == ["near"]


async def test_owner_and_thread_must_both_match(store):
    vector = [1, 0, 0]
    owners = {"mine": (USER, THREAD), "other-thread": (USER, "d" * 24), "other-user": (OTHER, THREAD)}
    await store.add([row(*owner, name, vector) for name, owner in owners.items()])
    for name, owner in owners.items():
        assert [hit.file_id for hit in await store.search(*owner, vector, 6)] == [name]
    await store.delete(USER, THREAD)
    assert await store.search(USER, THREAD, vector, 6) == []
    assert len(await store.search(USER, "d" * 24, vector, 6)) == 1
    assert len(await store.search(OTHER, THREAD, vector, 6)) == 1


async def test_ping_and_preparing_twice(store):
    await store.ping()
    await store.prepare()


async def test_postgres_rejects_another_dimension(database_url):
    small, large = PostgresStore(database_url, 3), PostgresStore(database_url, 4)
    try:
        await small.prepare()
        with pytest.raises(RuntimeError, match="EMBEDDING_DIM"):
            await large.prepare()
    finally:
        await small.close()
        await large.close()


async def test_the_database_url_selects_postgres(tmp_path):
    url = "postgresql+psycopg://askora_agent:x@db/askora"
    for overrides, expected in (({}, QdrantStore), ({"agent_database_url": url}, PostgresStore)):
        made = build_vectors(make_settings(tmp_path, **overrides))
        assert type(made) is expected
        await made.close()
