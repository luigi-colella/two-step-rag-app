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

from two_step_rag_app import heartbeat
from two_step_rag_app.db.migrate import DATABASE_URL_ATTRIBUTE
from two_step_rag_app.settings import HeartbeatSettings, SchedulerSettings, WorkerSettings


@pytest.fixture(autouse=True)
def service_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "mq-secret")


def _run_as_main(module: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the module may already be imported
        runpy.run_module(module, run_name="__main__")


@pytest.mark.parametrize(
    "module",
    [
        "two_step_rag_app.api.__main__",
        "two_step_rag_app.worker.__main__",
        "two_step_rag_app.scheduler.__main__",
        "two_step_rag_app.worker.healthcheck",
        "two_step_rag_app.scheduler.healthcheck",
        "two_step_rag_app.db.migrate",
    ],
)
def test_importing_an_entry_point_starts_nothing(module: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        namespace = runpy.run_module(module)

    assert namespace["__name__"] == module


def test_api_serves_the_application_on_port_8000(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(app: FastAPI, **options: Any) -> None:  # noqa: ANN401 - uvicorn's options
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", fake_run)

    _run_as_main("two_step_rag_app.api")

    (call,) = calls
    assert isinstance(call["app"], FastAPI)
    assert (call["host"], call["port"]) == ("0.0.0.0", 8000)  # noqa: S104


@pytest.mark.parametrize(
    ("package", "settings_type"),
    [("worker", WorkerSettings), ("scheduler", SchedulerSettings)],
)
def test_background_services_run_until_stopped(
    monkeypatch: pytest.MonkeyPatch, package: str, settings_type: type[HeartbeatSettings]
) -> None:
    calls: list[tuple[str, HeartbeatSettings]] = []

    async def fake_run_until_stopped(name: str, settings: HeartbeatSettings) -> None:
        calls.append((name, settings))

    monkeypatch.setattr(heartbeat, "run_until_stopped", fake_run_until_stopped)

    _run_as_main(f"two_step_rag_app.{package}")

    ((name, settings),) = calls
    assert name == package
    assert type(settings) is settings_type


@pytest.mark.parametrize("package", ["worker", "scheduler"])
def test_healthcheck_exits_with_the_heartbeat_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, package: str
) -> None:
    monkeypatch.setenv("HEARTBEAT_FILE", str(tmp_path / "beat"))

    with pytest.raises(SystemExit) as missing:
        _run_as_main(f"two_step_rag_app.{package}.healthcheck")
    (tmp_path / "beat").touch()
    with pytest.raises(SystemExit) as fresh:
        _run_as_main(f"two_step_rag_app.{package}.healthcheck")

    assert missing.value.code == 1
    assert fresh.value.code == 0


def test_migrate_upgrades_the_configured_database_to_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Any, str]] = []

    def fake_upgrade(config: Any, revision: str) -> None:  # noqa: ANN401 - Alembic's Config
        calls.append((config, revision))

    monkeypatch.setattr(command, "upgrade", fake_upgrade)
    monkeypatch.setenv("POSTGRES_HOST", "postgres")

    _run_as_main("two_step_rag_app.db.migrate")

    ((config, revision),) = calls
    assert revision == "head"
    assert config.attributes[DATABASE_URL_ATTRIBUTE].host == "postgres"
    assert config.get_main_option("script_location") == "two_step_rag_app.db:migrations"
