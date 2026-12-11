"""FM-32: the Gemini quota is exhausted during a Question: a clear message, nothing stored."""

import uuid

import httpx
import pytest
from fakes import execute, insert_document
from fastapi import FastAPI
from google.genai.errors import ClientError
from langchain_core.embeddings import Embeddings
from langchain_google_genai._common import GoogleGenerativeAIError
from langchain_google_genai.chat_models import GoogleRateLimitError
from rag_fakes import (
    FailingChatModel,
    FakeRetriever,
    conversations_on,
    fake_graph,
    replying,
    retrieved,
)
from sqlalchemy.ext.asyncio import create_async_engine
from streams import question_input, run_events, threads_on

from base_langchain_rag.api.errors import install_error_handlers
from base_langchain_rag.rag.errors import AiQuotaExhaustedError
from base_langchain_rag.rag.graph import build_rag_graph
from base_langchain_rag.rag.retrieval import ChunkRetriever
from base_langchain_rag.settings import DatabaseSettings

MESSAGE = "The AI service quota is exhausted, try again later"

RESOURCE_EXHAUSTED = {
    "error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}
}


class _ExhaustedEmbeddings(Embeddings):
    """Embeddings that fail as the Gemini embeddings do when the quota is exhausted."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError

    def embed_query(self, text: str) -> list[float]:
        error = GoogleGenerativeAIError(f"Error embedding content: {text}")
        error.__cause__ = ClientError(429, RESOURCE_EXHAUSTED)
        raise error


async def test_the_chat_model_out_of_quota_gives_a_clear_message(
    database: DatabaseSettings,
) -> None:
    model = FailingChatModel(error=GoogleRateLimitError("429 RESOURCE_EXHAUSTED"))
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with conversations_on(database, graph) as conversations:
        with pytest.raises(AiQuotaExhaustedError, match=MESSAGE):
            await conversations.ask("When does the office open?")

    assert await execute(database, "SELECT count(*) FROM conversations") == [(0,)]


async def test_the_embeddings_out_of_quota_give_the_same_message(
    database: DatabaseSettings,
) -> None:
    await insert_document(database, status="indexed")
    engine = create_async_engine(database.database_url)
    try:
        retriever = ChunkRetriever(engine, _ExhaustedEmbeddings(), min_similarity=0.6, top_k=6)
        graph = build_rag_graph(replying(), retriever.retrieve, model_name="fake-model")
        async with conversations_on(database, graph) as conversations:
            with pytest.raises(AiQuotaExhaustedError, match=MESSAGE):
                await conversations.ask("When does the office open?")
    finally:
        await engine.dispose()


async def test_the_api_answers_503_with_the_message() -> None:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/question")
    async def question() -> None:
        raise AiQuotaExhaustedError

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://api"
    ) as client:
        response = await client.get("/question")

    assert response.status_code == 503
    assert response.json() == {"code": "ai_quota_exhausted", "message": MESSAGE, "document": None}


async def test_a_streamed_answer_fails_with_the_quota_message(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()
    model = FailingChatModel(error=GoogleRateLimitError("429 RESOURCE_EXHAUSTED"))

    async with threads_on(database, fake_graph(model, FakeRetriever(retrieved()))) as threads:
        await threads.start_run(thread_id, question_input("When does it open?"))
        events = await run_events(threads, thread_id)

    assert events[-1]["params"]["data"]["event"] == "failed"
    assert events[-1]["params"]["data"]["error"] == MESSAGE
    assert await execute(database, "SELECT count(*) FROM messages") == [(0,)]
