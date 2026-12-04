"""Run the worker: `python -m two_step_rag_app.worker`."""

import asyncio

from two_step_rag_app.heartbeat import run_until_stopped
from two_step_rag_app.logs import configure_logging
from two_step_rag_app.settings import WorkerSettings


def main() -> None:
    """Run until SIGTERM, keeping the heartbeat fresh for the Docker healthcheck."""
    configure_logging()
    asyncio.run(run_until_stopped("worker", WorkerSettings.from_env()))


if __name__ == "__main__":
    main()
