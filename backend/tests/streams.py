"""Helpers for tests of streamed answers: the Threads service, an HTTP server and an SSE reader."""

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI
from langsmith import Client
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.graph import RagGraph
from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.protocol import ProtocolEvent, Subscription
from base_langchain_rag.streaming.store import RunStore
from base_langchain_rag.streaming.threads import Threads

WAIT_SECONDS = 10
"""How long a test waits for an event before it fails."""

TERMINAL = frozenset({"completed", "failed"})


@asynccontextmanager
async def threads_on(
    database: DatabaseSettings,
    graph: RagGraph,
    *,
    store: Callable[[async_sessionmaker[Any]], RunStore] = RunStore,
    tracing_client: Client | None = None,
    **options: Any,  # noqa: ANN401 - any option of the service
) -> AsyncGenerator[Threads]:
    """Yield the Threads service on the database, answering with `graph`; stop it at the end.

    With `tracing_client`, the graph's runs are traced to LangSmith through that client.
    """
    engine = create_async_engine(database.database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    conversations = Conversations(
        sessions, graph, tracing=tracing_client is not None, tracing_client=tracing_client
    )
    threads = Threads(conversations, store(sessions), **options)
    try:
        yield threads
    finally:
        await threads.close()
        await engine.dispose()


def question_input(text: str, *, message_id: str | None = None) -> dict[str, Any]:
    """Make a `run.start` input asking `text`, as `useStream` sends it."""
    message: dict[str, Any] = {"type": "human", "content": text}
    if message_id is not None:
        message["id"] = message_id
    return {"messages": [message]}


def is_terminal(event: ProtocolEvent) -> bool:
    """Tell whether the event ends a run."""
    return event["method"] == "lifecycle" and event["params"]["data"]["event"] in TERMINAL


async def events_until_terminal(
    events: AsyncIterator[ProtocolEvent], *, limit: int | None = None
) -> list[ProtocolEvent]:
    """Collect events until a run ends (or `limit` events), failing after `WAIT_SECONDS`."""
    collected: list[ProtocolEvent] = []
    async with asyncio.timeout(WAIT_SECONDS):
        async for event in events:
            collected.append(event)
            if is_terminal(event) or len(collected) == limit:
                break
    return collected


async def run_events(
    threads: Threads,
    thread_id: uuid.UUID,
    *,
    since: int | None = None,
    subscription: Subscription | None = None,
) -> list[ProtocolEvent]:
    """Follow the thread until a run ends; return the events received."""
    stream = threads.subscribe(thread_id, subscription or Subscription(), since)
    try:
        return await events_until_terminal(stream)
    finally:
        await stream.aclose()


def methods(events: list[ProtocolEvent]) -> list[str]:
    """Name each event: its method, with the lifecycle status or the messages event."""
    names: list[str] = []
    for event in events:
        data = event["params"]["data"]
        if event["method"] == "lifecycle":
            names.append(f"lifecycle:{data['event']}")
        elif event["method"] == "messages":
            names.append(f"messages:{data['event']}")
        else:
            names.append(event["method"])
    return names


def streamed_text(events: list[ProtocolEvent]) -> str:
    """Join the text deltas of the streamed message."""
    return "".join(
        event["params"]["data"]["delta"]["text"]
        for event in events
        if event["method"] == "messages"
        and event["params"]["data"]["event"] == "content-block-delta"
    )


@asynccontextmanager
async def served_over_http(app: FastAPI) -> AsyncGenerator[httpx.AsyncClient]:
    """Serve the application with uvicorn on a free local port; yield a client of it.

    Unlike the in-process transport, a real server streams responses as they are written.
    """
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, log_config=None, timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    async with asyncio.timeout(WAIT_SECONDS):
        while not server.started:  # noqa: ASYNC110 - uvicorn offers no event to wait on
            await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            yield client
    finally:
        server.should_exit = True
        await serving


async def sse_events(response: httpx.Response) -> AsyncIterator[ProtocolEvent]:
    """Parse an SSE response into protocol events; check each frame's `id` and `event`."""
    fields: dict[str, str] = {}
    async for line in response.aiter_lines():
        if line.startswith(":"):
            continue
        if line:
            name, _, value = line.partition(": ")
            fields[name] = value
            continue
        if "data" in fields:
            event = json.loads(fields["data"])
            assert fields["event"] == "message"
            assert fields["id"] == event["event_id"]
            yield event
        fields = {}
