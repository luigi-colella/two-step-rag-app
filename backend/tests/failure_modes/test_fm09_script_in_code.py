"""FM-09: a `<script>` inside a code block or inline code is left untouched, without asking."""

from fakes import library_api, upload

from two_step_rag_app.settings import DatabaseSettings

CONTENT = (
    "# Embedding the widget\n\n"
    'Add `<script src="widget.js"></script>` to the page:\n\n'
    "```html\n<script>\n  widget.start()\n</script>\n```\n\n"
    "    <script>indented()</script>\n"
)


async def test_scripts_shown_as_code_are_stored_unchanged(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await upload(client, "embedding.md", CONTENT)
        document = await client.get(f"/api/documents/{response.json()['id']}")

    assert response.status_code == 201
    assert document.json()["content"] == CONTENT
