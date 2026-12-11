"""FM-14: Gemini rejects the content permanently: `failed` with a reason, no retry."""

from fakes import (
    FakeIndexer,
    FakeJobPublisher,
    document_state,
    ingest_body,
    ingest_handler,
    insert_document,
)
from google.genai.errors import ClientError

from base_langchain_rag.settings import DatabaseSettings


async def test_a_rejected_document_fails_at_once(database: DatabaseSettings) -> None:
    document_id = await insert_document(database)
    indexer, publisher = FakeIndexer(), FakeJobPublisher()
    indexer.error = RuntimeError("Error embedding content")
    indexer.error.__cause__ = ClientError(
        400, {"error": {"code": 400, "message": "Input too long.", "status": "INVALID_ARGUMENT"}}
    )

    async with ingest_handler(database, indexer=indexer, publisher=publisher) as handle:
        await handle(ingest_body(document_id))

    assert publisher.published == []
    assert await document_state(database, document_id) == (
        "failed",
        "The embedding service refused this document: Input too long.",
        1,
    )
