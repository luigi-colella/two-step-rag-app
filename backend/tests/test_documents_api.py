"""The Documents routes: list, details, name conflicts, delete, replace and retry (ADR-0011)."""

import uuid
from datetime import timedelta

from fakes import (
    FakeClock,
    FakePublisher,
    add_derived_rows,
    execute,
    library_api,
    replace,
    upload,
)

from base_langchain_rag.settings import DatabaseSettings

SCRIPT = "<script>alert(1)</script>\n"


async def _fail(database: DatabaseSettings, document_id: str) -> None:
    await execute(
        database,
        "UPDATE documents SET status = 'failed', failure_reason = 'Quota exhausted' WHERE id = :id",
        id=uuid.UUID(document_id),
    )


async def test_the_list_shows_every_document_newest_first(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        first = (await upload(client, "first.md", "# First\n")).json()
        second = (await upload(client, "second.md", "---\ntitle: Second\n---\nText\n")).json()
        listing = await client.get("/api/documents")

    assert listing.status_code == 200
    assert [document["id"] for document in listing.json()] == [second["id"], first["id"]]
    assert listing.json()[0] == second
    assert second["title"] == "Second"
    assert second["file_name"] == "second.md"
    assert second["status"] == "pending"
    assert second["failure_reason"] is None
    assert second["size_bytes"] == len(b"---\ntitle: Second\n---\nText\n")
    assert second["retryable"] is False


async def test_details_of_an_unknown_document_are_not_found(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await client.get(f"/api/documents/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["code"] == "document_not_found"


async def test_a_file_named_like_an_existing_document_asks_to_replace_it(
    database: DatabaseSettings,
) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        existing = (await upload(client, "notes.md", "# Old notes\n")).json()
        conflict = await upload(client, "notes.md", "# New notes\n")
        kept_both = await upload(client, "notes.md", "# New notes\n", keep_both=True)

    assert conflict.status_code == 409
    assert conflict.json() == {
        "code": "name_conflict",
        "message": "A document named notes.md already exists. Replace it?",
        "document": {
            "id": existing["id"],
            "title": "notes.md",
            "uploaded_at": existing["created_at"],
        },
    }
    assert kept_both.status_code == 201
    assert len(publisher.published) == 2


async def test_delete_removes_the_document_and_clears_cited_excerpts(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        citation_id = await add_derived_rows(database, document_id)
        cited = await client.get(f"/api/documents/{document_id}")
        deleted = await client.delete(f"/api/documents/{document_id}")
        after = await client.get(f"/api/documents/{document_id}")
        deleted_again = await client.delete(f"/api/documents/{document_id}")

    assert cited.json()["citing_answers"] == 1
    assert deleted.status_code == 204
    assert after.status_code == 404
    assert deleted_again.status_code == 404
    citation = await execute(
        database,
        "SELECT document_id, excerpt, heading_path, document_deleted_at IS NOT NULL "
        "FROM citations WHERE id = :citation",
        citation=citation_id,
    )
    assert citation == [(None, None, None, True)]
    assert await execute(database, "SELECT count(*) FROM chunks") == [(0,)]
    assert await execute(database, "SELECT count(*) FROM upsertion_record") == [(0,)]
    assert await execute(database, "SELECT count(*) FROM messages") == [(1,)], "answers stay"


async def test_replace_deletes_the_document_and_uploads_the_file(
    database: DatabaseSettings,
) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        old = (await upload(client, "notes.md", "# Old\n")).json()
        replaced = await replace(client, old["id"], "notes-v2.md", "# New\n")
        listing = (await client.get("/api/documents")).json()

    assert replaced.status_code == 201
    assert replaced.json()["file_name"] == "notes-v2.md"
    assert [document["id"] for document in listing] == [replaced.json()["id"]]
    assert [str(document_id) for document_id in publisher.published] == [
        old["id"],
        replaced.json()["id"],
    ]


async def test_replacing_with_the_same_content_re_uploads_it(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        old = (await upload(client, "notes.md", "# Same\n")).json()
        replaced = await replace(client, old["id"], "notes.md", "# Same\n")

    assert replaced.status_code == 201
    assert replaced.json()["id"] != old["id"]


async def test_replacing_with_the_content_of_another_document_is_a_duplicate(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        old = (await upload(client, "old.md", "# Old\n")).json()
        other = (await upload(client, "other.md", "# Other\n")).json()
        replaced = await replace(client, old["id"], "new.md", "# Other\n")
        listing = (await client.get("/api/documents")).json()

    assert replaced.status_code == 409
    assert replaced.json()["document"]["id"] == other["id"]
    assert {document["id"] for document in listing} == {old["id"], other["id"]}


async def test_replacing_an_unknown_document_is_not_found(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await replace(client, str(uuid.uuid4()), "notes.md", "# Notes\n")

    assert response.status_code == 404


async def test_a_replacement_with_scripts_deletes_the_document_only_when_confirmed(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        old = (await upload(client, "notes.md", "# Old\n")).json()
        pending = await replace(client, old["id"], "notes.md", "# New\n" + SCRIPT)
        still_there = await client.get(f"/api/documents/{old['id']}")
        confirmed = await client.post(f"/api/pending-uploads/{pending.json()['id']}/confirm")
        listing = (await client.get("/api/documents")).json()

    assert pending.status_code == 202
    assert pending.json()["replaces_document_id"] == old["id"]
    assert still_there.status_code == 200
    assert confirmed.status_code == 201
    assert [document["id"] for document in listing] == [confirmed.json()["id"]]


async def test_a_pending_replacement_whose_document_was_deleted_becomes_an_upload(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        old = (await upload(client, "notes.md", "# Old\n")).json()
        pending = (await replace(client, old["id"], "notes.md", "# New\n" + SCRIPT)).json()
        await client.delete(f"/api/documents/{old['id']}")
        confirmed = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")

    assert confirmed.status_code == 201


async def test_a_confirmation_that_became_a_duplicate_keeps_the_pending_upload(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        pending = (await upload(client, "page.md", "# Page\n" + SCRIPT)).json()
        await upload(client, "clean.md", "# Page\n\n")
        confirmed = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        cancelled = await client.delete(f"/api/pending-uploads/{pending['id']}")

    assert confirmed.status_code == 409
    assert confirmed.json()["code"] == "duplicate"
    assert cancelled.status_code == 204


async def test_a_failed_document_can_be_retried(database: DatabaseSettings) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        await _fail(database, document_id)
        failed = (await client.get(f"/api/documents/{document_id}")).json()
        retried = await client.post(f"/api/documents/{document_id}/retry")
        retried_again = await client.post(f"/api/documents/{document_id}/retry")

    assert (failed["status"], failed["failure_reason"], failed["retryable"]) == (
        "failed",
        "Quota exhausted",
        True,
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "pending"
    assert retried.json()["failure_reason"] is None
    assert [str(document_id) for document_id in publisher.published] == [document_id] * 2
    assert retried_again.status_code == 409
    assert retried_again.json()["code"] == "not_retryable"


async def test_a_document_stuck_in_ingestion_can_be_retried(database: DatabaseSettings) -> None:
    clock = FakeClock()
    async with library_api(database, clock=clock, documents_stuck_after_seconds=600) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        await execute(
            database,
            "UPDATE documents SET status = 'processing' WHERE id = :id",
            id=uuid.UUID(document_id),
        )
        clock.advance(timedelta(minutes=11))
        stuck = (await client.get("/api/documents")).json()[0]
        retried = await client.post(f"/api/documents/{document_id}/retry")

    assert stuck["retryable"] is True
    assert retried.status_code == 200
    assert retried.json()["status"] == "pending"


async def test_indexed_or_unknown_documents_cannot_be_retried(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        await execute(
            database,
            "UPDATE documents SET status = 'indexed' WHERE id = :id",
            id=uuid.UUID(document_id),
        )
        indexed = await client.post(f"/api/documents/{document_id}/retry")
        unknown = await client.post(f"/api/documents/{uuid.uuid4()}/retry")

    assert indexed.status_code == 409
    assert unknown.status_code == 404


async def test_retry_all_failed_queues_every_failed_document(database: DatabaseSettings) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        ids = [
            (await upload(client, f"doc{index}.md", f"# Doc {index}\n")).json()["id"]
            for index in range(3)
        ]
        await _fail(database, ids[0])
        await _fail(database, ids[2])
        publisher.published.clear()
        response = await client.post("/api/documents/retry-failed")
        statuses = {
            document["id"]: document["status"]
            for document in (await client.get("/api/documents")).json()
        }

    assert response.status_code == 200
    assert sorted(response.json()["document_ids"]) == sorted([ids[0], ids[2]])
    assert sorted(str(document_id) for document_id in publisher.published) == sorted(
        [ids[0], ids[2]]
    )
    assert set(statuses.values()) == {"pending"}


async def test_an_unconfirmed_ingest_job_saves_nothing(database: DatabaseSettings) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        document_id = (await upload(client, "notes.md", "# Notes\n")).json()["id"]
        await _fail(database, document_id)
        publisher.refuse = True
        uploaded = await upload(client, "other.md", "# Other\n")
        retried = await client.post(f"/api/documents/{document_id}/retry")
        retried_all = await client.post("/api/documents/retry-failed")
        listing = (await client.get("/api/documents")).json()

    for response in (uploaded, retried, retried_all):
        assert response.status_code == 503
        assert response.json() == {
            "code": "ingest_not_queued",
            "message": "The document could not be queued for indexing, please try again",
            "document": None,
        }
    assert [(document["id"], document["status"]) for document in listing] == [
        (document_id, "failed")
    ]


async def test_every_response_carries_a_request_id(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        generated = await client.get("/api/documents")
        kept = await client.get("/api/documents", headers={"X-Request-ID": "abc-123"})

    assert len(generated.headers["X-Request-ID"]) == 32
    assert kept.headers["X-Request-ID"] == "abc-123"


async def test_the_openapi_schema_documents_both_upload_outcomes(
    database: DatabaseSettings,
) -> None:
    async with library_api(database) as client:
        schema = (await client.get("/api/openapi.json")).json()

    responses = schema["paths"]["/api/documents"]["post"]["responses"]
    assert {"201", "202", "409", "413", "422", "429"} <= set(responses)
    assert "/api/pending-uploads/{pending_upload_id}/confirm" in schema["paths"]
