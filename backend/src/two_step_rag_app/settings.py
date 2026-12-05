"""Configuration read from environment variables.

Each service reads only the groups it needs, so a service never requires a credential it does
not use (the scheduler has no database access, for example). Every variable is documented in
`.env.example` at the repository root.
"""

import tempfile
from pathlib import Path
from typing import Annotated, Self
from urllib.parse import quote

from limits import parse
from pydantic import AfterValidator, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class _Settings(BaseSettings):
    model_config = SettingsConfigDict(frozen=True, extra="ignore", env_ignore_empty=True)

    @classmethod
    def from_env(cls) -> Self:
        """Read the settings from the environment; a missing required variable raises."""
        return cls()


class DatabaseSettings(_Settings):
    """PostgreSQL connection (`POSTGRES_*`)."""

    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "two_step_rag_app"
    postgres_user: str = "two_step_rag_app"
    postgres_password: SecretStr

    @property
    def database_url(self) -> URL:
        """SQLAlchemy URL for the asyncpg driver; SQLAlchemy escapes the credentials."""
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


class BrokerSettings(_Settings):
    """RabbitMQ connection (`RABBITMQ_*`)."""

    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_vhost: str = "/"
    rabbitmq_user: str = "two_step_rag_app"
    rabbitmq_password: SecretStr
    rabbitmq_timeout_seconds: float = Field(default=10.0, gt=0)
    """Time to connect to the broker, and for the broker to confirm a published message."""

    @property
    def rabbitmq_url(self) -> str:
        """AMQP URL with every component percent-encoded."""
        user = quote(self.rabbitmq_user, safe="")
        password = quote(self.rabbitmq_password.get_secret_value(), safe="")
        vhost = quote(self.rabbitmq_vhost, safe="")
        return f"amqp://{user}:{password}@{self.rabbitmq_host}:{self.rabbitmq_port}/{vhost}"


class HeartbeatSettings(_Settings):
    """Liveness of the services without an HTTP server (`HEARTBEAT_*`)."""

    heartbeat_file: Path = Path(tempfile.gettempdir()) / "two-step-rag-app.heartbeat"
    heartbeat_interval_seconds: float = Field(default=10.0, gt=0)
    heartbeat_max_age_seconds: float = Field(default=60.0, gt=0)


def _rate_limit(value: str) -> str:
    """Accept only the notation of the `limits` library, such as `30/minute` (ADR-0028)."""
    try:
        parse(value)
    except ValueError as error:
        message = f"not a rate limit such as '30/minute': {value!r}"
        raise ValueError(message) from error
    return value


type RateLimit = Annotated[str, AfterValidator(_rate_limit)]


class ApiSettings(DatabaseSettings, BrokerSettings):
    """The api service (`API_*`, `READINESS_*`, `FORWARDED_ALLOW_IPS`, `RATE_LIMIT_*`, ...)."""

    api_host: str = "0.0.0.0"  # noqa: S104 - the api listens on every interface of its container
    api_port: int = Field(default=8000, ge=1, le=65535)
    readiness_timeout_seconds: float = Field(default=2.0, gt=0)
    forwarded_allow_ips: str = "127.0.0.1"
    """Peers whose `X-Forwarded-For` header gives the client address (uvicorn's setting)."""
    rate_limit_api: RateLimit = "600/minute"
    """Requests per client address to any `/api` route."""
    rate_limit_uploads: RateLimit = "30/minute"
    """Requests per client address that upload, confirm, replace or retry Documents."""
    documents_stuck_after_seconds: float = Field(default=900.0, gt=0)
    """Time in `pending` or `processing` after which a Document can be retried."""


class EmbeddingSettings(_Settings):
    """The Gemini API, which embeds Chunks (`GOOGLE_API_KEY`, ADR-0006)."""

    google_api_key: SecretStr


class WorkerSettings(DatabaseSettings, BrokerSettings, HeartbeatSettings, EmbeddingSettings):
    """The worker service (`INGEST_*`)."""

    ingest_concurrency: int = Field(default=1, ge=1)
    """Ingest jobs the worker runs at the same time (the prefetch of its channel)."""
    ingest_max_attempts: int = Field(default=5, ge=1)
    """Tries of an ingest job that keeps failing transiently, before the Document fails."""
    ingest_timeout_seconds: float = Field(default=300.0, gt=0)
    """Time one try may take to split, embed and index a Document."""


class SchedulerSettings(BrokerSettings, HeartbeatSettings):
    """The scheduler service: no database access."""
