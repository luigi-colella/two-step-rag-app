"""FM-33: a streaming client disconnects and reconnects.

The stream resumes from the replay buffer, with nothing missed and nothing twice.
"""

import uuid

import httpx
from fakes import api_app
from rag_fakes import GatedChatModel, index_document
from streams import (
    events_until_terminal,
    question_input,
    served_over_http,
    sse_events,
    streamed_text,
)

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.protocol import ProtocolEvent

GUIDE = """# Guide

Set the zanzibar option before you start.
"""

REPLY = "Set the zanzibar option before you start [1]."


async def _stream(
    client: httpx.AsyncClient,
    thread_id: uuid.UUID,
    request: dict[str, object],
    *,
    limit: int | None = None,
) -> list[ProtocolEvent]:
    async with client.stream(
        "POST", f"/api/threads/{thread_id}/stream/events", json=request
    ) as response:
        return await events_until_terminal(sse_events(response), limit=limit)


async def test_a_reconnecting_client_resumes_after_the_last_event_it_saw(
    database: DatabaseSettings,
) -> None:
    await index_document(database, GUIDE)
    model = GatedChatModel(reply=REPLY)
    thread_id = uuid.uuid4()

    async with served_over_http(api_app(database, chat_model=model)) as client:
        command = {
            "id": 1,
            "method": "run.start",
            "params": {"input": question_input("zanzibar start")},
        }
        await client.post(f"/api/threads/{thread_id}/commands", json=command)
        before = await _stream(client, thread_id, {}, limit=5)
        model.gate.set()
        await _stream(client, thread_id, {"channels": ["lifecycle"]})
        after = await _stream(client, thread_id, {"since": before[-1]["seq"]})
        replayed = await _stream(client, thread_id, {})

    assert before[-1]["params"]["data"]["event"] == "content-block-delta"
    assert after[0]["seq"] == before[-1]["seq"] + 1
    assert streamed_text(before + after) == REPLY
    assert after[-1]["params"]["data"]["event"] == "completed"
    assert [e["seq"] for e in before + after] == list(range(len(before) + len(after)))
    assert replayed == before + after
