"""Shared fixtures: a real PostgreSQL with pgvector (testcontainers) and clean environments."""

import asyncio
import signal
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.postgres import PostgresContainer

from two_step_rag_app.settings import DatabaseSettings

POSTGRES_IMAGE = "pgvector/pgvector:pg17"
"""The image of the compose `postgres` service."""

SETTINGS_VARIABLES = (
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "RABBITMQ_HOST",
    "RABBITMQ_PORT",
    "RABBITMQ_VHOST",
    "RABBITMQ_USER",
    "RABBITMQ_PASSWORD",
    "READINESS_TIMEOUT_SECONDS",
    "HEARTBEAT_FILE",
    "HEARTBEAT_INTERVAL_SECONDS",
    "HEARTBEAT_MAX_AGE_SECONDS",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the settings variables of the machine running the tests."""
    for name in SETTINGS_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def restore_signal_handlers() -> Iterator[None]:
    """Put back the stop-signal handlers that a test replaces."""
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
    yield
    for sig, handler in saved.items():
        signal.signal(sig, handler)


@pytest.fixture(scope="session")
def postgres() -> Iterator[DatabaseSettings]:
    """Start PostgreSQL from the image of the compose stack; yield its settings."""
    with PostgresContainer(
        POSTGRES_IMAGE,
        username="test",
        password="test",
        dbname="test",
        driver=None,
    ) as container:
        yield DatabaseSettings(
            postgres_host=container.get_container_host_ip(),
            postgres_port=container.get_exposed_port(5432),
            postgres_db="test",
            postgres_user="test",
            postgres_password=SecretStr("test"),
        )


async def _execute_autocommit(url: URL, statement: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(statement))
    finally:
        await engine.dispose()


@pytest.fixture
def empty_database(postgres: DatabaseSettings) -> Iterator[DatabaseSettings]:
    """Create an empty database for one test; yield its settings."""
    name = f"test_{uuid.uuid4().hex}"
    asyncio.run(_execute_autocommit(postgres.database_url, f'CREATE DATABASE "{name}"'))
    yield postgres.model_copy(update={"postgres_db": name})
    asyncio.run(_execute_autocommit(postgres.database_url, f'DROP DATABASE "{name}" WITH (FORCE)'))


@asynccontextmanager
async def serve(app: FastAPI) -> AsyncGenerator[httpx.AsyncClient]:
    """Run the application's lifespan and yield a client that calls it in process."""
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as client,
    ):
        yield client
