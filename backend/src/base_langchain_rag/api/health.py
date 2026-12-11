"""Health endpoints: `/healthz` (the process is alive) and `/readyz` (dependencies usable).

Both are served at the root of the api, outside the `/api` prefix that Caddy proxies, so they
are reachable from Docker and operators but not from browsers (ADR-0019).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from base_langchain_rag.clock import Clock
from base_langchain_rag.db.models import JobRun
from base_langchain_rag.messaging.queues import Queue

logger = logging.getLogger(__name__)

type ReadinessCheck = Callable[[], Awaitable[None]]
"""Completes when its dependency is usable; raises otherwise."""


class CheckResult(StrEnum):
    """Outcome of one readiness check."""

    OK = "ok"
    UNAVAILABLE = "unavailable"


class Health(BaseModel):
    """The process is alive."""

    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    """Whether every dependency is usable, and the outcome of each check."""

    status: Literal["ready", "degraded"]
    checks: dict[str, CheckResult]


def database_check(engine: AsyncEngine) -> ReadinessCheck:
    """Readiness check that runs `SELECT 1` on the database."""

    async def check() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    return check


class LateJobError(Exception):
    """A scheduled Job has not run for more than two intervals."""


def scheduled_jobs_check(
    engine: AsyncEngine, intervals: Mapping[Queue, timedelta], clock: Clock, started_at: datetime
) -> ReadinessCheck:
    """Readiness check that every scheduled Job ran in the last two intervals (ADR-0016).

    The time of the last run comes from `job_runs`. Until two intervals after the api started,
    a Job that has not run since is not late yet: after a deployment the scheduler and the
    worker have that long to run it.
    """

    async def check() -> None:
        async with engine.connect() as connection:
            rows = await connection.execute(
                select(JobRun.queue, func.max(JobRun.completed_at)).group_by(JobRun.queue)
            )
            last_runs = dict(rows.all())
        now = clock()
        late = [
            queue.value
            for queue, interval in intervals.items()
            if now - max(last_runs.get(queue.value, started_at), started_at) > 2 * interval
        ]
        if late:
            message = f"not run for more than two intervals: {', '.join(late)}"
            raise LateJobError(message)

    return check


async def _run(name: str, check: ReadinessCheck, timeout_seconds: float) -> CheckResult:
    try:
        async with asyncio.timeout(timeout_seconds):
            await check()
    except Exception:  # any failure, including a timeout, means the dependency is unusable
        logger.warning("readiness check %r failed", name, exc_info=True)
        return CheckResult.UNAVAILABLE
    return CheckResult.OK


def health_router(checks: Mapping[str, ReadinessCheck], timeout_seconds: float) -> APIRouter:
    """Router with `/healthz` and `/readyz`; each check has `timeout_seconds` to complete."""
    router = APIRouter(include_in_schema=False)

    @router.get("/healthz")
    async def healthz() -> Health:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        return Health()

    @router.get("/readyz")
    async def readyz(response: Response) -> Readiness:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        names = list(checks)
        results = await asyncio.gather(
            *(_run(name, checks[name], timeout_seconds) for name in names)
        )
        ready = all(result is CheckResult.OK for result in results)
        if not ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Readiness(
            status="ready" if ready else "degraded",
            checks=dict(zip(names, results, strict=True)),
        )

    return router
