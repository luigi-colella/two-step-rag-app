"""Conversation routes: the list, one Conversation's summary, and deletion (ADR-0036)."""

import uuid
from datetime import UTC, datetime

from deletion import DELETED, tombstone
from fakes import api_app, execute, library_api
from rag_fakes import FakeRetriever, conversations_on, fake_graph, index_document, replying
from streams import events_until_terminal, question_input, served_over_http, sse_events

from base_langchain_rag.settings import DatabaseSettings

GUIDE = """# Guide

Set the zanzibar option before you start.
"""

EARLY = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
LATE = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)


async def _conversation(database: DatabaseSettings, title: str, *messages: datetime) -> uuid.UUID:
    """Insert a Conversation created at `EARLY`, with one Question stored at each time given."""
    conversation_id = uuid.uuid4()
    await execute(
        database,
        "INSERT INTO conversations (id, title, created_at) VALUES (:id, :title, :created_at)",
        id=conversation_id,
        title=title,
        created_at=EARLY,
    )
    for created_at in messages:
        await execute(
            database,
            "INSERT INTO messages (id, conversation_id, kind, content, created_at) "
            "VALUES (:id, :conversation_id, 'question', 'Q?', :created_at)",
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            created_at=created_at,
        )
    return conversation_id


async def test_conversations_are_listed_by_their_latest_message(
    database: DatabaseSettings,
) -> None:
    older = await _conversation(database, "Older", EARLY)
    newer = await _conversation(database, "Newer", EARLY, LATE)
    await _conversation(database, "Never answered")

    async with library_api(database) as client:
        response = await client.get("/api/conversations")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(newer),
            "title": "Newer",
            "created_at": "2026-12-06T09:00:00Z",
            "updated_at": "2026-12-06T10:00:00Z",
        },
        {
            "id": str(older),
            "title": "Older",
            "created_at": "2026-12-06T09:00:00Z",
            "updated_at": "2026-12-06T09:00:00Z",
        },
    ]


async def test_only_the_most_recent_conversations_are_listed(database: DatabaseSettings) -> None:
    await _conversation(database, "Older", EARLY)
    newer = await _conversation(database, "Newer", LATE)
    graph = fake_graph(replying(), FakeRetriever())

    async with conversations_on(database, graph) as conversations:
        listed = await conversations.recent(limit=1)

    assert [summary.id for summary in listed] == [newer]


async def test_a_conversation_is_summarised_by_its_latest_message(
    database: DatabaseSettings,
) -> None:
    conversation_id = await _conversation(database, "Hours", EARLY, LATE)

    async with library_api(database) as client:
        response = await client.get(f"/api/conversations/{conversation_id}")

    assert response.status_code == 200
    assert response.json() == {
        "id": str(conversation_id),
        "title": "Hours",
        "created_at": "2026-12-06T09:00:00Z",
        "updated_at": "2026-12-06T10:00:00Z",
    }


async def test_a_conversation_without_messages_was_last_active_when_created(
    database: DatabaseSettings,
) -> None:
    conversation_id = await _conversation(database, "First question being answered")

    async with library_api(database) as client:
        response = await client.get(f"/api/conversations/{conversation_id}")

    assert response.json()["updated_at"] == "2026-12-06T09:00:00Z"


async def test_an_unknown_conversation_is_not_found(database: DatabaseSettings) -> None:
    unknown = uuid.uuid4()

    async with library_api(database) as client:
        summary = await client.get(f"/api/conversations/{unknown}")
        deleted = await client.delete(f"/api/conversations/{unknown}")

    for response in (summary, deleted):
        assert response.status_code == 404
        assert response.json()["code"] == "conversation_not_found"


async def test_deleting_removes_the_turns_citations_runs_and_events(
    database: DatabaseSettings,
) -> None:
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    kept = await _conversation(database, "Kept", EARLY)
    command = {"id": 1, "method": "run.start", "params": {"input": question_input("zanzibar")}}

    async with served_over_http(api_app(database, chat_model=replying("Set it [1]."))) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=command)
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={"channels": ["lifecycle"]}
        ) as response:
            await events_until_terminal(sse_events(response))
        before = await tombstone(database, thread_id)
        deleted = await client.delete(f"/api/conversations/{thread_id}")
        listed = (await client.get("/api/conversations")).json()

    _title, _deleted, messages, citations, runs, events = before
    assert (messages, citations, runs) == (2, 1, 1)
    assert events > 0
    assert deleted.status_code == 204
    assert await tombstone(database, thread_id) == DELETED
    assert [conversation["id"] for conversation in listed] == [str(kept)]
