"""Docker healthcheck of the scheduler: `python -m base_langchain_rag.scheduler.healthcheck`."""

import sys

from base_langchain_rag.heartbeat import healthcheck

if __name__ == "__main__":
    sys.exit(healthcheck())
