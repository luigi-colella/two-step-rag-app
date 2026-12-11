"""FM-06: an upload with the same content as an existing Document is rejected.

Content counts as the same through BOM, CRLF line endings, trailing blanks and the Unicode
normalization form, whatever the file name (ADR-0012).
"""

import pytest
from fakes import FakePublisher, library_api, upload

from base_langchain_rag.settings import DatabaseSettings

ORIGINAL = "---\ntitle: Café guide\n---\n# Café\n\nOpening hours.\n"


@pytest.mark.parametrize(
    "variant",
    [
        ORIGINAL.encode(),
        b"\xef\xbb\xbf" + ORIGINAL.encode(),
        ORIGINAL.replace("\n", "\r\n").encode(),
        ORIGINAL.replace("hours.", "hours.   ").encode(),
        ORIGINAL.replace("é", "é").encode(),
    ],
    ids=["same bytes", "bom", "crlf", "trailing blanks", "nfd"],
)
async def test_the_same_content_is_rejected_naming_the_existing_document(
    database: DatabaseSettings, variant: bytes
) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        original = (await upload(client, "guide.md", ORIGINAL)).json()
        response = await upload(client, "copy.md", variant)
        documents = await client.get("/api/documents")

    assert response.status_code == 409
    uploaded_on = original["created_at"][:10]
    assert response.json() == {
        "code": "duplicate",
        "message": f"Same content as Café guide, uploaded on {uploaded_on}",
        "document": {
            "id": original["id"],
            "title": "Café guide",
            "uploaded_at": original["created_at"],
        },
    }
    assert [document["id"] for document in documents.json()] == [original["id"]]
    assert len(publisher.published) == 1


async def test_deleting_a_document_frees_its_content(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        original = (await upload(client, "guide.md", ORIGINAL)).json()
        await client.delete(f"/api/documents/{original['id']}")
        response = await upload(client, "guide.md", ORIGINAL)

    assert response.status_code == 201
