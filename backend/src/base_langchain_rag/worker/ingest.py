"""The worker's handler of `api.documents.ingest` jobs (ADR-0011, ADR-0015).

A job moves its Document from `pending` (or `processing`, when a job is redelivered after a
crash) to `processing`, indexes it, then marks it `indexed`. Every outcome has one path:

* transient failure: the job is published again with the next attempt number and a delay
  (exponential backoff with jitter); after the last attempt the Document becomes `failed`;
* permanent failure (the embedding service refuses the content): `failed` at once;
* Document not found: it may not be committed yet, so the job is published again after 2, 4
  and 8 seconds; if it is still missing, the api's transaction never committed and the job is
  discarded;
* Document already `indexed` or `failed` (a duplicate job): skipped.

The handler returns once its database work has committed and any follow-up job is confirmed;
the consumer acks the message only then. An exception that escapes (for example the database
is down when marking a Document `failed`) requeues the message.
"""

import asyncio
import logging
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from base_langchain_rag.db.models import Document, DocumentStatus
from base_langchain_rag.ingestion.failures import EXHAUSTED_REASON, permanent_failure_reason
from base_langchain_rag.messaging.jobs import IngestJob
from base_langchain_rag.messaging.publisher import JobPublisher
from base_langchain_rag.messaging.queues import Queue

LOOKUP_DELAYS = (timedelta(seconds=2), timedelta(seconds=4), timedelta(seconds=8))
"""Delays before looking again for a Document that is not visible yet."""

_IN_INGESTION = (DocumentStatus.PENDING, DocumentStatus.PROCESSING)

logger = logging.getLogger(__name__)


class DocumentIndexer(Protocol):
    """Splits, embeds and stores a Document's Chunks, idempotently."""

    async def index(self, document_id: uuid.UUID, content: str) -> object:
        """Index the Document's text."""
        ...


@dataclass(frozen=True)
class Backoff:
    """Exponential backoff with jitter: the delay before attempt `n + 1` after attempt `n`."""

    base: timedelta = timedelta(seconds=10)
    maximum: timedelta = timedelta(minutes=10)

    def delay(self, attempt: int, jitter: float) -> timedelta:
        """Between half and all of `base * 2^(attempt - 1)`, capped; `jitter` is in [0, 1)."""
        ceiling = min(self.maximum, self.base * 2 ** (attempt - 1))
        return ceiling / 2 + ceiling / 2 * jitter


class IngestHandler:
    """Handles one `api.documents.ingest` message body."""

    def __init__(  # noqa: PLR0913 - the handler's collaborators and limits
        self,
        sessions: async_sessionmaker[AsyncSession],
        indexer: DocumentIndexer,
        publisher: JobPublisher,
        *,
        max_attempts: int,
        timeout_seconds: float,
        backoff: Backoff | None = None,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        """Work on the database behind `sessions`; publish follow-up jobs to `publisher`."""
        self._sessions = sessions
        self._indexer = indexer
        self._publisher = publisher
        self._max_attempts = max_attempts
        self._timeout_seconds = timeout_seconds
        self._backoff = backoff if backoff is not None else Backoff()
        self._jitter = jitter

    async def __call__(self, body: bytes) -> None:
        """Ingest the Document the job names; raise `MalformedJobError` for a bad body."""
        job = IngestJob.decode(body)
        log = {"document_id": str(job.document_id), "attempt": job.attempt}
        try:
            content = await self._start(job.document_id)
            if content is None:
                content = await self._not_started(job)
            if content is None:
                return
            async with asyncio.timeout(self._timeout_seconds):
                result = await self._indexer.index(job.document_id, content)
            await self._finish(job.document_id)
        except Exception as error:
            logger.warning("ingestion failed", exc_info=True, extra=log)
            await self._after_failure(job, error)
            return
        logger.info("document indexed", extra={**log, "result": result})

    async def _start(self, document_id: uuid.UUID) -> str | None:
        """Mark the Document `processing` and return its text; `None` if it is not in ingestion."""
        async with self._sessions.begin() as session:
            return await session.scalar(
                update(Document)
                .where(Document.id == document_id, Document.status.in_(_IN_INGESTION))
                .values(
                    status=DocumentStatus.PROCESSING,
                    ingest_attempts=Document.ingest_attempts + 1,
                    status_changed_at=func.now(),
                )
                .returning(Document.content)
            )

    async def _not_started(self, job: IngestJob) -> str | None:
        """Look again for a Document that `_start` did not find in ingestion.

        Return its text if the api's transaction committed in between (FM-18) and it is now
        started; otherwise skip the job, or look again later for a Document not visible yet.
        """
        log = {"document_id": str(job.document_id), "lookups": job.lookups}
        async with self._sessions() as session:
            status = await session.scalar(
                select(Document.status).where(Document.id == job.document_id)
            )
        if status in _IN_INGESTION:
            return await self._start(job.document_id)
        if status is not None:
            logger.info("job skipped: the document is %s", status.value, extra=log)
        elif job.lookups < len(LOOKUP_DELAYS):
            delay = LOOKUP_DELAYS[job.lookups]
            logger.info("document not visible yet, looking again in %s", delay, extra=log)
            await self._publisher.publish(
                Queue.DOCUMENTS_INGEST, job.next_lookup().encode(), delay=delay
            )
        else:
            logger.warning("job discarded: the document does not exist", extra=log)
        return None

    async def _after_failure(self, job: IngestJob, error: Exception) -> None:
        reason = permanent_failure_reason(error)
        if reason is not None:
            await self._fail(job.document_id, reason)
        elif job.attempt >= self._max_attempts:
            await self._fail(job.document_id, EXHAUSTED_REASON)
        else:
            delay = self._backoff.delay(job.attempt, self._jitter())
            logger.info(
                "ingestion retried in %s",
                delay,
                extra={"document_id": str(job.document_id), "attempt": job.attempt + 1},
            )
            await self._publisher.publish(
                Queue.DOCUMENTS_INGEST, job.next_attempt().encode(), delay=delay
            )

    async def _finish(self, document_id: uuid.UUID) -> None:
        """Mark the Document `indexed`, unless it was deleted or retried meanwhile."""
        await self._set_status(document_id, DocumentStatus.INDEXED, (DocumentStatus.PROCESSING,))

    async def _fail(self, document_id: uuid.UUID, reason: str) -> None:
        logger.warning("document failed: %s", reason, extra={"document_id": str(document_id)})
        await self._set_status(document_id, DocumentStatus.FAILED, _IN_INGESTION, reason)

    async def _set_status(
        self,
        document_id: uuid.UUID,
        status: DocumentStatus,
        expected: tuple[DocumentStatus, ...],
        failure_reason: str | None = None,
    ) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(Document)
                .where(Document.id == document_id, Document.status.in_(expected))
                .values(status=status, failure_reason=failure_reason, status_changed_at=func.now())
            )
