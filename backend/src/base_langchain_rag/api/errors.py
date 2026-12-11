"""Error responses: every refusal is a JSON body with a `code` and a message for the user."""

import logging
import uuid
from datetime import datetime

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError

from base_langchain_rag.api.rate_limit import RateLimitExceededError
from base_langchain_rag.library.errors import (
    DocumentNotFoundError,
    ExistingDocumentError,
    IngestNotQueuedError,
    LibraryError,
    PassageNotFoundError,
    PendingUploadExpiredError,
    PendingUploadNotFoundError,
)
from base_langchain_rag.library.validation import Rejection, UploadRejectedError
from base_langchain_rag.rag.errors import (
    AiQuotaExhaustedError,
    ConversationDeletedError,
    ConversationNotFoundError,
    InvalidQuestionError,
    QuestionError,
    QuestionInProgressError,
)

logger = logging.getLogger(__name__)


class ExistingDocument(BaseModel):
    """The Document that caused a refusal."""

    id: uuid.UUID
    title: str
    uploaded_at: datetime


class ErrorBody(BaseModel):
    """Why a request was refused."""

    code: str
    message: str
    document: ExistingDocument | None = None


_LIBRARY_STATUS: dict[type[LibraryError], int] = {
    DocumentNotFoundError: status.HTTP_404_NOT_FOUND,
    PassageNotFoundError: status.HTTP_404_NOT_FOUND,
    PendingUploadNotFoundError: status.HTTP_404_NOT_FOUND,
    PendingUploadExpiredError: status.HTTP_410_GONE,
    IngestNotQueuedError: status.HTTP_503_SERVICE_UNAVAILABLE,
}
"""Status of each refusal; any other one is a conflict with the Library's state (409)."""


_QUESTION_STATUS: dict[type[QuestionError], int] = {
    ConversationNotFoundError: status.HTTP_404_NOT_FOUND,
    ConversationDeletedError: status.HTTP_404_NOT_FOUND,
    InvalidQuestionError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    QuestionInProgressError: status.HTTP_409_CONFLICT,
    AiQuotaExhaustedError: status.HTTP_503_SERVICE_UNAVAILABLE,
}
"""Status of each Question not answered; any other one is a server error (500)."""


def _error(
    status_code: int, body: ErrorBody, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(body.model_dump(mode="json"), status_code=status_code, headers=headers)


async def _library_error(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, LibraryError)  # noqa: S101 - registered for this type only
    document = None
    if isinstance(error, ExistingDocumentError):
        document = ExistingDocument(
            id=error.document_id, title=error.title, uploaded_at=error.uploaded_at
        )
    status_code = _LIBRARY_STATUS.get(type(error), status.HTTP_409_CONFLICT)
    return _error(status_code, ErrorBody(code=error.code, message=error.message, document=document))


async def _question_error(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, QuestionError)  # noqa: S101 - registered for this type only
    status_code = _QUESTION_STATUS.get(type(error), status.HTTP_500_INTERNAL_SERVER_ERROR)
    return _error(status_code, ErrorBody(code=error.code, message=error.message))


async def _upload_rejected(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, UploadRejectedError)  # noqa: S101 - registered for this type only
    status_code = (
        status.HTTP_413_CONTENT_TOO_LARGE
        if error.rejection is Rejection.TOO_LARGE
        else status.HTTP_422_UNPROCESSABLE_CONTENT
    )
    return _error(status_code, ErrorBody(code=error.code, message=error.message))


async def _rate_limited(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RateLimitExceededError)  # noqa: S101 - registered for this type only
    seconds = "1 second" if error.retry_after == 1 else f"{error.retry_after} seconds"
    body = ErrorBody(
        code="rate_limited",
        message=f"Too many requests. Please wait {seconds} and try again.",
    )
    return _error(
        status.HTTP_429_TOO_MANY_REQUESTS, body, headers={"Retry-After": str(error.retry_after)}
    )


async def _database_error(_request: Request, error: Exception) -> JSONResponse:
    logger.error("database error", exc_info=error)
    body = ErrorBody(
        code="database_error",
        message="The request could not be completed and nothing was changed. Please try again.",
    )
    return _error(status.HTTP_503_SERVICE_UNAVAILABLE, body)


def install_error_handlers(app: FastAPI) -> None:
    """Answer refusals, unanswered Questions, rate limits and database errors with a body."""
    app.add_exception_handler(LibraryError, _library_error)
    app.add_exception_handler(QuestionError, _question_error)
    app.add_exception_handler(UploadRejectedError, _upload_rejected)
    app.add_exception_handler(RateLimitExceededError, _rate_limited)
    app.add_exception_handler(DBAPIError, _database_error)
