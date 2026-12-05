"""Hybrid retrieval returns only Chunks that pass the retrieval cutoff (ADR-0030).

The fake embeddings give equal texts equal vectors (cosine similarity 1) and different texts
unrelated vectors (similarity near 0), so a Chunk passes on similarity only when the query is
its exact text, and on full text when it holds every word of the query.
"""

import uuid
from typing import Any

from fakes import insert_document
from rag_fakes import fake_embeddings, retriever_on
from sqlalchemy.ext.asyncio import create_async_engine

from two_step_rag_app.ingestion.indexer import Indexer
from two_step_rag_app.rag.retrieval import RetrievedChunk, cutoff_fusion
from two_step_rag_app.settings import DatabaseSettings

GUIDE = """# Guide

How to install the frobnicator.

## Configuration

Set the zanzibar option before you start.
"""

ONLY_STOP_WORDS = "It is what it is."
"""A text with no word left for full-text search: only its embedding can match it."""


async def _indexed(
    database: DatabaseSettings, content: str, *, status: str = "indexed"
) -> uuid.UUID:
    document_id = await insert_document(database, content, status=status)
    engine = create_async_engine(database.database_url)
    try:
        indexer = await Indexer.create(engine, fake_embeddings())
        await indexer.index(document_id, content)
    finally:
        await engine.dispose()
    return document_id


def _row(chunk_id: str, distance: float) -> dict[str, Any]:
    return {"langchain_id": chunk_id, "distance": distance}


def test_the_cutoff_keeps_vector_results_at_or_above_the_minimum_similarity() -> None:
    fuse = cutoff_fusion(0.6)
    vector = [_row("close", 0.1), _row("edge", 0.4), _row("far", 0.41)]

    fused = fuse(vector, [], fetch_top_k=10)  # pyright: ignore[reportArgumentType] - rows as PGVectorStore passes them

    assert [row["langchain_id"] for row in fused] == ["close", "edge"]


def test_the_cutoff_keeps_every_full_text_result_and_ranks_by_reciprocal_rank_fusion() -> None:
    fuse = cutoff_fusion(0.6)
    vector = [_row("both", 0.2), _row("vector only", 0.3), _row("far", 0.9)]
    full_text = [_row("keyword only", 0.5), _row("both", 0.1)]

    fused = fuse(vector, full_text, fetch_top_k=10)  # pyright: ignore[reportArgumentType] - rows as PGVectorStore passes them

    assert [row["langchain_id"] for row in fused] == ["both", "keyword only", "vector only"]


async def test_a_chunk_matching_every_word_of_the_query_passes(
    database: DatabaseSettings,
) -> None:
    document_id = await _indexed(database, GUIDE)

    async with retriever_on(database) as retriever:
        found = await retriever.retrieve("zanzibar start")

    assert len(found) == 1
    assert found[0] == RetrievedChunk(
        chunk_id=found[0].chunk_id,
        document_id=document_id,
        title="Guide",
        heading_path="Guide › Configuration",  # noqa: RUF001 - the heading path separator
        content="Set the zanzibar option before you start.",
    )


async def test_a_chunk_similar_enough_passes_without_a_word_in_common(
    database: DatabaseSettings,
) -> None:
    await _indexed(database, f"# Saying\n\n{ONLY_STOP_WORDS}\n")

    async with retriever_on(database) as retriever:
        found = await retriever.retrieve(ONLY_STOP_WORDS)
        unrelated = await retriever.retrieve("It is not what it was.")

    assert [chunk.content for chunk in found] == [ONLY_STOP_WORDS]
    assert unrelated == []


async def test_an_unrelated_question_retrieves_nothing(database: DatabaseSettings) -> None:
    await _indexed(database, GUIDE)

    async with retriever_on(database) as retriever:
        found = await retriever.retrieve("What is the capital of Australia?")

    assert found == []


async def test_a_minimum_similarity_of_zero_lets_more_chunks_through(
    database: DatabaseSettings,
) -> None:
    await _indexed(database, GUIDE)

    async with retriever_on(database, min_similarity=-1) as retriever:
        found = await retriever.retrieve("What is the capital of Australia?")

    assert len(found) == 2


async def test_chunks_of_documents_not_indexed_are_not_retrieved(
    database: DatabaseSettings,
) -> None:
    await _indexed(database, GUIDE, status="processing")
    indexed = await _indexed(database, "# Other\n\nThe zanzibar option is optional.\n")

    async with retriever_on(database) as retriever:
        found = await retriever.retrieve("zanzibar option")

    assert [chunk.document_id for chunk in found] == [indexed]


async def test_at_most_top_k_chunks_are_retrieved(database: DatabaseSettings) -> None:
    for number in range(4):
        await _indexed(database, f"# Note {number}\n\nThe zanzibar option, note {number}.\n")

    async with retriever_on(database, top_k=3) as retriever:
        found = await retriever.retrieve("zanzibar option")

    assert len(found) == 3


async def test_each_search_uses_its_own_query_for_full_text(database: DatabaseSettings) -> None:
    await _indexed(database, GUIDE)

    async with retriever_on(database) as retriever:
        first = await retriever.retrieve("frobnicator")
        second = await retriever.retrieve("zanzibar")

    assert [chunk.content for chunk in first] == ["How to install the frobnicator."]
    assert [chunk.content for chunk in second] == ["Set the zanzibar option before you start."]
