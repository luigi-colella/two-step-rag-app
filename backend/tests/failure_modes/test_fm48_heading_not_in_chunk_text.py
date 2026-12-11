"""FM-48 (accepted limit): a heading is in the Chunk's heading path, not in its text.

The text is what gets embedded, so the embedding does not see the headings above the Chunk.
"""

from base_langchain_rag.ingestion.splitter import MarkdownSplitter


def test_the_heading_is_only_in_the_metadata() -> None:
    (chunk,) = MarkdownSplitter().split("# Frobnicator setup\n\nRun the installer.\n")

    assert chunk.page_content == "Run the installer."
    assert chunk.metadata["heading_path"] == "Frobnicator setup"
