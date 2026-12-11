"""FM-16: RabbitMQ is unavailable when the api publishes an ingest job.

The transaction that inserted the Document rolls back and the user sees an error; `/readyz`
names the broker.
"""

from conftest import serve
from fakes import api_settings, upload

from base_langchain_rag.api.app import create_app
from base_langchain_rag.settings import DatabaseSettings


async def test_the_upload_is_refused_and_nothing_is_saved(database: DatabaseSettings) -> None:
    settings = api_settings(
        database, rabbitmq_port=1, rabbitmq_timeout_seconds=3, readiness_timeout_seconds=3
    )

    async with serve(create_app(settings)) as client:
        uploaded = await upload(client, "guide.md", "# Guide\n\nText.")
        listing = await client.get("/api/documents")
        readiness = await client.get("/readyz")

    assert uploaded.status_code == 503
    assert uploaded.json()["code"] == "ingest_not_queued"
    assert listing.json() == []
    assert readiness.status_code == 503
    assert readiness.json()["checks"] == {
        "database": "ok",
        "broker": "unavailable",
        "consumers": "unavailable",
        "scheduled_jobs": "ok",
    }
