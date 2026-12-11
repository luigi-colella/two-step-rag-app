"""Reconciliation repairs Documents in ingestion; the purge deletes expired Pending Uploads."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from fakes import (
    FakeDeadLetters,
    FakeJobPublisher,
    document_state,
    execute,
    ingest_body,
    insert_document,
    insert_pending_upload,
    make_stuck,
    scheduled_body,
    scheduled_handler,
)

from base_langchain_rag.ingestion.failures import DEAD_LETTERED_REASON, EXHAUSTED_REASON
from base_langchain_rag.messaging.dead_letters import DeadLetter
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import DatabaseSettings
from base_langchain_rag.worker.maintenance import (
    DEAD_LETTER_BATCH,
    Reconciler,
    purge_expired_uploads,
)

MAX_ATTEMPTS = 3


@asynccontextmanager
async def reconcile(
    database: DatabaseSettings,
    *letters: DeadLetter,
    publisher: FakeJobPublisher | None = None,
) -> AsyncGenerator[tuple[FakeJobPublisher, FakeDeadLetters]]:
    """Run one reconciliation Job on exit; yield its publisher and dead letters."""
    publisher = publisher if publisher is not None else FakeJobPublisher()
    dead_letters = FakeDeadLetters(*letters)
    reconciler = Reconciler(
        publisher,
        dead_letters,
        stuck_after=timedelta(minutes=15),
        max_attempts=MAX_ATTEMPTS,
    )
    yield publisher, dead_letters
    async with scheduled_handler(database, reconciler, queue=Queue.DOCUMENTS_RECONCILE) as handler:
        await handler(scheduled_body(Queue.DOCUMENTS_RECONCILE))


def _dead_letter(document_id: uuid.UUID, died_at: datetime) -> DeadLetter:
    return DeadLetter(ingest_body(document_id), died_at)


async def _status_changed_at(database: DatabaseSettings, document_id: uuid.UUID) -> datetime:
    ((changed_at,),) = await execute(
        database, "SELECT status_changed_at FROM documents WHERE id = :id", id=document_id
    )
    return changed_at


async def _died_later(database: DatabaseSettings, document_id: uuid.UUID) -> DeadLetter:
    """Return a dead letter of the Document's job, dead-lettered after its last status change."""
    changed_at = await _status_changed_at(database, document_id)
    return _dead_letter(document_id, changed_at + timedelta(seconds=5))


async def test_a_document_whose_job_was_dead_lettered_fails(database: DatabaseSettings) -> None:
    document_id = await insert_document(database, status="processing")
    letter = await _died_later(database, document_id)

    async with reconcile(database, letter) as (publisher, dead_letters):
        pass

    assert await document_state(database, document_id) == ("failed", DEAD_LETTERED_REASON, 0)
    assert dead_letters.letters == []
    assert dead_letters.taken == [(Queue.DOCUMENTS_INGEST, DEAD_LETTER_BATCH)]
    assert publisher.published == []


async def test_a_dead_letter_from_the_same_second_still_fails_the_document(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database, status="processing")
    changed_at = await _status_changed_at(database, document_id)

    async with reconcile(database, _dead_letter(document_id, changed_at.replace(microsecond=0))):
        pass

    assert (await document_state(database, document_id))[0] == "failed"


async def test_a_dead_letter_older_than_a_retry_leaves_the_document_alone(
    database: DatabaseSettings,
) -> None:
    document_id = await insert_document(database)
    retried_at = await _status_changed_at(database, document_id)
    letter = _dead_letter(document_id, retried_at - timedelta(seconds=2))

    async with reconcile(database, letter) as (_, dead_letters):
        pass

    assert await document_state(database, document_id) == ("pending", None, 0)
    assert dead_letters.letters == []


@pytest.mark.parametrize("status", ["indexed", "failed"])
async def test_a_dead_letter_of_a_finished_document_changes_nothing(
    database: DatabaseSettings, status: str
) -> None:
    document_id = await insert_document(database, status=status)
    before = await document_state(database, document_id)

    async with reconcile(database, await _died_later(database, document_id)):
        pass

    assert await document_state(database, document_id) == before


async def test_a_malformed_dead_letter_is_dropped(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    document_id = await insert_document(database, status="processing")
    junk = DeadLetter(b"junk", datetime.now(UTC))
    letter = await _died_later(database, document_id)

    async with reconcile(database, junk, letter) as (_, dead_letters):
        pass

    assert dead_letters.letters == []
    assert (await document_state(database, document_id))[0] == "failed"
    assert "malformed dead letter dropped" in caplog.text


async def test_a_stuck_document_is_queued_again_with_its_next_attempt(
    database: DatabaseSettings,
) -> None:
    pending = await insert_document(database)
    await make_stuck(database, pending)
    processing = await insert_document(database, "# Other\n\nText.", status="processing")
    await make_stuck(database, processing, attempts=MAX_ATTEMPTS - 1)

    async with reconcile(database) as (publisher, _):
        pass

    jobs = {job.job.document_id: job.job.attempt for job in publisher.published}
    assert jobs == {pending: 1, processing: MAX_ATTEMPTS}
    assert all(job.queue is Queue.DOCUMENTS_INGEST for job in publisher.published)
    assert all(job.delay is None for job in publisher.published)
    restarted = await execute(
        database,
        "SELECT count(*) FROM documents WHERE status_changed_at > now() - interval '1 minute'",
    )
    assert restarted == [(2,)]


async def test_a_stuck_document_out_of_attempts_fails(database: DatabaseSettings) -> None:
    document_id = await insert_document(database, status="processing")
    await make_stuck(database, document_id, attempts=MAX_ATTEMPTS)

    async with reconcile(database) as (publisher, _):
        pass

    assert await document_state(database, document_id) == (
        "failed",
        EXHAUSTED_REASON,
        MAX_ATTEMPTS,
    )
    assert publisher.published == []


async def test_documents_in_ingestion_for_less_than_the_threshold_are_left_alone(
    database: DatabaseSettings,
) -> None:
    pending = await insert_document(database)
    exhausted = await insert_document(database, "# Other\n\nText.", status="processing")
    await execute(
        database, "UPDATE documents SET ingest_attempts = :n WHERE id = :id", n=9, id=exhausted
    )

    async with reconcile(database) as (publisher, _):
        pass

    assert publisher.published == []
    assert await document_state(database, pending) == ("pending", None, 0)
    assert await document_state(database, exhausted) == ("processing", None, 9)


async def test_finished_documents_are_never_queued_again(database: DatabaseSettings) -> None:
    for status in ("indexed", "failed"):
        await make_stuck(database, await insert_document(database, status, status=status))

    async with reconcile(database) as (publisher, _):
        pass

    assert publisher.published == []


async def test_expired_pending_uploads_are_deleted_and_the_others_kept(
    database: DatabaseSettings,
) -> None:
    await insert_pending_upload(database, expires_in=-timedelta(seconds=1))
    kept = await insert_pending_upload(database, expires_in=timedelta(minutes=30))

    async with scheduled_handler(database, purge_expired_uploads) as handler:
        await handler(scheduled_body())

    assert await execute(database, "SELECT id FROM pending_uploads") == [(kept,)]
