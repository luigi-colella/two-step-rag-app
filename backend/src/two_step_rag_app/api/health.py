"""Health endpoints: `/healthz` (the process is alive) and `/readyz` (dependencies usable).

Both are served at the root of the api, outside the `/api` prefix that Caddy proxies, so they
are reachable from Docker and operators but not from browsers (ADR-0019).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from enum import StrEnum
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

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
