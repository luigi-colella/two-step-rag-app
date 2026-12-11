"""FM-28: a Document is deleted while an Answer citing it streams.

The Answer completes, and its Citation is stored and shown as a deleted Document.
"""

import uuid

from fakes import api_app
from rag_fakes import GatedChatModel, index_document
from streams import events_until_terminal, question_input, served_over_http, sse_events

from base_langchain_rag.settings import DatabaseSettings

GUIDE = """# Guide

Set the zanzibar option before you start.
"""

REPLY = "Set the option before you start [1]."


async def test_the_answer_completes_and_cites_a_deleted_document(
    database: DatabaseSettings,
) -> None:
    document_id = await index_document(database, GUIDE)
    model = GatedChatModel(reply=REPLY)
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
            deleted = await client.delete(f"/api/documents/{document_id}")
            model.gate.set()
            rest = await events_until_terminal(events)
        state = (await client.get(f"/api/threads/{thread_id}/state")).json()

    assert streaming[-1]["params"]["data"]["event"] == "content-block-delta"
    assert deleted.status_code == 204
    assert rest[-1]["params"]["data"]["event"] == "completed"
    (live,) = [e["params"]["data"]["payload"] for e in rest if e["method"] == "custom"]
    assert live["citations"][0]["document_id"] == str(document_id)
    (stored,) = [e["params"]["data"] for e in rest if e["method"] == "values"]
    assert stored == state["values"]
    (answer,) = stored["answers"].values()
    assert answer["status"] == "supported"
    (citation,) = answer["citations"]
    assert citation["marker"] == 1
    assert citation["document_id"] is None
    assert citation["title"] is None
    assert citation["excerpt"] is None
    assert citation["heading_path"] is None
    assert citation["document_deleted_at"] is not None
