"""Each evaluator scores the Answers its metric applies to, and skips the others."""

from typing import Any

import pytest
from evals_fakes import FakeJudge

from two_step_rag_app.evals.evaluators import (
    METRICS,
    NOT_APPLICABLE,
    Evaluators,
    citation_validity,
    correct_abstention,
    english_answer,
    english_share,
    expected_source_cited,
    retrieval_hit,
)

QUESTION = {"question": "When does the office open?"}
ANSWERABLE: dict[str, Any] = {"answer": "At nine.", "sources": ["guide.md"]}
UNANSWERABLE: dict[str, Any] = {"answer": "Not found in your documents.", "sources": []}

ENGLISH = "The office opens at nine in the morning, and it is closed on Sundays [1]."
FRENCH = "Le bureau ouvre à neuf heures du matin, et il est fermé le dimanche [1]."


def chunk(source: str = "guide.md") -> dict[str, str]:
    return {"source": source, "heading_path": "Office", "content": "The office opens at nine."}


def outputs(
    status: str = "supported",
    answer: str = ENGLISH,
    *,
    cited: tuple[str, ...] = ("guide.md",),
    retrieved: tuple[str, ...] = ("guide.md",),
) -> dict[str, Any]:
    return {
        "answer": answer,
        "status": status,
        "model_name": "fake-model",
        "citations": [{"marker": n + 1, **chunk(source)} for n, source in enumerate(cited)],
        "retrieved": [chunk(source) for source in retrieved],
    }


ABSTENTION = outputs("not_found", "Not found in your documents.", cited=(), retrieved=())


@pytest.mark.parametrize(
    ("answer", "reference", "passed"),
    [
        (outputs(), ANSWERABLE, True),
        (ABSTENTION, UNANSWERABLE, True),
        (ABSTENTION, ANSWERABLE, False),
        (outputs("unsupported"), UNANSWERABLE, False),
    ],
)
async def test_correct_abstention_is_not_found_exactly_without_sources(
    answer: dict[str, Any], reference: dict[str, Any], *, passed: bool
) -> None:
    score = await correct_abstention(QUESTION, answer, reference)

    assert score == {"key": "correct_abstention", "score": passed}


async def test_citation_validity_is_a_supported_answer() -> None:
    assert await citation_validity(QUESTION, outputs(), ANSWERABLE) == {
        "key": "citation_validity",
        "score": True,
    }
    assert (await citation_validity(QUESTION, outputs("unsupported"), ANSWERABLE))["score"] is False
    assert await citation_validity(QUESTION, ABSTENTION, ANSWERABLE) == NOT_APPLICABLE


async def test_retrieval_hit_needs_a_chunk_of_an_expected_file() -> None:
    assert (await retrieval_hit(QUESTION, outputs(), ANSWERABLE))["score"] is True
    missed = outputs(retrieved=("other.md",))
    assert (await retrieval_hit(QUESTION, missed, ANSWERABLE))["score"] is False
    assert (await retrieval_hit(QUESTION, ABSTENTION, ANSWERABLE))["score"] is False
    assert await retrieval_hit(QUESTION, outputs(), UNANSWERABLE) == NOT_APPLICABLE


async def test_expected_source_cited_needs_a_citation_of_an_expected_file() -> None:
    assert (await expected_source_cited(QUESTION, outputs(), ANSWERABLE))["score"] is True
    elsewhere = outputs(cited=("other.md",))
    assert (await expected_source_cited(QUESTION, elsewhere, ANSWERABLE))["score"] is False
    assert (await expected_source_cited(QUESTION, ABSTENTION, ANSWERABLE))["score"] is False
    assert await expected_source_cited(QUESTION, outputs(), UNANSWERABLE) == NOT_APPLICABLE


def test_english_prose_has_many_english_function_words() -> None:
    english, french = english_share(ENGLISH), english_share(FRENCH)

    assert english is not None
    assert english > 0.3
    assert french is not None
    assert french < 0.1
    assert english_share("At nine [1].") is None


async def test_an_answer_in_another_language_fails_the_english_check() -> None:
    assert (await english_answer(QUESTION, outputs(), ANSWERABLE))["score"] is True
    assert (await english_answer(QUESTION, outputs(answer=FRENCH), ANSWERABLE))["score"] is False
    short = outputs(answer="At nine [1].")
    assert await english_answer(QUESTION, short, ANSWERABLE) == NOT_APPLICABLE
    assert await english_answer(QUESTION, ABSTENTION, UNANSWERABLE) == NOT_APPLICABLE


async def test_correctness_shows_the_judge_the_question_answer_and_reference() -> None:
    judge = FakeJudge(verdict=False)

    score = await Evaluators(judge).correctness(QUESTION, outputs(), ANSWERABLE)

    assert score["key"] == "correctness"
    assert score["score"] is False
    assert score["comment"] == "Fake reasoning."
    assert QUESTION["question"] in judge.prompts[0]
    assert ENGLISH in judge.prompts[0]
    assert "At nine." in judge.prompts[0]


async def test_groundedness_and_helpfulness_judge_answers_but_not_abstentions() -> None:
    judge = FakeJudge()
    evaluators = Evaluators(judge)

    grounded = await evaluators.groundedness(QUESTION, outputs(), ANSWERABLE)
    helpful = await evaluators.helpfulness(QUESTION, outputs(), ANSWERABLE)

    assert (grounded["key"], grounded["score"]) == ("groundedness", True)
    assert (helpful["key"], helpful["score"]) == ("helpfulness", True)
    assert "[guide.md: Office]\nThe office opens at nine." in judge.prompts[0]
    assert await evaluators.groundedness(QUESTION, ABSTENTION, UNANSWERABLE) == NOT_APPLICABLE
    assert await evaluators.helpfulness(QUESTION, ABSTENTION, UNANSWERABLE) == NOT_APPLICABLE
    assert len(judge.prompts) == 2


async def test_retrieval_relevance_judges_only_when_something_was_retrieved() -> None:
    judge = FakeJudge()
    evaluators = Evaluators(judge)

    relevant = await evaluators.retrieval_relevance(QUESTION, outputs(), ANSWERABLE)
    nothing = await evaluators.retrieval_relevance(QUESTION, ABSTENTION, UNANSWERABLE)

    assert (relevant["key"], relevant["score"]) == ("retrieval_relevance", True)
    assert "The office opens at nine." in judge.prompts[0]
    assert nothing == NOT_APPLICABLE


async def test_every_metric_has_one_evaluator_in_the_same_order() -> None:
    judge = FakeJudge()

    results = [
        await evaluate(QUESTION, outputs(), ANSWERABLE) for evaluate in Evaluators(judge).all()
    ]

    assert [result["key"] for result in results] == [metric.key for metric in METRICS]


async def test_an_evaluator_that_raises_is_recorded_as_an_error() -> None:
    evaluators = Evaluators(FakeJudge(error=RuntimeError("quota exhausted")))
    correctness = evaluators.all()[5]

    with pytest.raises(RuntimeError, match="quota exhausted"):
        await correctness(QUESTION, outputs(), ANSWERABLE)

    assert correctness.__name__ == "correctness"
    assert evaluators.errors == ["correctness: RuntimeError('quota exhausted')"]
