"""The thread routes speak the Agent Protocol subset that `HttpAgentServerAdapter` uses."""

import uuid

import httpx
import pytest
from fakes import api_app, library_api
from rag_fakes import index_document, replying
from streams import events_until_terminal, methods, question_input, served_over_http, sse_events

from base_langchain_rag.settings import DatabaseSettings

GUIDE = """# Guide

Set the zanzibar option before you start.
"""

QUESTION = "zanzibar start"
REPLY = "Set it first [1]."


def _run_start(text: str, command_id: int = 1) -> dict[str, object]:
    return {
        "id": command_id,
        "method": "run.start",
        "params": {"assistant_id": "two-step-rag", "input": question_input(text)},
    }


async def _until_completed(client: httpx.AsyncClient, thread_id: uuid.UUID) -> None:
    """Follow the thread's lifecycle until its run ends."""
    async with client.stream(
        "POST", f"/api/threads/{thread_id}/stream/events", json={"channels": ["lifecycle"]}
    ) as response:
        await events_until_terminal(sse_events(response))


async def test_a_question_is_answered_over_server_sent_events(database: DatabaseSettings) -> None:
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying(REPLY))

    async with served_over_http(app) as client:
        started = await client.post(f"/api/threads/{thread_id}/commands", json=_run_start(QUESTION))
        async with client.stream(
            "POST", f"/api/threads/{thread_id}/stream/events", json={}
        ) as response:
            content_type = response.headers["content-type"]
            events = await events_until_terminal(sse_events(response))

    assert started.status_code == 200
    body = started.json()
    assert body["type"] == "success"
    assert body["id"] == 1
    uuid.UUID(body["result"]["run_id"])
    assert content_type.startswith("text/event-stream")
    assert methods(events)[0] == "lifecycle:running"
    assert methods(events)[-1] == "lifecycle:completed"


async def test_an_idle_stream_sends_keep_alive_comments(
    database: DatabaseSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.1)
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying(REPLY))

    async with served_over_http(app) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=_run_start(QUESTION))
        await _until_completed(client, thread_id)
        async with client.stream(
            "POST",
            f"/api/threads/{thread_id}/stream/events",
            json={"channels": ["values"], "since": 1_000},
        ) as response:
            first_line = await anext(response.aiter_lines())

    assert first_line == ": ping"


async def test_commands_other_than_run_start_are_refused(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await client.post(
            f"/api/threads/{uuid.uuid4()}/commands",
            json={"id": 3, "method": "state.get", "params": {}},
        )

    assert response.status_code == 200
    assert response.json() == {
        "type": "error",
        "id": 3,
        "error": "unknown_command",
        "message": "Unsupported command: state.get. Only run.start is supported.",
    }


async def test_an_unknown_thread_has_no_state_or_history(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()

    async with library_api(database) as client:
        responses = [
            await client.get(f"/api/threads/{thread_id}/state"),
            await client.post(f"/api/threads/{thread_id}/history", json={}),
        ]

    for response in responses:
        assert response.status_code == 404
        assert response.json()["code"] == "conversation_not_found"


async def test_a_stream_opened_before_the_thread_exists_receives_its_first_run(
    database: DatabaseSettings,
) -> None:
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying(REPLY))

    async with (
        served_over_http(app) as client,
        client.stream("POST", f"/api/threads/{thread_id}/stream/events", json={}) as response,
    ):
        assert response.status_code == 200
        events = sse_events(response)
        started = await client.post(f"/api/threads/{thread_id}/commands", json=_run_start(QUESTION))
        received = await events_until_terminal(events)

    assert started.json()["type"] == "success"
    assert methods(received)[0] == "lifecycle:running"
    assert methods(received)[-1] == "lifecycle:completed"


async def test_the_state_and_history_describe_the_thread(database: DatabaseSettings) -> None:
    await index_document(database, GUIDE)
    thread_id = uuid.uuid4()
    app = api_app(database, chat_model=replying(REPLY))

    async with served_over_http(app) as client:
        await client.post(f"/api/threads/{thread_id}/commands", json=_run_start(QUESTION))
        await _until_completed(client, thread_id)
        state = await client.get(f"/api/threads/{thread_id}/state")
        history = await client.post(f"/api/threads/{thread_id}/history", json={"limit": 10})
        without_body = await client.post(f"/api/threads/{thread_id}/history")
        older = await client.post(
            f"/api/threads/{thread_id}/history", json={"limit": 10, "before": "checkpoint"}
        )

    assert state.status_code == 200
    assert state.json()["next"] == []
    assert [m["content"] for m in state.json()["values"]["messages"]] == [QUESTION, REPLY]
    assert history.json() == [state.json()]
    assert without_body.json() == [state.json()]
    assert older.json() == []
