"""FM-51: the broker does not confirm a scheduled Job; the scheduler logs it and carries on.

The next slot publishes the Job again; if the broker stays down, `/readyz` reports the Job late
(FM-24).
"""

from datetime import timedelta

import pytest
from brokers import unreachable_broker
from fakes import FakeClock, FakeJobPublisher

from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.scheduler.service import publish_job

FIFTEEN_MINUTES = timedelta(minutes=15)


async def test_a_refused_job_is_logged_and_the_next_one_is_published(
    caplog: pytest.LogCaptureFixture,
) -> None:
    publisher, clock = FakeJobPublisher(), FakeClock()
    publisher.refuse = True

    refused = await publish_job(publisher, Queue.DOCUMENTS_RECONCILE, FIFTEEN_MINUTES, clock)
    publisher.refuse = False
    clock.advance(FIFTEEN_MINUTES)
    published = await publish_job(publisher, Queue.DOCUMENTS_RECONCILE, FIFTEEN_MINUTES, clock)

    assert refused is None
    assert published is not None
    assert len(publisher.messages) == 1
    assert "scheduled job not published" in caplog.text


async def test_an_unreachable_broker_does_not_stop_the_scheduler(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rabbitmq = RabbitMQ(unreachable_broker().rabbitmq_url, timeout_seconds=1)

    job = await publish_job(rabbitmq, Queue.UPLOADS_PURGE_EXPIRED, FIFTEEN_MINUTES, FakeClock())

    assert job is None
    assert "scheduler.uploads.purge-expired" in caplog.text
