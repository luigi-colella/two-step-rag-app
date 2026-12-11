"""Idempotency of scheduled Jobs (ADR-0016).

A Job's idempotency key is inserted into `job_runs` in the same transaction as its work. If the
key is already there, the Job has run: the handler skips the work and the message is acked. A
concurrent insert of the same key waits for the other transaction and then finds the key, so
two workers never both do the work.
"""

from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from base_langchain_rag.db.models import JobRun
from base_langchain_rag.messaging.queues import Queue


async def claim_job_run(
    session: AsyncSession, idempotency_key: str, queue: Queue, scheduled_at: datetime
) -> bool:
    """Record the Job in the session's transaction; `False` if it has already run."""
    claimed = await session.scalar(
        insert(JobRun)
        .values(idempotency_key=idempotency_key, queue=queue.value, scheduled_at=scheduled_at)
        .on_conflict_do_nothing(index_elements=[JobRun.idempotency_key])
        .returning(JobRun.idempotency_key)
    )
    return claimed is not None
