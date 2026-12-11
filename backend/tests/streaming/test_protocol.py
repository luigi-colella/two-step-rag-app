"""The wire format: graph events become protocol events; subscriptions pick events; inputs parse."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from rag_fakes import retrieved

from base_langchain_rag.db.models import AnswerStatus, MessageKind
from base_langchain_rag.rag.conversations import StoredCitation, StoredMessage
from base_langchain_rag.rag.errors import InvalidQuestionError
from base_langchain_rag.rag.graph import CitedChunk, GraphAnswer
from base_langchain_rag.streaming.protocol import (
    AskedQuestion,
    GraphEvents,
    IncompleteRunError,
    PendingQuestion,
    ProtocolEvent,
    Subscription,
    asked_question,
    event_channel,
    lifecycle_event,
    matches,
    stamped,
    thread_values,
)

NO_METADATA: dict[str, object] = {}
"""The metadata that LangGraph sends with each message event, here empty."""

MOMENT = datetime(2026, 12, 6, 10, 0, 0, 123456, tzinfo=UTC)


def _graph_event(method: str, data: object, namespace: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "event",
        "method": method,
        "params": {"namespace": namespace or [], "timestamp": 0, "data": data},
    }


def _event(method: str, data: object, namespace: list[str] | None = None) -> ProtocolEvent:
    params = {"namespace": namespace or [], "data": data}
    return {"type": "event", "method": method, "params": params}


def test_a_lifecycle_event_names_the_graph_and_the_error() -> None:
    assert lifecycle_event("running")["params"]["data"] == {
        "event": "running",
        "graph_name": "two-step-rag",
    }
    assert lifecycle_event("failed", error="Try again.")["params"]["data"]["error"] == "Try again."


def test_stamping_numbers_an_event_and_marks_lifecycle_events_as_the_servers() -> None:
    run_id = uuid.uuid4()

    lifecycle = stamped(lifecycle_event("running"), run_id=run_id, seq=3, timestamp=MOMENT)
    message = stamped(_event("messages", {}), run_id=run_id, seq=4, timestamp=MOMENT)

    assert lifecycle["seq"] == 3
    assert lifecycle["event_id"] == f"synth:{run_id}:3"
    assert lifecycle["params"]["timestamp"] == 1796551200123
    assert message["event_id"] == f"{run_id}:4"


def test_the_thread_values_hold_the_messages_and_the_answers_by_message_id() -> None:
    question_id, answer_id, pending_id, document_id, chunk_id = (uuid.uuid4() for _ in range(5))
    transcript = [
        StoredMessage(question_id, MessageKind.QUESTION, "Q?", None, None, (), MOMENT),
        StoredMessage(
            answer_id,
            MessageKind.ANSWER,
            "A [1][2].",
            AnswerStatus.SUPPORTED,
            "model",
            (
                StoredCitation(1, chunk_id, document_id, "Guide", "Guide › Hours", "Text", None),  # noqa: RUF001 - the heading path separator
                StoredCitation(2, None, None, None, None, None, MOMENT),
            ),
            MOMENT,
        ),
    ]

    values = thread_values(transcript, PendingQuestion(pending_id, "Next?"))

    assert [(m["type"], m["id"], m["content"]) for m in values["messages"]] == [
        ("human", str(question_id), "Q?"),
        ("ai", str(answer_id), "A [1][2]."),
        ("human", str(pending_id), "Next?"),
    ]
    assert values["answers"] == {
        str(answer_id): {
            "message_id": str(answer_id),
            "status": "supported",
            "model_name": "model",
            "citations": [
                {
                    "marker": 1,
                    "chunk_id": str(chunk_id),
                    "document_id": str(document_id),
                    "title": "Guide",
                    "heading_path": "Guide › Hours",  # noqa: RUF001 - the heading path separator
                    "excerpt": "Text",
                    "document_deleted_at": None,
                },
                {
                    "marker": 2,
                    "chunk_id": None,
                    "document_id": None,
                    "title": None,
                    "heading_path": None,
                    "excerpt": None,
                    "document_deleted_at": MOMENT.isoformat(),
                },
            ],
        }
    }


def test_an_answer_without_status_is_described_without_one() -> None:
    message = StoredMessage(uuid.uuid4(), MessageKind.ANSWER, "A.", None, None, (), MOMENT)

    (answer,) = thread_values([message])["answers"].values()

    assert answer["status"] is None


def _answer(content: str = "It opens [1].", *, model_name: str | None = "model") -> GraphAnswer:
    return GraphAnswer(content, AnswerStatus.SUPPORTED, (CitedChunk(1, retrieved()),), model_name)


def test_only_the_answers_tokens_leave_the_graph_with_the_stored_message_id() -> None:
    answer_id = uuid.uuid4()
    converter = GraphEvents(answer_id)
    start = {"event": "message-start", "role": "ai", "id": "lc_run--1"}
    text = {"type": "text-delta", "text": "It"}
    delta = {"event": "content-block-delta", "index": 0, "delta": text}

    assert converter.convert(_graph_event("values", {"question": "Q?"})) == []
    assert converter.convert(_graph_event("messages", (start, {"node": "generate"}))) == [
        _event("messages", {**start, "id": str(answer_id)})
    ]
    assert converter.convert(_graph_event("messages", (delta, NO_METADATA))) == [
        _event("messages", delta)
    ]
    assert converter.convert(_graph_event("custom", {"type": "answer"})) == []
    assert converter.convert(_graph_event("messages", (start, NO_METADATA), ["subgraph:1"])) == []


def test_the_answer_event_comes_last_with_the_message_id() -> None:
    answer_id = uuid.uuid4()
    answer = _answer()
    converter = GraphEvents(answer_id)
    start = {"event": "message-start", "id": "x"}
    converter.convert(_graph_event("messages", (start, NO_METADATA)))
    converter.convert(_graph_event("values", {"answer": answer}))

    events, final = converter.finish()

    assert final == answer
    (event,) = events
    assert event["method"] == "custom"
    assert event["params"]["data"]["name"] == "answer"
    payload = event["params"]["data"]["payload"]
    assert payload["message_id"] == str(answer_id)
    assert payload["status"] == "supported"
    assert "type" not in payload


def test_an_answer_that_no_model_streamed_is_sent_as_a_whole_message() -> None:
    answer_id = uuid.uuid4()
    converter = GraphEvents(answer_id)
    converter.convert(_graph_event("values", {"answer": _answer("Not found.", model_name=None)}))

    events, _answer_out = converter.finish()

    assert [event["params"]["data"]["event"] for event in events[:-1]] == [
        "message-start",
        "content-block-start",
        "content-block-delta",
        "content-block-finish",
        "message-finish",
    ]
    assert events[0]["params"]["data"]["id"] == str(answer_id)
    assert events[2]["params"]["data"]["delta"] == {"type": "text-delta", "text": "Not found."}


def test_a_graph_without_an_answer_is_an_incomplete_run() -> None:
    converter = GraphEvents(uuid.uuid4())
    converter.convert(_graph_event("values", {"answer": "not an answer"}))

    with pytest.raises(IncompleteRunError):
        converter.finish()


@pytest.mark.parametrize(
    ("event", "channel"),
    [
        (_event("custom", {"name": "answer", "payload": {}}), "custom:answer"),
        (_event("custom", {"payload": {}}), "custom"),
        (_event("custom", "text"), "custom"),
        (_event("custom", {"name": 1}), "custom"),
        (_event("messages", {"name": "answer"}), "messages"),
    ],
)
def test_a_named_custom_event_has_its_own_channel(event: ProtocolEvent, channel: str) -> None:
    assert event_channel(event) == channel


@pytest.mark.parametrize(
    ("subscription", "expected"),
    [
        (Subscription(), True),
        (Subscription(channels=frozenset({"messages"})), True),
        (Subscription(channels=frozenset({"values"})), False),
        (Subscription(namespaces=((),)), True),
        (Subscription(namespaces=(("agent",),)), True),
        (Subscription(namespaces=(("agent:1",),)), True),
        (Subscription(namespaces=(("agent:2",),)), False),
        (Subscription(namespaces=(("tools",),)), False),
        (Subscription(namespaces=(("agent", "inner"),)), False),
        (Subscription(namespaces=((),), depth=0), False),
        (Subscription(namespaces=((),), depth=1), True),
    ],
)
def test_a_subscription_picks_events_by_channel_namespace_and_depth(
    subscription: Subscription, *, expected: bool
) -> None:
    assert matches(_event("messages", {}, ["agent:1"]), subscription) is expected


@pytest.mark.parametrize(
    ("channels", "expected"),
    [({"custom"}, True), ({"custom:answer"}, True), ({"custom:other"}, False)],
)
def test_the_custom_channel_includes_every_named_custom_channel(
    channels: set[str], *, expected: bool
) -> None:
    event = _event("custom", {"name": "answer", "payload": {}})

    assert matches(event, Subscription(channels=frozenset(channels))) is expected


@pytest.mark.parametrize(
    ("run_input", "asked"),
    [
        ({"messages": ["When?"]}, AskedQuestion("When?", None)),
        ({"messages": [{"type": "human", "content": "When?"}]}, AskedQuestion("When?", None)),
        ({"messages": [{"role": "user", "content": "When?"}]}, AskedQuestion("When?", None)),
        (
            {
                "messages": [
                    {"type": "ai", "content": "Earlier."},
                    {
                        "type": "human",
                        "content": ["When ", {"type": "text", "text": "does it open?"}],
                        "id": "8f0d4ba4-7c58-4d0e-9a51-0f1b1f6e5a43",
                    },
                ]
            },
            AskedQuestion("When does it open?", uuid.UUID("8f0d4ba4-7c58-4d0e-9a51-0f1b1f6e5a43")),
        ),
        (
            {"messages": [{"type": "human", "content": "When?", "id": "message-1"}]},
            AskedQuestion("When?", None),
        ),
        (
            {"messages": [{"type": "human", "content": "When?", "id": 7}]},
            AskedQuestion("When?", None),
        ),
    ],
)
def test_the_question_is_the_text_of_the_last_human_message(
    run_input: object, asked: AskedQuestion
) -> None:
    assert asked_question(run_input) == asked


@pytest.mark.parametrize(
    "run_input",
    [
        None,
        "When?",
        {},
        {"messages": "When?"},
        {"messages": []},
        {"messages": [42]},
        {"messages": [{"type": "ai", "content": "When?"}]},
        {"messages": [{"type": "human", "content": 42}]},
        {"messages": [{"type": "human", "content": [{"type": "image", "url": "x"}]}]},
        {"messages": [{"type": "human", "content": [{"type": "text", "text": 42}]}]},
        {"messages": [{"type": "human", "content": [42]}]},
    ],
)
def test_an_input_without_a_human_question_is_refused(run_input: object) -> None:
    with pytest.raises(InvalidQuestionError, match="human message"):
        asked_question(run_input)
