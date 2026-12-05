"""Settings come from the environment and build connection URLs safely."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from two_step_rag_app.settings import (
    ApiSettings,
    BrokerSettings,
    DatabaseSettings,
    HeartbeatSettings,
    SchedulerSettings,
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
    assert "google_api_key" not in ApiSettings.model_fields


def test_heartbeat_defaults_to_a_file_in_the_temporary_directory() -> None:
    settings = HeartbeatSettings()

    assert settings.heartbeat_file.name == "two-step-rag-app.heartbeat"
    assert settings.heartbeat_max_age_seconds > settings.heartbeat_interval_seconds


def test_heartbeat_file_can_be_configured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HEARTBEAT_FILE", str(tmp_path / "beat"))

    assert HeartbeatSettings.from_env().heartbeat_file == tmp_path / "beat"


def test_empty_variables_fall_back_to_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_DB", "")
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-secret")

    assert DatabaseSettings.from_env().postgres_db == "two_step_rag_app"
