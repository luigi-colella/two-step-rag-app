"""The Agent Protocol wire format spoken with LangChain's `HttpAgentServerAdapter` (ADR-0017).

An event is a JSON object: `{"type": "event", "method": <channel>, "seq": n, "event_id": ...,
"params": {"namespace": [], "timestamp": <epoch ms>, "data": ...}}`. One run of the RAG graph
sends, in order:

1. `lifecycle` `running`, and `values` with the thread state and the new Question;
2. `messages`: the Answer's tokens, from `message-start` to `message-finish`; the message id is
   the id the Answer is stored with, so a client that reloads the thread finds the same message;
3. `custom`, named `answer`: the Answer Status, the model name and the Citations;
4. `values` with the thread state once the Answer is stored, then `lifecycle` `completed` (or
   `failed` at any point, with an `error` written for the user).

The thread state's `values` hold `messages` (LangChain message dictionaries) and `answers`
(the status, model and Citations of each Answer, by message id). A thread is a Conversation:
both have the same id.
"""

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from langchain_core.messages import AIMessage, HumanMessage

from base_langchain_rag.db.models import MessageKind
from base_langchain_rag.rag.conversations import StoredCitation, StoredMessage
from base_langchain_rag.rag.errors import InvalidQuestionError
from base_langchain_rag.rag.graph import ANSWER_EVENT, GraphAnswer

type ProtocolEvent = dict[str, Any]
"""An event as sent on the wire."""

type RunStatusEvent = Literal["running", "completed", "failed"]

GRAPH_NAME = "two-step-rag"
"""Name of the graph in `lifecycle` events and of the running task in the thread state."""

ANSWER_CHANNEL = f"custom:{ANSWER_EVENT}"
"""The channel of the event that carries the Answer Status and the Citations."""


class IncompleteRunError(Exception):
    """The graph ended without an Answer."""


def _jsonable(value: object) -> Any:  # noqa: ANN401 - any JSON value
    """Return `value` as plain JSON values (an object without a JSON form becomes its text)."""
    return json.loads(json.dumps(value, default=str))


def _event(method: str, data: object) -> ProtocolEvent:
    return {"type": "event", "method": method, "params": {"namespace": [], "data": data}}


def lifecycle_event(status: RunStatusEvent, *, error: str | None = None) -> ProtocolEvent:
    """Say that the run started, completed, or failed with `error`."""
    data: dict[str, str] = {"event": status, "graph_name": GRAPH_NAME}
    if error is not None:
        data["error"] = error
    return _event("lifecycle", data)


def values_event(values: Mapping[str, Any]) -> ProtocolEvent:
    """Send the whole thread state."""
    return _event("values", values)


def stamped(
    event: ProtocolEvent, *, run_id: uuid.UUID, seq: int, timestamp: datetime
) -> ProtocolEvent:
    """Give an event its place in the thread's stream: `seq`, `event_id` and `timestamp`.

    Lifecycle events are produced by this server, not by the graph: their ids start with
    `synth:<run id>:`, which tells the client which run they belong to.
    """
    prefix = "synth:" if event["method"] == "lifecycle" else ""
    return {
        **event,
        "seq": seq,
        "event_id": f"{prefix}{run_id}:{seq}",
        "params": {**event["params"], "timestamp": epoch_milliseconds(timestamp)},
    }


def epoch_milliseconds(moment: datetime) -> int:
    """Milliseconds since the Unix epoch, as protocol timestamps count."""
    return int(moment.timestamp() * 1000)


def _citation(citation: StoredCitation) -> dict[str, Any]:
    return {
        "marker": citation.marker,
        "chunk_id": None if citation.chunk_id is None else str(citation.chunk_id),
        "document_id": None if citation.document_id is None else str(citation.document_id),
        "title": citation.title,
        "heading_path": citation.heading_path,
        "excerpt": citation.excerpt,
        "document_deleted_at": (
            None if (deleted_at := citation.document_deleted_at) is None else deleted_at.isoformat()
        ),
    }


def answer_payload(answer_id: uuid.UUID, answer: GraphAnswer) -> dict[str, Any]:
    """Return the `answer` event's data: the graph's final event and the Answer's message id."""
    event = {key: value for key, value in answer.event().items() if key != "type"}
    return {"message_id": str(answer_id), **event}


def _stored_answer(message: StoredMessage) -> dict[str, Any]:
    """Describe an Answer in the thread state.

    A Citation of a deleted Document has `null` Document fields and the deletion time in
    `document_deleted_at`.
    """
    return {
        "message_id": str(message.id),
        "status": None if message.answer_status is None else message.answer_status.value,
        "model_name": message.model_name,
        "citations": [_citation(citation) for citation in message.citations],
    }


@dataclass(frozen=True)
class PendingQuestion:
    """A Question whose Answer is being streamed: not stored yet."""

    message_id: uuid.UUID
    text: str


def thread_values(
    transcript: Sequence[StoredMessage], pending: PendingQuestion | None = None
) -> dict[str, Any]:
    """Return the thread state's values: every message, then the Question being answered."""
    messages: list[dict[str, Any]] = []
    answers: dict[str, dict[str, Any]] = {}
    for message in transcript:
        if message.kind is MessageKind.QUESTION:
            messages.append(HumanMessage(message.content, id=str(message.id)).model_dump())
        else:
            messages.append(
                AIMessage(
                    message.content,
                    id=str(message.id),
                    response_metadata={"model_name": message.model_name},
                ).model_dump()
            )
            answers[str(message.id)] = _stored_answer(message)
    if pending is not None:
        messages.append(HumanMessage(pending.text, id=str(pending.message_id)).model_dump())
    return {"messages": _jsonable(messages), "answers": answers}


def thread_state(
    thread_id: uuid.UUID,
    values: Mapping[str, Any],
    *,
    running: bool,
    checkpoint_id: uuid.UUID | None,
    created_at: datetime | None,
) -> dict[str, Any]:
    """Return the thread state as the LangGraph SDK reads it (`GET /threads/{id}/state`).

    `next` names a task while a run is answering, which tells the client to follow the stream.
    Events older than `created_at` are already part of the values: the client skips them when
    it replays the stream.
    """
    return {
        "values": values,
        "next": [GRAPH_NAME] if running else [],
        "tasks": [],
        "checkpoint": {
            "thread_id": str(thread_id),
            "checkpoint_id": None if checkpoint_id is None else str(checkpoint_id),
            "checkpoint_ns": "",
        },
        "parent_checkpoint": None,
        "metadata": {},
        "created_at": None if created_at is None else created_at.isoformat(),
    }


def _text_message(message_id: str, text: str) -> list[ProtocolEvent]:
    """Stream a whole AI message with one text block as `messages` events."""
    return [
        _event("messages", {"event": "message-start", "role": "ai", "id": message_id}),
        _event(
            "messages",
            {"event": "content-block-start", "index": 0, "content": {"type": "text", "text": ""}},
        ),
        _event(
            "messages",
            {
                "event": "content-block-delta",
                "index": 0,
                "delta": {"type": "text-delta", "text": text},
            },
        ),
        _event(
            "messages",
            {
                "event": "content-block-finish",
                "index": 0,
                "content": {"type": "text", "text": text},
            },
        ),
        _event("messages", {"event": "message-finish"}),
    ]


class GraphEvents:
    """Turns the events of one graph run into the events sent to clients.

    Only the Answer's tokens and the `answer` event leave the server: the graph's `values` hold
    the retrieved Chunks and the history. The `answer` event is held until the graph ends, so
    that an Answer that no model wrote (nothing passed the retrieval cutoff) is streamed as a
    message first.
    """

    def __init__(self, answer_id: uuid.UUID) -> None:
        """Convert the events of the run that answers with message id `answer_id`."""
        self._answer_id = answer_id
        self._streamed = False
        self._answer: GraphAnswer | None = None

    def convert(self, event: Mapping[str, Any]) -> list[ProtocolEvent]:
        """Return what the client receives for one event of the graph (often nothing)."""
        params = event["params"]
        if params["namespace"]:
            return []
        data = params["data"]
        if event["method"] == "values":
            answer = data.get("answer")
            if isinstance(answer, GraphAnswer):
                self._answer = answer
            return []
        if event["method"] == "messages":
            payload, _metadata = data
            if payload["event"] == "message-start":
                self._streamed = True
                payload = {**payload, "id": str(self._answer_id)}
            return [_event("messages", _jsonable(payload))]
        return []

    def finish(self) -> tuple[list[ProtocolEvent], GraphAnswer]:
        """Return the events that end the graph's part of the run, and the Answer.

        Raise `IncompleteRunError` if the graph gave no Answer.
        """
        answer = self._answer
        if answer is None:
            message = "the graph ended without an answer"
            raise IncompleteRunError(message)
        events: list[ProtocolEvent] = []
        if not self._streamed:
            events.extend(_text_message(str(self._answer_id), answer.content))
        answer_event = {"name": ANSWER_EVENT, "payload": answer_payload(self._answer_id, answer)}
        events.append(_event("custom", answer_event))
        return events, answer


@dataclass(frozen=True)
class Subscription:
    """What an event stream sends: the events of some channels and namespaces.

    No channels means every channel; no namespaces means every namespace.
    """

    channels: frozenset[str] = frozenset()
    namespaces: tuple[tuple[str, ...], ...] = ()
    depth: int | None = None


def event_channel(event: ProtocolEvent) -> str:
    """Return the channel of an event; a named custom event is on `custom:<name>`."""
    method: str = event["method"]
    fields = _json_object(event["params"]["data"]) if method == "custom" else None
    name = None if fields is None else fields.get("name")
    return f"custom:{name}" if isinstance(name, str) else method


def _segment_matches(wanted: str, segment: str) -> bool:
    """Tell whether a namespace segment is `wanted`, or `wanted:<task id>` for a bare name."""
    return wanted == segment if ":" in wanted else segment.split(":", maxsplit=1)[0] == wanted


def _in_namespace(namespace: Sequence[str], prefix: Sequence[str], depth: int | None) -> bool:
    if len(prefix) > len(namespace):
        return False
    if not all(map(_segment_matches, prefix, namespace)):
        return False
    return depth is None or len(namespace) - len(prefix) <= depth


def matches(event: ProtocolEvent, subscription: Subscription) -> bool:
    """Tell whether the subscription sends the event."""
    channel = event_channel(event)
    channels = subscription.channels
    named_custom = channel.startswith("custom:") and "custom" in channels
    if channels and channel not in channels and not named_custom:
        return False
    if not subscription.namespaces:
        return True
    namespace: list[str] = event["params"]["namespace"]
    return any(
        _in_namespace(namespace, prefix, subscription.depth) for prefix in subscription.namespaces
    )


@dataclass(frozen=True)
class AskedQuestion:
    """The Question a `run.start` command asks, and the message id the client gave it."""

    text: str
    message_id: uuid.UUID | None


_HUMAN_TYPES = frozenset({"human", "user"})


def _json_object(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _json_array(value: object) -> list[object] | None:
    return cast("list[object]", value) if isinstance(value, list) else None


def _text(content: object) -> str | None:
    """Return the text of a message's content: a string, or a list of strings and text blocks."""
    if isinstance(content, str):
        return content
    blocks = _json_array(content)
    if blocks is None:
        return None
    parts: list[str] = []
    for block in blocks:
        text = block if isinstance(block, str) else _block_text(_json_object(block))
        if text is None:
            return None
        parts.append(text)
    return "".join(parts)


def _block_text(block: dict[str, object] | None) -> str | None:
    if block is None or block.get("type") != "text":
        return None
    text = block.get("text")
    return text if isinstance(text, str) else None


def _message_id(value: object) -> uuid.UUID | None:
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def asked_question(run_input: object) -> AskedQuestion:
    """Read the Question from a `run.start` input: the text of its last message, a human one.

    Raise `InvalidQuestionError` when the input holds no such message.
    """
    message = "Send the question as a human message in `messages`."
    run = _json_object(run_input)
    messages = _json_array(None if run is None else run.get("messages"))
    if not messages:
        raise InvalidQuestionError(message)
    last = messages[-1]
    if isinstance(last, str):
        return AskedQuestion(last, None)
    entry = _json_object(last)
    if entry is None:
        raise InvalidQuestionError(message)
    text = _text(entry.get("content"))
    if entry.get("type", entry.get("role")) not in _HUMAN_TYPES or text is None:
        raise InvalidQuestionError(message)
    return AskedQuestion(text, _message_id(entry.get("id")))
