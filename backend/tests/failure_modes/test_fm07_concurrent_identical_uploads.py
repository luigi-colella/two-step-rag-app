"""FM-07: two identical uploads at the same time: exactly one is accepted.

Both pass the duplicate check before either commits. The first one to insert holds its
transaction open (inside the publisher) until the database shows the second one waiting on the
unique Fingerprint; then the first commits and the second finds the conflict.
"""

import asyncio

from fakes import FakePublisher, library_api, upload
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from base_langchain_rag.settings import DatabaseSettings

CONTENT = "# Same\n\nIdentical content.\n"


async def _until_an_insert_waits_on_a_lock(database: DatabaseSettings) -> None:
    engine = create_async_engine(database.database_url)
    try:
        async with asyncio.timeout(10):
            while True:
                async with engine.connect() as connection:
                    waiting = await connection.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                        )
                    )
                if waiting:
                    return
                await asyncio.sleep(0.01)
    finally:
        await engine.dispose()


async def test_exactly_one_of_two_concurrent_identical_uploads_is_accepted(
    database: DatabaseSettings,
) -> None:
    publisher = FakePublisher()

    async def hold_the_first_transaction() -> None:
        publisher.before_confirm = None
        await _until_an_insert_waits_on_a_lock(database)

    publisher.before_confirm = hold_the_first_transaction
    async with library_api(database, publisher=publisher) as client:
        responses = await asyncio.gather(
            upload(client, "first.md", CONTENT), upload(client, "second.md", CONTENT)
        )
        documents = (await client.get("/api/documents")).json()

    assert sorted(response.status_code for response in responses) == [201, 409]
    rejected = next(response for response in responses if response.status_code == 409)
    assert rejected.json()["code"] == "duplicate"
    assert len(documents) == 1
    assert [str(document_id) for document_id in publisher.published] == [documents[0]["id"]]
