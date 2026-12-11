"""FM-19: the worker crashes during ingestion.

The broker redelivers the unacked job to the next consumer, and indexing the Document again
writes nothing new: re-indexing is idempotent.
"""

import asyncio

from brokers import get_message
from fakes import document_state, execute, ingest_body, ingest_handler, insert_document
from langchain_core.embeddings import DeterministicFakeEmbedding
from sqlalchemy.ext.asyncio import create_async_engine

from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.ingestion.indexer import Indexer
from base_langchain_rag.messaging.consumer import consume
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.settings import BrokerSettings, DatabaseSettings

GUIDE = "# Guide\n\nFirst part.\n\n## More\n\nSecond part."


async def test_an_unacked_job_is_redelivered_after_a_crash(broker: BrokerSettings) -> None:
    crashed = RabbitMQ(broker.rabbitmq_url)
    started = asyncio.Event()

    async def hang(_body: bytes) -> None:
        started.set()
        await asyncio.Event().wait()  # the worker dies before it acks

    await consume(await crashed.connection(), Queue.DOCUMENTS_INGEST, hang, prefetch=1)
    await crashed.publish(Queue.DOCUMENTS_INGEST, b"job")
    async with asyncio.timeout(10):
        await started.wait()
    await crashed.close()

    redelivered = await get_message(broker, Queue.DOCUMENTS_INGEST.value)

    assert redelivered is not None
    assert redelivered.body == b"job"
    assert redelivered.redelivered


async def test_indexing_the_redelivered_job_again_writes_nothing_new(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, GUIDE)
    engine = create_async_engine(database.database_url)
    try:
        indexer = await Indexer.create(
            engine, DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS)
        )
        async with ingest_handler(database, indexer=indexer) as handle:
            await handle(ingest_body(document_id))
            chunks = await execute(database, "SELECT langchain_id FROM chunks ORDER BY 1")
            # The crash came after indexing, before the status was saved and the job acked.
            await execute(
                database,
                "UPDATE documents SET status = 'processing' WHERE id = :id",
                id=document_id,
            )
            await handle(ingest_body(document_id))
    finally:
        await engine.dispose()

    assert len(chunks) == 2
    assert await execute(database, "SELECT langchain_id FROM chunks ORDER BY 1") == chunks
    assert await document_state(database, document_id) == ("indexed", None, 2)
