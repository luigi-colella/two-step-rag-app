"""FM-20: a job whose handler keeps failing is dead-lettered after the delivery limit."""

import pytest
from brokers import consume_until, get_message

from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.settings import BrokerSettings

DELIVERY_LIMIT = 5
"""The `delivery-limit` of the `job-queues` policy in infra/rabbitmq/definitions.json."""


async def test_a_poison_message_is_retried_then_dead_lettered(
    broker: BrokerSettings, caplog: pytest.LogCaptureFixture
) -> None:
    received = await consume_until(
        broker, b"poison", DELIVERY_LIMIT + 1, raises=RuntimeError("handler bug")
    )

    dead = await get_message(broker, Queue.DOCUMENTS_INGEST.dead_letter_queue)
    assert received == [b"poison"] * (DELIVERY_LIMIT + 1)
    assert dead is not None
    assert dead.headers["x-first-death-reason"] == "delivery_limit"
    assert await get_message(broker, Queue.DOCUMENTS_INGEST.value, timeout_seconds=1) is None
    assert "job failed, requeued" in caplog.text
