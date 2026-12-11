"""FM-25: no Chunk passes the retrieval cutoff: Answer Status "Not found", no model call."""

from fakes import execute, insert_document
from rag_fakes import conversations_on, fake_embeddings, replying, retriever_on
from sqlalchemy.ext.asyncio import create_async_engine

from base_langchain_rag.ingestion.indexer import Indexer
from base_langchain_rag.rag.citations import NOT_FOUND_MESSAGE
from base_langchain_rag.rag.graph import build_rag_graph
from base_langchain_rag.settings import DatabaseSettings

GUIDE = "# Guide\n\nSet the zanzibar option before you start.\n"


async def test_an_unrelated_question_is_not_found_without_asking_the_model(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, GUIDE, status="indexed")
    engine = create_async_engine(database.database_url)
    try:
        await (await Indexer.create(engine, fake_embeddings())).index(document_id, GUIDE)
    finally:
        await engine.dispose()
    model = replying()

    async with retriever_on(database) as retriever:
        graph = build_rag_graph(model, retriever.retrieve, model_name="fake-model")
        async with conversations_on(database, graph) as conversations:
            answered = await conversations.ask("What is the capital of Australia?")

    assert model.prompts == []
    assert answered.answer.content == NOT_FOUND_MESSAGE
    assert await execute(
        database, "SELECT answer_status FROM messages WHERE id = :id", id=answered.answer_id
    ) == [("not_found",)]


async def test_an_empty_library_finds_nothing(database: DatabaseSettings) -> None:
    model = replying()

    async with retriever_on(database) as retriever:
        graph = build_rag_graph(model, retriever.retrieve, model_name="fake-model")
        async with conversations_on(database, graph) as conversations:
            answered = await conversations.ask("Anything?")

    assert model.prompts == []
    assert answered.answer.content == NOT_FOUND_MESSAGE
