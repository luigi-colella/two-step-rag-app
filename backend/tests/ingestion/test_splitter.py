"""Chunks follow the headings and never cut code blocks or tables (ADR-0010, ADR-0029)."""

from textwrap import dedent

from two_step_rag_app.ingestion.splitter import MarkdownChunk, MarkdownSplitter


def _split(text: str, chunk_size: int = 1500) -> list[MarkdownChunk]:
    return MarkdownSplitter(chunk_size=chunk_size).split_markdown(dedent(text).lstrip("\n"))


def test_each_chunk_carries_the_headings_above_it() -> None:
    chunks = _split(
        """
        Text before any heading.

        # Installation

        Install it.

        ## Requirements

        Python 3.13.

        Setext section
        --------------

        Under a setext heading.

        # Usage

        Run it.
        """
    )

    assert [(chunk.heading_path, chunk.text) for chunk in chunks] == [
        ("", "Text before any heading."),
        ("Installation", "# Installation\n\nInstall it."),
        ("Installation › Requirements", "## Requirements\n\nPython 3.13."),  # noqa: RUF001
        (
            "Installation › Setext section",  # noqa: RUF001
            "Setext section\n--------------\n\nUnder a setext heading.",
        ),
        ("Usage", "# Usage\n\nRun it."),
    ]
    assert chunks[1].headings == ("Installation",)


def test_chunks_record_the_lines_they_cover() -> None:
    chunks = _split(
        """
        # Title

        First paragraph.

        Second paragraph.
        """,
        chunk_size=30,
    )

    assert [(chunk.start_line, chunk.end_line, chunk.text) for chunk in chunks] == [
        (1, 3, "# Title\n\nFirst paragraph."),
        (5, 5, "Second paragraph."),
    ]


def test_a_heading_alone_makes_no_chunk() -> None:
    chunks = _split(
        """
        # Guide

        ## Empty section

        ## Section

        Content.
        """
    )

    assert [chunk.text for chunk in chunks] == ["## Section\n\nContent."]
    assert _split("# Only a heading\n") == []


def test_a_hash_inside_a_code_block_is_not_a_heading_and_indentation_is_kept() -> None:
    chunks = _split(
        """
        # Code

        ```python
        # a comment, not a heading
        def main():
            return 1
        ```

            # indented code, not a heading
        """
    )

    assert len(chunks) == 1
    assert chunks[0].heading_path == "Code"
    assert "    return 1" in chunks[0].text
    assert "    # indented code, not a heading" in chunks[0].text


def test_paragraphs_are_merged_while_they_fit_and_split_between_blocks() -> None:
    paragraphs = [f"Paragraph {index} " + "word " * 10 for index in range(6)]
    chunks = _split("\n\n".join(paragraphs), chunk_size=130)

    assert [chunk.text.count("Paragraph") for chunk in chunks] == [2, 2, 2]
    assert all(len(chunk.text) <= 130 for chunk in chunks)


def test_an_oversized_code_block_or_table_becomes_one_whole_chunk() -> None:
    code = "\n".join(f"line_{index} = {index}" for index in range(20))
    rows = "\n".join(f"| row {index} | value {index} |" for index in range(20))
    chunks = _split(
        f"Intro.\n\n```\n{code}\n```\n\n| name | value |\n|---|---|\n{rows}\n\nOutro.",
        chunk_size=60,
    )

    assert [chunk.text for chunk in chunks] == [
        "Intro.",
        f"```\n{code}\n```",
        f"| name | value |\n|---|---|\n{rows}",
        "Outro.",
    ]


def test_an_oversized_list_is_split_between_items_without_cutting_their_code() -> None:
    chunks = _split(
        """
        - first item with some words
        - second item with some words
        - third item

          ```sh
          echo "a fenced block inside an item, longer than the limit"
          ```
        - fourth item
        """,
        chunk_size=70,
    )

    assert [chunk.text for chunk in chunks] == [
        "- first item with some words\n- second item with some words",
        "- third item",
        '  ```sh\n  echo "a fenced block inside an item, longer than the limit"\n  ```',
        "- fourth item",
    ]


def test_an_oversized_block_quote_is_split_between_its_paragraphs() -> None:
    chunks = _split(
        """
        > The first quoted paragraph.
        >
        > The second quoted paragraph.
        """,
        chunk_size=40,
    )

    assert [chunk.text for chunk in chunks] == [
        "> The first quoted paragraph.",
        "> The second quoted paragraph.",
    ]


def test_an_oversized_paragraph_is_split_between_lines_and_a_long_line_inside_it() -> None:
    long_line = "This sentence is long. " * 4
    chunks = _split(f"# Title\n\nshort line\n{long_line.strip()}\nlast line", chunk_size=50)

    assert [(chunk.start_line, chunk.text) for chunk in chunks] == [
        (1, "# Title\n\nshort line"),
        (4, "This sentence is long. This sentence is long."),
        (4, "This sentence is long. This sentence is long."),
        (5, "last line"),
    ]


def test_split_text_and_create_documents_follow_the_langchain_interface() -> None:
    splitter = MarkdownSplitter()
    text = "# Title\n\nBody.\n\n## Part\n\nMore."

    documents = splitter.create_documents([text], metadatas=[{"document_id": "abc"}])

    assert splitter.split_text(text) == ["# Title\n\nBody.", "## Part\n\nMore."]
    assert [document.metadata for document in documents] == [
        {"document_id": "abc", "heading_path": "Title", "start_line": 1, "end_line": 3},
        {
            "document_id": "abc",
            "heading_path": "Title › Part",  # noqa: RUF001
            "start_line": 5,
            "end_line": 7,
        },
    ]
    assert splitter.create_documents([text])[0].metadata["heading_path"] == "Title"


def test_a_chunk_does_not_end_with_the_blank_lines_after_a_list() -> None:
    chunks = _split("- one\n- two\n\n\nAfter the list.", chunk_size=20)

    assert [(chunk.text, chunk.end_line) for chunk in chunks] == [
        ("- one\n- two", 2),
        ("After the list.", 5),
    ]
