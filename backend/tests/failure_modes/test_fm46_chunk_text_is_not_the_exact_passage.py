"""FM-46 (accepted limit): a Chunk's text is not an exact passage of the Document.

The splitter strips every line, drops blank lines and joins the blocks of a section with a hard
line break (two spaces and a line break); a hard line break made of trailing spaces is lost. A
Citation therefore cannot point to the exact lines it quotes.
"""

from two_step_rag_app.ingestion.splitter import MarkdownSplitter

CONTENT = "# Notes\n\n   First paragraph,  \nwith a hard line break.\n\n\n> A quote.\n\n- An item\n"


def test_the_chunk_text_differs_from_the_document_text() -> None:
    (chunk,) = MarkdownSplitter().split(CONTENT)

    assert chunk.page_content == (
        "First paragraph,\nwith a hard line break.  \n> A quote.  \n- An item"
    )
    assert chunk.page_content not in CONTENT
