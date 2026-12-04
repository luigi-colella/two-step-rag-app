"""In-memory fakes and helpers for tests of the Library through the api."""

import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from conftest import serve
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from two_step_rag_app.api.app import create_app
from two_step_rag_app.messaging.publisher import PublishError
from two_step_rag_app.settings import ApiSettings, DatabaseSettings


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
    return ApiSettings(**database.model_dump(), rabbitmq_password=SecretStr("unused"), **overrides)


@asynccontextmanager
async def library_api(
    database: DatabaseSettings,
    *,
    publisher: FakePublisher | None = None,
    clock: FakeClock | None = None,
    **settings: Any,  # noqa: ANN401 - any setting
) -> AsyncGenerator[httpx.AsyncClient]:
    """Serve the api on the database, with a fake publisher and clock."""
    app = create_app(
        api_settings(database, **settings),
        publisher=publisher if publisher is not None else FakePublisher(),
        clock=clock if clock is not None else FakeClock(),
    )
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
