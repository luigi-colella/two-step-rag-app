"""The Answer Status follows from the Answer's citation markers alone (ADR-0008)."""

import pytest

from base_langchain_rag.db.models import AnswerStatus
from base_langchain_rag.rag.citations import (
    NOT_FOUND_MESSAGE,
    CitationCheck,
    check_citations,
    cited_markers,
    is_abstention,
)


@pytest.mark.parametrize(
    ("answer", "markers"),
    [
        ("No citation.", []),
        ("One [1].", [1]),
        ("Adjacent [1][3].", [1, 3]),
        ("Grouped [2, 1] and [1,4].", [2, 1, 4]),
        ("Repeated [2] and [2].", [2]),
        ("Not a marker: [a], [], [1a], [-1].", []),
    ],
)
def test_markers_are_read_once_each_in_order_of_first_use(answer: str, markers: list[int]) -> None:
    assert cited_markers(answer) == markers


@pytest.mark.parametrize(
    "answer",
    [NOT_FOUND_MESSAGE, "Not found in your documents", "  NOT FOUND IN YOUR DOCUMENTS.\n"],
)
def test_the_abstention_message_is_recognized_whatever_its_case_and_final_period(
    answer: str,
) -> None:
    assert is_abstention(answer)


def test_an_answer_that_only_mentions_the_abstention_is_not_one() -> None:
    assert not is_abstention("The guide says: Not found in your documents. [1]")


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Yes [1].", CitationCheck(AnswerStatus.SUPPORTED, (1,))),
        ("Yes [2][1].", CitationCheck(AnswerStatus.SUPPORTED, (2, 1))),
        ("Yes.", CitationCheck(AnswerStatus.UNSUPPORTED, ())),
        ("Yes [3].", CitationCheck(AnswerStatus.UNSUPPORTED, ())),
        ("Yes [0] [1].", CitationCheck(AnswerStatus.UNSUPPORTED, (1,))),
        ("Yes [1] [2] [3].", CitationCheck(AnswerStatus.UNSUPPORTED, (1, 2))),
        (NOT_FOUND_MESSAGE, CitationCheck(AnswerStatus.NOT_FOUND, ())),
    ],
)
def test_the_status_is_supported_only_when_every_marker_numbers_a_source(
    answer: str, expected: CitationCheck
) -> None:
    assert check_citations(answer, source_count=2) == expected
