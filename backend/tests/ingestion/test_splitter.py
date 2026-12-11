"""LangChain's Markdown splitters make the Chunks; a split that would change the text is refused."""

from textwrap import dedent

import pytest
from langchain_core.documents import Document

from base_langchain_rag.ingestion.markdown_support import (
    FENCED_CODE_BLOCK,
    UNREADABLE_TEXT,
    UnsupportedElement,
    UnsupportedMarkdownError,
)
from base_langchain_rag.ingestion.splitter import MarkdownSplitter


def _split(text: str, chunk_size: int = 1500) -> list[Document]:
    return MarkdownSplitter(chunk_size=chunk_size).split(dedent(text).lstrip("\n"))


def _refusal(text: str) -> tuple[UnsupportedElement, ...]:
    with pytest.raises(UnsupportedMarkdownError) as refused:
        _split(text)
    return refused.value.elements


def test_each_section_is_a_chunk_with_its_heading_path() -> None:
    chunks = _split(
        """
        Before any heading.

        # Guide

        Intro.

        ## Install

        Run the installer.

        ### Linux

        Use the package.

        ## Use

        Start it.
        """
    )

    assert [(chunk.metadata["heading_path"], chunk.page_content) for chunk in chunks] == [
        ("", "Before any heading."),
        ("Guide", "Intro."),
        ("Guide › Install", "Run the installer."),  # noqa: RUF001
        ("Guide › Install › Linux", "Use the package."),  # noqa: RUF001
        ("Guide › Use", "Start it."),  # noqa: RUF001
    ]


def test_a_heading_without_text_of_its_own_makes_no_chunk() -> None:
    chunks = _split("# Guide\n\n## Install\n\nRun it.\n")

    assert [(chunk.metadata["heading_path"], chunk.page_content) for chunk in chunks] == [
        ("Guide › Install", "Run it.")  # noqa: RUF001
    ]


def test_a_long_section_is_cut_into_chunks_of_the_size_limit() -> None:
    chunks = _split("# Notes\n\n" + "word " * 50 + "\n", chunk_size=60)

    assert all(len(chunk.page_content) <= 60 for chunk in chunks)
    assert " ".join(chunk.page_content for chunk in chunks) == ("word " * 50).strip()
    assert {chunk.metadata["heading_path"] for chunk in chunks} == {"Notes"}


def test_the_given_metadata_is_kept_on_every_chunk() -> None:
    chunks = MarkdownSplitter().split("# A\n\nOne.\n\n# B\n\nTwo.\n", {"document_id": "abc"})

    assert [chunk.metadata for chunk in chunks] == [
        {"document_id": "abc", "heading_path": "A"},
        {"document_id": "abc", "heading_path": "B"},
    ]


def test_an_empty_text_makes_no_chunk() -> None:
    assert MarkdownSplitter().split("") == []


def test_unsupported_markdown_is_refused_before_splitting() -> None:
    assert _refusal("# Code\n\n```python\nx = 1\n```\n") == (
        UnsupportedElement(FENCED_CODE_BLOCK, 3),
    )


def test_a_line_read_as_a_heading_by_mistake_is_refused() -> None:
    # CommonMark continues the paragraph; LangChain strips the line and sees a heading.
    assert _refusal("A paragraph\n    # that goes on.\n") == (
        UnsupportedElement(UNREADABLE_TEXT, 2),
    )


def test_a_heading_missed_at_the_end_is_refused_at_the_last_line_with_text() -> None:
    # LangChain takes the first line for a code fence, so it misses the heading after it.
    assert _refusal("``` not a fence `` here\n\n# Title\n\n") == (
        UnsupportedElement(UNREADABLE_TEXT, 3),
    )


def test_a_heading_missed_before_more_text_is_refused_where_the_text_differs() -> None:
    assert _refusal("``` not a fence `` here\n\n# Title\n\nMore text.\n") == (
        UnsupportedElement(UNREADABLE_TEXT, 5),
    )
