"""The scheduler publishes each maintenance Job once per slot, at start and on its timetable."""

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from brokers import consume_messages
from fakes import FakeClock, FakeJobPublisher

from base_langchain_rag.messaging.jobs import ScheduledJob
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.scheduler.service import (
    EPOCH,
    create_scheduler,
    publish_job,
    run_scheduler,
    slot_start,
)
from base_langchain_rag.settings import BrokerSettings, SchedulerSettings

FIFTEEN_MINUTES = timedelta(minutes=15)


@pytest.mark.parametrize(
    ("now", "start"),
    [
        (datetime(2026, 12, 5, 12, 0, tzinfo=UTC), datetime(2026, 12, 5, 12, 0, tzinfo=UTC)),
        (
            datetime(2026, 12, 5, 12, 14, 59, 999999, tzinfo=UTC),
            datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
        ),
        (datetime(2026, 12, 5, 12, 15, tzinfo=UTC), datetime(2026, 12, 5, 12, 15, tzinfo=UTC)),
    ],
)
def test_slots_are_aligned_on_the_interval(now: datetime, start: datetime) -> None:
    assert slot_start(now, FIFTEEN_MINUTES) == start


async def test_a_job_is_published_for_the_current_slot_and_expires_after_an_interval() -> None:
    publisher, clock = FakeJobPublisher(), FakeClock()
    clock.now = datetime(2026, 12, 5, 12, 7, tzinfo=UTC)

    job = await publish_job(publisher, Queue.DOCUMENTS_RECONCILE, FIFTEEN_MINUTES, clock)

    assert job == ScheduledJob(
        idempotency_key="scheduler.documents.reconcile:2026-12-05T12:00:00+00:00",
        scheduled_at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
    )
    (message,) = publisher.messages
    assert message.queue is Queue.DOCUMENTS_RECONCILE
    assert ScheduledJob.decode(message.body) == job
    assert message.expiration == FIFTEEN_MINUTES


async def test_two_publications_in_one_slot_carry_the_same_idempotency_key() -> None:
    publisher, clock = FakeJobPublisher(), FakeClock()
    clock.now = datetime(2026, 12, 5, 12, 1, tzinfo=UTC)

    first = await publish_job(publisher, Queue.UPLOADS_PURGE_EXPIRED, FIFTEEN_MINUTES, clock)
    clock.advance(timedelta(minutes=10))
    second = await publish_job(publisher, Queue.UPLOADS_PURGE_EXPIRED, FIFTEEN_MINUTES, clock)

    assert first is not None
    assert second == first


def test_each_job_runs_at_start_then_on_its_aligned_timetable() -> None:
    clock = FakeClock()
    intervals = {
        Queue.DOCUMENTS_RECONCILE: FIFTEEN_MINUTES,
        Queue.UPLOADS_PURGE_EXPIRED: timedelta(minutes=1),
    }

    scheduler = create_scheduler(FakeJobPublisher(), intervals, clock)

    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {queue.value for queue in intervals}
    for queue, interval in intervals.items():
        job = jobs[queue.value]
        assert job.next_run_time == clock.now
        assert job.trigger.interval == interval
        assert job.trigger.start_date == EPOCH
        assert (job.coalesce, job.max_instances) == (True, 1)
        assert job.misfire_grace_time == interval.total_seconds()


async def test_the_scheduler_publishes_every_job_at_start_and_every_interval() -> None:
    publisher = FakeJobPublisher()
    scheduler = create_scheduler(
        publisher,
        {Queue.DOCUMENTS_RECONCILE: timedelta(seconds=1)},
    )

    scheduler.start()
    try:
        async with asyncio.timeout(10):
            while len(publisher.messages) < 3:  # noqa: ASYNC110 - polling the fake publisher
                await asyncio.sleep(0.05)
    finally:
        scheduler.shutdown(wait=False)

    keys = [ScheduledJob.decode(message.body).idempotency_key for message in publisher.messages]
    slots = [ScheduledJob.decode(message.body).scheduled_at for message in publisher.messages]
    assert len(set(keys)) == len(keys)
    assert all((slot - EPOCH) % timedelta(seconds=1) == timedelta(0) for slot in slots)


def _settings(broker: BrokerSettings, heartbeat: Path) -> SchedulerSettings:
    return SchedulerSettings(
        **broker.model_dump(),
        heartbeat_file=heartbeat,
        heartbeat_interval_seconds=0.1,
    )


async def test_the_scheduler_publishes_to_rabbitmq_until_stopped(
    broker: BrokerSettings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    stop = asyncio.Event()
    scheduler = asyncio.create_task(run_scheduler(_settings(broker, tmp_path / "beat"), stop=stop))
    try:
        received = await consume_messages(
            broker, [Queue.DOCUMENTS_RECONCILE, Queue.UPLOADS_PURGE_EXPIRED]
        )
    finally:
        stop.set()
        await asyncio.wait_for(scheduler, timeout=10)

    assert set(received) == {Queue.DOCUMENTS_RECONCILE, Queue.UPLOADS_PURGE_EXPIRED}
    for queue, message in received.items():
        assert ScheduledJob.decode(message.body).idempotency_key.startswith(f"{queue.value}:")
        assert message.expiration == pytest.approx(900)
    assert (tmp_path / "beat").exists()
    assert "scheduler started" in caplog.text
    assert "scheduler stopped" in caplog.text


@pytest.mark.usefixtures("restore_signal_handlers")
async def test_the_scheduler_stops_on_sigterm(broker: BrokerSettings, tmp_path: Path) -> None:
    scheduler = asyncio.create_task(run_scheduler(_settings(broker, tmp_path / "beat")))
    async with asyncio.timeout(20):
        while not (tmp_path / "beat").exists():  # noqa: ASYNC110 - polling the heartbeat file
            await asyncio.sleep(0.1)

    handler = signal.getsignal(signal.SIGTERM)
    assert callable(handler)
    handler(signal.SIGTERM, None)

    await asyncio.wait_for(scheduler, timeout=10)
    assert scheduler.done()
