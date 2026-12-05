# Type stubs for the parts of APScheduler 3.11 the scheduler uses: it ships no types.

from datetime import datetime, timedelta, tzinfo

class IntervalTrigger:
    interval: timedelta
    start_date: datetime
    def __init__(
        self,
        weeks: float = 0,
        days: float = 0,
        hours: float = 0,
        minutes: float = 0,
        seconds: float = 0,
        start_date: datetime | str | None = None,
        end_date: datetime | str | None = None,
        timezone: tzinfo | str | None = None,
        jitter: int | None = None,
    ) -> None: ...
    def get_next_fire_time(
        self, previous_fire_time: datetime | None, now: datetime
    ) -> datetime | None: ...
