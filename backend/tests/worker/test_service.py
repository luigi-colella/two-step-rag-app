"""The worker consumes the jobs the api publishes: an upload ends `indexed` (end to end)."""

import asyncio
import logging
import signal
from pathlib import Path

import httpx
import pytest
from conftest import serve
from fakes import api_settings, upload
from langchain_core.embeddings import DeterministicFakeEmbedding
from pydantic import SecretStr

from base_langchain_rag.api.app import create_app
from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.settings import BrokerSettings, DatabaseSettings, WorkerSettings
from base_langchain_rag.worker.service import run_worker


def _worker_settings(
    database: DatabaseSettings,
    broker: BrokerSettings,
    heartbeat: Path,
    *,
    fake_ai_models: bool = False,
) -> WorkerSettings:
    return WorkerSettings(
        **database.model_dump(),
        **broker.model_dump(),
        google_api_key=SecretStr("unused"),
        heartbeat_file=heartbeat,
        heartbeat_interval_seconds=0.1,
        fake_ai_models=fake_ai_models,
    )


async def _wait_for_status(client: httpx.AsyncClient, document_id: str, status: str) -> None:
    async with asyncio.timeout(30):
        while True:
            response = await client.get(f"/api/documents/{document_id}")
            if response.json()["status"] == status:
                return
            await asyncio.sleep(0.2)


async def test_an_uploaded_document_ends_indexed(
    database: DatabaseSettings, broker: BrokerSettings, tmp_path: Path
) -> None:
    heartbeat = tmp_path / "beat"
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_worker(
            _worker_settings(database, broker, heartbeat),
            embeddings=DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS),
            stop=stop,
        )
    )
    app = create_app(api_settings(database, **broker.model_dump()))
    try:
        async with serve(app) as client:
            uploaded = await upload(client, "guide.md", "# Guide\n\nHow to use it.")
            document_id = uploaded.json()["id"]
            await _wait_for_status(client, document_id, "indexed")
            details = await client.get(f"/api/documents/{document_id}")
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=10)

    assert uploaded.json()["status"] == "pending"
    assert details.json()["status"] == "indexed"
    assert heartbeat.exists()


async def test_with_fake_models_a_document_is_indexed_without_gemini(
    database: DatabaseSettings,
    broker: BrokerSettings,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    stop = asyncio.Event()
    settings = _worker_settings(database, broker, tmp_path / "beat", fake_ai_models=True)
    with caplog.at_level(logging.WARNING):
        worker = asyncio.create_task(run_worker(settings, stop=stop))
        app = create_app(api_settings(database, **broker.model_dump()))
        try:
            async with serve(app) as client:
                uploaded = await upload(client, "guide.md", "# Guide\n\nHow to use it.")
                await _wait_for_status(client, uploaded.json()["id"], "indexed")
        finally:
            stop.set()
            await asyncio.wait_for(worker, timeout=10)

    assert "FAKE_AI_MODELS is on" in caplog.text


@pytest.mark.usefixtures("restore_signal_handlers")
async def test_the_worker_stops_on_sigterm(
    database: DatabaseSettings, broker: BrokerSettings, tmp_path: Path
) -> None:
    worker = asyncio.create_task(
        run_worker(
            _worker_settings(database, broker, tmp_path / "beat"),
            embeddings=DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS),
        )
    )
    async with asyncio.timeout(20):  # the first heartbeat follows the start of the consumer
        while True:
            if (tmp_path / "beat").exists():
                break
            await asyncio.sleep(0.1)

    handler = signal.getsignal(signal.SIGTERM)
    assert callable(handler)
    handler(signal.SIGTERM, None)

    await asyncio.wait_for(worker, timeout=10)
    assert worker.done()
