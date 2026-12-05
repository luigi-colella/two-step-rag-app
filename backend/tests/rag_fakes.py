"""Fakes for tests of the RAG graph and Conversations: chat models, retrievers and Chunks."""

import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from typing import Any, override

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel, GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import Field
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from two_step_rag_app.db.models import EMBEDDING_DIMENSIONS
from two_step_rag_app.rag.conversations import Conversations
from two_step_rag_app.rag.graph import RagGraph, build_rag_graph
from two_step_rag_app.rag.retrieval import ChunkRetriever, RetrievedChunk
from two_step_rag_app.settings import DatabaseSettings

MODEL_NAME = "fake-model"


class RecordingChatModel(GenericFakeChatModel):
    """Answers with the given replies, in order, and records every prompt it receives."""

    prompts: list[list[BaseMessage]] = Field(default_factory=list[list[BaseMessage]])

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.prompts.append(messages)
        return super()._generate(messages, stop, run_manager, **kwargs)


def replying(*replies: str) -> RecordingChatModel:
    """Make a chat model that answers with `replies`, one per call, and no more."""
    messages: Iterator[AIMessage | str] = iter(replies)
    return RecordingChatModel(messages=messages)


class FailingChatModel(BaseChatModel):
    """A chat model whose every call raises `error`."""

    error: Exception

    @property
    def _llm_type(self) -> str:
        return "failing"

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise self.error


def retrieved(
    content: str = "The office opens at 9:00.",
    *,
    title: str = "Handbook",
    heading_path: str = "Handbook › Hours",  # noqa: RUF001 - the heading path separator
    document_id: uuid.UUID | None = None,
) -> RetrievedChunk:
    """Make a retrieved Chunk with fresh ids."""
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=document_id if document_id is not None else uuid.uuid4(),
        title=title,
        heading_path=heading_path,
        content=content,
    )


class FakeRetriever:
    """Returns the same Chunks for every query, and records the queries."""

    def __init__(self, *chunks: RetrievedChunk) -> None:
        """Retrieve `chunks` (none: nothing passes the cutoff)."""
        self.chunks = list(chunks)
        self.queries: list[str] = []

    async def retrieve(self, query: str) -> list[RetrievedChunk]:
        """Record the query; return the Chunks."""
        self.queries.append(query)
        return self.chunks


def fake_graph(chat_model: BaseChatModel, retriever: FakeRetriever) -> RagGraph:
    """Compile the RAG graph with a fake chat model and retriever."""
    return build_rag_graph(chat_model, retriever.retrieve, model_name=MODEL_NAME)


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Make embeddings whose vectors are equal for equal texts and unrelated otherwise."""
    return DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS)


@asynccontextmanager
async def retriever_on(
    database: DatabaseSettings, *, min_similarity: float = 0.6, top_k: int = 6
) -> AsyncGenerator[ChunkRetriever]:
    """Yield a Chunk retriever on the database, with fake embeddings."""
    engine = create_async_engine(database.database_url)
    try:
        yield ChunkRetriever(engine, fake_embeddings(), min_similarity=min_similarity, top_k=top_k)
    finally:
        await engine.dispose()


@asynccontextmanager
async def conversations_on(
    database: DatabaseSettings,
    graph: RagGraph,
    **options: Any,  # noqa: ANN401 - any option of the service
) -> AsyncGenerator[Conversations]:
    """Yield the Conversations service on the database, answering with `graph`."""
    engine = create_async_engine(database.database_url)
    try:
        yield Conversations(async_sessionmaker(engine, expire_on_commit=False), graph, **options)
    finally:
        await engine.dispose()
