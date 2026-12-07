"""The system under evaluation: the corpus in the Library and the RAG graph answering over it.

The corpus goes through the same upload checks as a user's file, then the worker's indexer, so
an evaluation measures what the api serves. Each question is the first Question of a new
Conversation, answered by the graph without storing anything.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from itertools import batched
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import BaseRateLimiter
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from two_step_rag_app.db.models import Document, DocumentStatus
from two_step_rag_app.evals.dataset import CorpusFile
from two_step_rag_app.ingestion.indexer import Indexer
from two_step_rag_app.library.service import ConfirmationRequired, Library
from two_step_rag_app.rag.graph import build_rag_graph
from two_step_rag_app.rag.retrieval import ChunkRetriever, RetrievedChunk


class _NoIngestJobs:
    """Takes the ingest jobs of uploads: the corpus is indexed in place, not by a worker."""

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Drop the job of `document_id`."""


class CorpusFileRefusedError(Exception):
    """A corpus file would need a confirmation to upload: it contains scripts."""


async def index_corpus(
    engine: AsyncEngine, embeddings: Embeddings, corpus: Sequence[CorpusFile]
) -> dict[uuid.UUID, str]:
    """Upload and index every corpus file; return the file name of each Document, by id.

    An upload refusal (unsupported Markdown, a duplicate) raises the Library's error.
    """
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    library = Library(sessions, _NoIngestJobs(), stuck_after=timedelta(hours=1))
    indexer = await Indexer.create(engine, embeddings)
    names: dict[uuid.UUID, str] = {}
    for corpus_file in corpus:
        document = await library.upload(corpus_file.name, corpus_file.data)
        if isinstance(document, ConfirmationRequired):
            raise CorpusFileRefusedError(corpus_file.name)
        await indexer.index(document.id, document.content)
        names[document.id] = corpus_file.name
    async with sessions.begin() as session:
        await session.execute(
            update(Document).where(Document.id.in_(names)).values(status=DocumentStatus.INDEXED)
        )
    return names


@dataclass(frozen=True)
class Pipeline:
    """The RAG graph's components, as the api builds them."""

    chat_model: BaseChatModel
    model_name: str
    retriever: ChunkRetriever
    file_names: dict[uuid.UUID, str]
    """The corpus file of each Document, to name the sources in the outputs."""

    def _source(self, chunk: RetrievedChunk) -> dict[str, str]:
        return {
            "source": self.file_names[chunk.document_id],
            "heading_path": chunk.heading_path,
            "content": chunk.content,
        }

    async def answer(self, inputs: dict[str, Any]) -> dict[str, Any]:
        """Answer `inputs["question"]`; the outputs hold the Answer and every retrieved Chunk."""
        retrieved: list[RetrievedChunk] = []

        async def retrieve(query: str) -> list[RetrievedChunk]:
            chunks = await self.retriever.retrieve(query)
            retrieved.extend(chunks)
            return chunks

        graph = build_rag_graph(self.chat_model, retrieve, model_name=self.model_name)
        result = await graph.ainvoke({"question": inputs["question"], "history": []})
        answer = result["answer"]
        return {
            "answer": answer.content,
            "status": answer.status.value,
            "model_name": answer.model_name,
            "citations": [
                {"marker": cited.marker, **self._source(cited.chunk)} for cited in answer.citations
            ],
            "retrieved": [self._source(chunk) for chunk in retrieved],
        }


EMBEDDING_BATCH = 10
"""Texts sent in one embedding request: small batches keep the rate even within a minute."""


class ThrottledEmbeddings(Embeddings):
    """Embeddings whose texts are sent at most at the rate of `throttle`, one token per text.

    Embedding APIs count each text of a batch as a request, so a Document is embedded in
    batches of `EMBEDDING_BATCH` texts, each sent once it has a token per text.
    """

    def __init__(self, embeddings: Embeddings, throttle: BaseRateLimiter) -> None:
        """Embed with `embeddings`, taking a token of `throttle` for every text."""
        self._embeddings = embeddings
        self._throttle = throttle

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed `texts` in throttled batches."""
        vectors: list[list[float]] = []
        for batch in batched(texts, EMBEDDING_BATCH, strict=False):
            for _text in batch:
                self._throttle.acquire()
            vectors += self._embeddings.embed_documents(list(batch))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        """Embed `text`, waiting for a token first."""
        self._throttle.acquire()
        return self._embeddings.embed_query(text)

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed `texts` in throttled batches."""
        vectors: list[list[float]] = []
        for batch in batched(texts, EMBEDDING_BATCH, strict=False):
            for _text in batch:
                await self._throttle.aacquire()
            vectors += await self._embeddings.aembed_documents(list(batch))
        return vectors

    async def aembed_query(self, text: str) -> list[float]:
        """Embed `text`, waiting for a token first."""
        await self._throttle.aacquire()
        return await self._embeddings.aembed_query(text)
