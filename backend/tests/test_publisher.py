"""Until the RabbitMQ publisher exists, the api keeps ingest jobs in memory."""

import uuid

import pytest

from two_step_rag_app.messaging.publisher import InMemoryIngestPublisher


async def test_published_jobs_are_kept_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    publisher = InMemoryIngestPublisher()
    document_id = uuid.uuid4()

    await publisher.publish_ingest(document_id)

    assert publisher.published == [document_id]
    assert caplog.records[0].__dict__["document_id"] == str(document_id)
