"""The api's FastAPI application."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from two_step_rag_app.api.documents import library_router
from two_step_rag_app.api.errors import install_error_handlers
from two_step_rag_app.api.health import (
    ReadinessCheck,
    database_check,
    health_router,
    scheduled_jobs_check,
)
from two_step_rag_app.api.rate_limit import RateLimit, rate_limiter
from two_step_rag_app.clock import Clock, utc_now
from two_step_rag_app.library.service import Library
from two_step_rag_app.logs import RequestIdMiddleware
from two_step_rag_app.messaging.publisher import IngestPublisher
from two_step_rag_app.messaging.rabbitmq import RabbitIngestPublisher, RabbitMQ
from two_step_rag_app.settings import ApiSettings

API_PREFIX = "/api"
"""Prefix of every route that Caddy proxies to the api."""


def create_app(
    settings: ApiSettings,
    *,
    publisher: IngestPublisher | None = None,
    clock: Clock = utc_now,
) -> FastAPI:
    """Build the application; its connections are closed at shutdown.

    `/readyz` checks the database and that the scheduled Jobs run. Ingest jobs go to RabbitMQ,
    and `/readyz` then also checks the broker and that the worker consumes every queue, unless
    `publisher` replaces it (tests).
    """
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    checks: dict[str, ReadinessCheck] = {"database": database_check(engine)}
    broker: RabbitMQ | None = None
    if publisher is None:
        broker = RabbitMQ(settings.rabbitmq_url, timeout_seconds=settings.rabbitmq_timeout_seconds)
        publisher = RabbitIngestPublisher(broker)
        checks["broker"] = broker.check
        checks["consumers"] = broker.check_consumers
    checks["scheduled_jobs"] = scheduled_jobs_check(engine, settings.intervals, clock, clock())
    library = Library(
        async_sessionmaker(engine, expire_on_commit=False),
        publisher,
        stuck_after=settings.documents_stuck_after,
        clock=clock,
    )
    limiter = rate_limiter()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        yield
        if broker is not None:
            await broker.close()
        await engine.dispose()

    app = FastAPI(
        title="two-step-rag-app",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)
    app.include_router(
        health_router(
            checks,
            timeout_seconds=settings.readiness_timeout_seconds,
        )
    )
    app.include_router(
        library_router(
            library,
            api_limit=RateLimit("api", settings.rate_limit_api, limiter),
            upload_limit=RateLimit("uploads", settings.rate_limit_uploads, limiter),
        ),
        prefix=API_PREFIX,
    )
    return app
