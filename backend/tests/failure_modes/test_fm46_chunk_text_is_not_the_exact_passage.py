"""FM-46 (accepted limit): a Chunk's text is not an exact passage of the Document.

The splitter strips every line, drops blank lines and joins the blocks of a section with a hard
line break (two spaces and a line break); a hard line break made of trailing spaces is lost.
Only whitespace changes, so the document view finds the cited passage by its other characters.
"""

from base_langchain_rag.ingestion.splitter import MarkdownSplitter
from base_langchain_rag.library.passages import locate_passage

CONTENT = "# Notes\n\n   First paragraph,  \nwith a hard line break.\n\n\n> A quote.\n\n- An item\n"


def test_the_chunk_text_differs_from_the_document_text() -> None:
    (chunk,) = MarkdownSplitter().split(CONTENT)

    assert chunk.page_content == (
        "First paragraph,\nwith a hard line break.  \n> A quote.  \n- An item"
    )
    assert chunk.page_content not in CONTENT


def test_the_passage_is_still_found_in_the_document_text() -> None:
    (chunk,) = MarkdownSplitter().split(CONTENT)

    span = locate_passage(CONTENT, chunk.page_content)

    assert span is not None
    assert CONTENT[span.start : span.end].startswith("First paragraph,  \nwith")
    assert CONTENT[span.start : span.end].endswith("- An item")
