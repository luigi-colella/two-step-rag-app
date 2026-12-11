"""Jobs are acked after their handler returns, and failures are requeued or dead-lettered."""

from enum import StrEnum

import aio_pika
import pytest
from aio_pika.exceptions import ChannelNotFoundEntity
from brokers import consume_until, get_message

from base_langchain_rag.messaging.consumer import consume
from base_langchain_rag.messaging.jobs import MalformedJobError
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import BrokerSettings


async def test_a_handled_job_is_acked(broker: BrokerSettings) -> None:
    received = await consume_until(broker, b"job", 1, raises=None)

    assert received == [b"job"]
    assert await get_message(broker, Queue.DOCUMENTS_INGEST.value, timeout_seconds=1) is None


async def test_a_malformed_job_is_dead_lettered_at_once(
    broker: BrokerSettings, caplog: pytest.LogCaptureFixture
) -> None:
    received = await consume_until(broker, b"junk", 1, raises=MalformedJobError("junk"))

    dead = await get_message(broker, Queue.DOCUMENTS_INGEST.dead_letter_queue)
    assert received == [b"junk"]
    assert dead is not None
    assert dead.body == b"junk"
    assert "malformed job dead-lettered" in caplog.text


class MissingQueue(StrEnum):
    """A queue name that the topology does not declare."""

    DOCUMENTS_MISSING = "api.documents.missing"


async def test_the_queue_must_exist(broker: BrokerSettings) -> None:
    connection = await aio_pika.connect(broker.rabbitmq_url)
    async with connection:

        async def handler(_body: bytes) -> None:
            raise AssertionError

        with pytest.raises(ChannelNotFoundEntity):
            await consume(
                connection,
                MissingQueue.DOCUMENTS_MISSING,  # pyright: ignore[reportArgumentType]
                handler,
                prefetch=1,
            )
