"""The ports through which services publish jobs (ADR-0015).

The api publishes an ingest job inside the database transaction that creates or resets the
Document, after the row is written and before the commit: if publishing fails, the transaction
rolls back. The worker and the scheduler publish any job through `JobPublisher`.
"""

import uuid
from datetime import timedelta
from typing import Protocol

from base_langchain_rag.messaging.queues import Queue


class PublishError(Exception):
    """The broker did not confirm the message."""


class IngestPublisher(Protocol):
    """Publishes `api.documents.ingest` jobs and returns once the broker has confirmed them."""

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Ask the worker to index the Document; raise `PublishError` if it is not confirmed."""
        ...


class JobPublisher(Protocol):
    """Publishes a job to a queue; raises `PublishError` if the broker does not confirm it."""

    async def publish(
        self,
        queue: Queue,
        body: bytes,
        *,
        delay: timedelta | None = None,
        expiration: timedelta | None = None,
    ) -> None:
        """Publish `body` to `queue`, delivered after `delay`, dropped after `expiration`."""
        ...
