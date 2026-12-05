"""Publishing to a real RabbitMQ with the versioned topology (testcontainers)."""

import time
import uuid
from datetime import timedelta

import aio_pika
import pytest
from brokers import get_message, unreachable_broker

from two_step_rag_app.messaging.jobs import IngestJob
from two_step_rag_app.messaging.publisher import PublishError
from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.messaging.rabbitmq import RabbitIngestPublisher, RabbitMQ
from two_step_rag_app.settings import BrokerSettings


async def test_an_ingest_job_is_confirmed_and_queued_as_persistent_json(
    broker: BrokerSettings,
) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    document_id = uuid.uuid4()
    try:
        await RabbitIngestPublisher(rabbitmq).publish_ingest(document_id)
    finally:
        await rabbitmq.close()

    message = await get_message(broker, Queue.DOCUMENTS_INGEST.value)

    assert message is not None
    assert IngestJob.decode(message.body) == IngestJob(document_id=document_id)
    assert message.content_type == "application/json"
    assert message.delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert message.message_id


async def test_a_delayed_job_is_delivered_only_after_its_delay(broker: BrokerSettings) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}", delay=timedelta(seconds=2))
        published = time.monotonic()
    finally:
        await rabbitmq.close()

    early = await get_message(broker, Queue.DOCUMENTS_INGEST.value, timeout_seconds=1)
    late = await get_message(broker, Queue.DOCUMENTS_INGEST.value, timeout_seconds=5)

    assert early is None
    assert late is not None
    assert time.monotonic() - published >= 2
    assert isinstance(late.headers["x-opt-delivery-time"], int)


async def test_publishing_reuses_one_connection_and_reopens_after_close(
    broker: BrokerSettings,
) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    await rabbitmq.close()  # closing a broker that was never used does nothing
    try:
        first = await rabbitmq.connection()
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}")
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}")
        assert await rabbitmq.connection() is first
        await rabbitmq.close()
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}")
        assert await rabbitmq.connection() is not first
    finally:
        await rabbitmq.close()


async def test_an_unreachable_broker_raises_publish_error() -> None:
    rabbitmq = RabbitMQ(unreachable_broker().rabbitmq_url, timeout_seconds=3)

    with pytest.raises(PublishError, match=r"api\.documents\.ingest"):
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}")


async def test_the_readiness_check_needs_the_broker_and_its_queues(
    broker: BrokerSettings,
) -> None:
    reachable = RabbitMQ(broker.rabbitmq_url)
    unreachable = RabbitMQ(unreachable_broker().rabbitmq_url, timeout_seconds=3)
    try:
        await reachable.check()
        with pytest.raises(OSError):  # noqa: PT011 - the connection error of the platform
            await unreachable.check()
    finally:
        await reachable.close()
