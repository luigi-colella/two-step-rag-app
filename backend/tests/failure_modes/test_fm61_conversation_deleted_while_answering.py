"""FM-61: a Conversation is deleted while one of its Questions is being answered.

The run is cancelled and fails with "This conversation was deleted."; nothing is stored, the
deletion completes and the thread's event stream ends.
"""

import asyncio
import uuid

from deletion import DELETED, tombstone
from fakes import api_app
from rag_fakes import GatedChatModel, index_document
from streams import (
    WAIT_SECONDS,
    events_until_terminal,
    question_input,
    served_over_http,
    sse_events,
)

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.threads import DELETED_MESSAGE

GUIDE = """# Guide

Set the zanzibar option before you start.
"""


async def test_the_answer_is_stopped_and_the_conversation_deleted(
    database: DatabaseSettings,
) -> None:
    await index_document(database, GUIDE)
    model = GatedChatModel(reply="Set the option before you start [1].")
    thread_id = uuid.uuid4()

    async with served_over_http(api_app(database, chat_model=model)) as client:
        command = {
            "id": 1,
            "method": "run.start",
            "params": {"input": question_input("zanzibar start")},
        }
        await client.post(f"/api/threads/{thread_id}/commands", json=command)
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={}
        ) as response:
            events = sse_events(response)
            streaming = await events_until_terminal(events, limit=5)
            deleted = await client.delete(f"/api/conversations/{thread_id}")
            async with asyncio.timeout(WAIT_SECONDS):
                rest = [event async for event in events]

    assert streaming[-1]["params"]["data"]["event"] == "content-block-delta"
    assert not model.gate.is_set()
    assert deleted.status_code == 204
    # The stream may end before it reads the failed run, whose events are deleted with it.
    endings = [
        (data["event"], data.get("error"))
        for data in (event["params"]["data"] for event in rest if event["method"] == "lifecycle")
    ]
    assert endings in ([], [("failed", DELETED_MESSAGE)])
    assert await tombstone(database, thread_id) == DELETED
