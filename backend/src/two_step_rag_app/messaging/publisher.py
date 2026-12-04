"""The port through which the api hands Documents to the worker (ADR-0015).

Publishing happens inside the database transaction that creates or resets the Document, after
the row is written and before the commit: if publishing fails, the transaction rolls back.
"""

import logging
import uuid
from typing import Protocol

logger = logging.getLogger(__name__)


class PublishError(Exception):
    """The broker did not confirm the message."""


class IngestPublisher(Protocol):
    """Publishes `api.documents.ingest` jobs and returns once the broker has confirmed them."""

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Ask the worker to index the Document; raise `PublishError` if it is not confirmed."""
        ...


class InMemoryIngestPublisher:
    """Keeps published jobs in a list: the api's publisher until the RabbitMQ one exists."""

    def __init__(self) -> None:
        """Start with no published jobs."""
        self.published: list[uuid.UUID] = []

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Record the job."""
        self.published.append(document_id)
        logger.info("ingest job kept in memory", extra={"document_id": str(document_id)})
