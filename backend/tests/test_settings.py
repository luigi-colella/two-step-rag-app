"""Settings come from the environment and build connection URLs safely."""

from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from base_langchain_rag.messaging.queues import Queue
from base_langchain_rag.settings import (
    ApiSettings,
    BrokerSettings,
    DatabaseSettings,
    FakeModelSettings,
    HeartbeatSettings,
    QuestionSettings,
    SchedulerSettings,
    ScheduleSettings,
    StuckDocumentSettings,
    WorkerSettings,
)


def test_database_url_uses_asyncpg_and_escapes_credentials() -> None:
    settings = DatabaseSettings(
        postgres_host="db.internal",
        postgres_port=6543,
        postgres_db="library",
        postgres_user="app",
        postgres_password=SecretStr("p@ss:/word"),
    )

    url = settings.database_url

    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "p@ss:/word"
    assert url.render_as_string(hide_password=False) == (
        "postgresql+asyncpg://app:p%40ss%3A%2Fword@db.internal:6543/library"
    )


def test_rabbitmq_url_percent_encodes_every_component() -> None:
    settings = BrokerSettings(
        rabbitmq_host="broker",
        rabbitmq_user="app user",
        rabbitmq_password=SecretStr("p@ss/word"),
    )

    assert settings.rabbitmq_url == "amqp://app%20user:p%40ss%2Fword@broker:5672/%2F"


def test_from_env_reads_upper_case_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "postgres")
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")
    monkeypatch.setenv("RABBITMQ_HOST", "rabbitmq")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "mq-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "gemini-secret")
    monkeypatch.setenv("READINESS_TIMEOUT_SECONDS", "0.5")

    settings = ApiSettings.from_env()

    assert settings.postgres_host == "postgres"
    assert settings.postgres_password.get_secret_value() == "db-secret"
    assert settings.rabbitmq_host == "rabbitmq"
    assert settings.readiness_timeout_seconds == pytest.approx(0.5)


def test_from_env_rejects_a_missing_password() -> None:
    with pytest.raises(ValidationError, match="postgres_password"):
        DatabaseSettings.from_env()


def test_secrets_are_hidden_in_representations() -> None:
    settings = DatabaseSettings(postgres_password=SecretStr("db-secret"))

    assert "db-secret" not in repr(settings)
    assert "db-secret" not in str(settings.database_url)


def test_each_service_requires_only_its_own_credentials() -> None:
    assert "postgres_password" not in SchedulerSettings.model_fields
    assert {"postgres_password", "rabbitmq_password"} <= set(WorkerSettings.model_fields)
    assert {"postgres_password", "rabbitmq_password"} <= set(ApiSettings.model_fields)


def test_the_worker_needs_the_gemini_key_and_bounds_its_ingestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "mq-secret")
    with pytest.raises(ValidationError, match="google_api_key"):
        WorkerSettings.from_env()

    monkeypatch.setenv("GOOGLE_API_KEY", "gemini-secret")
    settings = WorkerSettings.from_env()

    assert settings.google_api_key.get_secret_value() == "gemini-secret"
    assert (settings.ingest_concurrency, settings.ingest_max_attempts) == (1, 5)
    assert settings.ingest_timeout_seconds == 300
    assert settings.rabbitmq_timeout_seconds == 10
    assert "google_api_key" not in SchedulerSettings.model_fields


def test_heartbeat_defaults_to_a_file_in_the_temporary_directory() -> None:
    settings = HeartbeatSettings()

    assert settings.heartbeat_file.name == "base-langchain-rag.heartbeat"
    assert settings.heartbeat_max_age_seconds > settings.heartbeat_interval_seconds


def test_heartbeat_file_can_be_configured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HEARTBEAT_FILE", str(tmp_path / "beat"))

    assert HeartbeatSettings.from_env().heartbeat_file == tmp_path / "beat"


def test_empty_variables_fall_back_to_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_DB", "")
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")

    assert DatabaseSettings.from_env().postgres_db == "base_langchain_rag"


def test_scheduled_jobs_run_every_15_minutes_by_default() -> None:
    settings = ScheduleSettings()

    assert settings.intervals == {
        Queue.DOCUMENTS_RECONCILE: timedelta(minutes=15),
        Queue.UPLOADS_PURGE_EXPIRED: timedelta(minutes=15),
    }


def test_each_scheduled_job_has_its_own_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECONCILE_INTERVAL_SECONDS", "60")
    monkeypatch.setenv("PURGE_EXPIRED_INTERVAL_SECONDS", "120")

    settings = ScheduleSettings.from_env()

    assert settings.interval(Queue.DOCUMENTS_RECONCILE) == timedelta(seconds=60)
    assert settings.interval(Queue.UPLOADS_PURGE_EXPIRED) == timedelta(seconds=120)


def test_only_scheduler_queues_have_an_interval() -> None:
    with pytest.raises(ValueError, match=r"api\.documents\.ingest is not a scheduler queue"):
        ScheduleSettings().interval(Queue.DOCUMENTS_INGEST)


def test_every_service_shares_the_schedule_and_api_and_worker_the_stuck_threshold() -> None:
    for service in (ApiSettings, WorkerSettings, SchedulerSettings):
        assert issubclass(service, ScheduleSettings)
    assert issubclass(ApiSettings, StuckDocumentSettings)
    assert issubclass(WorkerSettings, StuckDocumentSettings)
    assert StuckDocumentSettings().documents_stuck_after == timedelta(minutes=15)


def test_the_api_needs_the_gemini_key_and_answers_with_a_light_gemini_model_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "mq-secret")
    with pytest.raises(ValidationError, match="google_api_key"):
        ApiSettings.from_env()

    monkeypatch.setenv("GOOGLE_API_KEY", "gemini-secret")
    settings = ApiSettings.from_env()

    assert settings.chat_model == "google_genai:gemini-3.5-flash-lite"
    assert settings.retrieval_min_similarity == pytest.approx(0.6)
    assert settings.retrieval_top_k == 6
    assert settings.langsmith_tracing is False


def test_the_chat_model_the_cutoff_and_tracing_can_be_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CHAT_MODEL", "anthropic:claude-model")
    monkeypatch.setenv("RETRIEVAL_MIN_SIMILARITY", "0.7")
    monkeypatch.setenv("RETRIEVAL_TOP_K", "4")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    settings = QuestionSettings.from_env()

    assert settings.chat_model == "anthropic:claude-model"
    assert settings.retrieval_min_similarity == pytest.approx(0.7)
    assert settings.retrieval_top_k == 4
    assert settings.langsmith_tracing is True


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("RETRIEVAL_MIN_SIMILARITY", "1.1"),
        ("RETRIEVAL_MIN_SIMILARITY", "-0.1"),
        ("RETRIEVAL_TOP_K", "0"),
        ("RETRIEVAL_TOP_K", "21"),
    ],
)
def test_the_retrieval_settings_are_bounded(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(ValidationError, match=variable.lower()):
        QuestionSettings.from_env()


def test_fake_models_are_off_unless_asked_for_and_shared_by_api_and_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert FakeModelSettings().fake_ai_models is False
    assert issubclass(ApiSettings, FakeModelSettings)
    assert issubclass(WorkerSettings, FakeModelSettings)
    assert not issubclass(SchedulerSettings, FakeModelSettings)

    monkeypatch.setenv("FAKE_AI_MODELS", "true")

    assert FakeModelSettings.from_env().fake_ai_models is True
