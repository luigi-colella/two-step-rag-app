"""The messages that travel on the job queues (ADR-0015)."""

import uuid
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class MalformedJobError(Exception):
    """A message body is not a valid job: it can never succeed, so it is dead-lettered."""


class IngestJob(BaseModel):
    """Index one Document: the body of an `api.documents.ingest` message.

    `attempt` counts the tries after transient failures (the api publishes attempt 1);
    `lookups` counts the retries made because the Document was not visible yet.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: uuid.UUID
    attempt: int = Field(default=1, ge=1)
    lookups: int = Field(default=0, ge=0)

    def encode(self) -> bytes:
        """Write the message body: JSON."""
        return self.model_dump_json().encode()

    @classmethod
    def decode(cls, body: bytes) -> Self:
        """Read a message body; raise `MalformedJobError` if it is not an ingest job."""
        try:
            return cls.model_validate_json(body)
        except ValidationError as error:
            message = f"not an ingest job: {body[:200]!r}"
            raise MalformedJobError(message) from error

    def next_attempt(self) -> Self:
        """Return the job to publish after a transient failure."""
        return self.model_copy(update={"attempt": self.attempt + 1})

    def next_lookup(self) -> Self:
        """Return the job to publish when the Document is not visible yet."""
        return self.model_copy(update={"lookups": self.lookups + 1})
