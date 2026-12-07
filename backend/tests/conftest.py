"""Shared fixtures: real PostgreSQL and RabbitMQ (testcontainers) and clean environments."""

import asyncio
import signal
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import aio_pika
import httpx
import pytest
from alembic import command
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from two_step_rag_app.db.migrate import alembic_config
from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.settings import BrokerSettings, DatabaseSettings

POSTGRES_IMAGE = "pgvector/pgvector:pg17"
"""The image of the compose `postgres` service."""

RABBITMQ_IMAGE = "rabbitmq:4.4-management"
"""The image of the compose `rabbitmq` service."""

RABBITMQ_CONFIGURATION = Path(__file__).parents[2] / "infra" / "rabbitmq"
"""The topology, entrypoint and configuration that compose mounts into the broker."""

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
    "RABBITMQ_TIMEOUT_SECONDS",
    "READINESS_TIMEOUT_SECONDS",
    "HEARTBEAT_FILE",
    "HEARTBEAT_INTERVAL_SECONDS",
    "HEARTBEAT_MAX_AGE_SECONDS",
    "FORWARDED_ALLOW_IPS",
    "RATE_LIMIT_API",
    "RATE_LIMIT_UPLOADS",
    "DOCUMENTS_STUCK_AFTER_SECONDS",
    "GOOGLE_API_KEY",
    "INGEST_CONCURRENCY",
    "INGEST_MAX_ATTEMPTS",
    "INGEST_TIMEOUT_SECONDS",
    "RECONCILE_INTERVAL_SECONDS",
    "PURGE_EXPIRED_INTERVAL_SECONDS",
    "CHAT_MODEL",
    "RETRIEVAL_MIN_SIMILARITY",
    "RETRIEVAL_TOP_K",
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_API_KEY",
    "EVAL_JUDGE_MODEL",
    "EVAL_REQUESTS_PER_MINUTE",
    "EVAL_EMBEDDINGS_PER_MINUTE",
)

APPLICATION_TABLES = (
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


@pytest.fixture(scope="session")
def migrated_database(postgres: DatabaseSettings) -> Iterator[DatabaseSettings]:
    """Create one database at the latest migration for the whole session; yield its settings."""
    name = f"test_{uuid.uuid4().hex}"
    asyncio.run(_execute_autocommit(postgres.database_url, f'CREATE DATABASE "{name}"'))
    database = postgres.model_copy(update={"postgres_db": name})
    command.upgrade(alembic_config(database.database_url), "head")
    yield database
    asyncio.run(_execute_autocommit(postgres.database_url, f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture
async def database(migrated_database: DatabaseSettings) -> DatabaseSettings:
    """Empty every application table of the migrated database; return its settings."""
    engine = create_async_engine(migrated_database.database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f"TRUNCATE {', '.join(APPLICATION_TABLES)} CASCADE"))
    finally:
        await engine.dispose()
    return migrated_database


@asynccontextmanager
async def serve(app: FastAPI) -> AsyncGenerator[httpx.AsyncClient]:
    """Run the application's lifespan and yield a client that calls it in process."""
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as client,
    ):
        yield client


@pytest.fixture(scope="session")
def rabbitmq() -> Iterator[BrokerSettings]:
    """Start RabbitMQ as compose does, with the versioned topology; yield its settings."""
    container = (
        DockerContainer(RABBITMQ_IMAGE)
        .with_env("RABBITMQ_USER", "test")
        .with_env("RABBITMQ_PASSWORD", "test")
        .with_volume_mapping(
            RABBITMQ_CONFIGURATION / "entrypoint.sh",
            "/etc/rabbitmq/two-step-rag-app-entrypoint.sh",
        )
        .with_volume_mapping(
            RABBITMQ_CONFIGURATION / "definitions.json", "/etc/rabbitmq/definitions.json"
        )
        .with_volume_mapping(
            RABBITMQ_CONFIGURATION / "rabbitmq.conf",
            "/etc/rabbitmq/conf.d/20-two-step-rag-app.conf",
        )
        .with_kwargs(entrypoint=["bash", "/etc/rabbitmq/two-step-rag-app-entrypoint.sh"])
        .with_command("rabbitmq-server")
        .with_exposed_ports(5672)
        .waiting_for(LogMessageWaitStrategy("Server startup complete").with_startup_timeout(180))
    )
    with container:
        yield BrokerSettings(
            rabbitmq_host=container.get_container_host_ip(),
            rabbitmq_port=container.get_exposed_port(5672),
            rabbitmq_user="test",
            rabbitmq_password=SecretStr("test"),
        )


async def purge_queues(broker: BrokerSettings) -> None:
    """Empty every job queue and dead-letter queue."""
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        for queue in Queue:
            for name in (queue.value, queue.dead_letter_queue):
                await (await channel.get_queue(name, ensure=True)).purge()


@pytest.fixture
async def broker(rabbitmq: BrokerSettings) -> BrokerSettings:
    """Return the session's RabbitMQ with every queue emptied."""
    await purge_queues(rabbitmq)
    return rabbitmq
