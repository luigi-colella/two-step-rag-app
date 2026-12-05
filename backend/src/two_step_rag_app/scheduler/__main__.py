"""Run the scheduler: `python -m two_step_rag_app.scheduler`."""

import asyncio

from two_step_rag_app.logs import configure_logging
from two_step_rag_app.scheduler.service import run_scheduler
from two_step_rag_app.settings import SchedulerSettings


def main() -> None:
    """Publish the maintenance Jobs until SIGTERM, keeping the heartbeat fresh."""
    configure_logging()
    asyncio.run(run_scheduler(SchedulerSettings.from_env()))


if __name__ == "__main__":
    main()
