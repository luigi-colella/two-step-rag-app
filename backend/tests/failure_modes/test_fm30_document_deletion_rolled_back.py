"""FM-30: when a step of a Document's deletion fails, the whole deletion is rolled back.

A trigger makes the last step, deleting the `documents` row, fail after the citations were
cleared and the chunks and record-manager entries deleted.
"""

from collections.abc import AsyncIterator

import pytest
from fakes import add_derived_rows, execute, library_api, upload

from base_langchain_rag.settings import DatabaseSettings


@pytest.fixture
async def failing_document_delete(database: DatabaseSettings) -> AsyncIterator[DatabaseSettings]:
    await execute(
        database,
        "CREATE FUNCTION refuse_delete() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'deletion refused for the test'; END $$",
    )
    await execute(
        database,
        "CREATE TRIGGER refuse_delete BEFORE DELETE ON documents "
        "FOR EACH ROW EXECUTE FUNCTION refuse_delete()",
    )
    try:
        yield database
    finally:
        await execute(database, "DROP TRIGGER refuse_delete ON documents")
        await execute(database, "DROP FUNCTION refuse_delete()")


async def test_a_failed_deletion_leaves_the_document_and_its_citations_intact(
    failing_document_delete: DatabaseSettings,
) -> None:
    database = failing_document_delete
    async with library_api(database) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        citation_id = await add_derived_rows(database, document_id)
        response = await client.delete(f"/api/documents/{document_id}")
        document = await client.get(f"/api/documents/{document_id}")

    assert response.status_code == 503
    assert response.json()["code"] == "database_error"
    assert response.json()["message"] == (
        "The request could not be completed and nothing was changed. Please try again."
    )
    assert document.status_code == 200
    assert document.json()["citing_answers"] == 1
    citation = await execute(
        database,
        "SELECT document_id::text, excerpt, heading_path, document_deleted_at "
        "FROM citations WHERE id = :citation",
        citation=citation_id,
    )
    assert citation == [(document_id, "excerpt", "Heading", None)]
    chunks = await execute(database, "SELECT count(*) FROM chunks")
    records = await execute(database, "SELECT count(*) FROM upsertion_record")
    assert (chunks, records) == ([(1,)], [(1,)])
