"""The corpus is uploaded and indexed like a user's files, and the graph answers over it."""

from collections.abc import AsyncGenerator

import pytest
from evals_fakes import GUIDE
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.rate_limiters import BaseRateLimiter
from rag_fakes import fake_embeddings, replying
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from two_step_rag_app.evals.dataset import CorpusFile
from two_step_rag_app.evals.pipeline import (
    EMBEDDING_BATCH,
    CorpusFileRefusedError,
    Pipeline,
    ThrottledEmbeddings,
    index_corpus,
)
from two_step_rag_app.library.validation import UploadRejectedError
from two_step_rag_app.rag.retrieval import ChunkRetriever
from two_step_rag_app.settings import DatabaseSettings


@pytest.fixture
async def engine(database: DatabaseSettings) -> AsyncGenerator[AsyncEngine]:
    engine = create_async_engine(database.database_url)
    yield engine
    await engine.dispose()


async def test_the_corpus_is_indexed_and_its_documents_named(engine: AsyncEngine) -> None:
    other = CorpusFile("other.md", b"# Other\n\nAnother text.\n")

    names = await index_corpus(engine, fake_embeddings(), (GUIDE, other))

    assert sorted(names.values()) == ["guide.md", "other.md"]
    async with engine.connect() as connection:
        documents = (
            await connection.execute(text("SELECT id, title, status FROM documents ORDER BY title"))
        ).all()
        chunks = await connection.scalar(text("SELECT count(*) FROM chunks"))
    assert [(names[id_], title, status) for id_, title, status in documents] == [
        ("other.md", "other.md", "indexed"),
        ("guide.md", "The Guide", "indexed"),
    ]
    assert chunks == 2


async def test_a_corpus_file_with_scripts_is_refused(engine: AsyncEngine) -> None:
    scripted = CorpusFile("scripted.md", b"# Page\n\nText.\n\n<script>alert(1)</script>\n")

    with pytest.raises(CorpusFileRefusedError, match=r"scripted\.md"):
        await index_corpus(engine, fake_embeddings(), (scripted,))


async def test_a_corpus_file_with_unsupported_markdown_is_refused(engine: AsyncEngine) -> None:
    table = CorpusFile("table.md", b"# Page\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")

    with pytest.raises(UploadRejectedError, match="table"):
        await index_corpus(engine, fake_embeddings(), (table,))


async def test_the_outputs_hold_the_answer_its_citations_and_every_retrieved_chunk(
    engine: AsyncEngine,
) -> None:
    names = await index_corpus(engine, fake_embeddings(), (GUIDE,))
    retriever = ChunkRetriever(engine, fake_embeddings(), min_similarity=0.6, top_k=6)
    pipeline = Pipeline(replying("At nine [1]."), "fake-model", retriever, names)

    answered = await pipeline.answer({"question": "When the office opens"})
    abstained = await pipeline.answer({"question": "What is the capital of Australia?"})

    source = {
        "source": "guide.md",
        "heading_path": "Office",
        "content": "The office opens at nine every weekday.",
    }
    assert answered == {
        "answer": "At nine [1].",
        "status": "supported",
        "model_name": "fake-model",
        "citations": [{"marker": 1, **source}],
        "retrieved": [source],
    }
    assert abstained == {
        "answer": "Not found in your documents.",
        "status": "not_found",
        "model_name": None,
        "citations": [],
        "retrieved": [],
    }


class CountingLimiter(BaseRateLimiter):
    """Grants every token at once, counting them."""

    def __init__(self) -> None:
        """Start with no token granted."""
        self.tokens = 0

    def acquire(self, *, blocking: bool = True) -> bool:
        """Grant a token."""
        assert blocking
        self.tokens += 1
        return True

    async def aacquire(self, *, blocking: bool = True) -> bool:
        """Grant a token."""
        return self.acquire(blocking=blocking)


class BatchRecordingEmbeddings(DeterministicFakeEmbedding):
    """Records the size of every batch it embeds."""

    batches: list[int] = []  # noqa: RUF012 - a pydantic field with a fresh list per instance

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Record the batch size, then embed."""
        self.batches.append(len(texts))
        return super().embed_documents(texts)


def throttled() -> tuple[ThrottledEmbeddings, CountingLimiter, BatchRecordingEmbeddings]:
    limiter = CountingLimiter()
    inner = BatchRecordingEmbeddings(size=4, batches=[])
    return ThrottledEmbeddings(inner, limiter), limiter, inner


def test_each_text_takes_a_token_and_batches_stay_small() -> None:
    embeddings, limiter, inner = throttled()
    texts = [f"text {n}" for n in range(EMBEDDING_BATCH + 3)]

    vectors = embeddings.embed_documents(texts)
    query = embeddings.embed_query("text 0")

    assert vectors == inner.embed_documents(texts)
    assert query == vectors[0]
    assert inner.batches[:2] == [EMBEDDING_BATCH, 3]
    assert limiter.tokens == len(texts) + 1


async def test_async_embedding_is_throttled_the_same_way() -> None:
    embeddings, limiter, inner = throttled()
    texts = [f"text {n}" for n in range(EMBEDDING_BATCH + 3)]

    vectors = await embeddings.aembed_documents(texts)
    query = await embeddings.aembed_query("text 0")

    assert vectors == inner.embed_documents(texts)
    assert query == vectors[0]
    assert inner.batches[:2] == [EMBEDDING_BATCH, 3]
    assert limiter.tokens == len(texts) + 1
