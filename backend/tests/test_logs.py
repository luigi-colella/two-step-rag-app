"""Services log JSON to stdout, with the id of the request being served (ADR-0019)."""

import json
import logging
import sys
from collections.abc import Iterator

import httpx
import pytest
from fastapi import FastAPI

from base_langchain_rag.logs import (
    JsonFormatter,
    RequestIdMiddleware,
    configure_logging,
    current_request_id,
    logging_config,
)


def _record(message: str, *args: object, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        "base_langchain_rag.test", logging.INFO, __file__, 1, message, args, None
    )
    record.__dict__.update(extra)
    return record


def test_a_record_is_one_json_object_with_its_extra_fields() -> None:
    entry = json.loads(JsonFormatter().format(_record("hello %s", "world", document_id="d1")))

    assert entry["level"] == "INFO"
    assert entry["logger"] == "base_langchain_rag.test"
    assert entry["message"] == "hello world"
    assert entry["document_id"] == "d1"
    assert entry["time"].endswith("+00:00")
    assert "request_id" not in entry
    assert "args" not in entry


def test_the_current_request_id_and_exceptions_are_included() -> None:
    token = current_request_id.set("req-1")
    try:
        error = ValueError("boom")
        record = _record("failed")
        record.exc_info = (ValueError, error, None)
        entry = json.loads(JsonFormatter().format(record))
    finally:
        current_request_id.reset(token)

    assert entry["request_id"] == "req-1"
    assert entry["exception"].endswith("ValueError: boom")


def test_values_that_are_not_json_are_written_as_text() -> None:
    entry = json.loads(JsonFormatter().format(_record("x", path=sys)))

    assert entry["path"].startswith("<module 'sys'")


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.usefixtures("restore_root_logger")
def test_configure_logging_writes_json_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("uvicorn.error").info("started")

    entry = json.loads(capsys.readouterr().out)
    assert (entry["logger"], entry["message"]) == ("uvicorn.error", "started")


def test_the_configuration_routes_uvicorn_loggers_to_the_root_handler() -> None:
    config = logging_config("DEBUG")

    assert config["root"] == {"handlers": ["stdout"], "level": "DEBUG"}
    assert config["loggers"]["uvicorn.access"] == {"handlers": [], "propagate": True}


def _app_reporting_the_request_id() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/id")
    async def request_id() -> str | None:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        return current_request_id.get()

    return app


@pytest.mark.parametrize(
    ("sent", "kept"),
    [("abc.DEF_1-2", True), ("", False), ("bad id", False), ("x" * 65, False)],
)
async def test_a_valid_incoming_request_id_is_kept_otherwise_one_is_generated(
    sent: str, *, kept: bool
) -> None:
    transport = httpx.ASGITransport(app=_app_reporting_the_request_id())
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        response = await client.get("/id", headers={"X-Request-ID": sent})

    request_id = response.headers["X-Request-ID"]
    assert response.json() == request_id
    assert (request_id == sent) is kept
    assert current_request_id.get() is None


async def test_other_scopes_pass_through_without_a_request_id() -> None:
    seen: list[str | None] = []

    async def app(_scope: object, _receive: object, _send: object) -> None:
        seen.append(current_request_id.get())

    async def receive() -> dict[str, str]:
        return {"type": "lifespan.startup"}

    async def send(_message: object) -> None:
        return None

    await RequestIdMiddleware(app)({"type": "lifespan"}, receive, send)  # pyright: ignore[reportArgumentType]

    assert seen == [None]
