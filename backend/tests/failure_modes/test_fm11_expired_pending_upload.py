"""FM-11: confirming a Pending Upload after its one-hour expiry is rejected."""

from datetime import timedelta

from fakes import FakeClock, FakePublisher, library_api, upload

from base_langchain_rag.settings import DatabaseSettings

CONTENT = "# Page\n\n<script>alert(1)</script>\n"


async def test_a_confirmation_after_one_hour_is_rejected_and_the_upload_discarded(
    database: DatabaseSettings,
) -> None:
    clock = FakeClock()
    publisher = FakePublisher()
    async with library_api(database, clock=clock, publisher=publisher) as client:
        pending = (await upload(client, "page.md", CONTENT)).json()
        clock.advance(timedelta(hours=1))
        expired = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        again = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")
        documents = await client.get("/api/documents")

    assert expired.status_code == 410
    assert expired.json()["code"] == "pending_upload_expired"
    assert expired.json()["message"] == "Upload expired, please upload again"
    assert again.status_code == 404
    assert documents.json() == []
    assert publisher.published == []


async def test_a_confirmation_just_before_expiry_is_accepted(database: DatabaseSettings) -> None:
    clock = FakeClock()
    async with library_api(database, clock=clock) as client:
        pending = (await upload(client, "page.md", CONTENT)).json()
        clock.advance(timedelta(minutes=59, seconds=59))
        confirmed = await client.post(f"/api/pending-uploads/{pending['id']}/confirm")

    assert confirmed.status_code == 201
