"""Evidence is found in its sources as a reader sees them, whatever the Markdown around it."""

import pytest
from evals_fakes import OFFICE_HOURS, UNANSWERABLE

from two_step_rag_app.evals.evidence import (
    EvidenceSpan,
    evidence_spans,
    locate_evidence,
    missing_evidence,
)

GUIDE = """\
# Office

The office opens at **nine** every
weekday, see the [opening hours](https://example.com/hours).

* Closed on <a href="/holidays">public holidays</a>
* Use `SECURITY.md` for reports
"""


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("The office opens at nine every weekday", "The office opens at **nine** every\nweekday"),
        ("see the opening hours.", "see the [opening hours](https://example.com/hours)."),
        (
            "Closed on public holidays Use SECURITY.md",
            'Closed on <a href="/holidays">public holidays</a>\n* Use `SECURITY.md',
        ),
    ],
)
def test_a_quote_is_found_across_markup_and_line_breaks(quote: str, expected: str) -> None:
    span = locate_evidence(GUIDE, quote)

    assert span is not None
    assert GUIDE[span[0] : span[1]] == expected


@pytest.mark.parametrize("quote", ["The office opens at ten", "", "  **  "])
def test_a_quote_that_is_not_in_the_text_is_not_found(quote: str) -> None:
    assert locate_evidence(GUIDE, quote) is None


def test_each_quote_is_looked_for_in_every_source_in_order() -> None:
    question = OFFICE_HOURS.model_copy(
        update={
            "sources": ("missing.md", "guide.md", "other.md"),
            "evidence": ("opens at nine", "Other text.", "Not anywhere."),
        }
    )
    sources = {"guide.md": GUIDE, "other.md": "Other text.\n"}

    spans = evidence_spans(question, sources)

    assert spans[0] is not None
    assert spans[0].source == "guide.md"
    assert spans[1] == EvidenceSpan("other.md", 0, len("Other text."))
    assert spans[2] is None


def test_missing_evidence_names_each_question_and_quote() -> None:
    without = OFFICE_HOURS.model_copy(update={"id": "without", "evidence": ()})
    wrong = OFFICE_HOURS.model_copy(update={"id": "wrong", "evidence": ("opens at nine", "At ten")})

    problems = missing_evidence((without, wrong, UNANSWERABLE), {"guide.md": GUIDE})

    assert problems == ["without: no evidence", "wrong: not in its sources: 'At ten'"]
