"""FM-15: the database is unavailable during ingestion.

The job is retried with backoff. If the database is still down after the last attempt, the
Document cannot be marked `failed`: the error escapes, the consumer requeues the message, and
the delivery limit dead-letters it for the reconciliation to mark the Document `failed`.
"""

import socket
import uuid

import pytest
from fakes import FakeIndexer, FakeJobPublisher, ingest_body, ingest_handler
from pydantic import SecretStr

from base_langchain_rag.messaging.jobs import IngestJob
from base_langchain_rag.settings import DatabaseSettings


def _unreachable_database() -> DatabaseSettings:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return DatabaseSettings(
        postgres_host="127.0.0.1", postgres_port=port, postgres_password=SecretStr("unused")
    )


async def test_the_job_is_retried_while_attempts_remain() -> None:
    publisher = FakeJobPublisher()
    job = IngestJob.decode(ingest_body(uuid.uuid4()))

    async with ingest_handler(
        _unreachable_database(), indexer=FakeIndexer(), publisher=publisher
    ) as handle:
        await handle(job.encode())

    assert [published.job for published in publisher.published] == [job.next_attempt()]


async def test_the_error_escapes_when_no_attempt_remains() -> None:
    publisher = FakeJobPublisher()

    async with ingest_handler(
        _unreachable_database(), publisher=publisher, max_attempts=1
    ) as handle:
        with pytest.raises(OSError):  # noqa: PT011 - the connection error of the platform
            await handle(ingest_body(uuid.uuid4()))

    assert publisher.published == []
