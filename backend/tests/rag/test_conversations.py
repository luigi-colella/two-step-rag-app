"""Questions and Answers are stored with their Citations; follow-ups see the Conversation."""

import uuid
from typing import Any

import pytest
from fakes import execute, insert_document
from langchain_google_genai.chat_models import GoogleRateLimitError
from langsmith import Client
from rag_fakes import (
    MODEL_NAME,
    FailingChatModel,
    FakeRetriever,
    RecordingSession,
    conversations_on,
    fake_graph,
    replying,
    retrieved,
)

from base_langchain_rag.db.models import AnswerStatus
from base_langchain_rag.rag.citations import NOT_FOUND_MESSAGE
from base_langchain_rag.rag.conversations import (
    HISTORY_TURNS,
    MAX_TITLE_LENGTH,
    conversation_title,
)
from base_langchain_rag.rag.errors import (
    AiQuotaExhaustedError,
    ConversationDeletedError,
    ConversationNotFoundError,
)
from base_langchain_rag.rag.graph import CitedChunk, GraphAnswer
from base_langchain_rag.rag.prompts import Turn
from base_langchain_rag.settings import DatabaseSettings


async def _messages(
    database: DatabaseSettings, conversation_id: uuid.UUID
) -> list[tuple[Any, ...]]:
    rows = await execute(
        database,
        "SELECT kind, content, answer_status, model_name FROM messages "
        "WHERE conversation_id = :id ORDER BY created_at, kind DESC",
        id=conversation_id,
    )
    return [tuple(row) for row in rows]


async def _citations(database: DatabaseSettings, message_id: uuid.UUID) -> list[tuple[Any, ...]]:
    rows = await execute(
        database,
        "SELECT marker, document_id, chunk_id, excerpt, heading_path, "
        "document_deleted_at IS NOT NULL FROM citations WHERE message_id = :id ORDER BY marker",
        id=message_id,
    )
    return [tuple(row) for row in rows]


def test_the_title_is_the_first_line_of_the_first_question_shortened() -> None:
    assert conversation_title("  When does it open?\nI need to know.") == "When does it open?"
    title = conversation_title("x" * (MAX_TITLE_LENGTH + 1))
    assert title == "x" * (MAX_TITLE_LENGTH - 1) + "…"
    assert conversation_title("y" * MAX_TITLE_LENGTH) == "y" * MAX_TITLE_LENGTH


async def test_a_first_question_starts_a_conversation_and_is_stored_with_its_citations(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, status="indexed")
    chunk = retrieved("The office opens at 9:00.", document_id=document_id)
    graph = fake_graph(replying("It opens at 9:00 [1]."), FakeRetriever(chunk))

    async with conversations_on(database, graph) as conversations:
        answered = await conversations.ask("When does the office open?")

    assert await execute(
        database, "SELECT title FROM conversations WHERE id = :id", id=answered.conversation_id
    ) == [("When does the office open?",)]
    assert await _messages(database, answered.conversation_id) == [
        ("question", "When does the office open?", None, None),
        ("answer", "It opens at 9:00 [1].", "supported", MODEL_NAME),
    ]
    assert await _citations(database, answered.answer_id) == [
        (1, document_id, chunk.chunk_id, chunk.content, chunk.heading_path, False)
    ]
    assert answered.answer.citations == (CitedChunk(1, chunk),)


async def test_a_not_found_answer_is_stored_without_citations_or_model(
    database: DatabaseSettings,
) -> None:
    graph = fake_graph(replying(), FakeRetriever())

    async with conversations_on(database, graph) as conversations:
        answered = await conversations.ask("Who founded the company?")

    assert await _messages(database, answered.conversation_id) == [
        ("question", "Who founded the company?", None, None),
        ("answer", NOT_FOUND_MESSAGE, "not_found", None),
    ]
    assert await _citations(database, answered.answer_id) == []


async def test_a_follow_up_is_answered_in_the_context_of_the_conversation(
    database: DatabaseSettings,
) -> None:
    model = replying("It opens at 9:00 [1].", "When is the office closed?", "On Sundays [1].")
    retriever = FakeRetriever(retrieved())
    graph = fake_graph(model, retriever)

    async with conversations_on(database, graph) as conversations:
        first = await conversations.ask("When does the office open?")
        second = await conversations.ask("And when is it closed?", first.conversation_id)

    assert second.conversation_id == first.conversation_id
    assert retriever.queries == ["When does the office open?", "When is the office closed?"]
    assert "User: When does the office open?\nAssistant: It opens at 9:00 [1]." in str(
        model.prompts[1][-1].content
    )
    assert [kind for kind, *_ in await _messages(database, first.conversation_id)] == [
        "question",
        "answer",
        "question",
        "answer",
    ]


async def test_the_history_holds_the_last_answered_turns_oldest_first(
    database: DatabaseSettings,
) -> None:
    async with conversations_on(database, fake_graph(replying(), FakeRetriever())) as conversations:
        answer = GraphAnswer("Answer", AnswerStatus.UNSUPPORTED, (), MODEL_NAME)
        first = await conversations.save("Question 0", answer)
        for number in range(1, HISTORY_TURNS + 1):
            await conversations.save(f"Question {number}", answer, first.conversation_id)
        await execute(
            database,
            "INSERT INTO messages (id, conversation_id, kind, content) "
            "VALUES (gen_random_uuid(), :id, 'question', 'Unanswered')",
            id=first.conversation_id,
        )

        history = await conversations.history(first.conversation_id)

    assert history == [Turn(f"Question {n}", "Answer") for n in range(1, HISTORY_TURNS + 1)]


async def test_an_unknown_conversation_is_refused(database: DatabaseSettings) -> None:
    graph = fake_graph(replying(), FakeRetriever())
    answer = GraphAnswer(NOT_FOUND_MESSAGE, AnswerStatus.NOT_FOUND, (), None)

    async with conversations_on(database, graph) as conversations:
        with pytest.raises(ConversationNotFoundError):
            await conversations.ask("When?", uuid.uuid4())
        with pytest.raises(ConversationNotFoundError):
            await conversations.save("When?", answer, uuid.uuid4())

    assert await execute(database, "SELECT count(*) FROM messages") == [(0,)]


async def test_a_deleted_conversation_is_neither_read_nor_answered(
    database: DatabaseSettings,
) -> None:
    deleted_id, unknown_id = uuid.uuid4(), uuid.uuid4()
    await execute(
        database,
        "INSERT INTO conversations (id, title, deleted_at) VALUES (:id, '', now())",
        id=deleted_id,
    )
    graph = fake_graph(replying(), FakeRetriever())
    answer = GraphAnswer(NOT_FOUND_MESSAGE, AnswerStatus.NOT_FOUND, (), None)

    async with conversations_on(database, graph) as conversations:
        with pytest.raises(ConversationDeletedError):
            await conversations.history(deleted_id)
        with pytest.raises(ConversationDeletedError):
            await conversations.save("When?", answer, deleted_id)
        with pytest.raises(ConversationDeletedError):
            await conversations.transcript(deleted_id)
        with pytest.raises(ConversationDeletedError):
            await conversations.summary(deleted_id)
        assert await conversations.is_deleted(deleted_id)
        assert not await conversations.is_deleted(unknown_id)

    assert await execute(database, "SELECT count(*) FROM messages") == [(0,)]


async def test_a_citation_of_a_document_deleted_meanwhile_is_stored_as_deleted(
    database: DatabaseSettings,
) -> None:
    kept_id = await insert_document(database, status="indexed")
    kept, gone = retrieved(document_id=kept_id), retrieved("Gone text.")
    answer = GraphAnswer(
        "Yes [1][2].", AnswerStatus.SUPPORTED, (CitedChunk(1, kept), CitedChunk(2, gone)), "m"
    )

    async with conversations_on(database, fake_graph(replying(), FakeRetriever())) as conversations:
        answered = await conversations.save("Still there?", answer)

    assert await _citations(database, answered.answer_id) == [
        (1, kept_id, kept.chunk_id, kept.content, kept.heading_path, False),
        (2, None, gone.chunk_id, None, None, True),
    ]


async def test_an_exhausted_quota_is_reported_and_nothing_is_stored(
    database: DatabaseSettings,
) -> None:
    model = FailingChatModel(error=GoogleRateLimitError("429 RESOURCE_EXHAUSTED"))
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with conversations_on(database, graph) as conversations:
        with pytest.raises(AiQuotaExhaustedError) as raised:
            await conversations.ask("When?")

    assert raised.value.message == "The AI service quota is exhausted, try again later"
    assert await execute(database, "SELECT count(*) FROM messages") == [(0,)]


async def test_other_failures_of_the_model_propagate_unchanged(
    database: DatabaseSettings,
) -> None:
    graph = fake_graph(FailingChatModel(error=ValueError("boom")), FakeRetriever(retrieved()))

    async with conversations_on(database, graph) as conversations:
        with pytest.raises(ValueError, match="boom"):
            await conversations.ask("When?")


@pytest.mark.parametrize("tracing", [False, True])
async def test_runs_are_traced_to_langsmith_only_when_tracing_is_on(
    database: DatabaseSettings, *, tracing: bool
) -> None:
    session = RecordingSession()
    client = Client(
        api_url="http://langsmith.test", api_key="test", session=session, auto_batch_tracing=False
    )
    graph = fake_graph(replying("At 9:00 [1]."), FakeRetriever(retrieved()))

    async with conversations_on(
        database, graph, tracing=tracing, tracing_client=client
    ) as conversations:
        await conversations.ask("When does the office open?")
    client.flush()

    assert any("/runs" in url for url in session.urls) is tracing


async def test_a_history_cut_between_a_question_and_its_answer_starts_at_the_next_question(
    database: DatabaseSettings,
) -> None:
    answer = GraphAnswer("Answer", AnswerStatus.UNSUPPORTED, (), MODEL_NAME)

    async with conversations_on(database, fake_graph(replying(), FakeRetriever())) as conversations:
        first = await conversations.save("Question 0", answer)
        for number in range(1, HISTORY_TURNS + 1):
            await conversations.save(f"Question {number}", answer, first.conversation_id)

        history = await conversations.history(first.conversation_id)

    assert history == [Turn(f"Question {n}", "Answer") for n in range(1, HISTORY_TURNS + 1)]
