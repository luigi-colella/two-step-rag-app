"""Alembic migrations: configuration and the `migrate` service entry point.

The `migrate` service runs `python -m base_langchain_rag.db.migrate`, applies every pending
migration, then exits. Developers use the Alembic CLI with `backend/alembic.ini`, which points at
the same script location.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import URL

from base_langchain_rag.logs import configure_logging
from base_langchain_rag.settings import DatabaseSettings

SCRIPT_LOCATION = "base_langchain_rag.db:migrations"

DATABASE_URL_ATTRIBUTE = "database_url"
"""`Config.attributes` key holding the URL; without it, `env.py` reads `DatabaseSettings`."""


def alembic_config(database_url: URL | None = None) -> Config:
    """Alembic configuration for the package's migrations, optionally bound to a database."""
    config = Config()
    config.set_main_option("script_location", SCRIPT_LOCATION)
    if database_url is not None:
        config.attributes[DATABASE_URL_ATTRIBUTE] = database_url
    return config


def main() -> None:
    """Upgrade the database to the latest revision."""
    configure_logging()
    command.upgrade(alembic_config(DatabaseSettings.from_env().database_url), "head")


if __name__ == "__main__":
    main()
