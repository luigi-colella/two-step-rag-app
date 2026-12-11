"""Consuming jobs from RabbitMQ (ADR-0015, ADR-0016).

A message is acked only after its handler returns, that is after the handler's database work
has committed. A body that is not a valid job is rejected without requeueing, so the broker
dead-letters it at once; any other exception requeues the message, and the queue's delivery
limit dead-letters it after repeated failures (a poison message).
"""

import logging
from collections.abc import Awaitable, Callable

from aio_pika.abc import AbstractConnection, AbstractIncomingMessage

from base_langchain_rag.messaging.jobs import MalformedJobError
from base_langchain_rag.messaging.queues import Queue

type JobHandler = Callable[[bytes], Awaitable[None]]
"""Does the work a message body asks for; raises `MalformedJobError` for an invalid body."""

logger = logging.getLogger(__name__)


async def settle(queue: Queue, message: AbstractIncomingMessage, handler: JobHandler) -> None:
    """Run `handler` on the message, then ack, reject or requeue it."""
    try:
        await handler(message.body)
    except MalformedJobError:
        logger.exception("malformed job dead-lettered", extra={"queue": queue.value})
        await message.reject(requeue=False)
    except Exception:  # an unexpected failure must not stop the consumer: requeue the job
        logger.exception("job failed, requeued", extra={"queue": queue.value})
        await message.reject(requeue=True)
    else:
        await message.ack()


async def consume(
    connection: AbstractConnection,
    queue: Queue,
    handler: JobHandler,
    *,
    prefetch: int,
) -> None:
    """Start consuming `queue` on its own channel, with at most `prefetch` unacked jobs.

    The queue is declared passively: if the broker has no such queue, this raises at once.
    """
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=prefetch)
    declared = await channel.get_queue(queue.value, ensure=True)

    async def on_message(message: AbstractIncomingMessage) -> None:
        await settle(queue, message, handler)

    await declared.consume(on_message)
    logger.info("consuming %s", queue.value, extra={"queue": queue.value, "prefetch": prefetch})
