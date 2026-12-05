"""Chunks are indexed for hybrid search, idempotently, in the tables the migrations create."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
from fakes import execute, insert_document, library_api
from langchain_core.embeddings import DeterministicFakeEmbedding
from sqlalchemy.ext.asyncio import create_async_engine

from two_step_rag_app.db.models import EMBEDDING_DIMENSIONS
from two_step_rag_app.ingestion.indexer import Indexer
from two_step_rag_app.settings import DatabaseSettings

GUIDE = """# Guide

How to install the frobnicator.

## Configuration

Set the zanzibar option before you start.
"""


@asynccontextmanager
async def indexer_on(database: DatabaseSettings) -> AsyncGenerator[Indexer]:
    """Yield an indexer on the database, with deterministic fake embeddings."""
    engine = create_async_engine(database.database_url)
    try:
        yield await Indexer.create(engine, DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS))
    finally:
        await engine.dispose()


async def _chunks(database: DatabaseSettings, document_id: uuid.UUID) -> list[tuple[str, ...]]:
    rows = await execute(
        database,
        "SELECT langchain_id::text, content, content_tsv::text, "
        "langchain_metadata->>'heading_path' FROM chunks WHERE document_id = :id "
        "ORDER BY (langchain_metadata->>'start_line')::int",
        id=document_id,
    )
    return [tuple(row) for row in rows]


async def _records(database: DatabaseSettings, document_id: uuid.UUID) -> int:
    ((count,),) = await execute(
        database,
        "SELECT count(*) FROM upsertion_record WHERE group_id = :id AND namespace = 'chunks'",
        id=str(document_id),
    )
    return int(count)


async def test_each_chunk_is_stored_with_its_full_text_vector_and_metadata(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, GUIDE)

    async with indexer_on(database) as indexer:
        result = await indexer.index(document_id, GUIDE)

    chunks = await _chunks(database, document_id)
    assert result["num_added"] == 2
    assert [(content, path) for _id, content, _tsv, path in chunks] == [
        ("# Guide\n\nHow to install the frobnicator.", "Guide"),
        (
            "## Configuration\n\nSet the zanzibar option before you start.",
            "Guide › Configuration",  # noqa: RUF001
        ),
    ]
    assert "'frobnic'" in chunks[0][2]  # English stemming of the full-text vector
    assert await _records(database, document_id) == 2


async def test_indexing_again_writes_nothing(database: DatabaseSettings) -> None:
    document_id = await insert_document(database, GUIDE)

    async with indexer_on(database) as indexer:
        await indexer.index(document_id, GUIDE)
        before = await _chunks(database, document_id)
        result = await indexer.index(document_id, GUIDE)

    assert (result["num_added"], result["num_skipped"], result["num_deleted"]) == (0, 2, 0)
    assert await _chunks(database, document_id) == before


async def test_hybrid_search_finds_a_chunk_by_an_exact_keyword(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, GUIDE)

    async with indexer_on(database) as indexer:
        await indexer.index(document_id, GUIDE)
        (found,) = await indexer.vector_store.asimilarity_search("zanzibar", k=1)  # pyright: ignore[reportUnknownMemberType] - untyped filter parameter

    assert "zanzibar" in found.page_content
    assert found.metadata["document_id"] == document_id


async def test_deleting_the_document_removes_its_chunks_and_records(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, GUIDE)
    async with indexer_on(database) as indexer:
        await indexer.index(document_id, GUIDE)

    async with library_api(database) as client:
        deleted = await client.delete(f"/api/documents/{document_id}")

    assert deleted.status_code == 204
    assert await _chunks(database, document_id) == []
    assert await _records(database, document_id) == 0


async def test_a_chunks_table_without_full_text_column_is_refused(
    empty_database: DatabaseSettings,
) -> None:
    await execute(empty_database, "CREATE EXTENSION vector")
    await execute(
        empty_database,
        "CREATE TABLE chunks (langchain_id uuid PRIMARY KEY, content text NOT NULL, "
        "embedding vector(768) NOT NULL, document_id uuid, langchain_metadata json)",
    )

    with pytest.raises(RuntimeError, match="no tsvector column 'content_tsv'"):
        async with indexer_on(empty_database):
            pass
