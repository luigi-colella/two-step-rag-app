"""Docker healthcheck of the worker: `python -m two_step_rag_app.worker.healthcheck`."""

import sys

from two_step_rag_app.heartbeat import healthcheck

if __name__ == "__main__":
    sys.exit(healthcheck())
