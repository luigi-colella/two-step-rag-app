"""FM-17: the api's commit failed after its ingest job was published.

The worker never finds the Document: after the lookups of FM-18 it discards the job.
"""

import uuid

import pytest
from fakes import FakeIndexer, FakeJobPublisher, ingest_body, ingest_handler

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.worker.ingest import LOOKUP_DELAYS


async def test_the_job_is_discarded_after_the_last_lookup(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    indexer, publisher = FakeIndexer(), FakeJobPublisher()

    async with ingest_handler(database, indexer=indexer, publisher=publisher) as handle:
        await handle(ingest_body(uuid.uuid4(), lookups=len(LOOKUP_DELAYS)))

    assert publisher.published == []
    assert indexer.indexed == []
    assert "job discarded: the document does not exist" in caplog.text
