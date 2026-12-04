"""Run the scheduler: `python -m two_step_rag_app.scheduler`."""

import asyncio
import logging

from two_step_rag_app.heartbeat import run_until_stopped
from two_step_rag_app.settings import SchedulerSettings


def main() -> None:
    """Run until SIGTERM, keeping the heartbeat fresh for the Docker healthcheck."""
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_until_stopped("scheduler", SchedulerSettings.from_env()))


if __name__ == "__main__":
    main()
