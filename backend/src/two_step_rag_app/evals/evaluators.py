"""What each Answer is scored on: deterministic checks and LLM judges (ADR-0026).

Every evaluator returns pass or fail for one metric, or nothing when the metric does not apply
to the Answer (groundedness of an Abstention, for example). Each one takes the example's inputs
(`question`), the pipeline's outputs (see `Pipeline.answer`) and the reference outputs
(`answer`, `sources`), as LangSmith passes them.

An evaluator that raises (a judge over its quota, for example) is recorded in
`Evaluators.errors`, so that a run with missing scores is not reported as complete.
"""

import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from functools import wraps
from typing import Any, cast

from langchain_core.language_models import BaseChatModel
from openevals.llm import create_async_llm_as_judge  # pyright: ignore[reportUnknownVariableType] - untyped dict parameters
from openevals.prompts import (
    CORRECTNESS_PROMPT,
    RAG_GROUNDEDNESS_PROMPT,
    RAG_HELPFULNESS_PROMPT,
    RAG_RETRIEVAL_RELEVANCE_PROMPT,
)

from two_step_rag_app.db.models import AnswerStatus
from two_step_rag_app.rag.citations import MARKERS

type Score = dict[str, Any]
"""A LangSmith evaluation result: `{"key": ..., "score": ...}`, or `{"results": []}`."""

type Evaluator = Callable[[dict[str, Any], dict[str, Any], dict[str, Any]], Awaitable[Score]]

NOT_APPLICABLE: Score = {"results": []}
"""An evaluator's result when its metric does not apply to the Answer."""


class MetricKind(StrEnum):
    """How a metric is measured."""

    DETERMINISTIC = "deterministic"
    JUDGE = "LLM judge"


@dataclass(frozen=True)
class Metric:
    """A score of the report: the share of the Answers it applies to that pass it."""

    key: str
    title: str
    kind: MetricKind
    description: str


METRICS = (
    Metric(
        "correct_abstention",
        "Correct abstention",
        MetricKind.DETERMINISTIC,
        "Not found exactly when the corpus does not answer the question.",
    ),
    Metric(
        "citation_validity",
        "Citation validity",
        MetricKind.DETERMINISTIC,
        "Answers (not Abstentions) that cite at least one source and only given sources.",
    ),
    Metric(
        "retrieval_hit",
        "Retrieval hit",
        MetricKind.DETERMINISTIC,
        "Answerable questions with a retrieved Chunk from a file that answers them.",
    ),
    Metric(
        "expected_source_cited",
        "Expected source cited",
        MetricKind.DETERMINISTIC,
        "Answerable questions whose Answer cites a file that answers them.",
    ),
    Metric(
        "english_answer",
        "Answer in English",
        MetricKind.DETERMINISTIC,
        "Answers of at least 8 words written in English, the language of the questions.",
    ),
    Metric(
        "correctness",
        "Correctness",
        MetricKind.JUDGE,
        "The Answer agrees with the reference answer (an Abstention for unanswerable questions).",
    ),
    Metric(
        "groundedness",
        "Groundedness",
        MetricKind.JUDGE,
        "Every claim of the Answer is supported by the retrieved Chunks.",
    ),
    Metric(
        "helpfulness",
        "Helpfulness",
        MetricKind.JUDGE,
        "The Answer addresses the question.",
    ),
    Metric(
        "retrieval_relevance",
        "Retrieval relevance",
        MetricKind.JUDGE,
        "The retrieved Chunks are relevant to the question.",
    ),
)

ENGLISH_WORDS = frozenset(
    [
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "is",
        "are",
        "was",
        "be",
        "it",
        "this",
        "that",
        "as",
        "by",
        "from",
        "at",
        "not",
        "can",
        "you",
        "your",
        "their",
        "they",
        "have",
        "has",
        "if",
        "when",
        "which",
        "who",
    ]
)
"""Frequent English function words: they make up a large share of any English prose."""

ENGLISH_MIN_WORDS = 8
"""Answers shorter than this are too short to tell their language."""

ENGLISH_MIN_SHARE = 0.15
"""Share of `ENGLISH_WORDS` above which an Answer counts as English."""


def english_share(text: str) -> float | None:
    """Return the share of English function words in `text`; `None` if it is too short."""
    words = re.findall(r"[^\W\d_]+", MARKERS.sub(" ", text).casefold())
    if len(words) < ENGLISH_MIN_WORDS:
        return None
    return sum(word in ENGLISH_WORDS for word in words) / len(words)


def _score(key: str, *, passed: bool) -> Score:
    return {"key": key, "score": passed}


def _abstained(outputs: dict[str, Any]) -> bool:
    return outputs["status"] == AnswerStatus.NOT_FOUND


def _sources(items: Iterable[dict[str, Any]]) -> set[str]:
    return {item["source"] for item in items}


async def correct_abstention(
    inputs: dict[str, Any],  # noqa: ARG001 - LangSmith passes evaluators these three arguments
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
) -> Score:
    """Pass when the Answer is Not found exactly when the question has no source."""
    expected = not reference_outputs["sources"]
    return _score("correct_abstention", passed=_abstained(outputs) == expected)


async def citation_validity(
    inputs: dict[str, Any],  # noqa: ARG001 - LangSmith passes evaluators these three arguments
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],  # noqa: ARG001
) -> Score:
    """Pass when an Answer is Supported: it cites at least one source and only given ones."""
    if _abstained(outputs):
        return NOT_APPLICABLE
    return _score("citation_validity", passed=outputs["status"] == AnswerStatus.SUPPORTED)


async def retrieval_hit(
    inputs: dict[str, Any],  # noqa: ARG001 - LangSmith passes evaluators these three arguments
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
) -> Score:
    """Pass when a retrieved Chunk comes from a file that answers the question."""
    expected = set(reference_outputs["sources"])
    if not expected:
        return NOT_APPLICABLE
    return _score("retrieval_hit", passed=bool(_sources(outputs["retrieved"]) & expected))


async def expected_source_cited(
    inputs: dict[str, Any],  # noqa: ARG001 - LangSmith passes evaluators these three arguments
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
) -> Score:
    """Pass when the Answer cites a file that answers the question."""
    expected = set(reference_outputs["sources"])
    if not expected:
        return NOT_APPLICABLE
    return _score("expected_source_cited", passed=bool(_sources(outputs["citations"]) & expected))


async def english_answer(
    inputs: dict[str, Any],  # noqa: ARG001 - LangSmith passes evaluators these three arguments
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],  # noqa: ARG001
) -> Score:
    """Pass when an Answer long enough to tell is written in English."""
    share = None if _abstained(outputs) else english_share(outputs["answer"])
    if share is None:
        return NOT_APPLICABLE
    return _score("english_answer", passed=share >= ENGLISH_MIN_SHARE)


def _context(outputs: dict[str, Any]) -> str:
    """Write the retrieved Chunks as the judges read them."""
    return "\n\n".join(
        f"[{item['source']}: {item['heading_path']}]\n{item['content']}"
        for item in outputs["retrieved"]
    )


type _Judge = Callable[..., Awaitable[Any]]


class Evaluators:
    """The evaluators of a run, with the LLM judges of `judge`."""

    def __init__(self, judge: BaseChatModel) -> None:
        """Judge with `judge`, a model other than the pipeline's (ADR-0026)."""
        self.errors: list[str] = []

        def make(prompt: str, key: str) -> _Judge:
            return cast(
                "_Judge", create_async_llm_as_judge(prompt=prompt, judge=judge, feedback_key=key)
            )

        self._correctness = make(CORRECTNESS_PROMPT, "correctness")
        self._groundedness = make(RAG_GROUNDEDNESS_PROMPT, "groundedness")
        self._helpfulness = make(RAG_HELPFULNESS_PROMPT, "helpfulness")
        self._retrieval_relevance = make(RAG_RETRIEVAL_RELEVANCE_PROMPT, "retrieval_relevance")

    async def correctness(
        self,
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any],
    ) -> Score:
        """Judge whether the Answer agrees with the reference answer."""
        return await self._correctness(
            inputs=inputs["question"],
            outputs=outputs["answer"],
            reference_outputs=reference_outputs["answer"],
        )

    async def groundedness(
        self,
        inputs: dict[str, Any],  # noqa: ARG002 - LangSmith passes evaluators these three arguments
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any],  # noqa: ARG002
    ) -> Score:
        """Judge whether the retrieved Chunks support the Answer; not for Abstentions."""
        if _abstained(outputs):
            return NOT_APPLICABLE
        return await self._groundedness(context=_context(outputs), outputs=outputs["answer"])

    async def helpfulness(
        self,
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any],  # noqa: ARG002 - LangSmith passes these three arguments
    ) -> Score:
        """Judge whether the Answer addresses the question; not for Abstentions."""
        if _abstained(outputs):
            return NOT_APPLICABLE
        return await self._helpfulness(inputs=inputs["question"], outputs=outputs["answer"])

    async def retrieval_relevance(
        self,
        inputs: dict[str, Any],
        outputs: dict[str, Any],
        reference_outputs: dict[str, Any],  # noqa: ARG002 - LangSmith passes these three arguments
    ) -> Score:
        """Judge whether the retrieved Chunks are relevant; not when nothing was retrieved."""
        if not outputs["retrieved"]:
            return NOT_APPLICABLE
        return await self._retrieval_relevance(inputs=inputs["question"], context=_context(outputs))

    def _recording_errors(self, evaluator: Evaluator) -> Evaluator:
        """Wrap `evaluator` so that an exception is also recorded in `errors`."""

        @wraps(evaluator)
        async def evaluate(
            inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any]
        ) -> Score:
            try:
                return await evaluator(inputs, outputs, reference_outputs)
            except Exception as error:
                self.errors.append(f"{evaluator.__name__}: {error!r}")
                raise

        return evaluate

    def all(self) -> list[Evaluator]:
        """Every evaluator, in the order of `METRICS`."""
        evaluators: list[Evaluator] = [
            correct_abstention,
            citation_validity,
            retrieval_hit,
            expected_source_cited,
            english_answer,
            self.correctness,
            self.groundedness,
            self.helpfulness,
            self.retrieval_relevance,
        ]
        return [self._recording_errors(evaluator) for evaluator in evaluators]
