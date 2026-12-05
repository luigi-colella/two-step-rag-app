"""Run the worker: `python -m two_step_rag_app.worker`."""

import asyncio

from two_step_rag_app.logs import configure_logging
from two_step_rag_app.settings import WorkerSettings
from two_step_rag_app.worker.service import run_worker


def main() -> None:
    """Consume jobs until SIGTERM, keeping the heartbeat fresh for the Docker healthcheck."""
    configure_logging()
    asyncio.run(run_worker(WorkerSettings.from_env()))


if __name__ == "__main__":
    main()
