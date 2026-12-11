"""Which ingestion failures are worth retrying, and what the user reads when one is final.

A failure is permanent when retrying cannot change it: the text holds Markdown that the splitter
does not handle (ADR-0029), or the embedding service refused the request with a client error
other than a timeout (408) or a rate limit (429). Every other failure (rate limits,
server errors, timeouts, an unreachable database or broker, an unexpected error) is transient
and retried with backoff a bounded number of times (ADR-0015).
"""

from http import HTTPStatus

from google.genai.errors import APIError

from base_langchain_rag.ingestion.markdown_support import UnsupportedMarkdownError, describe

RETRYABLE_CLIENT_ERRORS = frozenset({HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS})

UNSUPPORTED_REASON = (
    "This document contains Markdown that is not supported yet: {elements}. Delete it, change "
    "these parts of the file and upload it again."
)
"""The Document's failure reason when its text cannot be split (ADR-0029)."""

REJECTED_REASON = "The embedding service refused this document: {message}"
"""The Document's failure reason after a permanent failure, with the service's explanation."""

EXHAUSTED_REASON = (
    "The document could not be indexed after several attempts. Use Retry to try again later."
)
"""The Document's failure reason once the transient failures used up every attempt."""

DEAD_LETTERED_REASON = (
    "The document could not be indexed: its ingestion failed repeatedly. Use Retry to try again."
)
"""The Document's failure reason when the broker dead-lettered its ingest job (FM-20)."""

MAX_MESSAGE_LENGTH = 300


def permanent_failure_reason(error: BaseException) -> str | None:
    """Return the failure reason when retrying cannot help, `None` for a transient failure.

    Retrying cannot help when the text cannot be split or the embedding service refused it.
    """
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, UnsupportedMarkdownError):
            return UNSUPPORTED_REASON.format(elements=describe(cause.elements))
        if isinstance(cause, APIError):
            client_error = HTTPStatus.BAD_REQUEST <= cause.code < HTTPStatus.INTERNAL_SERVER_ERROR
            if not client_error or cause.code in RETRYABLE_CLIENT_ERRORS:
                return None
            message = (cause.message or cause.status or str(cause.code))[:MAX_MESSAGE_LENGTH]
            return REJECTED_REASON.format(message=message)
        cause = cause.__cause__
    return None
