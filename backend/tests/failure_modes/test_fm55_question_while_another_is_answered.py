"""FM-55: a Question is asked while another of the Conversation is being answered.

It is refused with a message; the first Answer completes.
"""

import uuid

from fakes import api_app
from rag_fakes import GatedChatModel, index_document
from streams import events_until_terminal, question_input, served_over_http, sse_events

from base_langchain_rag.settings import DatabaseSettings

GUIDE = """# Guide

Set the zanzibar option before you start.
"""


def _run_start(text: str) -> dict[str, object]:
    return {"id": 2, "method": "run.start", "params": {"input": question_input(text)}}


async def test_the_second_question_is_refused_until_the_first_is_answered(
    database: DatabaseSettings,
) -> None:
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    model = GatedChatModel(reply="Set it first [1].")

    async with served_over_http(api_app(database, chat_model=model)) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=_run_start("zanzibar start"))
        refused = await client.post(
            f"/api/threads/{thread_id}/commands", json=_run_start("Another question?")
        )
        model.gate.set()
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={"channels": ["lifecycle"]}
        ) as response:
            lifecycle = await events_until_terminal(sse_events(response))

    assert refused.json() == {
        "type": "error",
        "id": 2,
        "error": "not_supported",
        "message": "A question is already being answered in this conversation. "
        "Wait for its answer, then ask again.",
    }
    assert lifecycle[-1]["params"]["data"]["event"] == "completed"
