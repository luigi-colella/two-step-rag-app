# Type stubs for the parts of APScheduler 3.11 the scheduler uses: it ships no types.

from collections.abc import Callable, Sequence
from datetime import datetime, tzinfo
from typing import Any

from apscheduler.triggers.interval import IntervalTrigger

class Job:
    id: str
    name: str
    trigger: IntervalTrigger
    coalesce: bool
    max_instances: int
    misfire_grace_time: int | None
    next_run_time: datetime | None

class AsyncIOScheduler:
    def __init__(self, *, timezone: tzinfo | str | None = None) -> None: ...
    def add_job(
        self,
        func: Callable[..., Any],
        trigger: IntervalTrigger,
        *,
        args: Sequence[Any] | None = None,
        id: str | None = None,  # noqa: A002 - APScheduler's keyword
        name: str | None = None,
        misfire_grace_time: int | None = None,
        coalesce: bool = ...,
        max_instances: int = ...,
        next_run_time: datetime | None = ...,
    ) -> Job: ...
    def get_jobs(self) -> list[Job]: ...
    def start(self, paused: bool = False) -> None: ...
    def shutdown(self, wait: bool = True) -> None: ...
    @property
    def running(self) -> bool: ...
