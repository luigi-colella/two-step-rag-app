"""FM-56: the api stops while answering.

The run fails with a message to ask again, at shutdown or, after a crash, when the api starts;
the thread is not blocked.
"""

import asyncio
import logging
import uuid

import pytest
from fakes import execute
from pydantic import SecretStr
from rag_fakes import FakeRetriever, GatedChatModel, fake_graph, replying, retrieved
from streams import WAIT_SECONDS, methods, question_input, run_events, threads_on

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.threads import RESTARTED_MESSAGE


async def _runs(database: DatabaseSettings, thread_id: uuid.UUID) -> list[tuple[object, ...]]:
    rows = await execute(
        database,
        "SELECT id, status, error FROM stream_runs WHERE conversation_id = :id",
        id=thread_id,
    )
    return [tuple(row) for row in rows]


async def test_stopping_the_api_fails_the_running_answers(database: DatabaseSettings) -> None:
    thread_id = uuid.uuid4()
    model = GatedChatModel(reply="It opens at 9:00 [1].")

    async with threads_on(database, fake_graph(model, FakeRetriever(retrieved()))) as threads:
        run_id = await threads.start_run(thread_id, question_input("When?"))
        async with asyncio.timeout(WAIT_SECONDS):
            await model.started.wait()
        await threads.close()
        events = await run_events(threads, thread_id)

    assert events[-1]["params"]["data"]["error"] == RESTARTED_MESSAGE
    assert await _runs(database, thread_id) == [(run_id, "failed", RESTARTED_MESSAGE)]


async def _orphan_run(database: DatabaseSettings, thread_id: uuid.UUID) -> uuid.UUID:
    """Store a run left running by a process that crashed, with one event."""
    run_id = uuid.uuid4()
    await execute(
        database, "INSERT INTO conversations (id, title) VALUES (:id, 'Title')", id=thread_id
    )
    await execute(
        database,
        "INSERT INTO stream_runs (id, conversation_id, question, question_id, answer_id, "
        "started_at) VALUES (:id, :thread, 'Question?', :question, :answer, now())",
        id=run_id,
        thread=thread_id,
        question=uuid.uuid4(),
        answer=uuid.uuid4(),
    )
    await execute(
        database,
        "INSERT INTO stream_events (run_id, seq, event) VALUES (:id, 4, '{}'::jsonb)",
        id=run_id,
    )
    return run_id


async def test_runs_left_running_by_a_crash_fail_when_the_api_starts(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    run_id = await _orphan_run(database, thread_id)

    async with threads_on(database, fake_graph(replying(), FakeRetriever())) as threads:
        await threads.recover()
        events = await run_events(threads, thread_id, since=4)

    assert methods(events) == ["lifecycle:failed"]
    assert events[0]["seq"] == 5
    assert events[0]["params"]["data"]["error"] == RESTARTED_MESSAGE
    assert await _runs(database, thread_id) == [(run_id, "failed", RESTARTED_MESSAGE)]


async def test_a_run_left_running_by_a_crash_does_not_block_the_thread(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    await _orphan_run(database, thread_id)
    graph = fake_graph(replying("It opens at 9:00 [1]."), FakeRetriever(retrieved()))

    async with threads_on(database, graph) as threads:
        state = await threads.state(thread_id)
        await threads.start_run(thread_id, question_input("When?"))
        events = await run_events(threads, thread_id, since=4)

    assert state is not None
    assert state["next"] == []
    assert events[0]["seq"] == 5
    assert methods(events)[-1] == "lifecycle:completed"


async def test_a_start_without_a_database_is_logged_and_does_not_stop_the_api(
    caplog: pytest.LogCaptureFixture,
) -> None:
    unreachable = DatabaseSettings(
        postgres_host="127.0.0.1", postgres_port=1, postgres_password=SecretStr("unused")
    )

    with caplog.at_level(logging.WARNING):
        async with threads_on(unreachable, fake_graph(replying(), FakeRetriever())) as threads:
            await threads.recover()

    assert "runs left running were not failed" in caplog.text
