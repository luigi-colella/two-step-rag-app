"""Only a refusal of the content by the embedding service is a permanent failure."""

import pytest
from google.genai.errors import ClientError, ServerError

from base_langchain_rag.ingestion.failures import permanent_failure_reason
from base_langchain_rag.ingestion.markdown_support import (
    TABLE,
    UnsupportedElement,
    UnsupportedMarkdownError,
)


class EmbeddingError(Exception):
    """Stands for langchain-google-genai's error, which wraps the SDK's error as its cause."""


def _wrapped(error: Exception) -> EmbeddingError:
    wrapped = EmbeddingError(f"Error embedding content: {error}")
    wrapped.__cause__ = error
    return wrapped


def _api_error(code: int, message: str | None = "API key not valid.") -> Exception:
    body = {"error": {"code": code, "message": message, "status": "INVALID_ARGUMENT"}}
    return ClientError(code, body) if code < 500 else ServerError(code, body)


@pytest.mark.parametrize("code", [400, 403, 404, 413])
def test_a_client_error_of_the_embedding_service_is_permanent(code: int) -> None:
    reason = permanent_failure_reason(_wrapped(_api_error(code)))

    assert reason == "The embedding service refused this document: API key not valid."


def test_the_reason_falls_back_to_the_status_and_stays_short() -> None:
    without_message = permanent_failure_reason(_api_error(400, message=None))
    long = permanent_failure_reason(_api_error(400, message="x" * 1000))

    assert without_message == "The embedding service refused this document: INVALID_ARGUMENT"
    assert long is not None
    assert len(long) < 400


@pytest.mark.parametrize("code", [408, 429, 500, 503])
def test_timeouts_rate_limits_and_server_errors_are_transient(code: int) -> None:
    assert permanent_failure_reason(_wrapped(_api_error(code))) is None


@pytest.mark.parametrize("error", [TimeoutError(), ConnectionError("refused"), ValueError()])
def test_any_other_failure_is_transient(error: Exception) -> None:
    assert permanent_failure_reason(error) is None
    assert permanent_failure_reason(_wrapped(error)) is None


def test_markdown_that_cannot_be_split_is_permanent() -> None:
    error = UnsupportedMarkdownError([UnsupportedElement(TABLE, 4), UnsupportedElement(TABLE, 9)])

    assert permanent_failure_reason(error) == (
        "This document contains Markdown that is not supported yet: table (lines 4, 9). "
        "Delete it, change these parts of the file and upload it again."
    )
