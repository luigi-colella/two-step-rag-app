"""The default clock is the current time in UTC."""

from datetime import UTC, datetime, timedelta

from base_langchain_rag.clock import utc_now


def test_the_default_clock_tells_the_current_time_with_its_timezone() -> None:
    now = utc_now()

    assert now.tzinfo is UTC
    assert abs(now - datetime.now(UTC)) < timedelta(seconds=5)
