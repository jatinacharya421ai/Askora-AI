import os

import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, create_engine, text
from sqlalchemy.engine import make_url

import askora.billing.models
import askora.chat.models  # noqa: F401
from askora.shared.database import Base
from tests.conftest import migrate

pytestmark = pytest.mark.integration
SCHEMAS = {"auth", "chat", "billing"}


def _tables(url):
    engine = create_engine(url)
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT schemaname, tablename FROM pg_tables WHERE schemaname = ANY(:s)"),
            {"s": list(SCHEMAS)},
        ).all()
    engine.dispose()
    return {tuple(row) for row in rows}


def test_models_match_and_downgrade_is_reversible(migrated_url):
    assert len(_tables(migrated_url)) == 8
    engine = create_engine(migrated_url)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={
                "include_schemas": True,
                "include_name": lambda name, kind, _: name in SCHEMAS if kind == "schema" else True,
            },
        )
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()
    migrate(migrated_url, command.downgrade, "base")
    assert _tables(migrated_url) == set()
    migrate(migrated_url, command.upgrade, "head")
    assert len(_tables(migrated_url)) == 8


def test_checks_match_the_models(migrated_url):
    """Autogenerate ignores CHECK constraints, so compare their names here."""
    engine = create_engine(migrated_url)
    with engine.connect() as connection:
        actual = set(
            connection.scalars(
                text(
                    "SELECT conname FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE contype = 'c' AND nspname = ANY(:s)"
                ),
                {"s": list(SCHEMAS)},
            )
        )
    engine.dispose()
    declared = {
        constraint.name
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert actual == {str(name) for name in declared}


def test_runtime_roles_only_reach_their_schema(database_url):
    """Uses its own cluster-wide roles, so it only runs where creating them is allowed."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("no database")
    url = make_url(database_url)
    plain = url.set(drivername="postgresql").render_as_string(hide_password=False)
    migrate(database_url, command.downgrade, "base")
    with psycopg.connect(plain, autocommit=True) as admin:
        for name in SCHEMAS:
            exists = admin.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (f"askora_{name}",)
            ).fetchone()
            if not exists:
                admin.execute(f"CREATE ROLE askora_{name} LOGIN PASSWORD 'test'")
    migrate(database_url, command.upgrade, "head")
    role = url.set(drivername="postgresql", username="askora_chat", password="test")
    with psycopg.connect(role.render_as_string(hide_password=False), autocommit=True) as chat:
        chat.execute("SELECT * FROM chat.conversations")
        for statement in (
            "SELECT * FROM auth.users",
            "UPDATE auth.users SET credits = 1000",
            "SELECT * FROM billing.payments",
            "CREATE TABLE chat.extra (id int)",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                chat.execute(statement)
