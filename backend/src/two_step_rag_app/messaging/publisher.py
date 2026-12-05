"""The port through which the api hands Documents to the worker (ADR-0015).

Publishing happens inside the database transaction that creates or resets the Document, after
the row is written and before the commit: if publishing fails, the transaction rolls back.
"""

import uuid
from typing import Protocol


class PublishError(Exception):
    """The broker did not confirm the message."""


class IngestPublisher(Protocol):
    """Publishes `api.documents.ingest` jobs and returns once the broker has confirmed them."""

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Ask the worker to index the Document; raise `PublishError` if it is not confirmed."""
        ...
