"""A cited passage is located in its Document's text, so the document view can highlight it."""

import uuid

from fakes import execute, insert_document, library_api
from rag_fakes import index_document

from base_langchain_rag.settings import DatabaseSettings

GUIDE = """# Guide

## Opening hours

The office opens   at nine.
It closes at five.

## Holidays

The office is closed on holidays.
"""


async def _chunks(database: DatabaseSettings, document_id: uuid.UUID) -> dict[str, uuid.UUID]:
    rows = await execute(
        database,
        "SELECT langchain_id, content FROM chunks WHERE document_id = :id",
        id=document_id,
    )
    return {content: chunk_id for chunk_id, content in rows}


async def test_a_chunk_is_located_in_the_document_text_with_its_heading_path(
    database: DatabaseSettings,
) -> None:
    document_id = await index_document(database, GUIDE)
    chunks = await _chunks(database, document_id)
    chunk_id = chunks["The office opens   at nine.\nIt closes at five."]

    async with library_api(database) as client:
        response = await client.get(f"/api/documents/{document_id}/passages/{chunk_id}")

    assert response.status_code == 200
    passage = response.json()
    assert passage == {
        "chunk_id": str(chunk_id),
        "heading_path": "Guide › Opening hours",  # noqa: RUF001 - the heading path separator
        "start": GUIDE.index("The office opens"),
        "end": GUIDE.index("five.") + len("five."),
    }


async def test_a_chunk_of_another_document_or_no_longer_in_the_text_is_not_found(
    database: DatabaseSettings,
) -> None:
    document_id = await index_document(database, GUIDE)
    other_id = await insert_document(database, "# Other\n\nText.\n")
    first, second = (await _chunks(database, document_id)).values()
    await execute(
        database, "UPDATE chunks SET content = 'Changed.' WHERE langchain_id = :id", id=second
    )

    async with library_api(database) as client:
        elsewhere = await client.get(f"/api/documents/{other_id}/passages/{first}")
        changed = await client.get(f"/api/documents/{document_id}/passages/{second}")
        unknown = await client.get(f"/api/documents/{document_id}/passages/{uuid.uuid4()}")

    for response in (elsewhere, changed, unknown):
        assert response.status_code == 404
        assert response.json() == {
            "code": "passage_not_found",
            "message": "The cited passage could not be found in this document.",
            "document": None,
        }


async def test_a_passage_of_a_missing_document_is_refused(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await client.get(f"/api/documents/{uuid.uuid4()}/passages/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["code"] == "document_not_found"
