"""FM-64: a client follows the event stream of a Conversation when it is deleted.

The server ends the stream; the client's reconnection gets 404 `conversation_deleted`.
"""

import asyncio
import uuid

from fakes import api_app
from rag_fakes import replying
from streams import (
    WAIT_SECONDS,
    events_until_terminal,
    question_input,
    served_over_http,
    sse_events,
)

from base_langchain_rag.settings import DatabaseSettings


async def test_the_stream_ends_and_cannot_be_reopened(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying("It opens at 9:00."))
    command = {"id": 1, "method": "run.start", "params": {"input": question_input("When?")}}

    async with served_over_http(app) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=command)
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={}
        ) as response:
            events = sse_events(response)
            answered = await events_until_terminal(events)
            deleted = await client.delete(f"/api/conversations/{thread_id}")
            async with asyncio.timeout(WAIT_SECONDS):
                after = [event async for event in events]
        since = answered[-1]["seq"]
        reconnected = await client.post(
            f"/api/threads/{thread_id}/stream/events", json={"since": since}
        )

    assert deleted.status_code == 204
    assert after == []
    assert reconnected.status_code == 404
    assert reconnected.json()["code"] == "conversation_deleted"
