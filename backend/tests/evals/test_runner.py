"""A run answers and scores every question, and refuses to report an incomplete run."""

import uuid
from collections.abc import AsyncGenerator
from datetime import date

import pytest
from evals_fakes import OFFICE_HOURS, FakeDatasetClient, FakeJudge, dataset
from langchain_core.language_models import BaseChatModel
from rag_fakes import FailingChatModel, fake_embeddings, replying
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from two_step_rag_app.db.models import AnswerStatus
from two_step_rag_app.evals.runner import (
    EvaluationFailedError,
    Models,
    RunInfo,
    dataset_name,
    evaluate_pipeline,
    local_examples,
    sync_dataset,
)
from two_step_rag_app.settings import DatabaseSettings

INFO = RunInfo(
    day=date(2026, 12, 7),
    commit="0123456789abcdef0123456789abcdef01234567",
    ref="main",
    note="Test run",
    min_similarity=0.6,
    top_k=6,
)


def models(chat: BaseChatModel, judge: FakeJudge | None = None) -> Models:
    return Models(
        chat=chat,
        chat_name="fake-model",
        judge=judge if judge is not None else FakeJudge(),
        judge_name="fake-judge",
        embeddings=fake_embeddings(),
        embeddings_name="fake-embeddings",
    )


@pytest.fixture
async def engine(database: DatabaseSettings) -> AsyncGenerator[AsyncEngine]:
    engine = create_async_engine(database.database_url)
    yield engine
    await engine.dispose()


async def test_every_question_is_answered_and_scored(engine: AsyncEngine) -> None:
    report = await evaluate_pipeline(
        dataset(), models(replying("At nine [1].")), engine, INFO, client=None
    )

    assert report.experiment_url is None
    assert report.name == "2026-12-07-0123456"
    assert report.note == "Test run"
    assert report.dataset_version == dataset().version
    assert report.corpus_files == 1
    assert report.configuration["Judge model"] == "fake-judge"
    assert report.configuration["Chunks per question"] == "at most 6"
    answered, abstained = report.questions
    assert (answered.id, answered.status, answered.cited_sources) == (
        "office-hours",
        AnswerStatus.SUPPORTED,
        ("guide.md",),
    )
    assert answered.reference == "At nine every weekday."
    assert all(answered.scores.values())
    assert set(answered.scores) == {
        "correct_abstention",
        "citation_validity",
        "retrieval_hit",
        "expected_source_cited",
        "correctness",
        "groundedness",
        "helpfulness",
        "retrieval_relevance",
    }
    assert (abstained.status, abstained.answerable) == (AnswerStatus.NOT_FOUND, False)
    assert abstained.scores == {"correct_abstention": True, "correctness": True}


async def test_a_question_without_an_answer_makes_the_run_fail(engine: AsyncEngine) -> None:
    failing = FailingChatModel(error=RuntimeError("model unavailable"))

    with pytest.raises(EvaluationFailedError, match=r"office-hours: .*model unavailable"):
        await evaluate_pipeline(dataset(), models(failing), engine, INFO, client=None)


async def test_a_failing_judge_makes_the_run_fail(engine: AsyncEngine) -> None:
    judge = FakeJudge(error=RuntimeError("quota exhausted"))

    with pytest.raises(EvaluationFailedError, match="correctness: RuntimeError"):
        await evaluate_pipeline(
            dataset(OFFICE_HOURS),
            models(replying("At nine [1]."), judge),
            engine,
            INFO,
            client=None,
        )


def test_local_examples_have_stable_ids_and_the_question_id_as_metadata() -> None:
    first, second = local_examples(dataset()), local_examples(dataset())

    assert [example.id for example in first] == [example.id for example in second]
    assert len({example.dataset_id for example in first}) == 1
    assert first[0].inputs == {"question": "When the office opens"}
    assert first[0].outputs == {"answer": "At nine every weekday.", "sources": ["guide.md"]}
    assert first[0].metadata == {"id": "office-hours"}
    assert isinstance(first[0].id, uuid.UUID)


def test_a_new_dataset_version_is_created_in_langsmith_with_every_question() -> None:
    client = FakeDatasetClient()

    name = sync_dataset(client, dataset())

    assert name == dataset_name(dataset()) == f"two-step-rag-app-{dataset().version}"
    assert [example["metadata"]["id"] for example in client.examples[name]] == [
        "office-hours",
        "unanswerable",
    ]
    assert client.examples[name][1] == {
        "inputs": {"question": "What is the capital of Australia?"},
        "outputs": {"answer": "Not found in your documents.", "sources": []},
        "metadata": {"id": "unanswerable"},
    }


def test_an_existing_dataset_version_is_reused() -> None:
    client = FakeDatasetClient(existing={dataset_name(dataset())})

    assert sync_dataset(client, dataset()) == dataset_name(dataset())
    assert client.examples == {}
