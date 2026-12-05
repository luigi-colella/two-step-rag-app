"""Services without an HTTP server prove liveness with a heartbeat file."""

import asyncio
import logging
import os
import signal
import time
from pathlib import Path

import pytest

from two_step_rag_app.heartbeat import (
    beat_until_stopped,
    healthcheck,
    install_stop_handlers,
    is_fresh,
    run_until_stopped,
)
from two_step_rag_app.settings import HeartbeatSettings


def _send(stop_signal: signal.Signals) -> None:
    handler = signal.getsignal(stop_signal)
    assert callable(handler)
    handler(stop_signal, None)


async def test_beat_touches_the_file_until_stopped(tmp_path: Path) -> None:
    path = tmp_path / "beat"
    stop = asyncio.Event()

    task = asyncio.create_task(beat_until_stopped(path, 0.01, stop))
    await asyncio.sleep(0.05)
    first = path.stat().st_mtime_ns
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=1)

    assert path.stat().st_mtime_ns >= first
    assert task.done()


async def test_beat_does_nothing_once_stopped(tmp_path: Path) -> None:
    stop = asyncio.Event()
    stop.set()

    await beat_until_stopped(tmp_path / "beat", 0.01, stop)

    assert not (tmp_path / "beat").exists()


async def test_beat_skips_the_file_while_the_service_is_not_alive(tmp_path: Path) -> None:
    stop = asyncio.Event()
    checks: list[None] = []

    def alive() -> bool:
        checks.append(None)
        stop.set()
        return False

    await beat_until_stopped(tmp_path / "beat", 0.01, stop, alive=alive)

    assert checks == [None]
    assert not (tmp_path / "beat").exists()


def test_missing_file_is_not_fresh(tmp_path: Path) -> None:
    assert not is_fresh(tmp_path / "beat", 60)


def test_recent_file_is_fresh(tmp_path: Path) -> None:
    path = tmp_path / "beat"
    path.touch()

    assert is_fresh(path, 60)


def test_old_file_is_not_fresh(tmp_path: Path) -> None:
    path = tmp_path / "beat"
    path.touch()
    two_minutes_ago = time.time() - 120
    os.utime(path, (two_minutes_ago, two_minutes_ago))

    assert not is_fresh(path, 60)


def test_healthcheck_passes_with_a_fresh_heartbeat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "beat"
    path.touch()
    monkeypatch.setenv("HEARTBEAT_FILE", str(path))

    assert healthcheck() == 0


def test_healthcheck_fails_and_explains_without_a_heartbeat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HEARTBEAT_FILE", str(tmp_path / "beat"))
    monkeypatch.setenv("HEARTBEAT_MAX_AGE_SECONDS", "30")

    assert healthcheck() == 1
    assert "missing or older than 30s" in capsys.readouterr().err


@pytest.mark.usefixtures("restore_signal_handlers")
@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT])
async def test_stop_signals_set_the_stop_event(stop_signal: signal.Signals) -> None:
    stop = asyncio.Event()
    install_stop_handlers(stop)

    _send(stop_signal)

    await asyncio.wait_for(stop.wait(), timeout=1)


@pytest.mark.usefixtures("restore_signal_handlers")
async def test_service_beats_until_sigterm(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    path = tmp_path / "beat"
    settings = HeartbeatSettings(heartbeat_file=path, heartbeat_interval_seconds=0.01)

    task = asyncio.create_task(run_until_stopped("worker", settings))
    while not path.exists():  # noqa: ASYNC110 - polling the file the task under test writes
        await asyncio.sleep(0.01)
    _send(signal.SIGTERM)
    await asyncio.wait_for(task, timeout=1)

    assert is_fresh(path, 60)
    assert "worker started" in caplog.text
    assert "worker stopped" in caplog.text
