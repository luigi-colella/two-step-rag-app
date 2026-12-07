"""`python -m two_step_rag_app.evals` writes a report, or nothing when the run is incomplete."""

import asyncio
import runpy
import sys
import warnings
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from evals_fakes import GUIDE, OFFICE_HOURS, UNANSWERABLE, FakeJudge
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import Client
from pydantic import SecretStr, ValidationError
from rag_fakes import fake_embeddings, replying
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine

from two_step_rag_app.evals import __main__ as cli
from two_step_rag_app.evals.pipeline import ThrottledEmbeddings
from two_step_rag_app.evals.runner import Models
from two_step_rag_app.settings import DEFAULT_CHAT_MODEL, DatabaseSettings, EvalSettings

COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """Set the Gemini key; record the logging setup instead of replacing pytest's handlers."""
    monkeypatch.setenv("GOOGLE_API_KEY", "gemini-secret")
    calls: list[None] = []
    monkeypatch.setattr(cli, "configure_logging", lambda: calls.append(None))
    return calls


@pytest.fixture
def inputs(tmp_path: Path) -> list[str]:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / GUIDE.name).write_bytes(GUIDE.data)
    questions = tmp_path / "questions.yaml"
    questions.write_text(
        "\n".join(f"- {question.model_dump_json()}" for question in (OFFICE_HOURS, UNANSWERABLE)),
        encoding="utf-8",
    )
    return [
        f"--corpus={corpus}",
        f"--questions={questions}",
        f"--reports={tmp_path / 'reports'}",
        f"--commit={COMMIT}",
        "--ref=main",
    ]


def fake_models(judge: FakeJudge) -> Callable[[EvalSettings], Models]:
    def build(settings: EvalSettings) -> Models:
        assert settings.google_api_key.get_secret_value() == "gemini-secret"
        return Models(
            replying("At nine [1]."), "fake-model", judge, "fake-judge", fake_embeddings(), "fake"
        )

    return build


def on(database: DatabaseSettings) -> cli.Database:
    @contextmanager
    def empty() -> Generator[URL]:
        yield database.database_url

    return empty


def test_a_complete_run_writes_its_report(
    empty_database: DatabaseSettings, inputs: list[str], tmp_path: Path
) -> None:
    status = cli.main(
        [*inputs, "--note=First run"],
        models=fake_models(FakeJudge()),
        database=on(empty_database),
        clock=lambda: datetime(2026, 12, 7, 23, 59, tzinfo=UTC),
    )

    assert status == 0
    reports = tmp_path / "reports"
    assert sorted(path.name for path in reports.iterdir()) == [
        "2026-12-07-0123456.json",
        "2026-12-07-0123456.md",
    ]
    markdown = (reports / "2026-12-07-0123456.md").read_text(encoding="utf-8")
    assert "Note: First run" in markdown
    assert "| `office-hours` | answer | Supported |" in markdown


def test_an_incomplete_run_writes_no_report(
    empty_database: DatabaseSettings, inputs: list[str], tmp_path: Path
) -> None:
    judge = FakeJudge(error=RuntimeError("quota exhausted"))

    status = cli.main(inputs, models=fake_models(judge), database=on(empty_database))

    assert status == 1
    assert not (tmp_path / "reports").exists()


def test_the_command_line_needs_the_inputs_and_the_commit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.parse_arguments(["--corpus=corpus"])

    assert "--questions" in capsys.readouterr().err


def test_running_the_module_reads_the_command_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["two_step_rag_app.evals", "--help"])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the module may already be imported
        with pytest.raises(SystemExit) as stopped:
            runpy.run_module("two_step_rag_app.evals", run_name="__main__")

    assert stopped.value.code == 0


def test_the_models_are_gemini_throttled() -> None:
    settings = EvalSettings(
        google_api_key=SecretStr("gemini-secret"),
        eval_requests_per_minute=6,
        eval_embeddings_per_minute=60,
    )

    models = cli.gemini_models(settings)

    assert isinstance(models.chat, ChatGoogleGenerativeAI)
    assert isinstance(models.judge, ChatGoogleGenerativeAI)
    assert (models.chat.model, models.judge.model) == ("gemini-3.5-flash-lite", "gemini-3.5-flash")
    assert (models.chat_name, models.judge_name) == ("gemini-3.5-flash-lite", "gemini-3.5-flash")
    for model in (models.chat, models.judge):
        assert isinstance(model.rate_limiter, InMemoryRateLimiter)
        assert model.rate_limiter.requests_per_second == pytest.approx(0.1)
    assert models.chat.rate_limiter is not models.judge.rate_limiter
    assert isinstance(models.embeddings, ThrottledEmbeddings)
    assert models.embeddings_name == "gemini-embedding-001"


def test_the_judge_must_differ_from_the_chat_model() -> None:
    with pytest.raises(ValidationError, match="must differ from CHAT_MODEL"):
        EvalSettings(google_api_key=SecretStr("key"), eval_judge_model=DEFAULT_CHAT_MODEL)


def test_runs_are_recorded_in_langsmith_only_with_a_key() -> None:
    assert cli.langsmith_client(None) is None
    assert isinstance(cli.langsmith_client(SecretStr("langsmith-key")), Client)


def test_the_throwaway_database_is_postgresql_with_pgvector() -> None:
    async def extensions(url: URL) -> list[str]:
        engine = create_async_engine(url)
        try:
            async with engine.begin() as connection:
                await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                rows = await connection.execute(text("SELECT extname FROM pg_extension"))
                return [row[0] for row in rows]
        finally:
            await engine.dispose()

    with cli.throwaway_database() as url:
        assert "vector" in asyncio.run(extensions(url))
