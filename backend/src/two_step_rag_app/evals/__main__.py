"""Run an evaluation and write its report: `python -m two_step_rag_app.evals --help`.

The run needs Docker (a throwaway PostgreSQL with pgvector, migrated to the latest revision),
`GOOGLE_API_KEY`, and optionally `LANGSMITH_API_KEY` to record the run in LangSmith. The other
settings are those of the api (`CHAT_MODEL`, `RETRIEVAL_*`) plus `EVAL_*` (see `EvalSettings`).
"""

import argparse
import asyncio
import logging
import secrets
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from alembic import command
from langchain_core.rate_limiters import InMemoryRateLimiter
from langsmith import Client
from pydantic import SecretStr
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.postgres import PostgresContainer

from two_step_rag_app.api.app import chat_model_from, model_display_name
from two_step_rag_app.clock import Clock, utc_now
from two_step_rag_app.db.migrate import alembic_config
from two_step_rag_app.evals.dataset import load_dataset
from two_step_rag_app.evals.pipeline import ThrottledEmbeddings
from two_step_rag_app.evals.report import write_report
from two_step_rag_app.evals.runner import EvaluationFailedError, Models, RunInfo, evaluate_pipeline
from two_step_rag_app.ingestion.embeddings import EMBEDDING_MODEL, gemini_embeddings
from two_step_rag_app.logs import configure_logging
from two_step_rag_app.settings import EvalSettings

POSTGRES_IMAGE = "pgvector/pgvector:pg17"
"""The image of the compose `postgres` service."""

logger = logging.getLogger(__name__)

type Database = Callable[[], AbstractContextManager[URL]]
"""Starts an empty PostgreSQL database for the run and yields its URL."""


@contextmanager
def throwaway_database() -> Generator[URL]:
    """Start PostgreSQL with pgvector in a container; remove it afterwards."""
    password = secrets.token_hex(16)
    with PostgresContainer(
        POSTGRES_IMAGE, username="evals", password=password, dbname="evals", driver=None
    ) as container:
        yield URL.create(
            "postgresql+asyncpg",
            username="evals",
            password=password,
            host=container.get_container_host_ip(),
            port=int(container.get_exposed_port(5432)),
            database="evals",
        )


def gemini_models(settings: EvalSettings) -> Models:
    """Build the pipeline's and the judge's chat models, each throttled, and the embeddings."""

    def throttle() -> InMemoryRateLimiter:
        return InMemoryRateLimiter(
            requests_per_second=settings.eval_requests_per_minute / 60,
            check_every_n_seconds=0.1,
            max_bucket_size=1,
        )

    return Models(
        chat=chat_model_from(settings.chat_model, settings.google_api_key, throttle=throttle()),
        chat_name=model_display_name(settings.chat_model),
        judge=chat_model_from(
            settings.eval_judge_model, settings.google_api_key, throttle=throttle()
        ),
        judge_name=model_display_name(settings.eval_judge_model),
        embeddings=ThrottledEmbeddings(
            gemini_embeddings(settings.google_api_key),
            InMemoryRateLimiter(
                requests_per_second=settings.eval_embeddings_per_minute / 60,
                check_every_n_seconds=0.1,
                max_bucket_size=1,
            ),
        ),
        embeddings_name=EMBEDDING_MODEL,
    )


def langsmith_client(api_key: SecretStr | None) -> Client | None:
    """Return a LangSmith client if there is a key (`LANGSMITH_ENDPOINT` picks the region)."""
    return None if api_key is None else Client(api_key=api_key.get_secret_value())


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        prog="python -m two_step_rag_app.evals",
        description="Evaluate the RAG pipeline on the evaluation dataset and write a report.",
    )
    parser.add_argument("--corpus", type=Path, required=True, help="directory of the corpus")
    parser.add_argument("--questions", type=Path, required=True, help="YAML file of questions")
    parser.add_argument("--reports", type=Path, required=True, help="directory of the reports")
    parser.add_argument("--commit", required=True, help="full SHA of the evaluated commit")
    parser.add_argument("--ref", required=True, help="branch, tag or SHA that was asked for")
    parser.add_argument("--note", default="", help="free text shown in the report")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    models: Callable[[EvalSettings], Models] = gemini_models,
    database: Database = throwaway_database,
    clock: Clock = utc_now,
) -> int:
    """Run the evaluation; return the exit status (0 when the report is written)."""
    configure_logging()
    arguments = parse_arguments(argv)
    settings = EvalSettings.from_env()
    dataset = load_dataset(arguments.corpus, arguments.questions)
    info = RunInfo(
        day=clock().date(),
        commit=arguments.commit,
        ref=arguments.ref,
        note=arguments.note,
        min_similarity=settings.retrieval_min_similarity,
        top_k=settings.retrieval_top_k,
    )
    with database() as url:
        command.upgrade(alembic_config(url), "head")

        async def run() -> Path:
            engine = create_async_engine(url)
            try:
                report = await evaluate_pipeline(
                    dataset,
                    models(settings),
                    engine,
                    info,
                    client=langsmith_client(settings.langsmith_api_key),
                )
            finally:
                await engine.dispose()
            return write_report(arguments.reports, report)

        try:
            path = asyncio.run(run())
        except EvaluationFailedError:
            logger.exception("evaluation incomplete: no report written")
            return 1
    logger.info("report written", extra={"path": str(path)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
