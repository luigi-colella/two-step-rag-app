"""Helpers for tests that use the RabbitMQ testcontainer."""

import asyncio
import time

import aio_pika
from aio_pika.abc import AbstractIncomingMessage
from pydantic import SecretStr

from base_langchain_rag.messaging.consumer import consume
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.settings import BrokerSettings


async def get_message(
    broker: BrokerSettings, queue: str, timeout_seconds: float = 5
) -> AbstractIncomingMessage | None:
    """Take one message from `queue` and ack it, waiting up to `timeout_seconds` for it."""
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        declared = await channel.get_queue(queue, ensure=True)
        deadline = time.monotonic() + timeout_seconds
        while True:
            message = await declared.get(fail=False)
            if message is not None:
                await message.ack()
                return message
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(0.1)


def unreachable_broker() -> BrokerSettings:
    """Return the settings of a broker that does not exist: nothing listens on port 1."""
    return BrokerSettings(rabbitmq_port=1, rabbitmq_password=SecretStr("unused"))


async def consume_until(
    broker: BrokerSettings, body: bytes, handler_calls: int, *, raises: Exception | None
) -> list[bytes]:
    """Publish `body`, consume it until the handler ran `handler_calls` times; return bodies."""
    received: list[bytes] = []
    done = asyncio.Event()

    async def handler(message_body: bytes) -> None:
        received.append(message_body)
        if len(received) == handler_calls:
            done.set()
        if raises is not None:
            raise raises

    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        await consume(await rabbitmq.connection(), Queue.DOCUMENTS_INGEST, handler, prefetch=1)
        await rabbitmq.publish(Queue.DOCUMENTS_INGEST, body)
        async with asyncio.timeout(20):
            await done.wait()
        await asyncio.sleep(0.5)  # let the broker settle the last delivery
    finally:
        await rabbitmq.close()
    return received


async def consume_messages(
    broker: BrokerSettings, queues: list[Queue], timeout_seconds: float = 20
) -> dict[Queue, AbstractIncomingMessage]:
    """Consume and ack the first message of each queue; fail if one does not arrive in time.

    Consuming works on every queue; `basic.get` is refused on queues with a single active
    consumer, such as the scheduler queues.
    """
    received: dict[Queue, AbstractIncomingMessage] = {}
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        async with asyncio.timeout(timeout_seconds):
            for queue in queues:
                declared = await channel.get_queue(queue.value, ensure=True)
                async with declared.iterator() as messages:
                    async for message in messages:
                        await message.ack()
                        received[queue] = message
                        break
    return received
