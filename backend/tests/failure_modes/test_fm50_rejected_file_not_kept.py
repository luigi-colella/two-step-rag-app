"""FM-50 (accepted limit): a file rejected for unsupported Markdown is not kept.

Once that Markdown is supported, the user has to upload the file again: the Library holds no
copy to process again. A Replace with such a file keeps the Document it would replace.
"""

from fakes import library_api, replace, unsupported_markdown_message, upload

from base_langchain_rag.settings import DatabaseSettings

UNSUPPORTED = "# Guide\n\n| a | b |\n|---|---|\n"


async def test_nothing_is_stored(database: DatabaseSettings) -> None:
    await unsupported_markdown_message(database, UNSUPPORTED)  # checks that nothing is kept


async def test_a_replace_with_an_unsupported_file_keeps_the_document(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        original = (await upload(client, "guide.md", "# Guide\n\nText.\n")).json()
        response = await replace(client, original["id"], "guide.md", UNSUPPORTED)
        document = await client.get(f"/api/documents/{original['id']}")

    assert response.status_code == 422
    assert response.json()["code"] == "unsupported_markdown"
    assert document.json()["content"] == "# Guide\n\nText.\n"
