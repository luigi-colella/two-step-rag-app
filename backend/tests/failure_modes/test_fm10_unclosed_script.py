"""FM-10: an unclosed `<script>`: the confirmation states how many lines are removed."""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings

CONTENT = "# Notes\n\nIntro.\n\n<script>\nvar a = 1;\n\n## Later heading\n\nMore text.\n"


async def test_the_confirmation_counts_the_lines_up_to_the_end_of_the_file(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        response = await upload(client, "notes.md", CONTENT)
        confirmed = await client.post(f"/api/pending-uploads/{response.json()['id']}/confirm")
        document = await client.get(f"/api/documents/{confirmed.json()['id']}")

    assert response.status_code == 202
    assert response.json()["scripts"] == [{"start_line": 5, "end_line": 10, "closed": False}]
    assert response.json()["message"] == (
        "This file contains 1 <script> element (lines 5-10). It will be removed before upload. "
        "The <script> element at line 5 is not closed, so everything up to the end of its "
        "block will be removed: lines 5-10 (6 lines). Continue?"
    )
    assert document.json()["content"] == "# Notes\n\nIntro.\n\n\n"
