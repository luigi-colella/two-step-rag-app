"""Fakes for tests of the RAG graph and Conversations: chat models, retrievers and Chunks."""

import asyncio
import json
import re
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any, override

import requests
from fakes import insert_document
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel, GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import ConfigDict, Field
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.ingestion.indexer import Indexer
from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.graph import RagGraph, build_rag_graph
from base_langchain_rag.rag.retrieval import ChunkRetriever, RetrievedChunk
from base_langchain_rag.settings import DatabaseSettings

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


class GatedChatModel(BaseChatModel):
    """Streams `reply` word by word; after the first word, waits until `gate` is set.

    `started` is set when the model is called, so a test knows the Answer is streaming.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    reply: str
    gate: asyncio.Event = Field(default_factory=asyncio.Event)
    started: asyncio.Event = Field(default_factory=asyncio.Event)

    @property
    def _llm_type(self) -> str:
        return "gated"

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(self.reply))])

    @override
    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        self.started.set()
        for index, token in enumerate(re.split(r"(\s)", self.reply)):
            if index == 1:
                await self.gate.wait()
            chunk = ChatGenerationChunk(message=AIMessageChunk(content=token))
            if run_manager is not None:
                await run_manager.on_llm_new_token(token, chunk=chunk)
            yield chunk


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


async def index_document(
    database: DatabaseSettings, content: str, *, status: str = "indexed"
) -> uuid.UUID:
    """Insert a Document and index its Chunks with the fake embeddings; return its id."""
    document_id = await insert_document(database, content, status=status)
    engine = create_async_engine(database.database_url)
    try:
        indexer = await Indexer.create(engine, fake_embeddings())
        await indexer.index(document_id, content)
    finally:
        await engine.dispose()
    return document_id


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


class RecordingSession(requests.Session):
    """Records the requests a LangSmith client sends, and accepts each of them."""

    def __init__(self) -> None:
        """Start with no request recorded."""
        super().__init__()
        self.urls: list[str] = []
        self.bodies: list[dict[str, Any]] = []
        """The JSON body of every request that has one: the runs created and updated."""

    def request(
        self,
        method: str | bytes,
        url: str | bytes,
        *_args: Any,  # noqa: ANN401 - requests' own signature
        **kwargs: Any,  # noqa: ANN401 - requests' own signature
    ) -> requests.Response:
        """Record the request and answer it with an empty JSON object."""
        self.urls.append(f"{method!s} {url!s}")
        if kwargs.get("data"):
            self.bodies.append(json.loads(kwargs["data"]))
        response = requests.Response()
        response.status_code = 200
        response._content = b"{}"  # noqa: SLF001  # pyright: ignore[reportPrivateUsage] - a canned response
        return response
