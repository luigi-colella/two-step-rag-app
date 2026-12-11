"""Reading a dead-letter queue (ADR-0015, ADR-0016).

Reconciliation takes the jobs that RabbitMQ dead-lettered from `api.documents.ingest` and fails
their Documents. The dead letters are taken without acknowledgement and acked only after the
database work has committed; if that work fails, they go back to the dead-letter queue.
"""

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from base_langchain_rag.messaging.queues import Queue

DEATH_HEADER = "x-death"
"""Header in which RabbitMQ records why, when and from which queue a message was dead-lettered."""


@dataclass(frozen=True)
class DeadLetter:
    """A dead-lettered message: its body and when the broker dead-lettered it."""

    body: bytes
    died_at: datetime


class DeadLetterSource(Protocol):
    """Takes the messages that a queue dead-lettered."""

    def take(self, queue: Queue, limit: int) -> AbstractAsyncContextManager[list[DeadLetter]]:
        """Take up to `limit` dead letters of `queue`.

        They leave the dead-letter queue when the context exits normally and go back to it when
        the context exits with an exception.
        """
        ...


def died_at(headers: Mapping[str, object], received_at: datetime) -> datetime:
    """When the message was dead-lettered, from its `x-death` header.

    RabbitMQ writes the time, to the second, in the header's first entry (the latest
    dead-lettering). A message without a readable time, which RabbitMQ never delivers, counts as
    dead-lettered when it was received.
    """
    deaths = headers.get(DEATH_HEADER)
    if isinstance(deaths, list) and deaths:
        first: object = deaths[0]  # pyright: ignore[reportUnknownVariableType] - a header value
        if isinstance(first, Mapping):
            time: object = first.get("time")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] - a header value
            if isinstance(time, datetime):
                return time if time.tzinfo is not None else time.replace(tzinfo=UTC)
    return received_at
