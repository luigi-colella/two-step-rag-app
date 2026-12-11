"""A scheduled Job runs at most once in effect: its idempotency key is recorded (ADR-0016)."""

from datetime import UTC, datetime

from fakes import execute
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.worker.job_runs import claim_job_run

SCHEDULED_AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
KEY = "scheduler.uploads.purge-expired:2026-12-05T12:00:00+00:00"


async def _claim(database: DatabaseSettings, *, commit: bool) -> bool:
    engine = create_async_engine(database.database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            claimed = await claim_job_run(session, KEY, Queue.UPLOADS_PURGE_EXPIRED, SCHEDULED_AT)
            if commit:
                await session.commit()
            return claimed
    finally:
        await engine.dispose()


async def test_a_job_is_claimed_once(database: DatabaseSettings) -> None:
    first = await _claim(database, commit=True)
    second = await _claim(database, commit=True)

    assert (first, second) == (True, False)
    assert await execute(database, "SELECT idempotency_key, queue, scheduled_at FROM job_runs") == [
        (KEY, "scheduler.uploads.purge-expired", SCHEDULED_AT)
    ]


async def test_a_claim_rolled_back_with_its_work_lets_the_job_run_again(
    database: DatabaseSettings,
) -> None:
    rolled_back = await _claim(database, commit=False)
    retried = await _claim(database, commit=True)

    assert (rolled_back, retried) == (True, True)
