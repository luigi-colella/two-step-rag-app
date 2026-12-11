"""The two-step RAG graph (ADR-0007): `rewrite` → `retrieve` → `generate`.

* `rewrite` runs only for follow-up Questions and turns them into a standalone query; it is
  tagged `nostream`, so its tokens never reach the user.
* `retrieve` runs hybrid search with the retrieval cutoff (ADR-0030). When no Chunk passes,
  `abstain` answers "Not found" without calling the model.
* `generate` answers from the retrieved Chunks with `[n]` citations; the Answer Status follows
  from the citations (ADR-0008).

Both `generate` and `abstain` end by writing an `answer` event on the custom stream channel,
with the status and the cited Chunks: the last event a streaming client receives (ADR-0017).
At most two LLM calls are made per Question.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, NotRequired, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.config import get_stream_writer
from langgraph.constants import TAG_NOSTREAM
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_langchain_rag.db.models import AnswerStatus
from base_langchain_rag.rag.citations import NOT_FOUND_MESSAGE, check_citations
from base_langchain_rag.rag.prompts import Turn, answer_prompt, rewrite_prompt
from base_langchain_rag.rag.retrieval import RetrievedChunk

type Retrieve = Callable[[str], Awaitable[list[RetrievedChunk]]]
"""Returns the Chunks that pass the retrieval cutoff for a query, best first."""

ANSWER_EVENT = "answer"
"""Type of the custom stream event that ends every run."""


@dataclass(frozen=True)
class CitedChunk:
    """A retrieved Chunk that the Answer cites with the marker `[marker]`."""

    marker: int
    chunk: RetrievedChunk


@dataclass(frozen=True)
class GraphAnswer:
    """The Answer to a Question: its text, status, Citations and the model that wrote it."""

    content: str
    status: AnswerStatus
    citations: tuple[CitedChunk, ...]
    model_name: str | None
    """`None` when no Chunk passed the retrieval cutoff and no model wrote the Answer."""

    def event(self) -> dict[str, Any]:
        """Write the final custom stream event: the status and every Citation, as JSON values."""
        return {
            "type": ANSWER_EVENT,
            "status": self.status.value,
            "model_name": self.model_name,
            "citations": [
                {
                    "marker": cited.marker,
                    "chunk_id": str(cited.chunk.chunk_id),
                    "document_id": str(cited.chunk.document_id),
                    "title": cited.chunk.title,
                    "heading_path": cited.chunk.heading_path,
                    "excerpt": cited.chunk.content,
                    "document_deleted_at": None,
                }
                for cited in self.citations
            ],
        }


class RagInput(TypedDict):
    """What a run starts from: the Question and the Conversation so far."""

    question: str
    history: list[Turn]
    """Earlier turns of the Conversation, oldest first; empty for a first Question."""


class RagOutput(TypedDict):
    """What a run ends with."""

    answer: GraphAnswer


class RagState(RagInput):
    """The state of one run: the Question, its context and, at the end, the Answer."""

    query: NotRequired[str]
    """The standalone query that `rewrite` wrote for a follow-up Question."""
    chunks: NotRequired[list[RetrievedChunk]]
    answer: NotRequired[GraphAnswer]


type RagGraph = CompiledStateGraph[RagInput, RagOutput]


def _query(state: RagState) -> str:
    return state.get("query", state["question"])


def _first_step(state: RagState) -> Literal["rewrite", "retrieve"]:
    return "rewrite" if state["history"] else "retrieve"


def _after_retrieve(state: RagState) -> Literal["generate", "abstain"]:
    return "generate" if state.get("chunks") else "abstain"


def _finish(answer: GraphAnswer) -> dict[str, GraphAnswer]:
    get_stream_writer()(answer.event())
    return {"answer": answer}


def build_rag_graph(chat_model: BaseChatModel, retrieve: Retrieve, *, model_name: str) -> RagGraph:
    """Compile the graph, answering with `chat_model` (named `model_name` to the user)."""
    rewriter = chat_model.with_config(tags=[TAG_NOSTREAM])

    async def rewrite(state: RagState) -> dict[str, str]:
        message = await rewriter.ainvoke(rewrite_prompt(state["question"], state["history"]))
        return {"query": message.text.strip() or state["question"]}

    async def retrieve_chunks(state: RagState) -> dict[str, list[RetrievedChunk]]:
        return {"chunks": await retrieve(_query(state))}

    def abstain(_state: RagState) -> dict[str, GraphAnswer]:
        return _finish(GraphAnswer(NOT_FOUND_MESSAGE, AnswerStatus.NOT_FOUND, (), None))

    async def generate(state: RagState) -> dict[str, GraphAnswer]:
        chunks = state.get("chunks", [])
        message = await chat_model.ainvoke(answer_prompt(_query(state), chunks))
        check = check_citations(message.text, len(chunks))
        content = NOT_FOUND_MESSAGE if check.status is AnswerStatus.NOT_FOUND else message.text
        citations = tuple(CitedChunk(marker, chunks[marker - 1]) for marker in check.markers)
        return _finish(GraphAnswer(content, check.status, citations, model_name))

    graph = StateGraph(RagState, input_schema=RagInput, output_schema=RagOutput)
    graph.add_node("rewrite", rewrite)
    graph.add_node("retrieve", retrieve_chunks)
    graph.add_node("generate", generate)
    graph.add_node("abstain", abstain)
    graph.add_conditional_edges(START, _first_step, ["rewrite", "retrieve"])
    graph.add_edge("rewrite", "retrieve")
    graph.add_conditional_edges("retrieve", _after_retrieve, ["generate", "abstain"])
    graph.add_edge("generate", END)
    graph.add_edge("abstain", END)
    return graph.compile(name="two-step-rag")
