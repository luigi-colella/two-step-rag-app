"""FM-13: Gemini answers 429 or times out during ingestion.

The job is published again with the next attempt and a backoff delay; after the last attempt
the Document becomes `failed` with a reason the user can act on.
"""

from datetime import timedelta

import pytest
from fakes import (
    FakeIndexer,
    FakeJobPublisher,
    document_state,
    ingest_body,
    ingest_handler,
    insert_document,
)
from google.genai.errors import ClientError

from base_langchain_rag.ingestion.failures import EXHAUSTED_REASON
from base_langchain_rag.messaging.jobs import IngestJob
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import DatabaseSettings

RATE_LIMITED = ClientError(429, {"error": {"code": 429, "message": "quota", "status": "x"}})


@pytest.mark.parametrize("cause", ["rate limit", "timeout"])
async def test_a_transient_failure_is_retried_with_backoff(
    database: DatabaseSettings, cause: str
) -> None:
    document_id = await insert_document(database)
    indexer, publisher = FakeIndexer(), FakeJobPublisher()
    if cause == "rate limit":
        indexer.error = RuntimeError("Error embedding content")
        indexer.error.__cause__ = RATE_LIMITED
    else:
        indexer.duration_seconds = 1

    async with ingest_handler(
        database, indexer=indexer, publisher=publisher, timeout_seconds=0.1, jitter=0
    ) as handle:
        await handle(ingest_body(document_id, attempt=2))

    (retry,) = publisher.published
    assert retry.queue is Queue.DOCUMENTS_INGEST
    assert retry.job == IngestJob(document_id=document_id, attempt=3)
    assert retry.delay == timedelta(seconds=10)  # half of 10 s x 2^(2 - 1), with no jitter
    assert await document_state(database, document_id) == ("processing", None, 1)


async def test_the_document_fails_after_the_last_attempt(database: DatabaseSettings) -> None:
    document_id = await insert_document(database)
    indexer, publisher = FakeIndexer(), FakeJobPublisher()
    indexer.error = TimeoutError()

    async with ingest_handler(
        database, indexer=indexer, publisher=publisher, max_attempts=3
    ) as handle:
        await handle(ingest_body(document_id, attempt=3))

    assert publisher.published == []
    assert await document_state(database, document_id) == ("failed", EXHAUSTED_REASON, 1)
