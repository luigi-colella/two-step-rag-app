"""Where the evidence of a question lies in its source files.

Evidence is quoted as plain text, as a reader sees the Markdown: link targets, HTML tags,
emphasis markers (`*`, `_`, backticks) and whitespace are ignored when it is matched, so a quote
may span a line break, a link or a list item boundary. The span returned covers the quoted
characters in the file as written.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from two_step_rag_app.evals.dataset import EvalQuestion

_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\n]*\)")
"""An inline link: its text is visible, its brackets and target are not."""

_TAG = re.compile(r"</?[A-Za-z][^>\n]*>")
"""An HTML tag, such as `<a href="...">` or `</a>`."""

_MARKUP = frozenset("*_`")


@dataclass(frozen=True)
class EvidenceSpan:
    """A quote found in a source file: `content[start:end]` covers it."""

    source: str
    start: int
    end: int


def _hidden(text: str) -> set[int]:
    hidden: set[int] = set()
    for match in _LINK.finditer(text):
        hidden.add(match.start())
        hidden.update(range(match.end(1), match.end()))
    for match in _TAG.finditer(text):
        hidden.update(range(match.start(), match.end()))
    return hidden


def _visible(text: str) -> list[int]:
    """Indexes of the characters of `text` that a quote must match."""
    hidden = _hidden(text)
    return [
        index
        for index, character in enumerate(text)
        if index not in hidden and not character.isspace() and character not in _MARKUP
    ]


def locate_evidence(content: str, quote: str) -> tuple[int, int] | None:
    """Return the first span of `content` that reads as `quote`; `None` if there is none."""
    positions = _visible(content)
    squeezed = "".join(content[index] for index in positions)
    needle = "".join(quote[index] for index in _visible(quote))
    found = squeezed.find(needle) if needle else -1
    if found < 0:
        return None
    return positions[found], positions[found + len(needle) - 1] + 1


def evidence_spans(question: EvalQuestion, sources: Mapping[str, str]) -> list[EvidenceSpan | None]:
    """Locate each quote of `question` in its sources (by file name); `None` when not found."""

    def first(quote: str) -> EvidenceSpan | None:
        for source in question.sources:
            span = locate_evidence(sources.get(source, ""), quote)
            if span is not None:
                return EvidenceSpan(source, *span)
        return None

    return [first(quote) for quote in question.evidence]


def missing_evidence(questions: Iterable[EvalQuestion], sources: Mapping[str, str]) -> list[str]:
    """Describe every answerable question without evidence, and every quote not found."""
    problems: list[str] = []
    for question in questions:
        if question.answerable and not question.evidence:
            problems.append(f"{question.id}: no evidence")
        spans = evidence_spans(question, sources)
        problems += [
            f"{question.id}: not in its sources: {quote!r}"
            for quote, span in zip(question.evidence, spans, strict=True)
            if span is None
        ]
    return problems
