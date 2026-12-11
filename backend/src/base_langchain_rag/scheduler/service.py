"""The scheduler: publishes the maintenance Jobs on a timetable (ADR-0016).

APScheduler 3 runs one timetable per scheduler queue. Slots are aligned on multiples of the
interval since the Unix epoch, so every scheduler instance (after a restart, or two during a
deployment) gives a slot the same idempotency key, and the worker runs it once. Each Job also
runs at start, for the current slot, so maintenance follows a deployment without waiting.

A Job's message expires after one interval: Jobs never pile up while the worker is down. If
the broker does not confirm a Job, the failure is logged and the next slot publishes again
(FM-51). The scheduler has no database access.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from base_langchain_rag.clock import Clock, utc_now
from base_langchain_rag.heartbeat import beat_until_stopped, install_stop_handlers
from base_langchain_rag.messaging.jobs import ScheduledJob
from base_langchain_rag.messaging.publisher import JobPublisher, PublishError
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.settings import SchedulerSettings

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
"""The origin of every timetable: slots start at whole multiples of the interval after it."""

logger = logging.getLogger(__name__)


def slot_start(now: datetime, interval: timedelta) -> datetime:
    """Return the start of the slot of length `interval` that contains `now`."""
    return now - (now - EPOCH) % interval


async def publish_job(
    publisher: JobPublisher, queue: Queue, interval: timedelta, clock: Clock
) -> ScheduledJob | None:
    """Publish the Job of `queue` for the current slot; `None` if the broker refused it."""
    job = ScheduledJob.for_slot(queue, slot_start(clock(), interval))
    log = {"queue": queue.value, "idempotency_key": job.idempotency_key}
    try:
        await publisher.publish(queue, job.encode(), expiration=interval)
    except PublishError:
        logger.warning("scheduled job not published", exc_info=True, extra=log)
        return None
    logger.info("scheduled job published", extra=log)
    return job


def create_scheduler(
    publisher: JobPublisher, intervals: dict[Queue, timedelta], clock: Clock = utc_now
) -> AsyncIOScheduler:
    """Build an APScheduler that publishes each queue's Job every interval and once at start."""
    scheduler = AsyncIOScheduler(timezone=UTC)
    for queue, interval in intervals.items():
        scheduler.add_job(
            publish_job,
            IntervalTrigger(seconds=interval.total_seconds(), start_date=EPOCH, timezone=UTC),
            args=(publisher, queue, interval, clock),
            id=queue.value,
            name=queue.value,
            coalesce=True,
            max_instances=1,
            # A late run publishes the slot it runs in, so lateness up to an interval is fine.
            misfire_grace_time=round(interval.total_seconds()),
            next_run_time=clock(),
        )
    return scheduler


async def run_scheduler(
    settings: SchedulerSettings,
    *,
    stop: asyncio.Event | None = None,
    clock: Clock = utc_now,
) -> None:
    """Publish the Jobs until `stop` is set, by default on SIGTERM or SIGINT."""
    if stop is None:
        stop = asyncio.Event()
        install_stop_handlers(stop)
    broker = RabbitMQ(settings.rabbitmq_url, timeout_seconds=settings.rabbitmq_timeout_seconds)
    try:
        connection = await broker.connection()
        scheduler = create_scheduler(broker, settings.intervals, clock)
        scheduler.start()
        logger.info("scheduler started")
        try:
            await beat_until_stopped(
                settings.heartbeat_file,
                settings.heartbeat_interval_seconds,
                stop,
                alive=connection.connected.is_set,
            )
        finally:
            scheduler.shutdown(wait=False)
    finally:
        await broker.close()
    logger.info("scheduler stopped")
