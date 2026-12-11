"""Splitting a Document into Chunks with LangChain's Markdown splitters (ADR-0029).

`MarkdownHeaderTextSplitter` splits the text at every ATX heading and records the headings above
each section; `RecursiveCharacterTextSplitter` then cuts the sections longer than a Chunk. The
heading text leaves the Chunk's text and goes to its heading path.

Text with Markdown that the splitter does not handle yet is refused before splitting
(`markdown_support`). After splitting, the Chunks must hold every character of the text that is
not whitespace and not part of a heading, in order: a split that would lose, add or move text
(a case no rule foresaw) is refused too, naming the line where the text first differs.
"""

from collections.abc import Mapping
from itertools import zip_longest
from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from base_langchain_rag.ingestion.markdown_support import (
    UNREADABLE_TEXT,
    UnsupportedElement,
    UnsupportedMarkdownError,
    find_unsupported,
    heading_lines,
    parse,
)

CHUNK_SIZE = 1500
"""Characters a Chunk may hold."""

HEADING_PATH_SEPARATOR = " › "  # noqa: RUF001 - the separator of the glossary
"""Joins the headings above a Chunk, outermost first."""

HEADINGS = [("#" * level, f"h{level}") for level in range(1, 7)]
"""The ATX headings the splitter follows, with their metadata keys, outermost first."""


def heading_path(metadata: Mapping[str, Any]) -> str:
    """Join the headings recorded by `MarkdownHeaderTextSplitter`, outermost first."""
    return HEADING_PATH_SEPARATOR.join(
        metadata[key] for _marker, key in HEADINGS if key in metadata
    )


def _first_changed_line(text: str, chunks: list[Document]) -> int | None:
    """Return the line (from 1) where the Chunks first differ from the text, else `None`.

    Only characters that are not whitespace count, and heading lines are left out of the text.
    """
    lines = text.split("\n")
    headings = heading_lines(parse(text)[0])
    expected = [
        (character, index + 1)
        for index, line in enumerate(lines)
        if index not in headings
        for character in line
        if not character.isspace()
    ]
    actual = [
        character for chunk in chunks for character in chunk.page_content if not character.isspace()
    ]
    for wanted, found in zip_longest(expected, actual):
        if wanted is None:  # the Chunks hold more text: from which line cannot be told
            return max(index + 1 for index, line in enumerate(lines) if line.strip())
        if wanted[0] != found:
            return wanted[1]
    return None


class MarkdownSplitter:
    """Splits supported Markdown into Chunks that carry their heading path."""

    def __init__(self, chunk_size: int = CHUNK_SIZE) -> None:
        """Make Chunks of at most `chunk_size` characters, without overlap."""
        self._sections = MarkdownHeaderTextSplitter(HEADINGS)
        self._chunks = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=0)

    def split(self, text: str, metadata: Mapping[str, Any] | None = None) -> list[Document]:
        """Split the text into Chunks with `metadata` and their `heading_path`.

        Raise `UnsupportedMarkdownError` if the text holds Markdown the splitter does not
        handle, or if the split would change the text.
        """
        unsupported = find_unsupported(text)
        if unsupported:
            raise UnsupportedMarkdownError(unsupported)
        chunks = self._chunks.split_documents(self._sections.split_text(text))
        changed = _first_changed_line(text, chunks)
        if changed is not None:
            raise UnsupportedMarkdownError([UnsupportedElement(UNREADABLE_TEXT, changed)])
        return [
            Document(
                page_content=chunk.page_content,
                metadata={**(metadata or {}), "heading_path": heading_path(chunk.metadata)},
            )
            for chunk in chunks
        ]
