"""FM-52: reconciliation fails before it commits; nothing changes and the Job runs again.

The transaction rolls back (including the `job_runs` entry), the dead letters go back to the
dead-letter queue, and the exception requeues the message, so the Job runs again in full.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fakes import (
    FakeDeadLetters,
    FakeJobPublisher,
    document_state,
    execute,
    ingest_body,
    insert_document,
    make_stuck,
    scheduled_body,
    scheduled_handler,
)

from two_step_rag_app.messaging.dead_letters import DeadLetter
from two_step_rag_app.messaging.publisher import PublishError
from two_step_rag_app.messaging.queues import Queue
from two_step_rag_app.settings import DatabaseSettings
from two_step_rag_app.worker.maintenance import Reconciler


async def test_a_refused_republish_rolls_back_the_whole_reconciliation(
    database: DatabaseSettings,
) -> None:
    dead = await insert_document(database, status="processing")
    stuck = await insert_document(database, "# Stuck\n\nText.")
    await make_stuck(database, stuck)
    letter = DeadLetter(ingest_body(dead), datetime.now(UTC) + timedelta(minutes=1))
    publisher, dead_letters = FakeJobPublisher(), FakeDeadLetters(letter)
    publisher.refuse = True
    reconciler = Reconciler(
        publisher, dead_letters, stuck_after=timedelta(minutes=15), max_attempts=3
    )

    async with scheduled_handler(database, reconciler, queue=Queue.DOCUMENTS_RECONCILE) as handler:
        with pytest.raises(PublishError):
            await handler(scheduled_body(Queue.DOCUMENTS_RECONCILE))

    assert await document_state(database, dead) == ("processing", None, 0)
    assert await document_state(database, stuck) == ("pending", None, 0)
    assert await execute(
        database,
        "SELECT count(*) FROM documents WHERE status_changed_at < now() - interval '30 minutes'",
    ) == [(1,)]
    assert dead_letters.letters == [letter]
    assert await execute(database, "SELECT count(*) FROM job_runs") == [(0,)]
