"""FM-47 (accepted limit): the heading path keeps a heading's inline Markdown and closing `#`."""

from base_langchain_rag.ingestion.splitter import MarkdownSplitter


def test_the_heading_path_holds_the_heading_as_written() -> None:
    content = "# Using `frob` with **care** ##\n\nText.\n\n## See [the docs](https://example.com)\n\nMore.\n"

    chunks = MarkdownSplitter().split(content)

    assert [chunk.metadata["heading_path"] for chunk in chunks] == [
        "Using `frob` with **care** ##",
        "Using `frob` with **care** ## › See [the docs](https://example.com)",  # noqa: RUF001
    ]
