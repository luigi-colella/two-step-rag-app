"""Helpers for tests of Conversation deletion (ADR-0036)."""

import uuid
from typing import Any

from fakes import execute

from base_langchain_rag.settings import DatabaseSettings


async def tombstone(database: DatabaseSettings, conversation_id: uuid.UUID) -> tuple[Any, ...]:
    """Return what is left of a Conversation: its title, whether it is deleted, and counts.

    The counts are of its messages, Citations, runs and stored events.
    """
    (row,) = await execute(
        database,
        "SELECT c.title, c.deleted_at IS NOT NULL,"
        " (SELECT count(*) FROM messages m WHERE m.conversation_id = c.id),"
        " (SELECT count(*) FROM citations t JOIN messages m ON m.id = t.message_id"
        "  WHERE m.conversation_id = c.id),"
        " (SELECT count(*) FROM stream_runs r WHERE r.conversation_id = c.id),"
        " (SELECT count(*) FROM stream_events e JOIN stream_runs r ON r.id = e.run_id"
        "  WHERE r.conversation_id = c.id)"
        " FROM conversations c WHERE c.id = :id",
        id=conversation_id,
    )
    return tuple(row)


DELETED = ("", True, 0, 0, 0, 0)
"""What is left of a deleted Conversation: no title, the deletion mark, nothing else."""
