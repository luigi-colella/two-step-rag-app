"""FM-23: a scheduled Job waited too long (the worker was down); it is not run.

The broker drops the message once it expires, one interval after publication; a copy older
than one interval that is delivered anyway is skipped by the worker.
"""

from datetime import timedelta

from brokers import get_message
from fakes import FakeClock, execute, insert_pending_upload, scheduled_body, scheduled_handler

from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.scheduler.service import publish_job
from base_langchain_rag.settings import BrokerSettings, DatabaseSettings
from base_langchain_rag.worker.maintenance import purge_expired_uploads


async def test_a_job_older_than_its_interval_is_skipped(database: DatabaseSettings) -> None:
    clock = FakeClock()
    body = scheduled_body(scheduled_at=clock.now)
    clock.advance(timedelta(minutes=15, seconds=1))
    expired = await insert_pending_upload(database, expires_in=-timedelta(minutes=1))

    async with scheduled_handler(
        database, purge_expired_uploads, interval=timedelta(minutes=15), clock=clock
    ) as handler:
        await handler(body)

    assert await execute(database, "SELECT id FROM pending_uploads") == [(expired,)]
    assert await execute(database, "SELECT count(*) FROM job_runs") == [(0,)]


async def test_the_broker_drops_a_job_nobody_took_within_its_interval(
    broker: BrokerSettings,
) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        job = await publish_job(
            rabbitmq, Queue.UPLOADS_PURGE_EXPIRED, timedelta(seconds=1), FakeClock()
        )
    finally:
        await rabbitmq.close()

    dropped = await get_message(broker, Queue.UPLOADS_PURGE_EXPIRED.dead_letter_queue)

    assert job is not None
    assert dropped is not None
    assert dropped.headers["x-first-death-reason"] == "expired"
