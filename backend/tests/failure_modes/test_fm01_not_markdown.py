"""FM-01: a file whose extension is not `.md` or `.markdown` is rejected."""

from fakes import FakePublisher, library_api, upload

from base_langchain_rag.settings import DatabaseSettings


async def test_a_text_file_is_rejected_as_not_markdown(database: DatabaseSettings) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        response = await upload(client, "notes.txt", "# Notes\n")
        documents = await client.get("/api/documents")

    assert response.status_code == 422
    assert response.json() == {
        "code": "not_markdown",
        "message": "Not a Markdown file",
        "document": None,
    }
    assert documents.json() == []
    assert publisher.published == []
