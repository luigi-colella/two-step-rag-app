"""FM-44: syntax outside CommonMark is read as plain text and indexed as written."""

from fakes import library_api, upload

from base_langchain_rag.ingestion.splitter import MarkdownSplitter
from base_langchain_rag.settings import DatabaseSettings

CONTENT = (
    "# Notes\n\n"
    "Energy is $E = mc^2$, see the note[^1].\n\n"
    "!!! warning\n"
    "    Not an admonition here.\n\n"
    "[^1]: Einstein, 1905.\n"
)


async def test_the_upload_is_accepted(database: DatabaseSettings) -> None:
    content = CONTENT.replace("    Not an admonition here.\n", "Not an admonition here.\n")

    async with library_api(database) as client:
        response = await upload(client, "notes.md", content)

    assert response.status_code == 201


def test_the_chunk_holds_the_syntax_as_text() -> None:
    content = CONTENT.replace("    Not an admonition here.\n", "Not an admonition here.\n")

    (chunk,) = MarkdownSplitter().split(content)

    assert chunk.page_content == (
        "Energy is $E = mc^2$, see the note[^1].  \n"
        "!!! warning\nNot an admonition here.  \n"
        "[^1]: Einstein, 1905."
    )
