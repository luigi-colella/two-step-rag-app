"""The time, behind a seam that tests replace."""

from collections.abc import Callable
from datetime import UTC, datetime

type Clock = Callable[[], datetime]
"""Tells the current time, timezone-aware."""


def utc_now() -> datetime:
    """Return the current time, timezone-aware."""
    return datetime.now(UTC)
