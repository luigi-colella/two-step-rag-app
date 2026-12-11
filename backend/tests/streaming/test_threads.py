"""Runs answer a thread's Questions as streams of events that clients follow and replay."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import timedelta
from typing import TYPE_CHECKING, Any, ClassVar, cast

import pytest
from fakes import FakeClock, execute, insert_document
from langsmith import Client
from rag_fakes import (
    MODEL_NAME,
    FailingChatModel,
    FakeRetriever,
    GatedChatModel,
    RecordingSession,
    conversations_on,
    fake_graph,
    replying,
    retrieved,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from streams import (
    WAIT_SECONDS,
    events_until_terminal,
    methods,
    question_input,
    run_events,
    streamed_text,
    threads_on,
)

from base_langchain_rag.db.models import RunStatus
from base_langchain_rag.rag.citations import NOT_FOUND_MESSAGE
from base_langchain_rag.rag.conversations import MAX_QUESTION_LENGTH
from base_langchain_rag.rag.errors import (
    ConversationDeletedError,
    InvalidQuestionError,
    QuestionInProgressError,
)
from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.protocol import ANSWER_CHANNEL, ProtocolEvent, Subscription
from base_langchain_rag.streaming.store import NewRun, RunStore
from base_langchain_rag.streaming.threads import (
    DELETED_MESSAGE,
    FAILED_MESSAGE,
    failure_message,
)

if TYPE_CHECKING:
    from base_langchain_rag.rag.graph import RagGraph

QUESTION = "When does the office open?"
REPLY = "It opens at 9:00 [1]."
SATURDAY_REPLY = "On Saturdays it opens at 10:00 [1]."


async def _stored_messages(database: DatabaseSettings, thread_id: uuid.UUID) -> list[Any]:
    rows = await execute(
        database,
        "SELECT id, kind, content, answer_status FROM messages WHERE conversation_id = :id "
        "ORDER BY created_at, kind DESC",
        id=thread_id,
    )
    return [tuple(row) for row in rows]


async def _runs(database: DatabaseSettings, thread_id: uuid.UUID) -> list[Any]:
    rows = await execute(
        database,
        "SELECT id, status, error FROM stream_runs WHERE conversation_id = :id",
        id=thread_id,
    )
    return [tuple(row) for row in rows]


def _data(events: list[ProtocolEvent], method: str) -> list[Any]:
    return [event["params"]["data"] for event in events if event["method"] == method]


async def _wait(event: asyncio.Event) -> None:
    async with asyncio.timeout(WAIT_SECONDS):
        await event.wait()


async def test_a_run_streams_the_answer_then_its_status_and_the_stored_thread(
    database: DatabaseSettings,
) -> None:
    chunk = retrieved()
    clock = FakeClock()
    thread_id = uuid.uuid4()
    message_id = uuid.uuid4()

    async with threads_on(
        database, fake_graph(replying(REPLY), FakeRetriever(chunk)), clock=clock
    ) as threads:
        run_id = await threads.start_run(
            thread_id, question_input(QUESTION, message_id=str(message_id))
        )
        events = await run_events(threads, thread_id)

    ((answer_id, *_),) = [
        row for row in await _stored_messages(database, thread_id) if row[1] == "answer"
    ]
    assert methods(events) == [
        "lifecycle:running",
        "values",
        "messages:message-start",
        "messages:content-block-start",
        *["messages:content-block-delta"] * 9,
        "messages:content-block-finish",
        "messages:message-finish",
        "custom",
        "values",
        "lifecycle:completed",
    ]
    assert [event["seq"] for event in events] == list(range(len(events)))
    assert events[0]["event_id"] == f"synth:{run_id}:0"
    assert events[1]["event_id"] == f"{run_id}:1"
    assert {event["params"]["timestamp"] for event in events} == {int(clock.now.timestamp() * 1000)}
    assert events[0]["params"]["data"] == {"event": "running", "graph_name": "two-step-rag"}
    started = events[1]["params"]["data"]
    assert [(m["type"], m["id"], m["content"]) for m in started["messages"]] == [
        ("human", str(message_id), QUESTION)
    ]
    assert events[2]["params"]["data"] == {
        "event": "message-start",
        "role": "ai",
        "id": str(answer_id),
    }
    assert streamed_text(events) == REPLY
    assert _data(events, "custom") == [
        {
            "name": "answer",
            "payload": {
                "message_id": str(answer_id),
                "status": "supported",
                "model_name": MODEL_NAME,
                "citations": [
                    {
                        "marker": 1,
                        "chunk_id": str(chunk.chunk_id),
                        "document_id": str(chunk.document_id),
                        "title": chunk.title,
                        "heading_path": chunk.heading_path,
                        "excerpt": chunk.content,
                        "document_deleted_at": None,
                    }
                ],
            },
        }
    ]
    stored = events[-2]["params"]["data"]
    assert [(m["type"], m["id"], m["content"]) for m in stored["messages"]] == [
        ("human", str(message_id), QUESTION),
        ("ai", str(answer_id), REPLY),
    ]
    assert stored["messages"][1]["response_metadata"] == {"model_name": MODEL_NAME}
    assert stored["answers"][str(answer_id)]["status"] == "supported"
    assert await _stored_messages(database, thread_id) == [
        (message_id, "question", QUESTION, None),
        (answer_id, "answer", REPLY, "supported"),
    ]
    assert await _runs(database, thread_id) == [(run_id, "completed", None)]


async def test_a_traced_run_names_its_conversation_question_and_answer(
    database: DatabaseSettings,
) -> None:
    session = RecordingSession()
    client = Client(
        api_url="http://langsmith.test", api_key="test", session=session, auto_batch_tracing=False
    )
    thread_id = uuid.uuid4()
    message_id = uuid.uuid4()

    async with threads_on(
        database, fake_graph(replying(REPLY), FakeRetriever(retrieved())), tracing_client=client
    ) as threads:
        await threads.start_run(thread_id, question_input(QUESTION, message_id=str(message_id)))
        await run_events(threads, thread_id)
    client.flush()

    ((answer_id, *_),) = [
        row for row in await _stored_messages(database, thread_id) if row[1] == "answer"
    ]
    labels = {
        "thread_id": str(thread_id),
        "question_id": str(message_id),
        "answer_id": str(answer_id),
    }
    created = {body["name"]: body["extra"]["metadata"] for body in session.bodies if "name" in body}
    assert {"two-step-rag", "retrieve", "generate"} <= created.keys()
    assert all(metadata.items() >= labels.items() for metadata in created.values())


async def test_an_answer_that_no_model_wrote_is_streamed_as_a_message(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()

    async with threads_on(database, fake_graph(replying(), FakeRetriever())) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        events = await run_events(threads, thread_id)

    assert streamed_text(events) == NOT_FOUND_MESSAGE
    (payload,) = [data["payload"] for data in _data(events, "custom")]
    assert payload["status"] == "not_found"
    assert payload["model_name"] is None
    assert methods(events)[-3:] == ["custom", "values", "lifecycle:completed"]


async def test_a_follow_up_continues_the_sequence_and_replaces_the_earlier_run(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    model = replying(REPLY, "When does the office open on Saturdays?", SATURDAY_REPLY)
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with threads_on(database, graph) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        first = await run_events(threads, thread_id)
        second_run = await threads.start_run(thread_id, question_input("And on Saturdays?"))
        second = await run_events(threads, thread_id, since=first[-1]["seq"])

    assert second[0]["seq"] == first[-1]["seq"] + 1
    assert streamed_text(second) == SATURDAY_REPLY
    started = second[1]["params"]["data"]["messages"]
    assert [m["content"] for m in started] == [QUESTION, REPLY, "And on Saturdays?"]
    assert REPLY in model.prompts[1][-1].text
    assert await _runs(database, thread_id) == [(second_run, "completed", None)]
    stored_events = await execute(database, "SELECT min(seq) FROM stream_events")
    assert stored_events == [(second[0]["seq"],)]


async def test_a_message_id_already_used_is_replaced(database: DatabaseSettings) -> None:
    first_thread, second_thread = uuid.uuid4(), uuid.uuid4()
    message_id = str(uuid.uuid4())
    graph = fake_graph(replying(REPLY, REPLY), FakeRetriever(retrieved()))

    async with threads_on(database, graph) as threads:
        await threads.start_run(first_thread, question_input(QUESTION, message_id=message_id))
        await run_events(threads, first_thread)
        await threads.start_run(second_thread, question_input(QUESTION, message_id=message_id))
        await run_events(threads, second_thread)

    ((question_id, *_), _answer) = await _stored_messages(database, second_thread)
    assert str(question_id) != message_id


@pytest.mark.parametrize(
    "run_input",
    [
        question_input("   "),
        question_input("x" * (MAX_QUESTION_LENGTH + 1)),
        {"messages": []},
    ],
)
async def test_an_invalid_question_starts_nothing(
    database: DatabaseSettings, run_input: dict[str, Any]
) -> None:
    thread_id = uuid.uuid4()

    async with threads_on(database, fake_graph(replying(), FakeRetriever())) as threads:
        with pytest.raises(InvalidQuestionError):
            await threads.start_run(thread_id, run_input)

        assert await threads.state(thread_id) is None


async def test_the_state_tells_whether_a_question_is_being_answered(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    clock = FakeClock()
    model = GatedChatModel(reply=REPLY)

    async with threads_on(
        database, fake_graph(model, FakeRetriever(retrieved())), clock=clock
    ) as threads:
        run_id = await threads.start_run(thread_id, question_input(QUESTION))
        started_at = clock.now
        await _wait(model.started)
        running = await threads.state(thread_id)
        clock.advance(timedelta(seconds=5))
        model.gate.set()
        await run_events(threads, thread_id)
        idle = await threads.state(thread_id)

    assert running is not None
    assert idle is not None
    assert running["next"] == ["two-step-rag"]
    assert running["created_at"] == started_at.isoformat()
    assert running["checkpoint"] == {
        "thread_id": str(thread_id),
        "checkpoint_id": str(run_id),
        "checkpoint_ns": "",
    }
    assert [m["content"] for m in running["values"]["messages"]] == [QUESTION]
    assert idle["next"] == []
    assert idle["created_at"] == clock.now.isoformat()
    assert [m["content"] for m in idle["values"]["messages"]] == [QUESTION, REPLY]
    assert idle["tasks"] == []
    assert idle["metadata"] == {}
    assert idle["parent_checkpoint"] is None


async def test_a_thread_whose_answer_was_stored_without_a_run_has_a_state(
    database: DatabaseSettings,
) -> None:
    graph = fake_graph(replying(REPLY), FakeRetriever(retrieved()))

    async with conversations_on(database, graph) as conversations:
        conversation_id = (await conversations.ask(QUESTION)).conversation_id
    async with threads_on(database, graph) as threads:
        state = await threads.state(conversation_id)

    assert state is not None
    assert state["checkpoint"]["checkpoint_id"] is None
    assert state["created_at"] is None
    assert [m["content"] for m in state["values"]["messages"]] == [QUESTION, REPLY]


async def test_a_subscription_replays_after_its_cursor_and_filters_channels(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    graph = fake_graph(replying(REPLY), FakeRetriever(retrieved()))

    async with threads_on(database, graph) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        everything = await run_events(threads, thread_id)
        later = await run_events(threads, thread_id, since=everything[5]["seq"])
        lifecycle_and_answer = await run_events(
            threads,
            thread_id,
            subscription=Subscription(channels=frozenset({"lifecycle", ANSWER_CHANNEL})),
        )

    assert later == everything[6:]
    assert methods(lifecycle_and_answer) == ["lifecycle:running", "custom", "lifecycle:completed"]


async def test_a_failed_run_ends_with_a_message_for_the_user_and_stores_nothing(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    thread_id = uuid.uuid4()
    model = FailingChatModel(error=RuntimeError("model crashed"))
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with threads_on(database, graph) as threads:
        run_id = await threads.start_run(thread_id, question_input(QUESTION))
        events = await run_events(threads, thread_id)
        state = await threads.state(thread_id)

    assert methods(events) == ["lifecycle:running", "values", "lifecycle:failed"]
    assert events[-1]["params"]["data"]["error"] == FAILED_MESSAGE
    assert await _runs(database, thread_id) == [(run_id, "failed", FAILED_MESSAGE)]
    assert await _stored_messages(database, thread_id) == []
    assert state is not None
    assert state["next"] == []
    assert state["values"]["messages"] == []
    assert "question not answered" in caplog.text


class _SilentStream:
    """A graph stream with no event: the graph ends without an Answer."""

    def __aiter__(self) -> AsyncIterator[Mapping[str, Any]]:
        return self._events()

    async def _events(self) -> AsyncIterator[Mapping[str, Any]]:
        for event in ():
            yield event

    async def abort(self) -> None:
        """Nothing to stop."""


class _SilentGraph:
    async def astream_events(self, *_args: object, **_kwargs: object) -> _SilentStream:
        return _SilentStream()


async def test_a_graph_ending_without_an_answer_fails_the_run(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()

    async with threads_on(database, cast("RagGraph", _SilentGraph())) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        events = await run_events(threads, thread_id)

    assert events[-1]["params"]["data"]["error"] == FAILED_MESSAGE


class _StoreThatCannotFinish(RunStore):
    async def finish(self, *_args: object, **_kwargs: Any) -> None:  # noqa: ANN401 - any argument
        message = "database unavailable"
        raise OSError(message)


async def test_a_run_whose_end_cannot_be_stored_is_logged_and_frees_the_thread(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    thread_id = uuid.uuid4()
    model = GatedChatModel(reply=REPLY)
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with threads_on(database, graph, store=_StoreThatCannotFinish) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        await _wait(model.started)
        await threads.close()
        await threads.start_run(thread_id, question_input(QUESTION))

    assert "the end of a run was not stored" in caplog.text


def test_the_failure_message_of_a_question_error_is_its_own() -> None:
    assert failure_message(QuestionInProgressError()) == QuestionInProgressError().message


async def test_a_document_still_cited_keeps_its_fields_in_the_thread(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, status="indexed")
    chunk = retrieved(document_id=document_id, title="Guide")
    thread_id = uuid.uuid4()

    async with threads_on(database, fake_graph(replying(REPLY), FakeRetriever(chunk))) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        events = await run_events(threads, thread_id)

    (answer,) = events[-2]["params"]["data"]["answers"].values()
    assert answer["citations"] == [
        {
            "marker": 1,
            "chunk_id": str(chunk.chunk_id),
            "document_id": str(document_id),
            "title": "Guide",
            "heading_path": chunk.heading_path,
            "excerpt": chunk.content,
            "document_deleted_at": None,
        }
    ]


async def test_every_subscription_of_a_thread_receives_its_events(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    model = GatedChatModel(reply=REPLY)

    async with threads_on(database, fake_graph(model, FakeRetriever(retrieved()))) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        first = threads.subscribe(thread_id, Subscription())
        second = threads.subscribe(thread_id, Subscription())
        await anext(first)
        await anext(second)
        model.gate.set()
        from_first = await events_until_terminal(first)
        await first.aclose()
        from_second = await events_until_terminal(second)
        await second.aclose()

    assert from_first == from_second
    assert methods(from_first)[-1] == "lifecycle:completed"


class _RecordingStore(RunStore):
    """Records how each run ends."""

    endings: ClassVar[list[tuple[RunStatus, str | None]]] = []

    async def finish(self, run_id: uuid.UUID, **ending: Any) -> None:  # noqa: ANN401 - any argument
        self.endings.append((ending["status"], ending["error"]))
        await super().finish(run_id, **ending)


async def test_deleting_a_thread_stops_its_run_and_only_its_own(
    database: DatabaseSettings,
) -> None:
    deleted_id, other_id = uuid.uuid4(), uuid.uuid4()
    model = GatedChatModel(reply=REPLY)
    _RecordingStore.endings.clear()

    async with threads_on(
        database, fake_graph(model, FakeRetriever(retrieved())), store=_RecordingStore
    ) as threads:
        await threads.start_run(deleted_id, question_input(QUESTION))
        await threads.start_run(other_id, question_input(QUESTION))
        await _wait(model.started)
        subscription = threads.subscribe(deleted_id, Subscription())
        await anext(subscription)
        await threads.delete(deleted_id)
        async with asyncio.timeout(WAIT_SECONDS):
            rest = [event async for event in subscription]
        assert _RecordingStore.endings == [(RunStatus.FAILED, DELETED_MESSAGE)]
        model.gate.set()
        other = await run_events(threads, other_id)

    assert "lifecycle:completed" not in methods(rest)
    assert methods(other)[-1] == "lifecycle:completed"


async def test_a_deleted_thread_streams_nothing_and_is_not_answered(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()

    async with threads_on(database, fake_graph(replying(REPLY), FakeRetriever())) as threads:
        await threads.start_run(thread_id, question_input(QUESTION))
        await run_events(threads, thread_id)
        await threads.delete(thread_id)
        streamed = [event async for event in threads.subscribe(thread_id, Subscription())]
        with pytest.raises(ConversationDeletedError):
            await threads.start_run(thread_id, question_input(QUESTION))
        with pytest.raises(ConversationDeletedError):
            await threads.state(thread_id)

    assert streamed == []


async def test_a_run_cannot_start_once_its_conversation_is_deleted(
    database: DatabaseSettings,
) -> None:
    """The store refuses too, for a run that passed the first check just before the deletion."""
    thread_id = uuid.uuid4()
    await execute(
        database,
        "INSERT INTO conversations (id, title, deleted_at) VALUES (:id, '', now())",
        id=thread_id,
    )
    engine = create_async_engine(database.database_url)
    sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(engine)
    new = NewRun(
        id=uuid.uuid4(),
        conversation_id=thread_id,
        question=QUESTION,
        question_id=None,
        answer_id=uuid.uuid4(),
        started_at=FakeClock()(),
    )

    try:
        with pytest.raises(ConversationDeletedError):
            await RunStore(sessions).start(new, is_live=lambda _: False, first_events=_no_events)
    finally:
        await engine.dispose()

    assert await execute(database, "SELECT count(*) FROM stream_runs") == [(0,)]


def _no_events(*_args: object) -> list[ProtocolEvent]:
    return []
