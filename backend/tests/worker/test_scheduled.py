"""A scheduled Job runs its work once, in one transaction with its `job_runs` entry."""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta

import pytest
from fakes import FakeClock, execute, scheduled_body, scheduled_handler
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from base_langchain_rag.messaging.jobs import MalformedJobError, ScheduledJob
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import DatabaseSettings


class WorkFailedError(Exception):
    """The Job's work failed."""


class RecordingWork:
    """Work that writes a row in the Job's transaction and records what happens after it."""

    def __init__(self, *, fail: bool = False) -> None:
        """Succeed, or fail after writing."""
        self.fail = fail
        self.calls = 0
        self.after_commit: list[str] = []

    @asynccontextmanager
    async def _after_commit(self) -> AsyncGenerator[None]:
        try:
            yield
        except WorkFailedError:
            self.after_commit.append("failed")
            raise
        self.after_commit.append("committed")

    async def __call__(self, session: AsyncSession, after_commit: AsyncExitStack) -> None:
        """Write a conversation, then succeed or fail."""
        self.calls += 1
        await after_commit.enter_async_context(self._after_commit())
        await session.execute(
            text("INSERT INTO conversations (id, title) VALUES (gen_random_uuid(), 'job')")
        )
        if self.fail:
            raise WorkFailedError


async def _rows(database: DatabaseSettings) -> tuple[int, int]:
    """Count the rows the work wrote and the Jobs recorded as run."""
    ((written,),) = await execute(database, "SELECT count(*) FROM conversations")
    ((runs,),) = await execute(database, "SELECT count(*) FROM job_runs")
    return written, runs


async def test_a_job_does_its_work_and_records_its_run(database: DatabaseSettings) -> None:
    work = RecordingWork()
    clock = FakeClock()
    body = scheduled_body(Queue.DOCUMENTS_RECONCILE, clock.now)

    async with scheduled_handler(
        database, work, queue=Queue.DOCUMENTS_RECONCILE, clock=clock
    ) as handler:
        await handler(body)

    job = ScheduledJob.decode(body)
    assert await _rows(database) == (1, 1)
    assert await execute(database, "SELECT idempotency_key, queue, scheduled_at FROM job_runs") == [
        (job.idempotency_key, "scheduler.documents.reconcile", job.scheduled_at)
    ]
    assert work.after_commit == ["committed"]


async def test_a_job_whose_work_fails_is_rolled_back_and_runs_again_when_redelivered(
    database: DatabaseSettings,
) -> None:
    failing, succeeding = RecordingWork(fail=True), RecordingWork()
    body = scheduled_body()

    async with scheduled_handler(database, failing) as handler:
        with pytest.raises(WorkFailedError):
            await handler(body)
    rolled_back = await _rows(database)
    async with scheduled_handler(database, succeeding) as handler:
        await handler(body)

    assert rolled_back == (0, 0)
    assert failing.after_commit == ["failed"]
    assert await _rows(database) == (1, 1)
    assert succeeding.after_commit == ["committed"]


async def test_a_job_published_in_its_slot_is_not_stale(database: DatabaseSettings) -> None:
    work = RecordingWork()
    clock = FakeClock()
    body = scheduled_body(scheduled_at=clock.now)
    clock.advance(timedelta(minutes=15))

    async with scheduled_handler(
        database, work, interval=timedelta(minutes=15), clock=clock
    ) as handler:
        await handler(body)

    assert work.calls == 1


async def test_a_body_that_is_not_a_scheduled_job_is_malformed(
    database: DatabaseSettings,
) -> None:
    work = RecordingWork()

    async with scheduled_handler(database, work) as handler:
        with pytest.raises(MalformedJobError):
            await handler(b'{"document_id": "00000000-0000-0000-0000-000000000000"}')

    assert work.calls == 0


async def test_work_that_commits_nothing_still_records_the_run(
    database: DatabaseSettings,
) -> None:
    async def nothing(_session: AsyncSession, _after_commit: AsyncExitStack) -> None:
        return None

    async with scheduled_handler(database, nothing) as handler:
        await handler(scheduled_body())

    assert await _rows(database) == (0, 1)
