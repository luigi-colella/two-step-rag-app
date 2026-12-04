"""Docker healthcheck of the scheduler: `python -m two_step_rag_app.scheduler.healthcheck`."""

import sys

from two_step_rag_app.heartbeat import healthcheck

if __name__ == "__main__":
    sys.exit(healthcheck())
