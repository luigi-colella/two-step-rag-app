"""The worker's handler of scheduled Jobs (ADR-0016).

A scheduled Job is done at most once in effect, and never late:

* a Job older than one interval is stale (the worker was down, or the message waited too long):
  it is skipped, since the next slot's Job does the same work on fresher state;
* its idempotency key is inserted into `job_runs` in the same transaction as its work: a key
  already there means another copy of the Job ran, so the work is skipped;
* the message is acked only after that transaction commits, and work that must wait for the
  commit (acking dead letters) runs after it. An exception rolls everything back and requeues
  the message, so the Job runs again, as a whole, on redelivery.
"""

import logging
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from base_langchain_rag.clock import Clock, utc_now
from base_langchain_rag.messaging.jobs import ScheduledJob
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.worker.job_runs import claim_job_run

type JobWork = Callable[[AsyncSession, AsyncExitStack], Awaitable[None]]
"""The work of a Job, done in the session's transaction.

Context managers entered on the exit stack exit after the transaction: normally once it has
committed, with the exception if it failed.
"""

logger = logging.getLogger(__name__)


class ScheduledJobHandler:
    """Handles the message bodies of one scheduler queue."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        queue: Queue,
        interval: timedelta,
        work: JobWork,
        *,
        clock: Clock = utc_now,
    ) -> None:
        """Do `work` for each Job of `queue`, published every `interval`."""
        self._sessions = sessions
        self._queue = queue
        self._interval = interval
        self._work = work
        self._clock = clock

    async def __call__(self, body: bytes) -> None:
        """Run the Job unless it is stale or has run; raise `MalformedJobError` for a bad body."""
        job = ScheduledJob.decode(body)
        log = {"queue": self._queue.value, "idempotency_key": job.idempotency_key}
        if self._clock() - job.scheduled_at > self._interval:
            logger.info("stale job skipped", extra=log)
            return
        async with AsyncExitStack() as after_commit, self._sessions.begin() as session:
            if not await claim_job_run(session, job.idempotency_key, self._queue, job.scheduled_at):
                logger.info("job skipped: it has already run", extra=log)
                return
            await self._work(session, after_commit)
        logger.info("job done", extra=log)
