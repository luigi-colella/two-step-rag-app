"""The conversation list: Conversations with a stored message, most recently active first."""

import uuid
from datetime import UTC, datetime

from fakes import execute, library_api
from rag_fakes import FakeRetriever, conversations_on, fake_graph, replying

from two_step_rag_app.settings import DatabaseSettings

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
