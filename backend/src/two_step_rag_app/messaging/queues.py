"""Job queues shared by publishers and consumers (ADR-0015)."""

from enum import StrEnum


class Queue(StrEnum):
    """A job queue. Its name states the origin of the job.

    Every queue, and its dead-letter queue `<name>.dlq`, is declared in
    `infra/rabbitmq/definitions.json`; services never create queues.
    """

    DOCUMENTS_INGEST = "api.documents.ingest"
    DOCUMENTS_RECONCILE = "scheduler.documents.reconcile"
    UPLOADS_PURGE_EXPIRED = "scheduler.uploads.purge-expired"

    @property
    def dead_letter_queue(self) -> str:
        """Name of the queue that receives this queue's dead-lettered messages."""
        return f"{self.value}.dlq"

    @property
    def is_scheduled(self) -> bool:
        """Whether the scheduler publishes to this queue (single active consumer)."""
        return self.value.startswith("scheduler.")
