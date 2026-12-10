"""Conversations: Questions answered by the RAG graph and stored in our tables (ADR-0007).

A Question and its Answer are stored together, with the Answer's Citations, once the graph has
answered; a Question that fails is not stored. Conversations live in the `conversations`,
`messages` and `citations` tables, not in a LangGraph checkpointer. A deleted Conversation keeps
only its row, as a tombstone (ADR-0036): reading or answering in it raises
`ConversationDeletedError`.
"""

import uuid
from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime

from langchain_core.runnables import RunnableConfig
from langsmith import Client, tracing_context  # pyright: ignore[reportUnknownVariableType] - a Mapping parameter is not parameterized
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from base_langchain_rag.db.models import (
    AnswerStatus,
    Citation,
    Conversation,
    Document,
    Message,
    MessageKind,
)
from base_langchain_rag.rag.errors import (
    AiQuotaExhaustedError,
    ConversationDeletedError,
    ConversationNotFoundError,
    InvalidQuestionError,
    is_quota_exhausted,
)
from base_langchain_rag.rag.graph import GraphAnswer, RagGraph
from base_langchain_rag.rag.prompts import Turn

HISTORY_TURNS = 3
"""Earlier turns that the rewrite step sees."""

MAX_QUESTION_LENGTH = 2_000
"""Characters a Question may have (FM-53)."""

MAX_TITLE_LENGTH = 100
"""Characters of the first Question kept as the Conversation's title."""

RECENT_CONVERSATIONS = 50
"""Conversations listed at most, the most recently active first."""

_QUESTION_FIRST = case((Message.kind == MessageKind.QUESTION, 0), else_=1)
"""Orders a Question before the Answer stored in the same transaction (same `created_at`)."""


@dataclass(frozen=True)
class AnsweredQuestion:
    """A Question and its Answer, as stored."""

    conversation_id: uuid.UUID
    question_id: uuid.UUID
    answer_id: uuid.UUID
    answer: GraphAnswer


@dataclass(frozen=True)
class StoredCitation:
    """A Citation as stored; the Document's fields are `None` once it is deleted (FM-28)."""

    marker: int
    chunk_id: uuid.UUID | None
    document_id: uuid.UUID | None
    title: str | None
    heading_path: str | None
    excerpt: str | None
    document_deleted_at: datetime | None


@dataclass(frozen=True)
class StoredMessage:
    """A Question or an Answer of a Conversation, with the Answer's status and Citations."""

    id: uuid.UUID
    kind: MessageKind
    content: str
    answer_status: AnswerStatus | None
    model_name: str | None
    citations: tuple[StoredCitation, ...]
    created_at: datetime


@dataclass(frozen=True)
class ConversationSummary:
    """A Conversation as the conversation list shows it."""

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    """When its latest message was stored."""


def checked_question(question: str) -> str:
    """Return the Question without surrounding whitespace; refuse it if empty or too long."""
    question = question.strip()
    if not question:
        message = "Write a question first."
        raise InvalidQuestionError(message)
    if len(question) > MAX_QUESTION_LENGTH:
        message = f"A question can be at most {MAX_QUESTION_LENGTH:,} characters long."
        raise InvalidQuestionError(message)
    return question


def conversation_title(question: str) -> str:
    """Return the first line of the Question, shortened to `MAX_TITLE_LENGTH` characters."""
    line = question.strip().split("\n", 1)[0].strip()
    return line if len(line) <= MAX_TITLE_LENGTH else f"{line[: MAX_TITLE_LENGTH - 1]}…"


async def _existing(
    session: AsyncSession, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    """Return the Conversation; raise if it does not exist or was deleted.

    With `lock`, it cannot be deleted until the transaction ends.
    """
    query = select(Conversation).where(Conversation.id == conversation_id)
    if lock:
        query = query.with_for_update(key_share=True)
    conversation = await session.scalar(query)
    if conversation is None:
        raise ConversationNotFoundError
    if conversation.deleted_at is not None:
        raise ConversationDeletedError
    return conversation


def _turns(messages: Sequence[Message]) -> list[Turn]:
    """Pair each Question with the Answer that follows it; unanswered Questions are dropped."""
    turns: list[Turn] = []
    question: str | None = None
    for message in messages:
        if message.kind is MessageKind.QUESTION:
            question = message.content
        elif question is not None:
            turns.append(Turn(question, message.content))
            question = None
    return turns


def trace_config(
    conversation_id: uuid.UUID, question_id: uuid.UUID, answer_id: uuid.UUID
) -> RunnableConfig:
    """Label a graph run's traces with its Conversation, Question and Answer (ADR-0035).

    LangSmith groups the traces of one Conversation by `thread_id` into a thread.
    """
    return {
        "metadata": {
            "thread_id": str(conversation_id),
            "question_id": str(question_id),
            "answer_id": str(answer_id),
        }
    }


class Conversations:
    """Answers Questions in Conversations and stores them."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        graph: RagGraph,
        *,
        tracing: bool = False,
        tracing_client: Client | None = None,
    ) -> None:
        """Answer with `graph`; trace its runs to LangSmith only if `tracing` (ADR-0019).

        `tracing_client` replaces the client configured by the `LANGSMITH_*` variables.
        """
        self._sessions = sessions
        self._graph = graph
        self._tracing = tracing
        self._tracing_client = tracing_client

    @property
    def graph(self) -> RagGraph:
        """The graph that answers Questions."""
        return self._graph

    def tracing(self) -> AbstractContextManager[None]:
        """Trace the graph runs inside this context to LangSmith only if tracing is on."""
        return tracing_context(enabled=self._tracing, client=self._tracing_client)

    async def history(self, conversation_id: uuid.UUID) -> list[Turn]:
        """Return the last `HISTORY_TURNS` turns of the Conversation, oldest first.

        Raise `ConversationNotFoundError` or `ConversationDeletedError`.
        """
        async with self._sessions() as session:
            await _existing(session, conversation_id)
            latest = await session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc(), _QUESTION_FIRST.desc())
                .limit(2 * HISTORY_TURNS + 1)
            )
            return _turns(list(latest)[::-1])[-HISTORY_TURNS:]

    async def ask(
        self, question: str, conversation_id: uuid.UUID | None = None
    ) -> AnsweredQuestion:
        """Answer `question`, in a new Conversation unless `conversation_id` names one; store it.

        A non-streaming path kept for tests of the graph and storage: the api answers Questions
        through `base_langchain_rag.streaming`.

        Raise `InvalidQuestionError` for an empty or too long Question,
        `ConversationNotFoundError` for an unknown Conversation, `ConversationDeletedError` for a
        deleted one and `AiQuotaExhaustedError` when the AI service has no quota left.
        """
        question = checked_question(question)
        history = [] if conversation_id is None else await self.history(conversation_id)
        try:
            with self.tracing():
                state = await self._graph.ainvoke({"question": question, "history": history})
        except Exception as error:
            if is_quota_exhausted(error):
                raise AiQuotaExhaustedError from error
            raise
        return await self.save(question, state["answer"], conversation_id)

    async def save(
        self,
        question: str,
        answer: GraphAnswer,
        conversation_id: uuid.UUID | None = None,
        *,
        question_id: uuid.UUID | None = None,
        answer_id: uuid.UUID | None = None,
    ) -> AnsweredQuestion:
        """Store a Question with its Answer and Citations in one transaction.

        The messages get `question_id` and `answer_id` when given, new ids otherwise. A Citation
        of a Document deleted meanwhile is stored as a deleted-document Citation (FM-28): the
        cited Documents are locked against deletion until the commit, and so is the Conversation:
        one deleted meanwhile raises `ConversationDeletedError` (ADR-0036).
        """
        async with self._sessions.begin() as session:
            if conversation_id is None:
                conversation = Conversation(title=conversation_title(question))
                session.add(conversation)
                await session.flush()
                conversation_id = conversation.id
            else:
                await _existing(session, conversation_id, lock=True)
            question_message = Message(
                id=question_id or uuid.uuid4(),
                conversation_id=conversation_id,
                kind=MessageKind.QUESTION,
                content=question,
            )
            answer_message = Message(
                id=answer_id or uuid.uuid4(),
                conversation_id=conversation_id,
                kind=MessageKind.ANSWER,
                content=answer.content,
                answer_status=answer.status,
                model_name=answer.model_name,
            )
            session.add_all([question_message, answer_message])
            await session.flush()
            session.add_all(await self._citations(session, answer_message.id, answer))
        return AnsweredQuestion(conversation_id, question_message.id, answer_message.id, answer)

    async def recent(self, limit: int = RECENT_CONVERSATIONS) -> list[ConversationSummary]:
        """Return the Conversations with at least one stored message, most recently active first.

        A Conversation whose first Question was never answered has no message and is left out,
        and so is a deleted one, whose messages are gone.
        """
        updated_at = func.max(Message.created_at).label("updated_at")
        async with self._sessions() as session:
            rows = await session.execute(
                select(Conversation.id, Conversation.title, Conversation.created_at, updated_at)
                .join(Message, Message.conversation_id == Conversation.id)
                .group_by(Conversation.id)
                .order_by(updated_at.desc(), Conversation.id)
                .limit(limit)
            )
            return [
                ConversationSummary(id=id_, title=title, created_at=created, updated_at=updated)
                for id_, title, created, updated in rows
            ]

    async def summary(self, conversation_id: uuid.UUID) -> ConversationSummary:
        """Return the Conversation as the list shows it; active since its creation if it is empty.

        Raise `ConversationNotFoundError` or `ConversationDeletedError`.
        """
        async with self._sessions() as session:
            conversation = await _existing(session, conversation_id)
            updated_at = await session.scalar(
                select(func.max(Message.created_at)).where(
                    Message.conversation_id == conversation_id
                )
            )
        return ConversationSummary(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=updated_at or conversation.created_at,
        )

    async def is_deleted(self, conversation_id: uuid.UUID) -> bool:
        """Tell whether the Conversation was deleted; an unknown one was not."""
        async with self._sessions() as session:
            deleted_at = await session.scalar(
                select(Conversation.deleted_at).where(Conversation.id == conversation_id)
            )
        return deleted_at is not None

    async def transcript(self, conversation_id: uuid.UUID) -> list[StoredMessage] | None:
        """Return every message of the Conversation, oldest first; `None` if it does not exist.

        Two messages stored together keep their order: the Question comes first. Raise
        `ConversationDeletedError` if it was deleted.
        """
        async with self._sessions() as session:
            try:
                await _existing(session, conversation_id)
            except ConversationNotFoundError:
                return None
            messages = list(
                await session.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at, _QUESTION_FIRST)
                )
            )
            rows = await session.execute(
                select(Citation, Document.title)
                .outerjoin(Document, Document.id == Citation.document_id)
                .where(Citation.message_id.in_([message.id for message in messages]))
                .order_by(Citation.marker)
            )
        citations: dict[uuid.UUID, list[StoredCitation]] = {}
        for citation, title in rows:
            citations.setdefault(citation.message_id, []).append(
                StoredCitation(
                    marker=citation.marker,
                    chunk_id=citation.chunk_id,
                    document_id=citation.document_id,
                    title=title,
                    heading_path=citation.heading_path,
                    excerpt=citation.excerpt,
                    document_deleted_at=citation.document_deleted_at,
                )
            )
        return [
            StoredMessage(
                id=message.id,
                kind=message.kind,
                content=message.content,
                answer_status=message.answer_status,
                model_name=message.model_name,
                citations=tuple(citations.get(message.id, ())),
                created_at=message.created_at,
            )
            for message in messages
        ]

    @staticmethod
    async def _citations(
        session: AsyncSession, message_id: uuid.UUID, answer: GraphAnswer
    ) -> list[Citation]:
        cited = {cited.chunk.document_id for cited in answer.citations}
        existing = set(
            await session.scalars(
                select(Document.id).where(Document.id.in_(cited)).with_for_update(key_share=True)
            )
        )
        citations: list[Citation] = []
        for cited_chunk in answer.citations:
            chunk = cited_chunk.chunk
            kept = chunk.document_id in existing
            citations.append(
                Citation(
                    message_id=message_id,
                    marker=cited_chunk.marker,
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id if kept else None,
                    excerpt=chunk.content if kept else None,
                    heading_path=chunk.heading_path if kept else None,
                    document_deleted_at=None if kept else func.now(),
                )
            )
        return citations
