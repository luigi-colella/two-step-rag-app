"""Routes of the Library: Documents and Pending Uploads (ADR-0003, ADR-0011, ADR-0013)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, JsonValue

from base_langchain_rag.api.errors import ErrorBody
from base_langchain_rag.api.rate_limit import RateLimit
from base_langchain_rag.db.models import Document, DocumentStatus
from base_langchain_rag.library.service import ConfirmationRequired, Library
from base_langchain_rag.library.validation import MAX_FILE_BYTES, file_name_of


class DocumentSummary(BaseModel):
    """A Document as the Documents page lists it."""

    id: uuid.UUID
    file_name: str
    title: str
    status: DocumentStatus
    failure_reason: str | None
    size_bytes: int
    created_at: datetime
    status_changed_at: datetime
    retryable: bool


class DocumentDetails(DocumentSummary):
    """A Document with its text, its front matter and the number of Answers citing it."""

    content: str
    front_matter: dict[str, JsonValue] | None
    citing_answers: int


class Passage(BaseModel):
    """Where a cited Chunk lies in its Document's text, to highlight it.

    `start` and `end` count Unicode code points of `content`: the passage is `content[start:end]`.
    """

    chunk_id: uuid.UUID
    heading_path: str
    start: int
    end: int


class ScriptElementOut(BaseModel):
    """A `<script>` element that confirming removes."""

    start_line: int
    end_line: int
    closed: bool


class PendingUploadOut(BaseModel):
    """An upload waiting for the user to confirm the removal of its `<script>` elements."""

    id: uuid.UUID
    file_name: str
    expires_at: datetime
    replaces_document_id: uuid.UUID | None
    scripts: list[ScriptElementOut]
    message: str


class RetriedDocuments(BaseModel):
    """The Documents queued again by Retry all failed."""

    document_ids: list[uuid.UUID]


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorBody} for code in codes}


_UPLOAD_RESPONSES = {
    status.HTTP_202_ACCEPTED: {
        "model": PendingUploadOut,
        "description": "The file has `<script>` elements: confirm or cancel the Pending Upload",
    },
    **_errors(
        status.HTTP_409_CONFLICT,
        status.HTTP_413_CONTENT_TOO_LARGE,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        status.HTTP_503_SERVICE_UNAVAILABLE,
    ),
}

type UploadedFile = Annotated[UploadFile, File(description="A Markdown file of at most 5 MB")]


def _summary(library: Library, document: Document) -> DocumentSummary:
    return DocumentSummary(
        id=document.id,
        file_name=document.file_name,
        title=document.title,
        status=document.status,
        failure_reason=document.failure_reason,
        size_bytes=document.size_bytes,
        created_at=document.created_at,
        status_changed_at=document.status_changed_at,
        retryable=library.is_retryable(document),
    )


def _created_or_held(
    library: Library, outcome: Document | ConfirmationRequired
) -> DocumentSummary | Response:
    """Answer 201 with the new Document, or 202 with the Pending Upload to confirm."""
    if isinstance(outcome, Document):
        return _summary(library, outcome)
    pending = outcome.pending_upload
    body = PendingUploadOut(
        id=pending.id,
        file_name=pending.file_name,
        expires_at=pending.expires_at,
        replaces_document_id=pending.replaces_document_id,
        scripts=[
            ScriptElementOut(
                start_line=element.start_line, end_line=element.end_line, closed=element.closed
            )
            for element in outcome.scripts
        ],
        message=outcome.message,
    )
    return JSONResponse(body.model_dump(mode="json"), status_code=status.HTTP_202_ACCEPTED)


def library_router(library: Library, *, api_limit: RateLimit, upload_limit: RateLimit) -> APIRouter:
    """Routes for Documents and Pending Uploads; every route counts against `api_limit`."""
    router = APIRouter(
        dependencies=[Depends(api_limit)],
        responses=_errors(status.HTTP_429_TOO_MANY_REQUESTS),
    )
    limited = [Depends(upload_limit)]

    @router.get("/documents", tags=["documents"])
    async def list_documents() -> list[DocumentSummary]:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Every Document with its status, newest first."""
        return [_summary(library, document) for document in await library.list_documents()]

    @router.post(
        "/documents",
        tags=["documents"],
        status_code=status.HTTP_201_CREATED,
        response_model=DocumentSummary,
        responses=_UPLOAD_RESPONSES,
        dependencies=limited,
    )
    async def upload_document(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        *, file: UploadedFile, keep_both: Annotated[bool, Form()] = False
    ) -> DocumentSummary | Response:
        """Upload a Markdown file.

        A file with the name of an existing Document is refused with `name_conflict`, unless
        `keep_both` is set; to replace that Document, use its replace route instead.
        """
        data = await file.read(MAX_FILE_BYTES + 1)
        return _created_or_held(
            library, await library.upload(file_name_of(file.filename), data, keep_both=keep_both)
        )

    @router.get(
        "/documents/{document_id}",
        tags=["documents"],
        responses=_errors(status.HTTP_404_NOT_FOUND),
    )
    async def get_document(document_id: uuid.UUID) -> DocumentDetails:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Return a Document with its text and the number of Answers that cite it."""
        details = await library.get_document(document_id)
        document = details.document
        return DocumentDetails(
            **_summary(library, document).model_dump(),
            content=document.content,
            front_matter=document.front_matter,
            citing_answers=details.citing_answers,
        )

    @router.delete(
        "/documents/{document_id}",
        tags=["documents"],
        status_code=status.HTTP_204_NO_CONTENT,
        responses=_errors(status.HTTP_404_NOT_FOUND, status.HTTP_503_SERVICE_UNAVAILABLE),
    )
    async def delete_document(document_id: uuid.UUID) -> None:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Delete a Document, its Chunks and the excerpts cited by past Answers."""
        await library.delete(document_id)

    @router.post(
        "/documents/{document_id}/replace",
        tags=["documents"],
        status_code=status.HTTP_201_CREATED,
        response_model=DocumentSummary,
        responses={**_UPLOAD_RESPONSES, **_errors(status.HTTP_404_NOT_FOUND)},
        dependencies=limited,
    )
    async def replace_document(  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        document_id: uuid.UUID, file: UploadedFile
    ) -> DocumentSummary | Response:
        """Delete the Document and upload the file in its place, in one transaction."""
        data = await file.read(MAX_FILE_BYTES + 1)
        return _created_or_held(
            library, await library.replace(document_id, file_name_of(file.filename), data)
        )

    @router.post(
        "/documents/{document_id}/retry",
        tags=["documents"],
        responses=_errors(
            status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT, status.HTTP_503_SERVICE_UNAVAILABLE
        ),
        dependencies=limited,
    )
    async def retry_document(document_id: uuid.UUID) -> DocumentSummary:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Queue a failed or stuck Document for ingestion again."""
        return _summary(library, await library.retry(document_id))

    @router.post(
        "/documents/retry-failed",
        tags=["documents"],
        responses=_errors(status.HTTP_503_SERVICE_UNAVAILABLE),
        dependencies=limited,
    )
    async def retry_failed_documents() -> RetriedDocuments:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Queue every failed Document for ingestion again."""
        return RetriedDocuments(document_ids=await library.retry_all_failed())

    @router.post(
        "/pending-uploads/{pending_upload_id}/confirm",
        tags=["pending uploads"],
        status_code=status.HTTP_201_CREATED,
        responses=_errors(
            status.HTTP_404_NOT_FOUND,
            status.HTTP_409_CONFLICT,
            status.HTTP_410_GONE,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ),
        dependencies=limited,
    )
    async def confirm_pending_upload(pending_upload_id: uuid.UUID) -> DocumentSummary:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Remove the `<script>` elements and add the file to the Library."""
        return _summary(library, await library.confirm(pending_upload_id))

    @router.delete(
        "/pending-uploads/{pending_upload_id}",
        tags=["pending uploads"],
        status_code=status.HTTP_204_NO_CONTENT,
        responses=_errors(status.HTTP_404_NOT_FOUND),
    )
    async def cancel_pending_upload(pending_upload_id: uuid.UUID) -> None:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Discard the upload."""
        await library.cancel(pending_upload_id)

    return router


def passages_router(library: Library, *, api_limit: RateLimit) -> APIRouter:
    """Route that finds cited passages in Documents; it counts against `api_limit`."""
    router = APIRouter(
        dependencies=[Depends(api_limit)],
        responses=_errors(status.HTTP_429_TOO_MANY_REQUESTS),
    )

    @router.get(
        "/documents/{document_id}/passages/{chunk_id}",
        tags=["documents"],
        responses=_errors(status.HTTP_404_NOT_FOUND),
    )
    async def get_passage(document_id: uuid.UUID, chunk_id: uuid.UUID) -> Passage:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Return where a Chunk of the Document lies in its text, such as a cited passage."""
        passage = await library.passage(document_id, chunk_id)
        return Passage(
            chunk_id=passage.chunk_id,
            heading_path=passage.heading_path,
            start=passage.span.start,
            end=passage.span.end,
        )

    return router
