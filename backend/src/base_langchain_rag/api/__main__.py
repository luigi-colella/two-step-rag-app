"""Run the api: `python -m base_langchain_rag.api`."""

import uvicorn

from base_langchain_rag.api.app import create_app
from base_langchain_rag.logs import configure_logging, logging_config
from base_langchain_rag.settings import ApiSettings

HOST = "0.0.0.0"  # noqa: S104 - the api listens on every interface of its container
PORT = 8000
SHUTDOWN_GRACE_SECONDS = 5
"""Time open requests get to finish at shutdown; event streams never finish by themselves."""


def main() -> None:
    """Serve the api with uvicorn until SIGTERM, logging JSON."""
    configure_logging()
    settings = ApiSettings.from_env()
    uvicorn.run(
        create_app(settings),
        host=HOST,
        port=PORT,
        log_config=logging_config(),
        forwarded_allow_ips=settings.forwarded_allow_ips,
        timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS,
    )


if __name__ == "__main__":
    main()
