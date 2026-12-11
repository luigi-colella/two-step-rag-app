"""Every container command starts the right code with settings read from the environment.

The modules are executed as `python -m` would, with their collaborators replaced, and also
imported normally to prove that importing them starts nothing.
"""

import runpy
import warnings
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from alembic import command
from fastapi import FastAPI

from base_langchain_rag import logs
from base_langchain_rag.db.migrate import DATABASE_URL_ATTRIBUTE
from base_langchain_rag.scheduler import service as scheduler_service
from base_langchain_rag.settings import SchedulerSettings, WorkerSettings
from base_langchain_rag.worker import service


@pytest.fixture(autouse=True)
def service_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "mq-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "gemini-secret")


@pytest.fixture(autouse=True)
def logging_configured(monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """Record the services' logging setup instead of replacing the test run's handlers."""
    calls: list[None] = []
    monkeypatch.setattr(logs, "configure_logging", lambda: calls.append(None))
    return calls


def _run_as_main(module: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the module may already be imported
        runpy.run_module(module, run_name="__main__")


@pytest.mark.parametrize(
    "module",
    [
        "base_langchain_rag.api.__main__",
        "base_langchain_rag.worker.__main__",
        "base_langchain_rag.scheduler.__main__",
        "base_langchain_rag.worker.healthcheck",
        "base_langchain_rag.scheduler.healthcheck",
        "base_langchain_rag.db.migrate",
    ],
)
def test_importing_an_entry_point_starts_nothing(module: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        namespace = runpy.run_module(module)

    assert namespace["__name__"] == module


def test_api_serves_the_application_on_port_8000(
    monkeypatch: pytest.MonkeyPatch, logging_configured: list[None]
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(app: FastAPI, **options: Any) -> None:  # noqa: ANN401 - uvicorn's options
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", fake_run)

    _run_as_main("base_langchain_rag.api")

    (call,) = calls
    assert isinstance(call["app"], FastAPI)
    assert (call["host"], call["port"]) == ("0.0.0.0", 8000)  # noqa: S104
    assert call["log_config"] == logs.logging_config()
    assert call["forwarded_allow_ips"] == "127.0.0.1"
    assert call["timeout_graceful_shutdown"] == 5
    assert logging_configured == [None]


def test_api_trusts_forwarded_addresses_from_the_configured_peers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda _app, **options: calls.append(options))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")

    _run_as_main("base_langchain_rag.api")

    assert calls[0]["forwarded_allow_ips"] == "*"


def test_the_worker_consumes_jobs_with_settings_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, logging_configured: list[None]
) -> None:
    calls: list[WorkerSettings] = []

    async def fake_run_worker(settings: WorkerSettings) -> None:
        calls.append(settings)

    monkeypatch.setattr(service, "run_worker", fake_run_worker)

    _run_as_main("base_langchain_rag.worker")

    (settings,) = calls
    assert type(settings) is WorkerSettings
    assert logging_configured == [None]


def test_the_scheduler_publishes_jobs_with_settings_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, logging_configured: list[None]
) -> None:
    calls: list[SchedulerSettings] = []

    async def fake_run_scheduler(settings: SchedulerSettings) -> None:
        calls.append(settings)

    monkeypatch.setattr(scheduler_service, "run_scheduler", fake_run_scheduler)

    _run_as_main("base_langchain_rag.scheduler")

    (settings,) = calls
    assert type(settings) is SchedulerSettings
    assert logging_configured == [None]


@pytest.mark.parametrize("package", ["worker", "scheduler"])
def test_healthcheck_exits_with_the_heartbeat_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, package: str
) -> None:
    monkeypatch.setenv("HEARTBEAT_FILE", str(tmp_path / "beat"))

    with pytest.raises(SystemExit) as missing:
        _run_as_main(f"base_langchain_rag.{package}.healthcheck")
    (tmp_path / "beat").touch()
    with pytest.raises(SystemExit) as fresh:
        _run_as_main(f"base_langchain_rag.{package}.healthcheck")

    assert missing.value.code == 1
    assert fresh.value.code == 0


def test_migrate_upgrades_the_configured_database_to_head(
    monkeypatch: pytest.MonkeyPatch, logging_configured: list[None]
) -> None:
    calls: list[tuple[Any, str]] = []

    def fake_upgrade(config: Any, revision: str) -> None:  # noqa: ANN401 - Alembic's Config
        calls.append((config, revision))

    monkeypatch.setattr(command, "upgrade", fake_upgrade)
    monkeypatch.setenv("POSTGRES_HOST", "postgres")

    _run_as_main("base_langchain_rag.db.migrate")

    ((config, revision),) = calls
    assert revision == "head"
    assert config.attributes[DATABASE_URL_ATTRIBUTE].host == "postgres"
    assert config.get_main_option("script_location") == "base_langchain_rag.db:migrations"
    assert logging_configured == [None]
