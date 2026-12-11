"""The Library's operations: upload, confirm, list, delete, replace and retry (ADR-0011).

Every operation that creates or resets a Document publishes its ingest job inside the database
transaction, after writing the row and before the commit (ADR-0015): if the broker does not
confirm the job, nothing is saved.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import ColumnElement, and_, delete, func, null, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import defer

from base_langchain_rag.clock import Clock, utc_now
from base_langchain_rag.db.models import (
    Chunk,
    Citation,
    Document,
    DocumentStatus,
    PendingUpload,
    UpsertionRecord,
)
from base_langchain_rag.library.errors import (
    DocumentNotFoundError,
    DuplicateDocumentError,
    IngestNotQueuedError,
    NameConflictError,
    NotRetryableError,
    PassageNotFoundError,
    PendingUploadExpiredError,
    PendingUploadNotFoundError,
)
from base_langchain_rag.library.fingerprint import FINGERPRINT_VERSION
from base_langchain_rag.library.passages import PassageSpan, locate_passage
from base_langchain_rag.library.scripts import ScriptElement
from base_langchain_rag.library.uploads import PreparedUpload, confirmation_message, prepare_upload
from base_langchain_rag.library.validation import validate_upload
from base_langchain_rag.messaging.publisher import IngestPublisher, PublishError

PENDING_UPLOAD_LIFETIME = timedelta(hours=1)
"""How long a Pending Upload waits for confirmation (ADR-0013)."""

_IN_INGESTION = (DocumentStatus.PENDING, DocumentStatus.PROCESSING)


@dataclass(frozen=True)
class ConfirmationRequired:
    """The upload contains `<script>` elements and waits as a Pending Upload."""

    pending_upload: PendingUpload
    scripts: tuple[ScriptElement, ...]

    @property
    def message(self) -> str:
        """The question to ask the user."""
        return confirmation_message(self.scripts)


@dataclass(frozen=True)
class DocumentDetails:
    """A Document with the number of Answers that cite it."""

    document: Document
    citing_answers: int


@dataclass(frozen=True)
class Passage:
    """Where a Chunk lies in its Document's text, and the headings above it."""

    chunk_id: uuid.UUID
    heading_path: str
    span: PassageSpan


class Library:
    """The single collection of all Documents."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        publisher: IngestPublisher,
        *,
        stuck_after: timedelta,
        clock: Clock = utc_now,
    ) -> None:
        """Use `sessions` for the database; Documents in ingestion for `stuck_after` are stuck."""
        self._sessions = sessions
        self._publisher = publisher
        self._stuck_after = stuck_after
        self._clock = clock

    def is_retryable(self, document: Document) -> bool:
        """Whether the Document is failed, or stuck in ingestion."""
        if document.status == DocumentStatus.FAILED:
            return True
        return (
            document.status in _IN_INGESTION
            and document.status_changed_at <= self._clock() - self._stuck_after
        )

    def _retryable(self) -> ColumnElement[bool]:
        return or_(
            Document.status == DocumentStatus.FAILED,
            and_(
                Document.status.in_(_IN_INGESTION),
                Document.status_changed_at <= self._clock() - self._stuck_after,
            ),
        )

    async def list_documents(self) -> Sequence[Document]:
        """Every Document, newest first, without its text."""
        async with self._sessions() as session:
            documents = await session.scalars(
                select(Document)
                .options(defer(Document.content, raiseload=True))
                .order_by(Document.created_at.desc(), Document.id)
            )
            return documents.all()

    async def get_document(self, document_id: uuid.UUID) -> DocumentDetails:
        """Return a Document with its text and the number of Answers that cite it."""
        async with self._sessions() as session:
            document = await session.get(Document, document_id)
            if document is None:
                raise DocumentNotFoundError
            citing_answers = await session.scalar(
                select(func.count(func.distinct(Citation.message_id))).where(
                    Citation.document_id == document_id
                )
            )
            return DocumentDetails(document=document, citing_answers=citing_answers or 0)

    async def passage(self, document_id: uuid.UUID, chunk_id: uuid.UUID) -> Passage:
        """Return where the Chunk `chunk_id` lies in the text of the Document `document_id`."""
        async with self._sessions() as session:
            content = await session.scalar(
                select(Document.content).where(Document.id == document_id)
            )
            if content is None:
                raise DocumentNotFoundError
            chunk = (
                await session.execute(
                    select(
                        Chunk.content, Chunk.langchain_metadata["heading_path"].as_string()
                    ).where(Chunk.langchain_id == chunk_id, Chunk.document_id == document_id)
                )
            ).one_or_none()
        span = None if chunk is None else locate_passage(content, chunk[0])
        if chunk is None or span is None:
            raise PassageNotFoundError
        return Passage(chunk_id, chunk[1] or "", span)

    async def upload(
        self, file_name: str, data: bytes, *, keep_both: bool = False
    ) -> Document | ConfirmationRequired:
        """Add a file to the Library, or hold it as a Pending Upload if it has scripts.

        Unless `keep_both` is set, a Document with the same file name refuses the upload, so
        the user can choose between Replace and Keep both.
        """
        prepared = prepare_upload(file_name, len(data), validate_upload(file_name, data))
        async with self._sessions.begin() as session:
            await self._refuse_duplicate(session, prepared.fingerprint)
            if not keep_both:
                await self._refuse_name_conflict(session, file_name)
            if prepared.scripts:
                return await self._hold(session, prepared, replaces=None)
            return await self._store(session, prepared)

    async def replace(
        self, document_id: uuid.UUID, file_name: str, data: bytes
    ) -> Document | ConfirmationRequired:
        """Delete a Document and add the file in its place, in one transaction."""
        prepared = prepare_upload(file_name, len(data), validate_upload(file_name, data))
        async with self._sessions.begin() as session:
            if await session.get(Document, document_id) is None:
                raise DocumentNotFoundError
            await self._refuse_duplicate(session, prepared.fingerprint, replacing=document_id)
            if prepared.scripts:
                return await self._hold(session, prepared, replaces=document_id)
            await self._delete(session, document_id)
            return await self._store(session, prepared)

    async def confirm(self, pending_upload_id: uuid.UUID) -> Document:
        """Store a Pending Upload without its scripts; an expired one is discarded instead."""
        async with self._sessions.begin() as session:
            pending = await session.get(PendingUpload, pending_upload_id, with_for_update=True)
            if pending is None:
                raise PendingUploadNotFoundError
            await session.delete(pending)
            if pending.expires_at > self._clock():
                prepared = prepare_upload(pending.file_name, pending.size_bytes, pending.content)
                if pending.replaces_document_id is not None:
                    await self._delete(session, pending.replaces_document_id)
                return await self._store(session, prepared)
        raise PendingUploadExpiredError

    async def cancel(self, pending_upload_id: uuid.UUID) -> None:
        """Discard a Pending Upload."""
        async with self._sessions.begin() as session:
            deleted = await session.scalar(
                delete(PendingUpload)
                .where(PendingUpload.id == pending_upload_id)
                .returning(PendingUpload.id)
            )
            if deleted is None:
                raise PendingUploadNotFoundError

    async def delete(self, document_id: uuid.UUID) -> None:
        """Delete a Document, its Chunks and the excerpts that Answers cite, in one transaction."""
        async with self._sessions.begin() as session:
            if not await self._delete(session, document_id):
                raise DocumentNotFoundError

    async def retry(self, document_id: uuid.UUID) -> Document:
        """Queue a failed or stuck Document for ingestion again."""
        async with self._sessions.begin() as session:
            document = await session.scalar(
                update(Document)
                .where(Document.id == document_id, self._retryable())
                .values(**_RESET)
                .returning(Document)
            )
            if document is None:
                if await session.get(Document, document_id) is None:
                    raise DocumentNotFoundError
                raise NotRetryableError
            await self._publish(document.id)
            return document

    async def retry_all_failed(self) -> list[uuid.UUID]:
        """Queue every failed Document for ingestion again; return their ids."""
        async with self._sessions.begin() as session:
            retried = list(
                await session.scalars(
                    update(Document)
                    .where(Document.status == DocumentStatus.FAILED)
                    .values(**_RESET)
                    .returning(Document.id)
                )
            )
            for document_id in retried:
                await self._publish(document_id)
            return retried

    async def _refuse_duplicate(
        self, session: AsyncSession, fingerprint: str, replacing: uuid.UUID | None = None
    ) -> None:
        statement = select(Document).where(Document.fingerprint == fingerprint)
        if replacing is not None:
            statement = statement.where(Document.id != replacing)
        existing = await session.scalar(statement)
        if existing is not None:
            raise DuplicateDocumentError(existing.id, existing.title, existing.created_at)

    async def _refuse_name_conflict(self, session: AsyncSession, file_name: str) -> None:
        existing = await session.scalar(
            select(Document).where(Document.file_name == file_name).order_by(Document.created_at)
        )
        if existing is not None:
            raise NameConflictError(file_name, existing.id, existing.title, existing.created_at)

    async def _hold(
        self, session: AsyncSession, prepared: PreparedUpload, replaces: uuid.UUID | None
    ) -> ConfirmationRequired:
        pending = PendingUpload(
            file_name=prepared.file_name,
            content=prepared.text,
            size_bytes=prepared.size_bytes,
            replaces_document_id=replaces,
            expires_at=self._clock() + PENDING_UPLOAD_LIFETIME,
        )
        session.add(pending)
        await session.flush()
        return ConfirmationRequired(pending_upload=pending, scripts=prepared.scripts)

    async def _store(self, session: AsyncSession, prepared: PreparedUpload) -> Document:
        """Insert the Document and publish its ingest job; the caller commits.

        `ON CONFLICT DO NOTHING` waits for a concurrent upload of the same content: once that
        one commits, this one inserts nothing and is a Duplicate (FM-07).
        """
        front_matter = prepared.front_matter
        document = await session.scalar(
            insert(Document)
            .values(
                file_name=prepared.file_name,
                title=prepared.title,
                content=front_matter.body,
                front_matter=null() if front_matter.data is None else front_matter.data,
                size_bytes=prepared.size_bytes,
                fingerprint=prepared.fingerprint,
                fingerprint_version=FINGERPRINT_VERSION,
            )
            .on_conflict_do_nothing(index_elements=[Document.fingerprint])
            .returning(Document)
        )
        if document is None:
            existing = (
                await session.scalars(
                    select(Document).where(Document.fingerprint == prepared.fingerprint)
                )
            ).one()
            raise DuplicateDocumentError(existing.id, existing.title, existing.created_at)
        await self._publish(document.id)
        return document

    async def _delete(self, session: AsyncSession, document_id: uuid.UUID) -> bool:
        """Delete a Document and everything derived from it; `False` if it does not exist."""
        locked = await session.scalar(
            select(Document.id).where(Document.id == document_id).with_for_update()
        )
        if locked is None:
            return False
        await session.execute(
            update(Citation)
            .where(Citation.document_id == document_id)
            .values(
                document_id=None,
                excerpt=None,
                heading_path=None,
                document_deleted_at=func.now(),
            )
        )
        await session.execute(
            delete(UpsertionRecord).where(UpsertionRecord.group_id == str(document_id))
        )
        await session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        await session.execute(delete(Document).where(Document.id == document_id))
        return True

    async def _publish(self, document_id: uuid.UUID) -> None:
        try:
            await self._publisher.publish_ingest(document_id)
        except PublishError as error:
            raise IngestNotQueuedError from error


_RESET = {
    "status": DocumentStatus.PENDING,
    "failure_reason": None,
    "ingest_attempts": 0,
    "status_changed_at": func.now(),
}
"""What Retry sets: the Document starts its ingestion again."""
