"""Hybrid retrieval of Chunks with the retrieval cutoff (ADR-0009, ADR-0030).

`PGVectorStore` runs a vector search and a full-text search and fuses the two rankings. A
fused score only tells a Chunk's rank, not its relevance, so the cutoff applies to the raw
signals before the fusion: a Chunk passes if its cosine similarity to the query reaches the
minimum, or if it matches every word of the query in full-text search. The passing Chunks are
fused with LangChain's reciprocal rank fusion.
"""

import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from langchain_core.embeddings import Embeddings
from langchain_postgres import PGVectorStore
from langchain_postgres.v2.hybrid_search_config import (
    HybridSearchConfig,
    reciprocal_rank_fusion,
)
from sqlalchemy import RowMapping, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from base_langchain_rag.db.models import Document, DocumentStatus
from base_langchain_rag.ingestion.indexer import CHUNKS_TSV_COLUMN, SOURCE_ID_KEY, chunk_store

CANDIDATES = 20
"""Chunks taken from each of the two searches before the cutoff and the fusion."""


@dataclass(frozen=True)
class RetrievedChunk:
    """A Chunk retrieved for a Question, with what a Citation shows of it."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    heading_path: str
    content: str


class FusionFunction(Protocol):
    """How `PGVectorStore` merges the vector and full-text results."""

    def __call__(
        self,
        primary_search_results: Sequence[RowMapping],
        secondary_search_results: Sequence[RowMapping],
        /,
        *args: Any,  # noqa: ANN401 - the signature PGVectorStore declares
        **kwargs: Any,  # noqa: ANN401 - PGVectorStore's fusion parameters
    ) -> Sequence[dict[str, Any]]:
        """Return the merged results, best first."""
        ...


def cutoff_fusion(min_similarity: float) -> FusionFunction:
    """Drop vector results below `min_similarity`, then fuse with reciprocal rank fusion.

    Vector results carry their cosine distance (1 - similarity); full-text results all
    matched the query, so all of them pass. The fusion is chosen here on purpose:
    langchain-postgres defaults to a weighted sum of the scores, not to reciprocal rank fusion.
    """

    def fuse(
        primary_search_results: Sequence[RowMapping],
        secondary_search_results: Sequence[RowMapping],
        *_args: Any,  # noqa: ANN401 - the signature PGVectorStore declares
        **kwargs: Any,  # noqa: ANN401 - PGVectorStore's fusion parameters, passed on
    ) -> Sequence[dict[str, Any]]:
        relevant = [
            row for row in primary_search_results if 1 - float(row["distance"]) >= min_similarity
        ]
        return reciprocal_rank_fusion(relevant, secondary_search_results, **kwargs)

    return fuse


class ChunkRetriever:
    """Retrieves the Chunks of indexed Documents that pass the retrieval cutoff."""

    def __init__(
        self,
        engine: AsyncEngine,
        embeddings: Embeddings,
        *,
        min_similarity: float,
        top_k: int,
    ) -> None:
        """Search the `chunks` table of the database behind `engine`.

        The store is opened at the first search, so the api starts without the database.
        """
        self._engine = engine
        self._embeddings = embeddings
        self._sessions = async_sessionmaker(engine)
        self._min_similarity = min_similarity
        self._top_k = top_k
        self._store: PGVectorStore | None = None
        self._lock = asyncio.Lock()

    async def _vector_store(self) -> PGVectorStore:
        async with self._lock:
            if self._store is None:
                self._store = await chunk_store(self._engine, self._embeddings)
            return self._store

    async def retrieve(self, query: str) -> list[RetrievedChunk]:
        """Return up to `top_k` Chunks for `query`, best first; empty when none passes."""
        store = await self._vector_store()
        # A new configuration for every search: PGVectorStore writes the query into it.
        config = HybridSearchConfig(
            tsv_column=CHUNKS_TSV_COLUMN,
            fts_query=query,
            fusion_function=cutoff_fusion(self._min_similarity),
            primary_top_k=CANDIDATES,
            secondary_top_k=CANDIDATES,
        )
        found = await store.asimilarity_search(query, k=self._top_k, hybrid_search_config=config)  # pyright: ignore[reportUnknownMemberType] - untyped filter parameter
        if not found:
            return []
        titles = await self._indexed_titles(
            {found_chunk.metadata[SOURCE_ID_KEY] for found_chunk in found}
        )
        return [
            RetrievedChunk(
                chunk_id=uuid.UUID(found_chunk.id),
                document_id=found_chunk.metadata[SOURCE_ID_KEY],
                title=titles[found_chunk.metadata[SOURCE_ID_KEY]],
                heading_path=found_chunk.metadata.get("heading_path", ""),
                content=found_chunk.page_content,
            )
            for found_chunk in found
            if found_chunk.metadata[SOURCE_ID_KEY] in titles
        ]

    async def _indexed_titles(self, document_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        """Titles of the Documents that are `indexed`: others are being (re)indexed."""
        async with self._sessions() as session:
            rows = await session.execute(
                select(Document.id, Document.title).where(
                    Document.id.in_(document_ids), Document.status == DocumentStatus.INDEXED
                )
            )
            return dict(rows.all())
