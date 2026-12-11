"""Threads: Conversations answered as runs whose events clients follow and replay (ADR-0017).

`run.start` stores the run and its first events, then answers in a task of the api process:
the graph runs with LangChain's event streaming (`astream_events(version="v3")`), and every
event sent to clients is stored first, then announced to the subscriptions of the thread. A
subscription reads the stored events after its cursor, so a client that reconnects with the
last sequence number it saw misses nothing and gets nothing twice (FM-33).

Runs live in the api process: at shutdown the running ones fail, and at start any run left
running by a crash is failed, so that no client waits forever.

Deleting a thread (ADR-0036) stops its running run, deletes the Conversation and ends the
thread's subscriptions; the client's reconnection is then refused.
"""

import asyncio
import logging
import uuid
import warnings
from collections import defaultdict
from collections.abc import AsyncGenerator, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from langchain_core._api import LangChainBetaWarning
from langgraph.stream.transformers import CustomTransformer
from sqlalchemy.exc import DBAPIError

from base_langchain_rag.clock import Clock, utc_now
from base_langchain_rag.db.models import RunStatus
from base_langchain_rag.rag.conversations import Conversations, checked_question, trace_config
from base_langchain_rag.rag.errors import (
    AiQuotaExhaustedError,
    ConversationDeletedError,
    QuestionError,
    is_quota_exhausted,
)
from base_langchain_rag.rag.graph import GraphAnswer
from base_langchain_rag.streaming.protocol import (
    GraphEvents,
    PendingQuestion,
    ProtocolEvent,
    Subscription,
    asked_question,
    lifecycle_event,
    matches,
    stamped,
    thread_state,
    thread_values,
    values_event,
)
from base_langchain_rag.streaming.store import NewRun, Run, RunStore

logger = logging.getLogger(__name__)

RUN_TIMEOUT_SECONDS = 180.0
"""Time an Answer may take before its run fails (FM-54)."""

FAILED_MESSAGE = "The question could not be answered. Please try again."
TIMEOUT_MESSAGE = "The answer took too long. Please ask again."
RESTARTED_MESSAGE = "The service restarted before the answer was complete. Please ask again."
DELETED_MESSAGE = ConversationDeletedError().message


def failure_message(error: BaseException) -> str:
    """Return what the user reads when a run fails with `error`."""
    if isinstance(error, QuestionError):
        return error.message
    if is_quota_exhausted(error):
        return AiQuotaExhaustedError().message
    if isinstance(error, TimeoutError):
        return TIMEOUT_MESSAGE
    return FAILED_MESSAGE


@dataclass(eq=False)
class Listener:
    """A subscription's view of its thread: woken on new events, ended when it is deleted."""

    wake: asyncio.Event = field(default_factory=asyncio.Event)
    ended: bool = False


class Signals:
    """Wakes the subscriptions of a thread when it has new events, or ends them."""

    def __init__(self) -> None:
        """Start with no subscription."""
        self._listeners: defaultdict[uuid.UUID, set[Listener]] = defaultdict(set)

    @contextmanager
    def listen(self, thread_id: uuid.UUID) -> Generator[Listener]:
        """Yield a listener woken whenever the thread has new events or ends."""
        listener = Listener()
        self._listeners[thread_id].add(listener)
        try:
            yield listener
        finally:
            self._listeners[thread_id].discard(listener)
            if not self._listeners[thread_id]:
                del self._listeners[thread_id]

    def notify(self, thread_id: uuid.UUID) -> None:
        """Wake every subscription of the thread."""
        for listener in self._listeners.get(thread_id, ()):
            listener.wake.set()

    def end(self, thread_id: uuid.UUID) -> None:
        """End every subscription of the thread."""
        for listener in self._listeners.get(thread_id, ()):
            listener.ended = True
            listener.wake.set()


def _numbered(
    events: list[ProtocolEvent], *, run_id: uuid.UUID, first_seq: int, timestamp: datetime
) -> list[ProtocolEvent]:
    return [
        stamped(event, run_id=run_id, seq=first_seq + offset, timestamp=timestamp)
        for offset, event in enumerate(events)
    ]


@dataclass
class _LiveRun:
    """A run answering in this process, and the sequence number of its next event."""

    run: Run
    next_seq: int
    cancel_message: str = RESTARTED_MESSAGE
    """What the user reads if the run is cancelled."""


class Threads:
    """Starts runs, serves thread states and streams events of threads."""

    def __init__(
        self,
        conversations: Conversations,
        store: RunStore,
        *,
        clock: Clock = utc_now,
        timeout_seconds: float = RUN_TIMEOUT_SECONDS,
    ) -> None:
        """Answer with `conversations`, keeping runs and events in `store`."""
        self._conversations = conversations
        self._store = store
        self._clock = clock
        self._timeout_seconds = timeout_seconds
        self._signals = Signals()
        self._tasks: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._live: dict[uuid.UUID, _LiveRun] = {}

    def _is_live(self, run_id: uuid.UUID) -> bool:
        return run_id in self._tasks

    async def start_run(self, thread_id: uuid.UUID, run_input: object) -> uuid.UUID:
        """Start answering the Question in `run_input`; return the run id.

        Raise `InvalidQuestionError` if the input holds no valid Question,
        `ConversationDeletedError` if the thread was deleted and `QuestionInProgressError` while
        another Question of the thread is being answered.
        """
        asked = asked_question(run_input)
        question = checked_question(asked.text)
        now = self._clock()
        new = NewRun(
            id=uuid.uuid4(),
            conversation_id=thread_id,
            question=question,
            question_id=asked.message_id,
            answer_id=uuid.uuid4(),
            started_at=now,
        )
        transcript = await self._conversations.transcript(thread_id) or []

        def first_events(run: Run, seq: int) -> list[ProtocolEvent]:
            values = thread_values(transcript, PendingQuestion(run.question_id, run.question))
            return _numbered(
                [lifecycle_event("running"), values_event(values)],
                run_id=run.id,
                first_seq=seq,
                timestamp=now,
            )

        run, next_seq = await self._store.start(
            new, is_live=self._is_live, first_events=first_events
        )
        live = _LiveRun(run, next_seq)
        self._live[run.id] = live
        self._tasks[run.id] = asyncio.create_task(self._execute(live), name=f"run {run.id}")
        self._signals.notify(thread_id)
        return run.id

    async def _publish(self, live: _LiveRun, events: list[ProtocolEvent]) -> None:
        if not events:
            return
        numbered = _numbered(
            events, run_id=live.run.id, first_seq=live.next_seq, timestamp=self._clock()
        )
        await self._store.append(live.run.id, numbered)
        live.next_seq += len(numbered)
        self._signals.notify(live.run.conversation_id)

    async def _finish(
        self, live: _LiveRun, status: RunStatus, events: list[ProtocolEvent], error: str | None
    ) -> None:
        now = self._clock()
        numbered = _numbered(events, run_id=live.run.id, first_seq=live.next_seq, timestamp=now)
        await self._store.finish(
            live.run.id, status=status, error=error, finished_at=now, events=numbered
        )
        live.next_seq += len(numbered)
        self._signals.notify(live.run.conversation_id)

    async def _answer(self, live: _LiveRun) -> GraphAnswer:
        """Run the graph, publishing the Answer's tokens; return the Answer."""
        run = live.run
        history = await self._conversations.history(run.conversation_id)
        converter = GraphEvents(run.answer_id)
        with warnings.catch_warnings():
            # Event streaming v3 is experimental: its versions are pinned (ADR-0017).
            warnings.simplefilter("ignore", LangChainBetaWarning)
            with self._conversations.tracing():
                stream = await self._conversations.graph.astream_events(
                    {"question": run.question, "history": history},
                    trace_config(run.conversation_id, run.question_id, run.answer_id),
                    version="v3",
                    transformers=[CustomTransformer],
                )
                try:
                    async for event in stream:
                        await self._publish(live, converter.convert(event))
                finally:
                    await stream.abort()
        events, answer = converter.finish()
        await self._publish(live, events)
        return answer

    async def _execute(self, live: _LiveRun) -> None:
        """Answer, store the Question and its Answer, and end the run."""
        run = live.run
        try:
            async with asyncio.timeout(self._timeout_seconds):
                answer = await self._answer(live)
            await self._conversations.save(
                run.question,
                answer,
                run.conversation_id,
                question_id=run.question_id,
                answer_id=run.answer_id,
            )
            transcript = await self._conversations.transcript(run.conversation_id) or []
            await self._finish(
                live,
                RunStatus.COMPLETED,
                [values_event(thread_values(transcript)), lifecycle_event("completed")],
                None,
            )
        except asyncio.CancelledError:
            await self._fail(live, live.cancel_message)
            raise
        except Exception as error:
            logger.exception("question not answered", extra={"run_id": str(run.id)})
            await self._fail(live, failure_message(error))
        finally:
            del self._tasks[run.id]
            del self._live[run.id]

    async def _fail(self, live: _LiveRun, message: str) -> None:
        try:
            await self._finish(
                live, RunStatus.FAILED, [lifecycle_event("failed", error=message)], message
            )
        except Exception:
            logger.exception("the end of a run was not stored", extra={"run_id": str(live.run.id)})

    async def state(self, thread_id: uuid.UUID) -> dict[str, Any] | None:
        """Return the thread state, or `None` if the thread does not exist.

        Raise `ConversationDeletedError` if it was deleted.
        """
        transcript = await self._conversations.transcript(thread_id)
        if transcript is None:
            return None
        run = await self._store.latest_run(thread_id)
        running = run is not None and run.status is RunStatus.RUNNING and self._is_live(run.id)
        if run is not None and running:
            values = thread_values(transcript, PendingQuestion(run.question_id, run.question))
            created_at = run.started_at
        else:
            values = thread_values(transcript)
            created_at = None if run is None else run.finished_at
        return thread_state(
            thread_id,
            values,
            running=running,
            checkpoint_id=None if run is None else run.id,
            created_at=created_at,
        )

    async def subscribe(
        self, thread_id: uuid.UUID, subscription: Subscription, since: int | None = None
    ) -> AsyncGenerator[ProtocolEvent]:
        """Yield the thread's events numbered after `since` (all if `None`), then new ones.

        Ends only when the thread is deleted, or was already deleted (`is_deleted` tells it
        before streaming); otherwise the client closes the stream.
        """
        cursor = -1 if since is None else since
        with self._signals.listen(thread_id) as listener:
            if await self.is_deleted(thread_id):
                return
            while True:
                listener.wake.clear()
                for event in await self._store.events_after(thread_id, cursor):
                    cursor = event["seq"]
                    if matches(event, subscription):
                        yield event
                await listener.wake.wait()
                if listener.ended:
                    return

    async def is_deleted(self, thread_id: uuid.UUID) -> bool:
        """Tell whether the thread was deleted."""
        return await self._conversations.is_deleted(thread_id)

    async def delete(self, thread_id: uuid.UUID) -> None:
        """Delete the thread's Conversation, stopping its running run; end its subscriptions.

        The run fails with `DELETED_MESSAGE`. Raise `ConversationNotFoundError` or
        `ConversationDeletedError`.
        """

        async def stop_runs() -> None:
            await self._stop_runs(thread_id, DELETED_MESSAGE)

        await self._store.delete(thread_id, deleted_at=self._clock(), stop_runs=stop_runs)
        self._signals.end(thread_id)

    async def _stop_runs(self, thread_id: uuid.UUID, message: str) -> None:
        """Cancel the thread's runs in this process; each fails with `message`."""
        tasks: list[asyncio.Task[None]] = []
        for run_id, live in self._live.items():
            if live.run.conversation_id == thread_id:
                live.cancel_message = message
                tasks.append(self._tasks[run_id])
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def recover(self) -> None:
        """Fail the runs that a stopped api process left running.

        Called at start, before any run of this process exists. A database that cannot be
        reached is logged and left for later: those runs then fail when the thread asks again.
        """
        try:
            orphans = await self._store.running_runs()
            for run, next_seq in orphans:
                await self._finish(
                    _LiveRun(run, next_seq),
                    RunStatus.FAILED,
                    [lifecycle_event("failed", error=RESTARTED_MESSAGE)],
                    RESTARTED_MESSAGE,
                )
        except (DBAPIError, OSError):
            logger.warning("runs left running were not failed", exc_info=True)

    async def close(self) -> None:
        """Stop the runs of this process; each fails with a message to ask again."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
