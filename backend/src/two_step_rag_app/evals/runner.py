"""One evaluation run: every question through the pipeline, then every evaluator, with LangSmith.

`langsmith.aevaluate` runs the questions one at a time (judges and the pipeline share the API's
rate limits). With a LangSmith client the dataset is synced to LangSmith and the run is recorded
as an experiment; without one, the same examples are evaluated locally.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import wraps
from typing import Any, Protocol, cast

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langsmith import Client, aevaluate, tracing_context  # pyright: ignore[reportUnknownVariableType] - untyped dict parameters
from langsmith.schemas import Example
from sqlalchemy.ext.asyncio import AsyncEngine

from two_step_rag_app.db.models import AnswerStatus
from two_step_rag_app.evals.dataset import EvalDataset, EvalQuestion
from two_step_rag_app.evals.evaluators import Evaluators
from two_step_rag_app.evals.pipeline import Pipeline, index_corpus
from two_step_rag_app.evals.report import QuestionResult, RunReport
from two_step_rag_app.rag.retrieval import ChunkRetriever

DATASET_PREFIX = "two-step-rag-app"
"""Prefix of the LangSmith datasets and experiments of the evaluations."""

_EXAMPLE_NAMESPACE = uuid.UUID("5d0f6d7e-4f0e-4f6b-9a39-0d1b5a0d9a1e")
"""Namespace of the local example ids, derived from the dataset version and question ids."""


class EvaluationFailedError(Exception):
    """Some questions have no Answer or no scores: the run is incomplete and not reported."""


@dataclass(frozen=True)
class Models:
    """The models of a run and the names the report shows for them."""

    chat: BaseChatModel
    chat_name: str
    judge: BaseChatModel
    judge_name: str
    embeddings: Embeddings
    embeddings_name: str


@dataclass(frozen=True)
class RunInfo:
    """What the report says about the run besides its results."""

    day: date
    commit: str
    ref: str
    note: str
    min_similarity: float
    top_k: int


class DatasetClient(Protocol):
    """The part of `langsmith.Client` that creates datasets."""

    def has_dataset(self, *, dataset_name: str) -> bool:
        """Whether a dataset named `dataset_name` exists."""
        ...

    def create_dataset(self, dataset_name: str, *, description: str) -> Any:  # noqa: ANN401 - LangSmith's Dataset
        """Create an empty dataset."""
        ...

    def create_examples(self, *, dataset_name: str, examples: Sequence[dict[str, Any]]) -> Any:  # noqa: ANN401 - LangSmith's response
        """Add examples to the dataset named `dataset_name`."""
        ...


def dataset_name(dataset: EvalDataset) -> str:
    """Name the LangSmith dataset of these inputs: a new version gets a new dataset."""
    return f"{DATASET_PREFIX}-{dataset.version}"


def _inputs(question: EvalQuestion) -> dict[str, Any]:
    return {"question": question.question}


def _reference(question: EvalQuestion) -> dict[str, Any]:
    return {"answer": question.answer, "sources": list(question.sources)}


def sync_dataset(client: DatasetClient, dataset: EvalDataset) -> str:
    """Create the LangSmith dataset of `dataset` unless it exists; return its name.

    A dataset's name holds its version, so an existing one already has these examples.
    """
    name = dataset_name(dataset)
    if not client.has_dataset(dataset_name=name):
        client.create_dataset(name, description="Questions of the two-step-rag-app evaluations.")
        client.create_examples(
            dataset_name=name,
            examples=[
                {
                    "inputs": _inputs(question),
                    "outputs": _reference(question),
                    "metadata": {"id": question.id},
                }
                for question in dataset.questions
            ],
        )
    return name


def local_examples(dataset: EvalDataset) -> list[Example]:
    """Make the questions LangSmith examples that exist only in this process."""
    dataset_id = uuid.uuid5(_EXAMPLE_NAMESPACE, dataset.version)
    return [
        Example(
            id=uuid.uuid5(dataset_id, question.id),
            dataset_id=dataset_id,
            inputs=_inputs(question),
            outputs=_reference(question),
            metadata={"id": question.id},
        )
        for question in dataset.questions
    ]


def _untraced[**P, R](function: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Run `function` with tracing off.

    Without a client, LangSmith traces in its "local" mode, yet LangChain runs and openevals
    judges still try to upload their traces to the default endpoint.
    """

    @wraps(function)
    async def untraced(*args: P.args, **kwargs: P.kwargs) -> R:
        with tracing_context(enabled=False):
            return await function(*args, **kwargs)

    return untraced


def _result(
    question: EvalQuestion, outputs: dict[str, Any], scores: dict[str, bool]
) -> QuestionResult:
    return QuestionResult(
        id=question.id,
        question=question.question,
        answerable=question.answerable,
        reference=question.answer,
        answer=outputs["answer"],
        status=AnswerStatus(outputs["status"]),
        cited_sources=tuple(dict.fromkeys(citation["source"] for citation in outputs["citations"])),
        scores=scores,
    )


async def evaluate_pipeline(
    dataset: EvalDataset,
    models: Models,
    engine: AsyncEngine,
    info: RunInfo,
    *,
    client: Client | None,
) -> RunReport:
    """Index the corpus on `engine`, answer and score every question; return the report.

    Raise `EvaluationFailedError` if a question has no Answer or an evaluator failed.
    """
    file_names = await index_corpus(engine, models.embeddings, dataset.corpus)
    retriever = ChunkRetriever(
        engine, models.embeddings, min_similarity=info.min_similarity, top_k=info.top_k
    )
    pipeline = Pipeline(models.chat, models.chat_name, retriever, file_names)
    evaluators = Evaluators(models.judge)
    configuration = {
        "Chat model": models.chat_name,
        "Judge model": models.judge_name,
        "Embedding model": models.embeddings_name,
        "Retrieval cutoff": f"cosine similarity ≥ {info.min_similarity} or full-text match",
        "Chunks per question": f"at most {info.top_k}",
    }
    local = client is None
    results = await aevaluate(
        _untraced(pipeline.answer) if local else pipeline.answer,
        data=local_examples(dataset) if local else sync_dataset(client, dataset),
        evaluators=[_untraced(evaluator) if local else evaluator for evaluator in evaluators.all()],  # pyright: ignore[reportArgumentType] - LangSmith calls async evaluators by argument name; its types omit them
        experiment_prefix=f"{DATASET_PREFIX}-{info.commit[:7]}",
        description=info.note or None,
        metadata={**configuration, "commit": info.commit, "ref": info.ref},
        max_concurrency=0,
        client=client,
        upload_runs=not local,
    )
    by_id = {question.id: question for question in dataset.questions}
    answered: dict[str, QuestionResult] = {}
    async for row in results:
        question = by_id[row["example"].metadata["id"]]  # pyright: ignore[reportOptionalSubscript] - every example has metadata
        if row["run"].error is not None:
            evaluators.errors.append(f"{question.id}: {row['run'].error}")
            continue
        outputs = cast("dict[str, Any]", row["run"].outputs)  # pyright: ignore[reportUnknownMemberType] - untyped dict
        scores = {
            result.key: bool(result.score)
            for result in row["evaluation_results"].get("results", [])
            if result.score is not None
        }
        answered[question.id] = _result(question, outputs, scores)
    if evaluators.errors:
        raise EvaluationFailedError("; ".join(evaluators.errors))
    return RunReport(
        day=info.day,
        commit=info.commit,
        ref=info.ref,
        note=info.note,
        dataset_version=dataset.version,
        corpus_files=len(dataset.corpus),
        configuration=configuration,
        experiment_url=None if client is None else results.url,
        questions=tuple(answered[question.id] for question in dataset.questions),
    )
