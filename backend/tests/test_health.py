"""`/healthz` and `/readyz` report liveness and the state of each dependency."""

import asyncio

import aio_pika
import httpx
import pytest
from aio_pika.abc import AbstractIncomingMessage
from conftest import serve
from fastapi import FastAPI
from pydantic import SecretStr

from base_langchain_rag.api.app import create_app
from base_langchain_rag.api.health import ReadinessCheck, health_router
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import ApiSettings, BrokerSettings, DatabaseSettings


async def _ok() -> None:
    return None


async def _broken() -> None:
    message = "connection refused"
    raise ConnectionError(message)


async def _hanging() -> None:
    await asyncio.sleep(10)


def _client(checks: dict[str, ReadinessCheck], timeout_seconds: float = 1) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(health_router(checks, timeout_seconds=timeout_seconds))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api")


async def test_healthz_reports_the_process_alive_without_checking_dependencies() -> None:
    async with _client({"database": _broken}) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readyz_is_ready_when_every_check_passes() -> None:
    async with _client({"database": _ok, "broker": _ok}) as client:
        response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok", "broker": "ok"}}


async def test_readyz_is_degraded_and_names_the_failing_check(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with _client({"database": _broken, "broker": _ok}) as client:
        response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "checks": {"database": "unavailable", "broker": "ok"},
    }
    assert "readiness check 'database' failed" in caplog.text


async def test_readyz_treats_a_slow_check_as_unavailable() -> None:
    async with _client({"database": _hanging}, timeout_seconds=0.01) as client:
        response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "unavailable"}


def _api_settings(database: DatabaseSettings, broker: BrokerSettings | None = None) -> ApiSettings:
    if broker is None:
        return ApiSettings(
            **database.model_dump(),
            rabbitmq_password=SecretStr("unused"),
            google_api_key=SecretStr("unused"),
        )
    return ApiSettings(
        **database.model_dump(), **broker.model_dump(), google_api_key=SecretStr("unused")
    )


async def _ignore(_message: AbstractIncomingMessage) -> None:
    return None


async def test_readyz_reaches_a_real_database_and_broker(
    migrated_database: DatabaseSettings, rabbitmq: BrokerSettings
) -> None:
    worker = await aio_pika.connect(rabbitmq.rabbitmq_url)  # stands in for the worker
    try:
        channel = await worker.channel()
        for queue in Queue:
            await (await channel.get_queue(queue.value, ensure=True)).consume(_ignore)
        async with serve(create_app(_api_settings(migrated_database, rabbitmq))) as client:
            response = await client.get("/readyz")
    finally:
        await worker.close()

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "broker": "ok", "consumers": "ok", "scheduled_jobs": "ok"},
    }


async def test_api_documentation_is_served_under_the_api_prefix(
    postgres: DatabaseSettings,
) -> None:
    async with serve(create_app(_api_settings(postgres))) as client:
        schema = await client.get("/api/openapi.json")
        docs = await client.get("/api/docs")

    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == "base-langchain-rag"
    assert "/healthz" not in schema.json()["paths"]
    assert docs.status_code == 200
