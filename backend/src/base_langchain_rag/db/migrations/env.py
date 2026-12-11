"""Alembic environment: runs migrations online (asyncpg) or renders them as SQL (`--sql`)."""

import asyncio
from typing import TYPE_CHECKING

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from base_langchain_rag.db.migrate import DATABASE_URL_ATTRIBUTE
from base_langchain_rag.db.models import Base
from base_langchain_rag.settings import DatabaseSettings

if TYPE_CHECKING:
    from sqlalchemy import URL


def _run_offline() -> None:
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_with(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    url: URL | None = context.config.attributes.get(DATABASE_URL_ATTRIBUTE)
    if url is None:
        url = DatabaseSettings.from_env().database_url
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_with)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    _run_offline()
else:
    asyncio.run(_run_online())
