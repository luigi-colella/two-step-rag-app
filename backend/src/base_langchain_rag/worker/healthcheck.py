"""Docker healthcheck of the worker: `python -m base_langchain_rag.worker.healthcheck`."""

import sys

from base_langchain_rag.heartbeat import healthcheck

if __name__ == "__main__":
    sys.exit(healthcheck())
