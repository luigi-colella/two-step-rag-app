"""Routes of the Agent Protocol subset that `HttpAgentServerAdapter` uses (ADR-0017).

* `POST /threads/{id}/commands`: `run.start` asks a Question; other commands are refused.
* `POST /threads/{id}/stream/events`: the thread's events as SSE, from `since` on.
* `GET /threads/{id}/state` and `POST /threads/{id}/history`: the thread state.

A thread is a Conversation with the same id; the first `run.start` creates it. Commands are
answered in the protocol's own terms (`success` or `error` bodies). The state of a thread that
does not exist is a 404; its event stream waits for the events of its first run, because the
client subscribes to a new Conversation before asking its first Question. A deleted thread
(ADR-0036) refuses `run.start`, and its state and event stream are a 404 `conversation_deleted`;
deleting a thread ends its open event streams.
"""

import json
import uuid
from collections.abc import AsyncIterable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field, JsonValue

from base_langchain_rag.api.rate_limit import RateLimit
from base_langchain_rag.rag.errors import (
    ConversationDeletedError,
    ConversationNotFoundError,
    InvalidQuestionError,
    QuestionInProgressError,
)
from base_langchain_rag.streaming.protocol import Subscription
from base_langchain_rag.streaming.threads import Threads

RUN_START = "run.start"


class ProtocolCommand(BaseModel):
    """A command sent to a thread."""

    id: int | None = None
    method: str
    params: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class CommandSuccess(BaseModel):
    """A command that was carried out."""

    type: Literal["success"] = "success"
    id: int | None
    result: dict[str, JsonValue]


class CommandError(BaseModel):
    """A command that was refused, with a message for the user."""

    type: Literal["error"] = "error"
    id: int | None
    error: Literal["invalid_argument", "unknown_command", "not_supported"]
    message: str


class EventStreamRequest(BaseModel):
    """Which events of the thread to stream: no channels means all of them."""

    channels: list[str] = Field(default_factory=list[str])
    namespaces: list[list[str]] | None = None
    depth: int | None = Field(default=None, ge=0)
    since: int | None = Field(default=None, ge=0)
    """Replay the events numbered after this one."""


class HistoryRequest(BaseModel):
    """A page of past thread states; only the latest state is kept."""

    limit: int = Field(default=10, ge=1)
    before: JsonValue = None


async def _run_command(
    threads: Threads, thread_id: uuid.UUID, command: ProtocolCommand
) -> CommandSuccess | CommandError:
    if command.method != RUN_START:
        return CommandError(
            id=command.id,
            error="unknown_command",
            message=f"Unsupported command: {command.method}. Only {RUN_START} is supported.",
        )
    try:
        run_id = await threads.start_run(thread_id, command.params.get("input"))
    except (InvalidQuestionError, ConversationDeletedError) as error:
        return CommandError(id=command.id, error="invalid_argument", message=error.message)
    except QuestionInProgressError as error:
        return CommandError(id=command.id, error="not_supported", message=error.message)
    return CommandSuccess(id=command.id, result={"run_id": str(run_id)})


def _subscription(request: EventStreamRequest) -> Subscription:
    return Subscription(
        channels=frozenset(request.channels),
        namespaces=tuple(tuple(namespace) for namespace in request.namespaces or ()),
        depth=request.depth,
    )


def threads_router(threads: Threads, *, api_limit: RateLimit) -> APIRouter:
    """Routes of threads; every route counts against `api_limit`."""
    router = APIRouter(dependencies=[Depends(api_limit)], tags=["threads"])

    async def not_deleted(thread_id: uuid.UUID) -> None:
        if await threads.is_deleted(thread_id):
            raise ConversationDeletedError

    async def current_state(thread_id: uuid.UUID) -> dict[str, Any]:
        state = await threads.state(thread_id)
        if state is None:
            raise ConversationNotFoundError
        return state

    @router.post("/threads/{thread_id}/commands")
    async def run_command(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        thread_id: uuid.UUID, command: ProtocolCommand
    ) -> CommandSuccess | CommandError:
        """Carry out a command: `run.start` with a human message asks a Question."""
        return await _run_command(threads, thread_id, command)

    @router.post(
        "/threads/{thread_id}/stream/events",
        response_class=EventSourceResponse,
        dependencies=[Depends(not_deleted)],
    )
    async def stream_events(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        thread_id: uuid.UUID, request: EventStreamRequest
    ) -> AsyncIterable[ServerSentEvent]:
        """Stream the thread's events after `since`, then the new ones, until the client leaves.

        A thread that does not exist yet streams the events of its first run once it starts. The
        stream ends when the thread is deleted.
        """
        subscription = _subscription(request)
        async for event in threads.subscribe(thread_id, subscription, request.since):
            yield ServerSentEvent(raw_data=json.dumps(event), event="message", id=event["event_id"])

    @router.get("/threads/{thread_id}/state")
    async def get_state(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        state: Annotated[dict[str, Any], Depends(current_state)],
    ) -> dict[str, Any]:
        """Return the thread's messages and Answers, and whether a Question is being answered."""
        return state

    @router.post("/threads/{thread_id}/history")
    async def get_history(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        state: Annotated[dict[str, Any], Depends(current_state)],
        request: HistoryRequest | None = None,
    ) -> list[dict[str, Any]]:
        """Return past thread states: only the current one is kept."""
        return [state] if request is None or request.before is None else []

    return router
