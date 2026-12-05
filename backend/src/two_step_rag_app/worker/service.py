"""The worker: consumes the job queues until SIGTERM (ADR-0015, ADR-0016).

The heartbeat file is touched only while the connection to the broker is up, so the Docker
healthcheck reports a worker that cannot receive jobs as unhealthy.
"""

import asyncio
import logging

from langchain_core.embeddings import Embeddings
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from two_step_rag_app.heartbeat import beat_until_stopped, install_stop_handlers
from two_step_rag_app.ingestion.embeddings import gemini_embeddings
from two_step_rag_app.ingestion.indexer import Indexer
from two_step_rag_app.messaging.consumer import consume
from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.messaging.rabbitmq import RabbitMQ
from two_step_rag_app.settings import WorkerSettings
from two_step_rag_app.worker.ingest import IngestHandler

logger = logging.getLogger(__name__)


async def run_worker(
    settings: WorkerSettings,
    *,
    embeddings: Embeddings | None = None,
    stop: asyncio.Event | None = None,
) -> None:
    """Consume ingest jobs until `stop` is set, by default on SIGTERM or SIGINT.

    `embeddings` replaces the Gemini model, for tests.
    """
    if stop is None:
        stop = asyncio.Event()
        install_stop_handlers(stop)
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    broker = RabbitMQ(settings.rabbitmq_url, timeout_seconds=settings.rabbitmq_timeout_seconds)
    try:
        indexer = await Indexer.create(
            engine,
            embeddings if embeddings is not None else gemini_embeddings(settings.google_api_key),
        )
        handler = IngestHandler(
            async_sessionmaker(engine, expire_on_commit=False),
            indexer,
            broker,
            max_attempts=settings.ingest_max_attempts,
            timeout_seconds=settings.ingest_timeout_seconds,
        )
        connection = await broker.connection()
        await consume(
            connection, Queue.DOCUMENTS_INGEST, handler, prefetch=settings.ingest_concurrency
        )
        logger.info("worker started")
        await beat_until_stopped(
            settings.heartbeat_file,
            settings.heartbeat_interval_seconds,
            stop,
            alive=connection.connected.is_set,
        )
    finally:
        await broker.close()
        await engine.dispose()
    logger.info("worker stopped")
