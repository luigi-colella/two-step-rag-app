"""FM-12: invalid YAML front matter is treated as text and the upload proceeds."""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings

CONTENT = "---\ntitle: [never closed\n\n---\n# Body\n"


async def test_invalid_front_matter_stays_in_the_indexed_text(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await upload(client, "broken.md", CONTENT)
        document = await client.get(f"/api/documents/{response.json()['id']}")

    assert response.status_code == 201
    assert document.json()["title"] == "broken.md"
    assert document.json()["front_matter"] is None
    assert document.json()["content"] == CONTENT


async def test_invalid_front_matter_read_as_an_underlined_heading_is_rejected(
    database: DatabaseSettings,
) -> None:
    # As text, the closing `---` right under a line underlines it as a heading (FM-39).
    async with library_api(database) as client:
        response = await upload(client, "broken.md", "---\ntitle: [never closed\n---\n# Body\n")

    assert response.status_code == 422
    assert response.json()["code"] == "unsupported_markdown"
    assert "heading underlined with === or --- (line 2)" in response.json()["message"]


async def test_valid_front_matter_is_kept_apart_and_names_the_document(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        response = await upload(client, "guide.md", "---\ntitle: The Guide\n---\n# Body\n")
        document = await client.get(f"/api/documents/{response.json()['id']}")

    assert document.json()["title"] == "The Guide"
    assert document.json()["front_matter"] == {"title": "The Guide"}
    assert document.json()["content"] == "# Body\n"
