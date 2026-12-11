"""FM-63: a Question is asked in a deleted Conversation (a stale tab, an old link).

Refused with "This conversation was deleted." (`invalid_argument`); the Conversation is not
created again, and its state, its event stream and its summary are 404 `conversation_deleted`.
"""

import uuid

from deletion import DELETED, tombstone
from fakes import api_app
from rag_fakes import replying
from streams import events_until_terminal, question_input, served_over_http, sse_events

from base_langchain_rag.settings import DatabaseSettings

DELETED_BODY = {
    "code": "conversation_deleted",
    "message": "This conversation was deleted.",
    "document": None,
}


def _run_start(text: str) -> dict[str, object]:
    return {"id": 3, "method": "run.start", "params": {"input": question_input(text)}}


async def test_a_deleted_conversation_is_not_answered_again(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying("Not used."))

    async with served_over_http(app) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=_run_start("First?"))
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={"channels": ["lifecycle"]}
        ) as response:
            await events_until_terminal(sse_events(response))
        await client.delete(f"/api/conversations/{thread_id}")
        refused = await client.post(f"/api/threads/{thread_id}/commands", json=_run_start("Again?"))
        state = await client.get(f"/api/threads/{thread_id}/state")
        history = await client.post(f"/api/threads/{thread_id}/history", json={})
        stream = await client.post(f"/api/threads/{thread_id}/stream/events", json={})
        summary = await client.get(f"/api/conversations/{thread_id}")

    assert refused.json() == {
        "type": "error",
        "id": 3,
        "error": "invalid_argument",
        "message": "This conversation was deleted.",
    }
    for response in (state, history, stream, summary):
        assert response.status_code == 404
        assert response.json() == DELETED_BODY
    assert await tombstone(database, thread_id) == DELETED
