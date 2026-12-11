"""FM-08: a `<script>` in raw HTML makes the upload a Pending Upload; confirming removes it."""

from fakes import FakePublisher, library_api, upload

from base_langchain_rag.settings import DatabaseSettings

CONTENT = "# Widget\n\n<script>\nsteal(document.cookie)\n</script>\n\nUsage notes.\n"


async def test_the_upload_waits_for_confirmation_and_stores_nothing(
    database: DatabaseSettings,
) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        response = await upload(client, "widget.md", CONTENT)
        documents = await client.get("/api/documents")

    assert response.status_code == 202
    pending = response.json()
    assert pending["file_name"] == "widget.md"
    assert pending["replaces_document_id"] is None
    assert pending["scripts"] == [{"start_line": 3, "end_line": 5, "closed": True}]
    assert pending["message"] == (
        "This file contains 1 <script> element (lines 3-5). It will be removed before upload. "
        "Continue?"
    )
    assert documents.json() == []
    assert publisher.published == []


async def test_confirming_stores_the_document_without_the_script(
    database: DatabaseSettings,
) -> None:
    publisher = FakePublisher()
    async with library_api(database, publisher=publisher) as client:
        pending = (await upload(client, "widget.md", CONTENT)).json()
        confirmed = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        document = await client.get(f"/api/documents/{confirmed.json()['id']}")
        confirmed_again = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        uploaded_again = await upload(client, "widget-copy.md", CONTENT)

    assert confirmed.status_code == 201
    assert confirmed.json()["status"] == "pending"
    assert document.json()["content"] == "# Widget\n\n\n\nUsage notes.\n"
    assert [str(document_id) for document_id in publisher.published] == [document.json()["id"]]
    assert confirmed_again.status_code == 404
    assert confirmed_again.json()["code"] == "pending_upload_not_found"
    assert uploaded_again.status_code == 409, "the sanitized content is a Duplicate"


async def test_cancelling_discards_the_pending_upload(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        pending = (await upload(client, "widget.md", CONTENT)).json()
        cancelled = await client.delete(f"/api/pending-uploads/{pending['id']}")
        cancelled_again = await client.delete(f"/api/pending-uploads/{pending['id']}")
        confirmed = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        documents = await client.get("/api/documents")

    assert cancelled.status_code == 204
    assert cancelled_again.status_code == 404
    assert confirmed.status_code == 404
    assert documents.json() == []
