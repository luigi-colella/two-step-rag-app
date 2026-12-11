"""FM-22: a scheduled Job arrives twice; its idempotency key lets it run only once."""

import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta

from fakes import execute, insert_pending_upload, scheduled_body, scheduled_handler
from sqlalchemy.ext.asyncio import AsyncSession

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.worker.maintenance import purge_expired_uploads


async def test_the_second_copy_of_a_job_is_skipped(
    database: DatabaseSettings,
) -> None:
    body = scheduled_body()
    await insert_pending_upload(database, expires_in=-timedelta(minutes=1))

    async with scheduled_handler(database, purge_expired_uploads) as handler:
        await handler(body)
        expired_later = await insert_pending_upload(database, expires_in=-timedelta(minutes=1))
        await handler(body)

    assert await execute(database, "SELECT id FROM pending_uploads") == [(expired_later,)]
    assert await execute(database, "SELECT count(*) FROM job_runs") == [(1,)]


async def test_two_copies_running_at_once_do_the_work_once(database: DatabaseSettings) -> None:
    runs: list[None] = []

    async def slow_work(_session: AsyncSession, _after_commit: AsyncExitStack) -> None:
        runs.append(None)
        await asyncio.sleep(0.5)  # the other copy waits on the idempotency key meanwhile

    body = scheduled_body()
    async with (
        scheduled_handler(database, slow_work) as first,
        scheduled_handler(database, slow_work) as second,
    ):
        await asyncio.gather(first(body), second(body))

    assert runs == [None]
    assert await execute(database, "SELECT count(*) FROM job_runs") == [(1,)]
