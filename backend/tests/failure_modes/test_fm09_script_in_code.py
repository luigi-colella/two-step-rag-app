"""FM-09: a `<script>` inside inline code is left untouched, without asking.

A code block is refused before that, as Markdown that is not supported yet (FM-36).
"""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings

CONTENT = (
    "# Embedding the widget\n\n"
    'Add `<script src="widget.js"></script>` to the page, then call\n'
    "`<script>widget.start()</script>`.\n"
)


async def test_scripts_shown_as_inline_code_are_stored_unchanged(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        response = await upload(client, "embedding.md", CONTENT)
        document = await client.get(f"/api/documents/{response.json()['id']}")

    assert response.status_code == 201
    assert document.json()["content"] == CONTENT


async def test_a_script_in_a_code_block_is_rejected_as_unsupported_markdown(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        response = await upload(
            client, "embedding.md", "# Embedding\n\n```html\n<script>\n</script>\n```\n"
        )

    assert response.status_code == 422
    assert response.json()["code"] == "unsupported_markdown"
