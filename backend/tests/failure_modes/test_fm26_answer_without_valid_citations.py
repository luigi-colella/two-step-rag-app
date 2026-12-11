"""FM-26: an Answer without citations, or citing a Chunk not retrieved, is "Unsupported"."""

import pytest
from fakes import execute
from rag_fakes import FakeRetriever, conversations_on, fake_graph, replying, retrieved

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize(
    "reply",
    [
        "The office opens at 9:00.",
        "The office opens at 9:00 [2].",
        "The office opens at 9:00 [1], says the handbook [4].",
    ],
)
async def test_an_answer_without_valid_citations_is_stored_unsupported(
    database: DatabaseSettings, reply: str
) -> None:
    graph = fake_graph(replying(reply), FakeRetriever(retrieved()))

    async with conversations_on(database, graph) as conversations:
        answered = await conversations.ask("When does the office open?")

    assert await execute(
        database,
        "SELECT content, answer_status FROM messages WHERE id = :id",
        id=answered.answer_id,
    ) == [(reply, "unsupported")]
