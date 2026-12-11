"""FM-62: a Conversation already deleted (for example from another tab) is deleted again.

Refused with 404 `conversation_deleted`; nothing changes.
"""

import uuid

from deletion import DELETED, tombstone
from fakes import execute, library_api

from base_langchain_rag.settings import DatabaseSettings


async def test_the_second_deletion_is_refused(database: DatabaseSettings) -> None:
    conversation_id = uuid.uuid4()
    await execute(
        database, "INSERT INTO conversations (id, title) VALUES (:id, 'Hours')", id=conversation_id
    )

    async with library_api(database) as client:
        first = await client.delete(f"/api/conversations/{conversation_id}")
        second = await client.delete(f"/api/conversations/{conversation_id}")

    assert first.status_code == 204
    assert second.status_code == 404
    assert second.json() == {
        "code": "conversation_deleted",
        "message": "This conversation was deleted.",
        "document": None,
    }
    assert await tombstone(database, conversation_id) == DELETED
