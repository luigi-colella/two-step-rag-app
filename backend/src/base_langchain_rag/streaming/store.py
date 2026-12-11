"""Runs and their replay buffers, kept in PostgreSQL (ADR-0017).

A Conversation keeps only its latest run and that run's events: starting a run deletes the
earlier ones, and its events continue the Conversation's sequence numbers. Deleting a
Conversation removes its runs with its messages and keeps its row as a tombstone (ADR-0036).
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from base_langchain_rag.db.models import Conversation, Message, RunStatus, StreamEvent, StreamRun
from base_langchain_rag.rag.conversations import conversation_title
from base_langchain_rag.rag.errors import (
    ConversationDeletedError,
    ConversationNotFoundError,
    QuestionInProgressError,
)
from base_langchain_rag.streaming.protocol import ProtocolEvent


@dataclass(frozen=True)
class Run:
    """A run that answers one Question of a Conversation."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    question_id: uuid.UUID
    answer_id: uuid.UUID
    status: RunStatus
    error: str | None
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, row: StreamRun) -> "Run":
        """Copy a stored run."""
        return cls(
            id=row.id,
            conversation_id=row.conversation_id,
            question=row.question,
            question_id=row.question_id,
            answer_id=row.answer_id,
            status=row.status,
            error=row.error,
            started_at=row.started_at,
            finished_at=row.finished_at,
        )


@dataclass(frozen=True)
class NewRun:
    """A run to start: its Question and the ids its messages will have."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    question_id: uuid.UUID | None
    """The id the client gave the Question; replaced by a new one if a message already has it."""
    answer_id: uuid.UUID
    started_at: datetime


type FirstEvents = Callable[[Run, int], list[ProtocolEvent]]
"""Builds a run's first events, numbered from the given sequence number."""


def _event_rows(run_id: uuid.UUID, events: Sequence[ProtocolEvent]) -> list[dict[str, object]]:
    return [{"run_id": run_id, "seq": event["seq"], "event": event} for event in events]


class RunStore:
    """Stores runs and their events."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        """Use the database behind `sessions`."""
        self._sessions = sessions

    async def start(
        self, new: NewRun, *, is_live: Callable[[uuid.UUID], bool], first_events: FirstEvents
    ) -> tuple[Run, int]:
        """Store a running run with its first events; return it and its next sequence number.

        One transaction. The Conversation is created if it does not exist, titled after the
        Question. Raise `ConversationDeletedError` if it was deleted, and
        `QuestionInProgressError` if another run of the Conversation is running and `is_live`.
        """
        async with self._sessions.begin() as session:
            await session.execute(
                pg_insert(Conversation)
                .values(id=new.conversation_id, title=conversation_title(new.question))
                .on_conflict_do_nothing()
            )
            deleted_at = await session.scalar(
                select(Conversation.deleted_at)
                .where(Conversation.id == new.conversation_id)
                .with_for_update()
            )
            if deleted_at is not None:
                raise ConversationDeletedError
            running = await session.scalar(
                select(StreamRun.id).where(
                    StreamRun.conversation_id == new.conversation_id,
                    StreamRun.status == RunStatus.RUNNING,
                )
            )
            if running is not None and is_live(running):
                raise QuestionInProgressError
            first_seq = (
                await session.execute(
                    select(func.coalesce(func.max(StreamEvent.seq) + 1, 0))
                    .join(StreamRun)
                    .where(StreamRun.conversation_id == new.conversation_id)
                )
            ).scalar_one()
            await session.execute(
                delete(StreamRun).where(StreamRun.conversation_id == new.conversation_id)
            )
            row = StreamRun(
                id=new.id,
                conversation_id=new.conversation_id,
                question=new.question,
                question_id=await self._free_message_id(session, new.question_id),
                answer_id=new.answer_id,
                status=RunStatus.RUNNING,
                started_at=new.started_at,
            )
            session.add(row)
            await session.flush()
            run = Run.of(row)
            events = first_events(run, first_seq)
            await session.execute(insert(StreamEvent), _event_rows(run.id, events))
        return run, first_seq + len(events)

    async def delete(
        self,
        conversation_id: uuid.UUID,
        *,
        deleted_at: datetime,
        stop_runs: Callable[[], Awaitable[None]],
    ) -> None:
        """Delete the Conversation's messages, Citations, runs and events; keep a tombstone.

        One transaction. The Conversation is locked first, so no run starts and no Answer is
        stored meanwhile; then `stop_runs` is awaited, for the runs still answering to end.
        Raise `ConversationNotFoundError` or `ConversationDeletedError`.
        """
        async with self._sessions.begin() as session:
            conversation = await session.scalar(
                select(Conversation).where(Conversation.id == conversation_id).with_for_update()
            )
            if conversation is None:
                raise ConversationNotFoundError
            if conversation.deleted_at is not None:
                raise ConversationDeletedError
            await stop_runs()
            await session.execute(
                delete(StreamRun).where(StreamRun.conversation_id == conversation_id)
            )
            await session.execute(delete(Message).where(Message.conversation_id == conversation_id))
            conversation.title = ""
            conversation.deleted_at = deleted_at

    @staticmethod
    async def _free_message_id(session: AsyncSession, wanted: uuid.UUID | None) -> uuid.UUID:
        if wanted is None or await session.get(Message, wanted) is not None:
            return uuid.uuid4()
        return wanted

    async def append(self, run_id: uuid.UUID, events: Sequence[ProtocolEvent]) -> None:
        """Store events of a run."""
        async with self._sessions.begin() as session:
            await session.execute(insert(StreamEvent), _event_rows(run_id, events))

    async def finish(
        self,
        run_id: uuid.UUID,
        *,
        status: RunStatus,
        error: str | None,
        finished_at: datetime,
        events: Sequence[ProtocolEvent],
    ) -> None:
        """End a running run with its last events, in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(StreamRun)
                .where(StreamRun.id == run_id)
                .values(status=status, error=error, finished_at=finished_at)
            )
            await session.execute(insert(StreamEvent), _event_rows(run_id, events))

    async def events_after(self, conversation_id: uuid.UUID, seq: int) -> list[ProtocolEvent]:
        """Return the Conversation's events numbered after `seq`, in order."""
        async with self._sessions() as session:
            events = await session.scalars(
                select(StreamEvent.event)
                .join(StreamRun)
                .where(StreamRun.conversation_id == conversation_id, StreamEvent.seq > seq)
                .order_by(StreamEvent.seq)
            )
            return list(events)

    async def latest_run(self, conversation_id: uuid.UUID) -> Run | None:
        """Return the Conversation's latest run, if it has one."""
        async with self._sessions() as session:
            row = await session.scalar(
                select(StreamRun)
                .where(StreamRun.conversation_id == conversation_id)
                .order_by(StreamRun.started_at.desc())
                .limit(1)
            )
            return None if row is None else Run.of(row)

    async def running_runs(self) -> list[tuple[Run, int]]:
        """Return every running run, with the sequence number its next event takes."""
        async with self._sessions() as session:
            rows = await session.execute(
                select(StreamRun, func.coalesce(func.max(StreamEvent.seq) + 1, 0))
                .outerjoin(StreamEvent)
                .where(StreamRun.status == RunStatus.RUNNING)
                .group_by(StreamRun.id)
            )
            return [(Run.of(row), next_seq) for row, next_seq in rows]
