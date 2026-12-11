"""Rate limits of the AI service are recognized wherever they sit in a chain of errors."""

import pytest
from google.genai.errors import ClientError, ServerError
from langchain_google_genai.chat_models import GoogleRateLimitError

from base_langchain_rag.rag.errors import is_quota_exhausted


def _client_error(code: int) -> ClientError:
    return ClientError(code, {"error": {"code": code, "message": "m", "status": "S"}})


def _caused_by(cause: BaseException) -> RuntimeError:
    error = RuntimeError("wrapper")
    error.__cause__ = cause
    return error


def _raised_while_handling(context: BaseException) -> RuntimeError:
    error = RuntimeError("during handling")
    error.__context__ = context
    return error


@pytest.mark.parametrize(
    "error",
    [
        GoogleRateLimitError("chat model rate limited"),
        _client_error(429),
        _caused_by(_client_error(429)),
        _caused_by(_caused_by(GoogleRateLimitError("deep"))),
        _raised_while_handling(_client_error(429)),
    ],
)
def test_a_rate_limit_anywhere_in_the_chain_is_quota_exhaustion(error: BaseException) -> None:
    assert is_quota_exhausted(error)


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("other"),
        _client_error(400),
        ServerError(503, {"error": {"code": 503, "message": "m", "status": "S"}}),
        _caused_by(_client_error(403)),
    ],
)
def test_other_errors_are_not_quota_exhaustion(error: BaseException) -> None:
    assert not is_quota_exhausted(error)


def test_a_chain_that_loops_is_walked_once() -> None:
    first, second = RuntimeError("first"), RuntimeError("second")
    first.__context__ = second
    second.__context__ = first

    assert not is_quota_exhausted(first)
