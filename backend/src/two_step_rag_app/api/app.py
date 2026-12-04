"""The api's FastAPI application."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from two_step_rag_app.api.health import database_check, health_router
from two_step_rag_app.settings import ApiSettings

API_PREFIX = "/api"
"""Prefix of every route that Caddy proxies to the api."""


def create_app(settings: ApiSettings) -> FastAPI:
    """Build the application; the database engine is disposed of at shutdown."""
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        yield
        await engine.dispose()

    app = FastAPI(
        title="two-step-rag-app",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    app.include_router(
        health_router(
            {"database": database_check(engine)},
            timeout_seconds=settings.readiness_timeout_seconds,
        )
    )
    return app
