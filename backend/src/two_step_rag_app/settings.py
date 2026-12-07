"""Configuration read from environment variables.

Each service reads only the groups it needs, so a service never requires a credential it does
not use (the scheduler has no database access, for example). Every variable is documented in
`.env.example` at the repository root.
"""

import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Self
from urllib.parse import quote

from limits import parse
from pydantic import AfterValidator, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from two_step_rag_app.messaging.queues import Queue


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


class ScheduleSettings(_Settings):
    """Intervals of the scheduled Jobs (`*_INTERVAL_SECONDS`, ADR-0016).

    The scheduler publishes each Job once per interval; the worker skips a Job older than one
    interval; the api's `/readyz` reports degraded when a Job has not run for two intervals.
    """

    reconcile_interval_seconds: int = Field(default=900, ge=1)
    """Interval of `scheduler.documents.reconcile`."""
    purge_expired_interval_seconds: int = Field(default=900, ge=1)
    """Interval of `scheduler.uploads.purge-expired`."""

    def interval(self, queue: Queue) -> timedelta:
        """Return the interval of a scheduler queue's Job; `ValueError` for any other queue."""
        match queue:
            case Queue.DOCUMENTS_RECONCILE:
                seconds = self.reconcile_interval_seconds
            case Queue.UPLOADS_PURGE_EXPIRED:
                seconds = self.purge_expired_interval_seconds
            case _:
                message = f"{queue.value} is not a scheduler queue"
                raise ValueError(message)
        return timedelta(seconds=seconds)

    @property
    def intervals(self) -> dict[Queue, timedelta]:
        """The interval of every scheduled Job, by queue."""
        return {queue: self.interval(queue) for queue in Queue if queue.is_scheduled}


class StuckDocumentSettings(_Settings):
    """When a Document in ingestion counts as stuck (`DOCUMENTS_STUCK_AFTER_SECONDS`)."""

    documents_stuck_after_seconds: float = Field(default=900.0, gt=0)
    """Time in `pending` or `processing` after which a Document can be retried by the user and
    is queued again by reconciliation."""

    @property
    def documents_stuck_after(self) -> timedelta:
        """`documents_stuck_after_seconds` as a duration."""
        return timedelta(seconds=self.documents_stuck_after_seconds)


class EmbeddingSettings(_Settings):
    """The Gemini API, which embeds Chunks and Questions (`GOOGLE_API_KEY`, ADR-0006)."""

    google_api_key: SecretStr


class FakeModelSettings(_Settings):
    """Deterministic fake AI models, for end-to-end tests only (`FAKE_AI_MODELS`, ADR-0032)."""

    fake_ai_models: bool = False
    """Embed and answer with deterministic fakes instead of Gemini: answers are not real."""


DEFAULT_CHAT_MODEL = "google_genai:gemini-3.5-flash-lite"


class QuestionSettings(_Settings):
    """Answering Questions: the chat model, the retrieval cutoff and tracing (ADR-0007, 0030)."""

    chat_model: str = Field(default=DEFAULT_CHAT_MODEL, min_length=1)
    """`<provider>:<model>` for LangChain's `init_chat_model`; the provider's integration package
    must be installed and its credentials set (for `google_genai`, `GOOGLE_API_KEY`)."""
    retrieval_min_similarity: float = Field(default=0.6, ge=0, le=1)
    """Cosine similarity a Chunk needs to pass the retrieval cutoff, unless it matches the
    Question's words in full-text search (ADR-0030)."""
    retrieval_top_k: int = Field(default=6, ge=1, le=20)
    """Chunks given to the chat model at most."""
    langsmith_tracing: bool = False
    """Send traces of the RAG graph to LangSmith (ADR-0019); the other `LANGSMITH_*` variables
    are read by the LangSmith client."""


class ApiSettings(
    DatabaseSettings,
    BrokerSettings,
    StuckDocumentSettings,
    ScheduleSettings,
    EmbeddingSettings,
    FakeModelSettings,
    QuestionSettings,
):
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


class WorkerSettings(
    DatabaseSettings,
    BrokerSettings,
    HeartbeatSettings,
    EmbeddingSettings,
    FakeModelSettings,
    StuckDocumentSettings,
    ScheduleSettings,
):
    """The worker service (`INGEST_*`)."""

    ingest_concurrency: int = Field(default=1, ge=1)
    """Ingest jobs the worker runs at the same time (the prefetch of its channel)."""
    ingest_max_attempts: int = Field(default=5, ge=1)
    """Tries of an ingest job that keeps failing transiently, before the Document fails."""
    ingest_timeout_seconds: float = Field(default=300.0, gt=0)
    """Time one try may take to split, embed and index a Document."""


class SchedulerSettings(BrokerSettings, HeartbeatSettings, ScheduleSettings):
    """The scheduler service: no database access."""


DEFAULT_JUDGE_MODEL = "google_genai:gemini-3.5-flash"


class EvalSettings(EmbeddingSettings, QuestionSettings):
    """Evaluation runs (`EVAL_*`, ADR-0026, ADR-0033): the pipeline as the api runs it, a judge."""

    eval_judge_model: str = Field(default=DEFAULT_JUDGE_MODEL, min_length=1)
    """`<provider>:<model>` of the LLM judges; it must differ from `CHAT_MODEL`."""
    eval_requests_per_minute: float = Field(default=10.0, gt=0)
    """Requests per minute sent to each chat model, the pipeline's and the judge's."""
    eval_embeddings_per_minute: float = Field(default=80.0, gt=0)
    """Texts per minute sent to the embedding model, which counts each text as a request."""
    langsmith_api_key: SecretStr | None = None
    """With a key, each run is recorded as a LangSmith experiment; without one, it stays local."""

    @model_validator(mode="after")
    def _judge_differs(self) -> Self:
        if self.eval_judge_model == self.chat_model:
            message = "EVAL_JUDGE_MODEL must differ from CHAT_MODEL: a model judges itself kindly"
            raise ValueError(message)
        return self
