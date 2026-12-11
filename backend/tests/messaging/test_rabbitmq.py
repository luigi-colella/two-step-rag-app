"""Publishing to a real RabbitMQ with the versioned topology (testcontainers)."""

import asyncio
import contextlib
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import NoReturn

import aio_pika
import pytest
from aio_pika.abc import AbstractConnection, AbstractIncomingMessage
from brokers import get_message, unreachable_broker

from base_langchain_rag.messaging.jobs import IngestJob
from base_langchain_rag.messaging.publisher import PublishError
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import (
    MissingConsumerError,
    RabbitIngestPublisher,
    RabbitMQ,
)
from base_langchain_rag.settings import BrokerSettings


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


async def test_an_expiring_job_carries_its_expiration(broker: BrokerSettings) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, b"{}", expiration=timedelta(minutes=15))
    finally:
        await rabbitmq.close()

    message = await get_message(broker, Queue.DOCUMENTS_INGEST.value)

    assert message is not None
    assert message.expiration == pytest.approx(900)


async def _ignore(_message: AbstractIncomingMessage) -> None:
    return None


async def _consume_forever(connection: AbstractConnection, queue: Queue) -> None:
    channel = await connection.channel()
    declared = await channel.get_queue(queue.value, ensure=True)
    await declared.consume(_ignore)


async def test_the_consumer_check_names_the_queues_without_a_consumer(
    broker: BrokerSettings,
) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    consumer = await aio_pika.connect(broker.rabbitmq_url)
    try:
        with pytest.raises(MissingConsumerError, match=r"api\.documents\.ingest, scheduler"):
            await rabbitmq.check_consumers()
        await _consume_forever(consumer, Queue.DOCUMENTS_INGEST)
        await _consume_forever(consumer, Queue.DOCUMENTS_RECONCILE)
        with pytest.raises(MissingConsumerError) as missing:
            await rabbitmq.check_consumers()
        await _consume_forever(consumer, Queue.UPLOADS_PURGE_EXPIRED)
        await rabbitmq.check_consumers()
    finally:
        await consumer.close()
        await rabbitmq.close()

    assert str(missing.value) == "no consumer on scheduler.uploads.purge-expired"


async def _dead_letter(broker: BrokerSettings, *bodies: bytes) -> None:
    """Publish each body to the ingest queue and reject it: the broker dead-letters it."""
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        for body in bodies:
            await channel.default_exchange.publish(
                aio_pika.Message(body), routing_key=Queue.DOCUMENTS_INGEST.value
            )
        queue = await channel.get_queue(Queue.DOCUMENTS_INGEST.value, ensure=True)
        for _ in bodies:
            message = await queue.get(timeout=5)
            assert message is not None
            await message.reject(requeue=False)


async def _dead_letter_count(broker: BrokerSettings) -> int:
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.get_queue(Queue.DOCUMENTS_INGEST.dead_letter_queue, ensure=True)
        count = queue.declaration_result.message_count
        assert count is not None
        return count


async def _wait_for_dead_letters(broker: BrokerSettings, count: int) -> None:
    async with asyncio.timeout(10):
        while await _dead_letter_count(broker) != count:  # noqa: ASYNC110 - polling the broker
            await asyncio.sleep(0.1)


async def test_dead_letters_are_taken_with_their_death_time_and_acked_on_success(
    broker: BrokerSettings,
) -> None:
    before = datetime.now(UTC).replace(microsecond=0)
    await _dead_letter(broker, b"first", b"second", b"third")
    await _wait_for_dead_letters(broker, 3)
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        async with rabbitmq.take(Queue.DOCUMENTS_INGEST, limit=2) as letters:
            pass
    finally:
        await rabbitmq.close()

    assert [letter.body for letter in letters] == [b"first", b"second"]
    assert all(before <= letter.died_at <= datetime.now(UTC) for letter in letters)
    await _wait_for_dead_letters(broker, 1)


class WorkFailedError(Exception):
    """The work done with the dead letters failed."""


def _fail() -> NoReturn:
    raise WorkFailedError


async def _take_and_fail(rabbitmq: RabbitMQ) -> list[bytes]:
    taken: list[bytes] = []
    with contextlib.suppress(WorkFailedError):
        async with rabbitmq.take(Queue.DOCUMENTS_INGEST, limit=10) as letters:
            taken.extend(letter.body for letter in letters)
            _fail()
    return taken


async def test_dead_letters_go_back_when_the_work_fails(broker: BrokerSettings) -> None:
    await _dead_letter(broker, b"letter")
    await _wait_for_dead_letters(broker, 1)
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        failed = await _take_and_fail(rabbitmq)
        async with rabbitmq.take(Queue.DOCUMENTS_INGEST, limit=10) as again:
            pass
    finally:
        await rabbitmq.close()

    assert failed == [b"letter"]
    assert [letter.body for letter in again] == [b"letter"]
    await _wait_for_dead_letters(broker, 0)
