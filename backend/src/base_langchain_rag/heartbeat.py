"""Liveness of the services that run no HTTP server (ADR-0016).

A service touches its heartbeat file on every loop; the Docker healthcheck reports it unhealthy
when the file is missing or older than the allowed age.
"""

import asyncio
import contextlib
import logging
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import FrameType

from base_langchain_rag.settings import HeartbeatSettings

STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)

logger = logging.getLogger(__name__)


def install_stop_handlers(stop: asyncio.Event) -> None:
    """Set `stop` when the process receives SIGTERM (`docker stop`) or SIGINT (Ctrl+C)."""
    loop = asyncio.get_running_loop()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop.set)

    for stop_signal in STOP_SIGNALS:
        signal.signal(stop_signal, request_stop)


async def beat_until_stopped(
    path: Path,
    interval_seconds: float,
    stop: asyncio.Event,
    *,
    alive: Callable[[], bool] = lambda: True,
) -> None:
    """Touch `path` every `interval_seconds` while `alive()` holds, until `stop` is set."""
    while not stop.is_set():
        if alive():
            await asyncio.to_thread(path.touch)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)


def is_fresh(path: Path, max_age_seconds: float) -> bool:
    """Whether `path` exists and was touched at most `max_age_seconds` ago."""
    try:
        modified = path.stat().st_mtime
    except FileNotFoundError:
        return False
    return time.time() - modified <= max_age_seconds


def healthcheck() -> int:
    """Exit status for a Docker healthcheck: 0 when the heartbeat is fresh, 1 otherwise."""
    settings = HeartbeatSettings.from_env()
    if is_fresh(settings.heartbeat_file, settings.heartbeat_max_age_seconds):
        return 0
    print(  # noqa: T201 - the healthcheck reports to Docker through stderr
        f"heartbeat {settings.heartbeat_file} missing or older than "
        f"{settings.heartbeat_max_age_seconds:g}s",
        file=sys.stderr,
    )
    return 1
