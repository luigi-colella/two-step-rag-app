"""The worker: consumes the job queues until SIGTERM (ADR-0015, ADR-0016).

Ingest jobs run `INGEST_CONCURRENCY` at a time; scheduled Jobs one at a time (prefetch 1, and
their queues have a single active consumer, so one worker runs them across the deployment).
The heartbeat file is touched only while the connection to the broker is up, so the Docker
healthcheck reports a worker that cannot receive jobs as unhealthy.
"""

import asyncio
import logging

from langchain_core.embeddings import Embeddings
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from two_step_rag_app.clock import Clock, utc_now
from two_step_rag_app.fake_models import fake_embeddings
from two_step_rag_app.heartbeat import beat_until_stopped, install_stop_handlers
from two_step_rag_app.ingestion.embeddings import gemini_embeddings
from two_step_rag_app.ingestion.indexer import Indexer
from two_step_rag_app.messaging.consumer import consume
from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.messaging.rabbitmq import RabbitMQ
from two_step_rag_app.settings import WorkerSettings
from two_step_rag_app.worker.ingest import IngestHandler
from two_step_rag_app.worker.maintenance import Reconciler, purge_expired_uploads
from two_step_rag_app.worker.scheduled import JobWork, ScheduledJobHandler

SCHEDULED_JOB_PREFETCH = 1
"""Scheduled Jobs run one at a time (ADR-0016)."""

logger = logging.getLogger(__name__)


async def run_worker(
    settings: WorkerSettings,
    *,
    embeddings: Embeddings | None = None,
    stop: asyncio.Event | None = None,
    clock: Clock = utc_now,
) -> None:
    """Consume ingest and scheduled jobs until `stop` is set, by default on SIGTERM or SIGINT.

    `embeddings` replaces the Gemini model and `clock` the current time, for tests. With
    `FAKE_AI_MODELS` the embeddings are deterministic fakes (ADR-0032).
    """
    if settings.fake_ai_models:
        logger.warning("FAKE_AI_MODELS is on: Documents get fake embeddings, for end-to-end tests")
        embeddings = fake_embeddings()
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
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        handler = IngestHandler(
            sessions,
            indexer,
            broker,
            max_attempts=settings.ingest_max_attempts,
            timeout_seconds=settings.ingest_timeout_seconds,
        )
        work: dict[Queue, JobWork] = {
            Queue.DOCUMENTS_RECONCILE: Reconciler(
                broker,
                broker,
                stuck_after=settings.documents_stuck_after,
                max_attempts=settings.ingest_max_attempts,
            ),
            Queue.UPLOADS_PURGE_EXPIRED: purge_expired_uploads,
        }
        connection = await broker.connection()
        await consume(
            connection, Queue.DOCUMENTS_INGEST, handler, prefetch=settings.ingest_concurrency
        )
        for queue, interval in settings.intervals.items():
            scheduled = ScheduledJobHandler(sessions, queue, interval, work[queue], clock=clock)
            await consume(connection, queue, scheduled, prefetch=SCHEDULED_JOB_PREFETCH)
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
