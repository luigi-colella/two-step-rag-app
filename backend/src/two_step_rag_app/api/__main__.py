"""Run the api: `python -m two_step_rag_app.api`."""

import uvicorn

from two_step_rag_app.api.app import create_app
from two_step_rag_app.settings import ApiSettings

HOST = "0.0.0.0"  # noqa: S104 - the api listens on every interface of its container
PORT = 8000


def main() -> None:
    """Serve the api with uvicorn until SIGTERM."""
    uvicorn.run(create_app(ApiSettings.from_env()), host=HOST, port=PORT)


if __name__ == "__main__":
    main()
