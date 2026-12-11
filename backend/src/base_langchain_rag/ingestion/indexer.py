"""Indexing a Document's Chunks for hybrid search (ADR-0009).

`PGVectorStore` writes the `chunks` table, filling `content_tsv` for full-text search, and
LangChain's indexing API with `SQLRecordManager` makes re-indexing idempotent: a redelivered or
retried job finds every Chunk already indexed and writes nothing. The record manager's source
id (`group_id`) is the Document id, which is how deleting a Document finds its records.

Both tables are created by the migrations, never by these components.
"""

import hashlib
import json
import uuid
from typing import Self

from langchain_classic.indexes import SQLRecordManager
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.indexing import aindex
from langchain_core.indexing.api import IndexingResult
from langchain_postgres import PGEngine, PGVectorStore
from langchain_postgres.v2.hybrid_search_config import HybridSearchConfig
from sqlalchemy.ext.asyncio import AsyncEngine

from base_langchain_rag.ingestion.splitter import MarkdownSplitter

CHUNKS_TABLE = "chunks"
CHUNKS_TSV_COLUMN = "content_tsv"
RECORD_NAMESPACE = "chunks"
"""Namespace of the Chunks in the record manager's `upsertion_record` table."""

SOURCE_ID_KEY = "document_id"


def chunk_key(chunk: Document) -> str:
    """Identify a Chunk by the SHA-256 of its text and metadata, shaped as a UUID.

    The key is both the record manager's key and the Chunk's id, and `chunks.langchain_id` is a
    UUID column: the first 128 bits of the digest fill it.
    """
    serialized = json.dumps([chunk.page_content, chunk.metadata], sort_keys=True)
    return str(uuid.UUID(bytes=hashlib.sha256(serialized.encode()).digest()[:16]))


async def chunk_store(engine: AsyncEngine, embeddings: Embeddings) -> PGVectorStore:
    """Open the `PGVectorStore` of the `chunks` table, with hybrid search on `content_tsv`.

    Raise `RuntimeError` if the table has no such column: `PGVectorStore` would silently search
    by vector only.
    """
    hybrid_search = HybridSearchConfig(tsv_column=CHUNKS_TSV_COLUMN)
    vector_store = await PGVectorStore.create(
        PGEngine.from_engine(engine),
        embedding_service=embeddings,
        table_name=CHUNKS_TABLE,
        metadata_columns=[SOURCE_ID_KEY],
        hybrid_search_config=hybrid_search,
    )
    if hybrid_search.tsv_column != CHUNKS_TSV_COLUMN:
        message = f"table {CHUNKS_TABLE!r} has no tsvector column {CHUNKS_TSV_COLUMN!r}"
        raise RuntimeError(message)
    return vector_store


class Indexer:
    """Splits a Document, embeds its Chunks and stores them, idempotently."""

    def __init__(
        self,
        vector_store: PGVectorStore,
        record_manager: SQLRecordManager,
        splitter: MarkdownSplitter,
    ) -> None:
        """Index with these components; `create` builds them for the application's tables."""
        self.vector_store = vector_store
        self._record_manager = record_manager
        self._splitter = splitter

    @classmethod
    async def create(
        cls, engine: AsyncEngine, embeddings: Embeddings, splitter: MarkdownSplitter | None = None
    ) -> Self:
        """Use the `chunks` and `upsertion_record` tables of the database behind `engine`."""
        return cls(
            await chunk_store(engine, embeddings),
            SQLRecordManager(RECORD_NAMESPACE, engine=engine),
            splitter if splitter is not None else MarkdownSplitter(),
        )

    async def index(self, document_id: uuid.UUID, content: str) -> IndexingResult:
        """Split `content` into Chunks and index those not indexed yet.

        Chunks of the same Document that the split no longer produces are removed. Raise
        `UnsupportedMarkdownError`, before anything is embedded, if the text cannot be split.
        """
        chunks = self._splitter.split(content, {SOURCE_ID_KEY: str(document_id)})
        return await aindex(
            chunks,
            self._record_manager,
            self.vector_store,
            cleanup="incremental",
            source_id_key=SOURCE_ID_KEY,
            key_encoder=chunk_key,
        )
