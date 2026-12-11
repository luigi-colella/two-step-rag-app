"""In-memory fakes and helpers for tests of the Library, the api and the worker."""

import asyncio
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from conftest import serve
from fastapi import FastAPI
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel, GenericFakeChatModel
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from base_langchain_rag.api.app import create_app
from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.messaging.dead_letters import DeadLetter
from base_langchain_rag.messaging.jobs import IngestJob, ScheduledJob
from base_langchain_rag.messaging.publisher import PublishError
from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import ApiSettings, DatabaseSettings
from base_langchain_rag.worker.ingest import DocumentIndexer, IngestHandler
from base_langchain_rag.worker.scheduled import JobWork, ScheduledJobHandler


class FakePublisher:
    """Records ingest jobs; can refuse them, or run a hook before confirming them."""

    def __init__(self) -> None:
        """Start accepting jobs, with no hook."""
        self.published: list[uuid.UUID] = []
        self.refuse = False
        self.before_confirm: Callable[[], Awaitable[None]] | None = None

    async def publish_ingest(self, document_id: uuid.UUID) -> None:
        """Run the hook, then refuse the job or record it."""
        if self.before_confirm is not None:
            await self.before_confirm()
        if self.refuse:
            message = "the broker did not confirm the message"
            raise PublishError(message)
        self.published.append(document_id)


class FakeClock:
    """A clock that moves only when told to."""

    def __init__(self) -> None:
        """Start at the current time."""
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        """Tell the time."""
        return self.now

    def advance(self, delta: timedelta) -> None:
        """Move the time forward."""
        self.now += delta


def api_settings(database: DatabaseSettings, **overrides: Any) -> ApiSettings:  # noqa: ANN401 - any setting
    settings: dict[str, Any] = {
        "rabbitmq_password": SecretStr("unused"),
        "google_api_key": SecretStr("unused"),
        **overrides,
    }
    return ApiSettings(**database.model_dump(), **settings)


def api_app(
    database: DatabaseSettings,
    *,
    publisher: "FakePublisher | None" = None,
    clock: "FakeClock | None" = None,
    chat_model: BaseChatModel | None = None,
    **settings: Any,  # noqa: ANN401 - any setting
) -> FastAPI:
    """Build the api on the database, with fakes for the broker, the clock and the AI models."""
    return create_app(
        api_settings(database, **settings),
        publisher=publisher if publisher is not None else FakePublisher(),
        clock=clock if clock is not None else FakeClock(),
        chat_model=chat_model
        if chat_model is not None
        else GenericFakeChatModel(messages=iter([])),
        embeddings=DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS),
    )


@asynccontextmanager
async def library_api(
    database: DatabaseSettings,
    *,
    publisher: FakePublisher | None = None,
    clock: FakeClock | None = None,
    chat_model: BaseChatModel | None = None,
    **settings: Any,  # noqa: ANN401 - any setting
) -> AsyncGenerator[httpx.AsyncClient]:
    """Serve the api on the database, with a fake publisher and clock."""
    app = api_app(database, publisher=publisher, clock=clock, chat_model=chat_model, **settings)
    async with serve(app) as client:
        yield client


async def upload(
    client: httpx.AsyncClient,
    file_name: str,
    content: bytes | str,
    *,
    keep_both: bool = False,
) -> httpx.Response:
    data = content.encode() if isinstance(content, str) else content
    return await client.post(
        "/api/documents",
        files={"file": (file_name, data, "text/markdown")},
        data={"keep_both": "true"} if keep_both else {},
    )


async def replace(
    client: httpx.AsyncClient, document_id: str, file_name: str, content: str
) -> httpx.Response:
    return await client.post(
        f"/api/documents/{document_id}/replace",
        files={"file": (file_name, content.encode(), "text/markdown")},
    )


async def execute(database: DatabaseSettings, sql: str, **parameters: Any) -> list[Any]:  # noqa: ANN401 - any SQL parameter
    """Run one SQL statement in its own transaction; return the rows it returns."""
    engine = create_async_engine(database.database_url)
    try:
        async with engine.begin() as connection:
            result = await connection.execute(text(sql), parameters)
            return list(result.all()) if result.returns_rows else []
    finally:
        await engine.dispose()


async def add_derived_rows(database: DatabaseSettings, document_id: str) -> uuid.UUID:
    """Give a Document a Chunk, a record-manager entry and an Answer citing it.

    Returns the id of the Citation.
    """
    chunk_id, conversation_id, message_id, citation_id = (uuid.uuid4() for _ in range(4))
    await execute(
        database,
        "INSERT INTO chunks (langchain_id, content, embedding, content_tsv, document_id) "
        "VALUES (:chunk, 'text', array_fill(0.1, ARRAY[768])::vector, to_tsvector('text'), "
        ":document)",
        chunk=chunk_id,
        document=uuid.UUID(document_id),
    )
    await execute(
        database,
        "INSERT INTO upsertion_record (uuid, key, namespace, group_id, updated_at) "
        "VALUES (:uuid, 'key', 'chunks', :document, 0)",
        uuid=str(uuid.uuid4()),
        document=document_id,
    )
    await execute(
        database,
        "INSERT INTO conversations (id, title) VALUES (:conversation, 'Conversation')",
        conversation=conversation_id,
    )
    await execute(
        database,
        "INSERT INTO messages (id, conversation_id, kind, content, answer_status) "
        "VALUES (:message, :conversation, 'answer', 'An answer [1]', 'supported')",
        message=message_id,
        conversation=conversation_id,
    )
    await execute(
        database,
        "INSERT INTO citations (id, message_id, marker, document_id, chunk_id, excerpt, "
        "heading_path) VALUES (:citation, :message, 1, :document, :chunk, 'excerpt', 'Heading')",
        citation=citation_id,
        message=message_id,
        document=uuid.UUID(document_id),
        chunk=chunk_id,
    )
    return citation_id


@dataclass(frozen=True)
class PublishedJob:
    """An ingest job published by the worker, with its delay."""

    queue: Queue
    job: IngestJob
    delay: timedelta | None


@dataclass(frozen=True)
class PublishedMessage:
    """A message published by the scheduler, with its expiration."""

    queue: Queue
    body: bytes
    expiration: timedelta | None


class FakeJobPublisher:
    """Records the jobs published by the worker or the scheduler; can refuse them."""

    def __init__(self) -> None:
        """Start accepting jobs."""
        self.published: list[PublishedJob] = []
        self.messages: list[PublishedMessage] = []
        self.refuse = False

    async def publish(
        self,
        queue: Queue,
        body: bytes,
        *,
        delay: timedelta | None = None,
        expiration: timedelta | None = None,
    ) -> None:
        """Refuse the job or record it; ingest jobs are also recorded decoded."""
        if self.refuse:
            message = "the broker did not confirm the message"
            raise PublishError(message)
        self.messages.append(PublishedMessage(queue, body, expiration))
        if queue is Queue.DOCUMENTS_INGEST:
            self.published.append(PublishedJob(queue, IngestJob.decode(body), delay))


class FakeDeadLetters:
    """Dead letters of the ingest queue held in memory, acked only by a normal exit."""

    def __init__(self, *letters: DeadLetter) -> None:
        """Hold `letters`, in order."""
        self.letters = list(letters)
        self.taken: list[tuple[Queue, int]] = []

    @asynccontextmanager
    async def take(self, queue: Queue, limit: int) -> AsyncGenerator[list[DeadLetter]]:
        """Yield up to `limit` letters; remove them only if the context exits normally."""
        self.taken.append((queue, limit))
        letters = self.letters[:limit]
        yield letters
        del self.letters[: len(letters)]


class FakeIndexer:
    """Records the Documents it indexes; can fail, take its time, or run a hook meanwhile."""

    def __init__(self) -> None:
        """Start indexing instantly and successfully."""
        self.indexed: list[tuple[uuid.UUID, str]] = []
        self.error: Exception | None = None
        self.duration_seconds = 0.0
        self.during: Callable[[], Awaitable[None]] | None = None

    async def index(self, document_id: uuid.UUID, content: str) -> dict[str, int]:
        """Record the Document, after the configured duration, or raise the configured error."""
        await asyncio.sleep(self.duration_seconds)
        if self.during is not None:
            await self.during()
        if self.error is not None:
            raise self.error
        self.indexed.append((document_id, content))
        return {"num_added": 1}


async def insert_document(
    database: DatabaseSettings,
    content: str = "# Guide\n\nHow to use the guide.",
    *,
    status: str = "pending",
    document_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Insert a Document directly, as the api commits it; return its id."""
    document_id = document_id if document_id is not None else uuid.uuid4()
    await execute(
        database,
        "INSERT INTO documents (id, file_name, title, content, size_bytes, fingerprint, "
        "fingerprint_version, status, failure_reason) VALUES (:id, 'guide.md', 'Guide', "
        ":content, 100, :fingerprint, 1, :status, :reason)",
        id=document_id,
        content=content,
        fingerprint=uuid.uuid4().hex * 2,
        status=status,
        reason="Earlier failure." if status == "failed" else None,
    )
    return document_id


async def document_state(database: DatabaseSettings, document_id: uuid.UUID) -> tuple[Any, ...]:
    """Return the Document's status, failure reason and ingest attempts."""
    (row,) = await execute(
        database,
        "SELECT status, failure_reason, ingest_attempts FROM documents WHERE id = :id",
        id=document_id,
    )
    return tuple(row)


@asynccontextmanager
async def ingest_handler(  # noqa: PLR0913 - every collaborator of the handler can be replaced
    database: DatabaseSettings,
    *,
    indexer: DocumentIndexer | None = None,
    publisher: FakeJobPublisher | None = None,
    max_attempts: int = 3,
    timeout_seconds: float = 5,
    jitter: float = 0.5,
) -> AsyncGenerator[IngestHandler]:
    """Yield an ingest handler on the database, with fakes for the indexer and the broker."""
    engine = create_async_engine(database.database_url)
    try:
        yield IngestHandler(
            async_sessionmaker(engine, expire_on_commit=False),
            indexer if indexer is not None else FakeIndexer(),
            publisher if publisher is not None else FakeJobPublisher(),
            max_attempts=max_attempts,
            timeout_seconds=timeout_seconds,
            jitter=lambda: jitter,
        )
    finally:
        await engine.dispose()


def ingest_body(document_id: uuid.UUID, *, attempt: int = 1, lookups: int = 0) -> bytes:
    """Write the body of an ingest message."""
    return IngestJob(document_id=document_id, attempt=attempt, lookups=lookups).encode()


async def unsupported_markdown_message(database: DatabaseSettings, content: str) -> str:
    """Upload `content`, check it is refused as unsupported Markdown and nothing is kept.

    Return the message shown to the user.
    """
    async with library_api(database) as client:
        response = await upload(client, "notes.md", content)
        documents = await client.get("/api/documents")
    pending_uploads = await execute(database, "SELECT count(*) FROM pending_uploads")
    assert response.status_code == 422
    assert response.json()["code"] == "unsupported_markdown"
    assert documents.json() == []
    assert pending_uploads == [(0,)]
    return response.json()["message"]


@asynccontextmanager
async def scheduled_handler(
    database: DatabaseSettings,
    work: JobWork,
    *,
    queue: Queue = Queue.UPLOADS_PURGE_EXPIRED,
    interval: timedelta = timedelta(minutes=15),
    clock: FakeClock | None = None,
) -> AsyncGenerator[ScheduledJobHandler]:
    """Yield a handler of `queue`'s scheduled Jobs on the database, doing `work`."""
    engine = create_async_engine(database.database_url)
    try:
        yield ScheduledJobHandler(
            async_sessionmaker(engine, expire_on_commit=False),
            queue,
            interval,
            work,
            clock=clock if clock is not None else FakeClock(),
        )
    finally:
        await engine.dispose()


def scheduled_body(
    queue: Queue = Queue.UPLOADS_PURGE_EXPIRED, scheduled_at: datetime | None = None
) -> bytes:
    """Write the body of a scheduled Job for the slot `scheduled_at` (by default now)."""
    slot = scheduled_at if scheduled_at is not None else datetime.now(UTC)
    return ScheduledJob.for_slot(queue, slot).encode()


async def insert_pending_upload(database: DatabaseSettings, *, expires_in: timedelta) -> uuid.UUID:
    """Insert a Pending Upload that expires `expires_in` from now (negative: expired)."""
    upload_id = uuid.uuid4()
    await execute(
        database,
        "INSERT INTO pending_uploads (id, file_name, content, size_bytes, expires_at) "
        "VALUES (:id, 'guide.md', '# Guide', 7, now() + :expires_in)",
        id=upload_id,
        expires_in=expires_in,
    )
    return upload_id


async def make_stuck(
    database: DatabaseSettings, document_id: uuid.UUID, *, attempts: int = 0
) -> None:
    """Make the Document look in ingestion for an hour, after `attempts` attempts."""
    await execute(
        database,
        "UPDATE documents SET status_changed_at = now() - interval '1 hour', "
        "ingest_attempts = :attempts WHERE id = :id",
        id=document_id,
        attempts=attempts,
    )
