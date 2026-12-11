"""Alembic migrations build exactly the schema of the models, and can be reverted."""

import asyncio
from collections.abc import Callable

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from base_langchain_rag.db.migrate import alembic_config
from base_langchain_rag.db.models import Base
from base_langchain_rag.settings import DatabaseSettings

APPLICATION_TABLES = {
    "documents",
    "pending_uploads",
    "chunks",
    "upsertion_record",
    "conversations",
    "messages",
    "citations",
    "stream_runs",
    "stream_events",
    "job_runs",
}


def _inspect_tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


def _schema_differences(connection: Connection) -> list[object]:
    return list(compare_metadata(MigrationContext.configure(connection), Base.metadata))


async def _run[T](database: DatabaseSettings, function: Callable[[Connection], T]) -> T:
    engine = create_async_engine(database.database_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(function)
    finally:
        await engine.dispose()


def test_upgrade_creates_exactly_the_modelled_schema(empty_database: DatabaseSettings) -> None:
    command.upgrade(alembic_config(empty_database.database_url), "head")

    tables = asyncio.run(_run(empty_database, _inspect_tables))
    differences = asyncio.run(_run(empty_database, _schema_differences))

    assert tables == APPLICATION_TABLES | {"alembic_version"}
    assert differences == []


def test_downgrade_removes_every_table_and_upgrade_runs_again(
    empty_database: DatabaseSettings,
) -> None:
    config = alembic_config(empty_database.database_url)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    after_downgrade = asyncio.run(_run(empty_database, _inspect_tables))
    command.upgrade(config, "head")

    assert after_downgrade == {"alembic_version"}
    assert asyncio.run(_run(empty_database, _inspect_tables)) >= APPLICATION_TABLES


def test_upgrade_enables_pgvector(empty_database: DatabaseSettings) -> None:
    command.upgrade(alembic_config(empty_database.database_url), "head")

    def extensions(connection: Connection) -> set[str]:
        return set(connection.execute(text("SELECT extname FROM pg_extension")).scalars())

    assert "vector" in asyncio.run(_run(empty_database, extensions))


def test_without_a_url_the_connection_comes_from_the_environment(
    empty_database: DatabaseSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTGRES_HOST", empty_database.postgres_host)
    monkeypatch.setenv("POSTGRES_PORT", str(empty_database.postgres_port))
    monkeypatch.setenv("POSTGRES_DB", empty_database.postgres_db)
    monkeypatch.setenv("POSTGRES_USER", empty_database.postgres_user)
    monkeypatch.setenv("POSTGRES_PASSWORD", empty_database.postgres_password.get_secret_value())

    command.upgrade(alembic_config(), "head")

    assert asyncio.run(_run(empty_database, _inspect_tables)) >= APPLICATION_TABLES


def test_offline_mode_renders_sql_without_a_database(capsys: pytest.CaptureFixture[str]) -> None:
    command.upgrade(alembic_config(), "head", sql=True)

    sql = capsys.readouterr().out
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "CREATE TABLE documents" in sql
    assert (
        "CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)" in sql
    )
