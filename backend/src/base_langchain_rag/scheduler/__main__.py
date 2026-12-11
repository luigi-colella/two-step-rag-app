"""Run the scheduler: `python -m base_langchain_rag.scheduler`."""

import asyncio

from base_langchain_rag.logs import configure_logging
from base_langchain_rag.scheduler.service import run_scheduler
from base_langchain_rag.settings import SchedulerSettings


def main() -> None:
    """Publish the maintenance Jobs until SIGTERM, keeping the heartbeat fresh."""
    configure_logging()
    asyncio.run(run_scheduler(SchedulerSettings.from_env()))


if __name__ == "__main__":
    main()
