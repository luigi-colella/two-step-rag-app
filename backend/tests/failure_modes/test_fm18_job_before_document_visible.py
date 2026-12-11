"""FM-18: the ingest job arrives before the api's transaction has committed.

The worker looks for the Document again after 2, 4 and 8 seconds, and indexes it once visible;
a Document committed while the worker checks why it was not found is indexed at once.
"""

import uuid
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

from base_langchain_rag.settings import DatabaseSettings


async def test_the_job_looks_again_after_2_4_and_8_seconds(database: DatabaseSettings) -> None:
    document_id = uuid.uuid4()
    publisher = FakeJobPublisher()

    async with ingest_handler(database, publisher=publisher) as handle:
        for lookups in range(3):
            await handle(ingest_body(document_id, lookups=lookups))

    assert [(published.job.lookups, published.delay) for published in publisher.published] == [
        (1, timedelta(seconds=2)),
        (2, timedelta(seconds=4)),
        (3, timedelta(seconds=8)),
    ]
    assert all(published.job.attempt == 1 for published in publisher.published)


async def test_the_document_is_indexed_once_it_is_visible(database: DatabaseSettings) -> None:
    indexer, publisher = FakeIndexer(), FakeJobPublisher()
    document_id = uuid.uuid4()

    async with ingest_handler(database, indexer=indexer, publisher=publisher) as handle:
        await handle(ingest_body(document_id))
        await insert_document(database, document_id=document_id)  # the api commits
        (retry,) = publisher.published
        await handle(retry.job.encode())

    assert [indexed for indexed, _content in indexer.indexed] == [document_id]
    assert await document_state(database, document_id) == ("indexed", None, 1)


async def test_a_document_committed_while_the_job_looks_for_it_is_indexed_at_once(
    database: DatabaseSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    indexer, publisher = FakeIndexer(), FakeJobPublisher()
    document_id = uuid.uuid4()

    async with ingest_handler(database, indexer=indexer, publisher=publisher) as handle:
        start = handle._start  # noqa: SLF001  # pyright: ignore[reportPrivateUsage] - the step the commit races with

        async def start_then_commit(started_id: uuid.UUID) -> str | None:
            content = await start(started_id)
            if content is None:
                await insert_document(database, document_id=started_id)  # the api commits
            return content

        monkeypatch.setattr(handle, "_start", start_then_commit)
        await handle(ingest_body(document_id))

    assert publisher.published == []
    assert [indexed for indexed, _content in indexer.indexed] == [document_id]
    assert await document_state(database, document_id) == ("indexed", None, 1)
