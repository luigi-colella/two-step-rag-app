"""FM-49 (accepted limit): a paragraph longer than a Chunk is cut between words.

A paragraph written on one line has no line break to cut at, so the cut can fall in the middle
of a sentence.
"""

from base_langchain_rag.ingestion.splitter import CHUNK_SIZE, MarkdownSplitter


def test_a_one_line_paragraph_is_cut_inside_a_sentence() -> None:
    sentence = "The frobnicator turns every input into a well-formed output. "
    paragraph = sentence * (CHUNK_SIZE // len(sentence) + 1)

    first, second = MarkdownSplitter().split(f"# Notes\n\n{paragraph}\n")

    assert len(first.page_content) <= CHUNK_SIZE
    assert not first.page_content.endswith(".")
    assert first.page_content + " " + second.page_content == paragraph.strip()
