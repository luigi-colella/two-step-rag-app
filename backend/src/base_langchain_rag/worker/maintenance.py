"""The work of the scheduled Jobs (ADR-0016): reconciling Documents and purging uploads.

Reconciliation repairs what no event reports. In one transaction it:

1. fails the Documents whose ingest job RabbitMQ dead-lettered (a poison job, FM-20), unless
   the Document changed status after the job died (the user retried it meanwhile);
2. fails the Documents stuck in ingestion that have used every attempt (the worker could not
   record the failure, FM-15);
3. publishes an ingest job again for the other stuck Documents (a lost job, FM-21), with the
   next attempt number, and restarts their stuck timer.

A Document is stuck when it has been `pending` or `processing` for longer than
`DOCUMENTS_STUCK_AFTER_SECONDS`, the same threshold after which the user may retry it. Jobs are
published before the commit (ADR-0015) and the dead letters are acked after it.
"""

import logging
from contextlib import AsyncExitStack
from datetime import timedelta

from sqlalchemy import delete, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from base_langchain_rag.db.models import Document, DocumentStatus, PendingUpload
from base_langchain_rag.ingestion.failures import DEAD_LETTERED_REASON, EXHAUSTED_REASON
from base_langchain_rag.messaging.dead_letters import DeadLetter, DeadLetterSource
from base_langchain_rag.messaging.jobs import IngestJob, MalformedJobError
from base_langchain_rag.messaging.publisher import JobPublisher
from base_langchain_rag.messaging.queues import Queue

DEAD_LETTER_BATCH = 100
"""Dead letters handled by one reconciliation; any others wait for the next one."""

DEATH_TIME_PRECISION = timedelta(seconds=1)
"""RabbitMQ records when a message died to the second."""

_IN_INGESTION = (DocumentStatus.PENDING, DocumentStatus.PROCESSING)

logger = logging.getLogger(__name__)


class Reconciler:
    """The work of `scheduler.documents.reconcile` Jobs."""

    def __init__(
        self,
        publisher: JobPublisher,
        dead_letters: DeadLetterSource,
        *,
        stuck_after: timedelta,
        max_attempts: int,
    ) -> None:
        """Republish through `publisher`; read the ingest dead letters from `dead_letters`."""
        self._publisher = publisher
        self._dead_letters = dead_letters
        self._stuck_after = stuck_after
        self._max_attempts = max_attempts

    async def __call__(self, session: AsyncSession, after_commit: AsyncExitStack) -> None:
        """Reconcile the Documents in ingestion, in the session's transaction."""
        letters = await after_commit.enter_async_context(
            self._dead_letters.take(Queue.DOCUMENTS_INGEST, DEAD_LETTER_BATCH)
        )
        dead_lettered = 0
        for letter in letters:
            dead_lettered += await self._fail_dead_lettered(session, letter)
        exhausted = await self._fail_exhausted(session)
        republished = await self._republish_stuck(session)
        logger.info(
            "documents reconciled",
            extra={
                "dead_letters": len(letters),
                "failed_dead_lettered": dead_lettered,
                "failed_exhausted": exhausted,
                "republished": republished,
            },
        )

    async def _fail_dead_lettered(self, session: AsyncSession, letter: DeadLetter) -> int:
        try:
            job = IngestJob.decode(letter.body)
        except MalformedJobError:
            logger.warning("malformed dead letter dropped", exc_info=True)
            return 0
        failed = await session.scalar(
            update(Document)
            .where(
                Document.id == job.document_id,
                Document.status.in_(_IN_INGESTION),
                Document.status_changed_at < letter.died_at + DEATH_TIME_PRECISION,
            )
            .values(
                status=DocumentStatus.FAILED,
                failure_reason=DEAD_LETTERED_REASON,
                status_changed_at=func.now(),
            )
            .returning(Document.id)
        )
        if failed is None:
            logger.info(
                "dead letter ignored: the document left ingestion or was retried since",
                extra={"document_id": str(job.document_id)},
            )
            return 0
        logger.warning(
            "document failed: its ingest job was dead-lettered",
            extra={"document_id": str(job.document_id)},
        )
        return 1

    async def _fail_exhausted(self, session: AsyncSession) -> int:
        failed = await session.scalars(
            update(Document)
            .where(
                Document.status.in_(_IN_INGESTION),
                Document.status_changed_at <= func.now() - self._stuck_after,
                Document.ingest_attempts >= self._max_attempts,
            )
            .values(
                status=DocumentStatus.FAILED,
                failure_reason=EXHAUSTED_REASON,
                status_changed_at=func.now(),
            )
            .returning(Document.id)
        )
        return len(failed.all())

    async def _republish_stuck(self, session: AsyncSession) -> int:
        stuck = await session.execute(
            update(Document)
            .where(
                Document.status.in_(_IN_INGESTION),
                Document.status_changed_at <= func.now() - self._stuck_after,
                Document.ingest_attempts < self._max_attempts,
            )
            .values(status_changed_at=func.now())
            .returning(Document.id, Document.ingest_attempts)
        )
        rows = [(document_id, attempts) for document_id, attempts in stuck]
        for document_id, attempts in rows:
            job = IngestJob(document_id=document_id, attempt=attempts + 1)
            await self._publisher.publish(Queue.DOCUMENTS_INGEST, job.encode())
            logger.info(
                "stuck document queued again",
                extra={"document_id": str(document_id), "attempt": job.attempt},
            )
        return len(rows)


async def purge_expired_uploads(session: AsyncSession, _after_commit: AsyncExitStack) -> None:
    """Delete expired Pending Uploads: the work of `scheduler.uploads.purge-expired` Jobs."""
    deleted = await session.scalars(
        delete(PendingUpload)
        .where(PendingUpload.expires_at <= func.now())
        .returning(PendingUpload.id)
    )
    logger.info("expired pending uploads deleted", extra={"count": len(deleted.all())})
