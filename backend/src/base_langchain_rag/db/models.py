"""Database schema: the SQLAlchemy models that Alembic migrations are checked against.

Two tables mirror the shape that LangChain components expect, because the migrations create
them instead of the components:

* `chunks` is the `PGVectorStore` table (langchain-postgres): id, content, embedding, the
  `content_tsv` column used by hybrid search, `document_id` as a metadata column, and the JSON
  metadata column (ADR-0009).
* `upsertion_record` is the `SQLRecordManager` table (langchain-classic), with the constraint
  name its upsert relies on (`uix_key_namespace`).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIMENSIONS = 768
"""Size of the Gemini embeddings stored in `chunks.embedding` (ADR-0006)."""

FINGERPRINT_LENGTH = 64
"""Hex digits of a SHA-256 Fingerprint (ADR-0012)."""

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base with deterministic constraint names."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class DocumentStatus(StrEnum):
    """Where a Document is in its life (glossary: Document Status)."""

    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class MessageKind(StrEnum):
    """A message of a Conversation is either a Question or an Answer."""

    QUESTION = "question"
    ANSWER = "answer"


class AnswerStatus(StrEnum):
    """The reliability signal of an Answer (ADR-0008)."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    NOT_FOUND = "not_found"


class RunStatus(StrEnum):
    """Where a streamed answer run is: answering, or ended with or without an Answer."""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


def _values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


def _string_enum(enum: type[StrEnum], name: str) -> Enum:
    """Store enum values as text with a CHECK constraint, so adding a value is a plain migration."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=max(len(member.value) for member in enum),
        values_callable=_values,
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(Base):
    """A Markdown file accepted into the Library, stored as sanitized text."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed') = (failure_reason IS NOT NULL)",
            name="failure_reason_iff_failed",
        ),
        CheckConstraint("ingest_attempts >= 0", name="ingest_attempts_not_negative"),
        CheckConstraint("size_bytes > 0", name="size_bytes_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    file_name: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, doc="Front matter title, else the file name")
    content: Mapped[str] = mapped_column(Text, doc="Sanitized text without the front matter")
    front_matter: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    size_bytes: Mapped[int] = mapped_column(Integer, doc="Size of the uploaded file")
    fingerprint: Mapped[str] = mapped_column(String(FINGERPRINT_LENGTH), unique=True)
    fingerprint_version: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[DocumentStatus] = mapped_column(
        _string_enum(DocumentStatus, "status"),
        index=True,
        default=DocumentStatus.PENDING,
        server_default=DocumentStatus.PENDING.value,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    ingest_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = _created_at()


class PendingUpload(Base):
    """An uploaded file with `<script>` elements, waiting for the user's confirmation."""

    __tablename__ = "pending_uploads"

    __table_args__ = (CheckConstraint("size_bytes > 0", name="size_bytes_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    file_name: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, doc="Uploaded text, scripts not removed yet")
    size_bytes: Mapped[int] = mapped_column(Integer, doc="Size of the uploaded file")
    replaces_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"),
        index=True,
        doc="The Document that confirming deletes, when the upload replaces one",
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = _created_at()


class Chunk(Base):
    """A passage of a Document: the PGVectorStore table."""

    __tablename__ = "chunks"
    __table_args__ = (
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_content_tsv", "content_tsv", postgresql_using="gin"),
    )

    langchain_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    content_tsv: Mapped[str] = mapped_column(TSVECTOR)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    langchain_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class UpsertionRecord(Base):
    """The SQLRecordManager table; `group_id` holds the Document id."""

    __tablename__ = "upsertion_record"
    __table_args__ = (
        UniqueConstraint("key", "namespace", name="uix_key_namespace"),
        Index("ix_key_namespace", "key", "namespace"),
    )

    uuid: Mapped[str] = mapped_column(
        String, primary_key=True, index=True, default=lambda: str(uuid.uuid4())
    )
    key: Mapped[str | None] = mapped_column(String, index=True)
    namespace: Mapped[str] = mapped_column(String, index=True)
    group_id: Mapped[str | None] = mapped_column(String, index=True)
    updated_at: Mapped[float | None] = mapped_column(Float, index=True)


class Conversation(Base):
    """A sequence of Questions and Answers.

    Deleting a Conversation removes its messages and runs and keeps this row as a tombstone,
    with `deleted_at` set and the title cleared (ADR-0036).
    """

    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("deleted_at IS NULL OR title = ''", name="title_cleared_when_deleted"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(Base):
    """A Question or an Answer in a Conversation."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'answer') = (answer_status IS NOT NULL)",
            name="answer_status_iff_answer",
        ),
        CheckConstraint("kind = 'answer' OR model_name IS NULL", name="model_name_only_on_answer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[MessageKind] = mapped_column(_string_enum(MessageKind, "kind"))
    content: Mapped[str] = mapped_column(Text)
    answer_status: Mapped[AnswerStatus | None] = mapped_column(
        _string_enum(AnswerStatus, "answer_status")
    )
    model_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class Citation(Base):
    """A `[n]` marker of an Answer, pointing to a Chunk retrieved for its Question.

    Deleting a Document clears `document_id`, `excerpt` and `heading_path` and sets
    `document_deleted_at` in the same transaction (ADR-0011). The foreign key has no
    `ON DELETE` action, so deleting a Document whose citations were not cleared fails.
    """

    __tablename__ = "citations"
    __table_args__ = (
        UniqueConstraint("message_id", "marker"),
        CheckConstraint("marker >= 1", name="marker_positive"),
        CheckConstraint(
            "(document_id IS NULL) = (document_deleted_at IS NOT NULL)",
            name="deleted_at_iff_document_cleared",
        ),
        CheckConstraint(
            "document_id IS NOT NULL OR (excerpt IS NULL AND heading_path IS NULL)",
            name="no_excerpt_of_deleted_document",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    marker: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"), index=True)
    chunk_id: Mapped[uuid.UUID | None]
    excerpt: Mapped[str | None] = mapped_column(Text)
    heading_path: Mapped[str | None] = mapped_column(Text)
    document_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StreamRun(Base):
    """A run of the RAG graph that answers one Question of a Conversation, as a stream (ADR-0017).

    Only the latest run of each Conversation is kept, with its events: starting a run deletes the
    earlier ones. At most one run per Conversation is running.
    """

    __tablename__ = "stream_runs"
    __table_args__ = (
        Index(
            "uq_stream_runs_running_conversation_id",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_at_iff_not_running"
        ),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error_iff_failed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str] = mapped_column(Text)
    question_id: Mapped[uuid.UUID] = mapped_column(doc="Id the Question is stored with")
    answer_id: Mapped[uuid.UUID] = mapped_column(doc="Id the Answer is stored with")
    status: Mapped[RunStatus] = mapped_column(
        _string_enum(RunStatus, "status"),
        default=RunStatus.RUNNING,
        server_default=RunStatus.RUNNING.value,
    )
    error: Mapped[str | None] = mapped_column(Text, doc="Why the run failed, for the user")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StreamEvent(Base):
    """One event of a run's stream, kept so a reconnecting client can replay it.

    `seq` grows across the runs of a Conversation, so a client's replay cursor stays valid
    when the next run starts.
    """

    __tablename__ = "stream_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq"),
        CheckConstraint("seq >= 0", name="seq_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stream_runs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    event: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()


class JobRun(Base):
    """A completed Job, keyed by its idempotency key (ADR-0016)."""

    __tablename__ = "job_runs"
    __table_args__ = (Index("ix_job_runs_queue_completed_at", "queue", "completed_at"),)

    idempotency_key: Mapped[str] = mapped_column(Text, primary_key=True)
    queue: Mapped[str] = mapped_column(Text)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime] = _created_at()
