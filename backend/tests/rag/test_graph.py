"""The RAG graph takes the same path for every Question and ends with an Answer Status."""

from typing import Any

from rag_fakes import MODEL_NAME, FakeRetriever, fake_graph, replying, retrieved

from base_langchain_rag.db.models import AnswerStatus
from base_langchain_rag.rag.citations import NOT_FOUND_MESSAGE
from base_langchain_rag.rag.graph import ANSWER_EVENT, CitedChunk, GraphAnswer, RagInput
from base_langchain_rag.rag.prompts import Turn

HOURS = retrieved("The office opens at 9:00.")
DAYS = retrieved("The office is closed on Sundays.", title="Calendar")
HISTORY = [Turn("When does the office open?", "At 9:00 [1].")]


def _first_question(question: str = "When does the office open?") -> RagInput:
    return {"question": question, "history": []}


async def _nodes(graph: Any, state: RagInput) -> list[str]:  # noqa: ANN401 - any compiled graph
    """Run the graph; return the nodes that ran, in order."""
    return [
        node
        for update in [u async for u in graph.astream(state, stream_mode="updates")]
        for node in update
    ]


async def test_a_first_question_is_retrieved_then_answered_with_one_model_call() -> None:
    model = replying("It opens at 9:00 [1].")
    retriever = FakeRetriever(HOURS)
    graph = fake_graph(model, retriever)

    nodes = await _nodes(graph, _first_question())

    assert nodes == ["retrieve", "generate"]
    assert retriever.queries == ["When does the office open?"]
    assert len(model.prompts) == 1


async def test_a_cited_answer_is_supported() -> None:
    graph = fake_graph(
        replying("It opens at 9:00 [1]. Sundays are off [2]."), FakeRetriever(HOURS, DAYS)
    )

    output = await graph.ainvoke(_first_question())

    assert output["answer"] == GraphAnswer(
        "It opens at 9:00 [1]. Sundays are off [2].",
        AnswerStatus.SUPPORTED,
        (CitedChunk(1, HOURS), CitedChunk(2, DAYS)),
        MODEL_NAME,
    )


async def test_a_follow_up_is_rewritten_before_retrieval_with_two_model_calls_at_most() -> None:
    model = replying("When is the office closed?", "On Sundays [1].")
    retriever = FakeRetriever(DAYS)
    graph = fake_graph(model, retriever)
    state: RagInput = {"question": "And when is it closed?", "history": HISTORY}

    nodes = await _nodes(graph, state)

    assert nodes == ["rewrite", "retrieve", "generate"]
    assert retriever.queries == ["When is the office closed?"]
    assert len(model.prompts) == 2
    rewrite_request = str(model.prompts[0][-1].content)
    assert "User: When does the office open?\nAssistant: At 9:00 [1]." in rewrite_request
    assert rewrite_request.endswith("Last question: And when is it closed?")
    assert str(model.prompts[1][-1].content).endswith("Question: When is the office closed?")


async def test_an_empty_rewrite_falls_back_to_the_question() -> None:
    retriever = FakeRetriever(DAYS)
    graph = fake_graph(replying("  ", "On Sundays [1]."), retriever)

    await graph.ainvoke({"question": "And when is it closed?", "history": HISTORY})

    assert retriever.queries == ["And when is it closed?"]


async def test_nothing_past_the_cutoff_is_not_found_without_calling_the_model() -> None:
    model = replying()
    graph = fake_graph(model, FakeRetriever())

    nodes = await _nodes(graph, _first_question())
    output = await graph.ainvoke(_first_question())

    assert nodes == ["retrieve", "abstain"]
    assert output["answer"] == GraphAnswer(NOT_FOUND_MESSAGE, AnswerStatus.NOT_FOUND, (), None)
    assert model.prompts == []


async def test_the_model_saying_the_documents_lack_the_answer_is_not_found() -> None:
    graph = fake_graph(replying("not found in your documents"), FakeRetriever(HOURS))

    output = await graph.ainvoke(_first_question("Who founded the company?"))

    assert output["answer"] == GraphAnswer(
        NOT_FOUND_MESSAGE, AnswerStatus.NOT_FOUND, (), MODEL_NAME
    )


async def test_an_answer_without_citations_is_unsupported() -> None:
    graph = fake_graph(replying("It opens at 9:00."), FakeRetriever(HOURS))

    output = await graph.ainvoke(_first_question())

    assert output["answer"].status is AnswerStatus.UNSUPPORTED
    assert output["answer"].citations == ()


async def test_an_answer_citing_a_source_not_retrieved_is_unsupported() -> None:
    graph = fake_graph(replying("It opens at 9:00 [1], or 8:00 [3]."), FakeRetriever(HOURS, DAYS))

    output = await graph.ainvoke(_first_question())

    assert output["answer"].status is AnswerStatus.UNSUPPORTED
    assert output["answer"].citations == (CitedChunk(1, HOURS),)


async def test_every_run_ends_with_one_answer_event_on_the_custom_channel() -> None:
    graph = fake_graph(replying("It opens at 9:00 [1]."), FakeRetriever(HOURS))

    events = [event async for event in graph.astream(_first_question(), stream_mode="custom")]

    assert events == [
        {
            "type": ANSWER_EVENT,
            "status": "supported",
            "model_name": MODEL_NAME,
            "citations": [
                {
                    "marker": 1,
                    "chunk_id": str(HOURS.chunk_id),
                    "document_id": str(HOURS.document_id),
                    "title": "Handbook",
                    "heading_path": "Handbook › Hours",  # noqa: RUF001 - the heading path separator
                    "excerpt": "The office opens at 9:00.",
                    "document_deleted_at": None,
                }
            ],
        }
    ]


async def test_a_not_found_run_also_ends_with_an_answer_event() -> None:
    graph = fake_graph(replying(), FakeRetriever())

    events = [event async for event in graph.astream(_first_question(), stream_mode="custom")]

    assert events == [
        {"type": ANSWER_EVENT, "status": "not_found", "model_name": None, "citations": []}
    ]


async def test_only_the_answer_streams_tokens_and_the_rewrite_does_not() -> None:
    graph = fake_graph(replying("When is it closed?", "On Sundays [1]."), FakeRetriever(DAYS))
    state: RagInput = {"question": "And when is it closed?", "history": HISTORY}

    streamed = [
        (metadata["langgraph_node"], chunk.content)
        async for chunk, metadata in graph.astream(state, stream_mode="messages")
    ]

    assert {node for node, _token in streamed} == {"generate"}
    assert "".join(token for _node, token in streamed) == "On Sundays [1]."
