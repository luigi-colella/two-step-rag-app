"""Citation validation and the Answer Status (ADR-0008).

An Answer cites the numbered sources of its prompt with markers such as `[1]`, `[1][3]` or
`[1, 3]`. Its status follows from the markers alone:

* **Not found** when the model replied with the abstention message (or nothing passed the
  retrieval cutoff, which never reaches the model);
* **Supported** when it has at least one marker and every marker numbers a source;
* **Unsupported** otherwise: no marker, or a marker that numbers no source.
"""

import re
from dataclasses import dataclass

from base_langchain_rag.db.models import AnswerStatus

NOT_FOUND_MESSAGE = "Not found in your documents."
"""The Abstention: the whole Answer when the documents do not contain the answer."""

MARKERS = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
"""A citation marker: one or more source numbers in square brackets."""


@dataclass(frozen=True)
class CitationCheck:
    """The status of an Answer and the source numbers it validly cites, in order of use."""

    status: AnswerStatus
    markers: tuple[int, ...]


def is_abstention(answer: str) -> bool:
    """Tell whether the answer is the abstention message, ignoring case and a final period."""
    return answer.strip().rstrip(".").casefold() == NOT_FOUND_MESSAGE.rstrip(".").casefold()


def cited_markers(answer: str) -> list[int]:
    """Every source number cited by `answer`, once each, in order of first use."""
    numbers = (int(number) for match in MARKERS.finditer(answer) for number in match[1].split(","))
    return list(dict.fromkeys(numbers))


def check_citations(answer: str, source_count: int) -> CitationCheck:
    """Give the Answer Status of `answer`, written from `source_count` numbered sources."""
    if is_abstention(answer):
        return CitationCheck(AnswerStatus.NOT_FOUND, ())
    markers = cited_markers(answer)
    valid = tuple(marker for marker in markers if 1 <= marker <= source_count)
    supported = bool(markers) and len(valid) == len(markers)
    return CitationCheck(AnswerStatus.SUPPORTED if supported else AnswerStatus.UNSUPPORTED, valid)
