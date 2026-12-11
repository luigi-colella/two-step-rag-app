"""The messages that travel on the job queues (ADR-0015)."""

import uuid
from datetime import datetime
from typing import ClassVar, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from base_langchain_rag.messaging.queues import Queue


class MalformedJobError(Exception):
    """A message body is not a valid job: it can never succeed, so it is dead-lettered."""


class _Job(BaseModel):
    """A message body: JSON, with no field beyond those of its kind."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ClassVar[str]
    """What the job is, for the message of a `MalformedJobError`."""

    def encode(self) -> bytes:
        """Write the message body: JSON."""
        return self.model_dump_json().encode()

    @classmethod
    def decode(cls, body: bytes) -> Self:
        """Read a message body; raise `MalformedJobError` if it is not a job of this kind."""
        try:
            return cls.model_validate_json(body)
        except ValidationError as error:
            message = f"not {cls.kind}: {body[:200]!r}"
            raise MalformedJobError(message) from error


class IngestJob(_Job):
    """Index one Document: the body of an `api.documents.ingest` message.

    `attempt` counts the tries after transient failures (the api publishes attempt 1);
    `lookups` counts the retries made because the Document was not visible yet.
    """

    kind = "an ingest job"

    document_id: uuid.UUID
    attempt: int = Field(default=1, ge=1)
    lookups: int = Field(default=0, ge=0)

    def next_attempt(self) -> Self:
        """Return the job to publish after a transient failure."""
        return self.model_copy(update={"attempt": self.attempt + 1})

    def next_lookup(self) -> Self:
        """Return the job to publish when the Document is not visible yet."""
        return self.model_copy(update={"lookups": self.lookups + 1})


class ScheduledJob(_Job):
    """A maintenance Job for one slot of its schedule: the body of a `scheduler.*` message.

    `idempotency_key` is `<queue>:<slot>`; the worker records it in `job_runs`, so the Job's work
    is done at most once whatever the number of copies (ADR-0016).
    """

    kind = "a scheduled job"

    idempotency_key: str = Field(min_length=1)
    scheduled_at: AwareDatetime

    @classmethod
    def for_slot(cls, queue: Queue, slot: datetime) -> Self:
        """Return the Job that `queue` runs for the slot starting at `slot`."""
        return cls(idempotency_key=f"{queue.value}:{slot.isoformat()}", scheduled_at=slot)
