"""A Chunk is found in its Document's text by its characters that are not whitespace."""

from base_langchain_rag.ingestion.splitter import MarkdownSplitter
from base_langchain_rag.library.passages import PassageSpan, locate_passage

CONTENT = "# Notes\n\n   First paragraph,  \nwith a hard line break.\n\n\n> A quote.\n\n- An item\n"


def test_a_chunk_is_found_although_the_splitter_changed_its_whitespace() -> None:
    (chunk,) = MarkdownSplitter().split(CONTENT)

    span = locate_passage(CONTENT, chunk.page_content)

    assert span == PassageSpan(start=CONTENT.index("First"), end=CONTENT.index("item") + 4)


def test_spans_count_code_points() -> None:
    content = "🙂 Smile.\n\nThe café opens.\n"

    span = locate_passage(content, "The café\nopens.")

    assert span is not None
    assert content[span.start : span.end] == "The café opens."
    assert span.start == 10


def test_the_first_occurrence_is_found() -> None:
    assert locate_passage("Tea. Tea.", "Tea.") == PassageSpan(start=0, end=4)


def test_a_passage_missing_from_the_text_or_without_characters_is_not_found() -> None:
    assert locate_passage(CONTENT, "Another paragraph.") is None
    assert locate_passage(CONTENT, " \n ") is None
