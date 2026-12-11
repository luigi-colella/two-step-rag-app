"""FM-24: the scheduler or the worker is down; the api's `/readyz` reports degraded."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from conftest import serve
from fakes import FakeClock, api_settings, execute, library_api
from langchain_core.embeddings import DeterministicFakeEmbedding
from pydantic import SecretStr

from base_langchain_rag.api.app import create_app
from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import BrokerSettings, DatabaseSettings, WorkerSettings
from base_langchain_rag.worker.service import run_worker


async def _checks(client: httpx.AsyncClient) -> tuple[int, dict[str, str]]:
    response = await client.get("/readyz")
    return response.status_code, response.json()["checks"]


async def test_readyz_names_the_missing_consumers_while_the_worker_is_down(
    database: DatabaseSettings, broker: BrokerSettings, tmp_path: Path
) -> None:
    worker_settings = WorkerSettings(
        **database.model_dump(),
        **broker.model_dump(),
        google_api_key=SecretStr("unused"),
        heartbeat_file=tmp_path / "beat",
        heartbeat_interval_seconds=0.1,
    )
    async with serve(create_app(api_settings(database, **broker.model_dump()))) as client:
        down = await _checks(client)
        stop = asyncio.Event()
        worker = asyncio.create_task(
            run_worker(
                worker_settings,
                embeddings=DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS),
                stop=stop,
            )
        )
        try:
            async with asyncio.timeout(20):
                while not (tmp_path / "beat").exists():  # noqa: ASYNC110 - the worker is up
                    await asyncio.sleep(0.1)
            up = await _checks(client)
        finally:
            stop.set()
            await asyncio.wait_for(worker, timeout=10)

    assert down == (
        503,
        {"database": "ok", "broker": "ok", "consumers": "unavailable", "scheduled_jobs": "ok"},
    )
    assert up == (
        200,
        {"database": "ok", "broker": "ok", "consumers": "ok", "scheduled_jobs": "ok"},
    )


async def _record_run(database: DatabaseSettings, queue: Queue, completed_at: datetime) -> None:
    await execute(
        database,
        "INSERT INTO job_runs (idempotency_key, queue, scheduled_at, completed_at) "
        "VALUES (:key, :queue, :at, :at)",
        key=f"{queue.value}:{completed_at.isoformat()}",
        queue=queue.value,
        at=completed_at,
    )


async def test_readyz_reports_jobs_that_have_not_run_for_two_intervals(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    clock = FakeClock()
    async with library_api(
        database, clock=clock, reconcile_interval_seconds=60, purge_expired_interval_seconds=60
    ) as client:
        after_start = await _checks(client)
        clock.advance(timedelta(minutes=2, seconds=1))
        await _record_run(database, Queue.UPLOADS_PURGE_EXPIRED, clock.now)
        reconcile_late = await _checks(client)
        await _record_run(database, Queue.DOCUMENTS_RECONCILE, clock.now)
        both_ran = await _checks(client)

    assert after_start == (200, {"database": "ok", "scheduled_jobs": "ok"})
    assert reconcile_late == (503, {"database": "ok", "scheduled_jobs": "unavailable"})
    assert "not run for more than two intervals: scheduler.documents.reconcile" in caplog.text
    assert "purge-expired" not in caplog.text
    assert both_ran == (200, {"database": "ok", "scheduled_jobs": "ok"})


async def test_runs_before_the_api_started_count_once_the_grace_period_is_over(
    database: DatabaseSettings,
) -> None:
    clock = FakeClock()
    for queue in Queue:
        if queue.is_scheduled:
            await _record_run(database, queue, clock.now - timedelta(minutes=10))
    async with library_api(database, clock=clock, reconcile_interval_seconds=60) as client:
        in_grace = await _checks(client)
        clock.advance(timedelta(minutes=2, seconds=1))
        late = await _checks(client)

    assert in_grace[0] == 200
    assert late[0] == 503
