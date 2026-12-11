"""FM-20: a job whose handler keeps failing is dead-lettered after the delivery limit.

Reconciliation then takes the dead letter and fails its Document.
"""

from datetime import timedelta

import pytest
from brokers import consume_until, get_message
from fakes import (
    FakeJobPublisher,
    document_state,
    ingest_body,
    insert_document,
    scheduled_body,
    scheduled_handler,
)

from base_langchain_rag.ingestion.failures import DEAD_LETTERED_REASON
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.settings import BrokerSettings, DatabaseSettings
from base_langchain_rag.worker.maintenance import Reconciler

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


async def test_reconciliation_fails_the_document_of_a_dead_lettered_job(
    database: DatabaseSettings, broker: BrokerSettings
) -> None:
    document_id = await insert_document(database, status="processing")
    await consume_until(
        broker, ingest_body(document_id), DELIVERY_LIMIT + 1, raises=RuntimeError("db down")
    )
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    reconciler = Reconciler(
        FakeJobPublisher(), rabbitmq, stuck_after=timedelta(minutes=15), max_attempts=5
    )
    try:
        async with scheduled_handler(
            database, reconciler, queue=Queue.DOCUMENTS_RECONCILE
        ) as handler:
            await handler(scheduled_body(Queue.DOCUMENTS_RECONCILE))
    finally:
        await rabbitmq.close()

    assert await document_state(database, document_id) == ("failed", DEAD_LETTERED_REASON, 0)
    assert await get_message(broker, Queue.DOCUMENTS_INGEST.dead_letter_queue, 1) is None
