"""FM-35: the database is unreachable when the api checks its readiness."""

import socket

from conftest import serve
from pydantic import SecretStr

from base_langchain_rag.api.app import create_app
from base_langchain_rag.settings import ApiSettings


def _closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


async def test_readyz_reports_degraded_while_the_api_stays_alive() -> None:
    settings = ApiSettings(
        postgres_host="127.0.0.1",
        postgres_port=_closed_port(),
        postgres_password=SecretStr("unused"),
        google_api_key=SecretStr("unused"),
        rabbitmq_port=1,
        rabbitmq_password=SecretStr("unused"),
        readiness_timeout_seconds=1,
    )

    async with serve(create_app(settings)) as client:
        readiness = await client.get("/readyz")
        liveness = await client.get("/healthz")

    assert readiness.status_code == 503
    assert readiness.json()["status"] == "degraded"
    assert readiness.json()["checks"]["database"] == "unavailable"
    assert liveness.status_code == 200
