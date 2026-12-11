"""FM-54: an Answer takes too long: its run fails with a message and the thread is free again."""

import uuid

from rag_fakes import FakeRetriever, GatedChatModel, fake_graph, retrieved
from streams import question_input, run_events, threads_on

from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.streaming.threads import TIMEOUT_MESSAGE


async def test_a_slow_answer_fails_and_the_next_question_can_be_asked(
    database: DatabaseSettings,
) -> None:
    thread_id = uuid.uuid4()
    model = GatedChatModel(reply="It opens at 9:00 [1].")
    graph = fake_graph(model, FakeRetriever(retrieved()))

    async with threads_on(database, graph, timeout_seconds=0.5) as threads:
        await threads.start_run(thread_id, question_input("When does it open?"))
        events = await run_events(threads, thread_id)
        model.gate.set()
        second = await threads.start_run(thread_id, question_input("When does it open?"))

    assert events[-1]["params"]["data"] == {
        "event": "failed",
        "graph_name": "two-step-rag",
        "error": TIMEOUT_MESSAGE,
    }
    assert isinstance(second, uuid.UUID)
