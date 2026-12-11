"""Ingest jobs travel as JSON; a body that is not a job is recognised as malformed."""

import uuid
from datetime import UTC, datetime

import pytest

from base_langchain_rag.messaging.jobs import IngestJob, MalformedJobError, ScheduledJob
from base_langchain_rag.messaging.queues import Queue


def test_a_job_survives_the_round_trip_through_its_body() -> None:
    job = IngestJob(document_id=uuid.uuid4(), attempt=2, lookups=1)

    assert IngestJob.decode(job.encode()) == job


def test_the_api_publishes_the_first_attempt_with_no_lookup() -> None:
    document_id = uuid.uuid4()

    job = IngestJob.decode(f'{{"document_id": "{document_id}"}}'.encode())

    assert (job.document_id, job.attempt, job.lookups) == (document_id, 1, 0)


def test_follow_up_jobs_count_attempts_and_lookups_separately() -> None:
    job = IngestJob(document_id=uuid.uuid4())

    assert (job.next_attempt().attempt, job.next_attempt().lookups) == (2, 0)
    assert (job.next_lookup().attempt, job.next_lookup().lookups) == (1, 1)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"document_id": "not a uuid"}',
        b'{"document_id": "00000000-0000-0000-0000-000000000000", "attempt": 0}',
        b'{"document_id": "00000000-0000-0000-0000-000000000000", "unknown": 1}',
    ],
)
def test_a_body_that_is_not_an_ingest_job_is_malformed(body: bytes) -> None:
    with pytest.raises(MalformedJobError, match="not an ingest job"):
        IngestJob.decode(body)


def test_a_scheduled_job_is_keyed_by_its_queue_and_slot() -> None:
    slot = datetime(2026, 12, 5, 12, 15, tzinfo=UTC)

    job = ScheduledJob.for_slot(Queue.DOCUMENTS_RECONCILE, slot)

    assert job.idempotency_key == "scheduler.documents.reconcile:2026-12-05T12:15:00+00:00"
    assert job.scheduled_at == slot
    assert ScheduledJob.decode(job.encode()) == job


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"idempotency_key": "", "scheduled_at": "2026-12-05T12:15:00+00:00"}',
        b'{"idempotency_key": "key", "scheduled_at": "2026-12-05T12:15:00"}',
        b'{"idempotency_key": "key"}',
    ],
)
def test_a_body_that_is_not_a_scheduled_job_is_malformed(body: bytes) -> None:
    with pytest.raises(MalformedJobError, match="not a scheduled job"):
        ScheduledJob.decode(body)
