"""RabbitMQ through aio-pika (ADR-0015).

Each service opens one reconnecting connection (aio-pika's `RobustConnection`). Messages go to
the default exchange, routed by the queue name, with the mandatory flag and publisher confirms:
a message that no queue receives, or that the broker refuses, raises `PublishError` instead of
being lost.
"""

import asyncio
import logging
import time
import uuid
from datetime import timedelta

import aio_pika
from aio_pika.abc import AbstractRobustChannel, AbstractRobustConnection
from aio_pika.connection import make_url
from aio_pika.exceptions import CONNECTION_EXCEPTIONS

from two_step_rag_app.messaging.jobs import IngestJob
from two_step_rag_app.messaging.publisher import PublishError
from two_step_rag_app.messaging.queues import Queue

DELIVERY_TIME_HEADER = "x-opt-delivery-time"
"""Header that delays a message on a quorum queue: the delivery time in epoch milliseconds."""

logger = logging.getLogger(__name__)


class RabbitMQ:
    """A lazily opened connection to the broker, with a confirming channel for publishing."""

    def __init__(self, url: str, *, timeout_seconds: float = 10.0) -> None:
        """Connect to `url` on first use; connecting and each publish have `timeout_seconds`."""
        self._url = url
        self._timeout_seconds = timeout_seconds
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None
        self._lock = asyncio.Lock()

    async def connection(self) -> AbstractRobustConnection:
        """Return the connection, opened on first use; it reconnects by itself afterwards."""
        async with self._lock:
            if self._connection is None:
                connection = aio_pika.RobustConnection(make_url(self._url))
                try:
                    async with asyncio.timeout(self._timeout_seconds):
                        await connection.connect()
                except BaseException:
                    # A connection that never opened keeps trying in the background, and
                    # cancelling it does not stop it: only closing it does.
                    await connection.close()
                    raise
                self._connection = connection
            return self._connection

    async def _publishing_channel(self) -> AbstractRobustChannel:
        connection = await self.connection()
        async with self._lock:
            if self._channel is None or self._channel.is_closed:
                self._channel = await connection.channel(
                    publisher_confirms=True, on_return_raises=True
                )
            return self._channel

    async def publish(self, queue: Queue, body: bytes, *, delay: timedelta | None = None) -> None:
        """Publish a JSON job to `queue` and wait for the broker's confirmation.

        With `delay`, the queue delivers the message only once the delay has passed.
        Raises `PublishError` when the broker is unreachable, does not confirm the message in
        time, refuses it, or has no queue for it.
        """
        headers: dict[str, int] = {}
        if delay is not None:
            delivery_time = time.time() + delay.total_seconds()
            headers[DELIVERY_TIME_HEADER] = round(delivery_time * 1000)
        message = aio_pika.Message(
            body,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=uuid.uuid4().hex,
            headers=headers,  # pyright: ignore[reportArgumentType] - an int is a valid header value
        )
        try:
            async with asyncio.timeout(self._timeout_seconds):
                channel = await self._publishing_channel()
                await channel.default_exchange.publish(
                    message, routing_key=queue.value, mandatory=True
                )
        except (*CONNECTION_EXCEPTIONS, TimeoutError) as error:
            reason = f"the broker did not confirm the message to {queue.value}: {error!r}"
            raise PublishError(reason) from error

    async def check(self) -> None:
        """Readiness check: raise unless the broker can take messages."""
        channel = await self._publishing_channel()
        await channel.get_queue(Queue.DOCUMENTS_INGEST.value, ensure=True)

    async def close(self) -> None:
        """Close the connection, if it was opened."""
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
            self._channel = None


class RabbitIngestPublisher:
    """Publishes `api.documents.ingest` jobs to RabbitMQ."""

    def __init__(self, broker: RabbitMQ) -> None:
        """Publish through `broker`."""
        self._broker = broker

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Ask the worker to index the Document; raise `PublishError` if it is not confirmed."""
        await self._broker.publish(
            Queue.DOCUMENTS_INGEST, IngestJob(document_id=document_id).encode()
        )
        logger.info("ingest job published", extra={"document_id": str(document_id)})
