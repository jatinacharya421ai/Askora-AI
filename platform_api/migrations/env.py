"""Runs as the migration role, which owns the schemas. Services never run this."""

from logging.config import fileConfig

from alembic import context
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine

import askora.auth.models
import askora.billing.models
import askora.chat.models  # noqa: F401
from askora.shared.database import Base
from askora.shared.settings import DatabaseUrl


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_ignore_empty=True, extra="ignore")
    migration_database_url: DatabaseUrl = Field()


SCHEMAS = {"auth", "chat", "billing"}


def include_name(name, type_, parent_names):
    return name in SCHEMAS if type_ == "schema" else True


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


config = context.config
if config.config_file_name and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

existing = config.attributes.get("connection")
if existing is not None:
    run(existing)
else:
    engine = create_engine(MigrationSettings().migration_database_url)
    with engine.connect() as connection:
        run(connection)
        connection.commit()
    engine.dispose()
