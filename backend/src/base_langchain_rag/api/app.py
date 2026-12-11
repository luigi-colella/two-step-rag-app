"""The api's FastAPI application."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from base_langchain_rag.api.conversations import conversations_router
from base_langchain_rag.api.documents import library_router, passages_router
from base_langchain_rag.api.errors import install_error_handlers
from base_langchain_rag.api.health import (
    ReadinessCheck,
    database_check,
    health_router,
    scheduled_jobs_check,
)
from base_langchain_rag.api.rate_limit import RateLimit, rate_limiter
from base_langchain_rag.clock import Clock, utc_now
from base_langchain_rag.fake_models import FAKE_CHAT_MODEL_NAME, FakeChatModel, fake_embeddings
from base_langchain_rag.ingestion.embeddings import gemini_embeddings
from base_langchain_rag.library.service import Library
from base_langchain_rag.logs import RequestIdMiddleware
from base_langchain_rag.messaging.publisher import IngestPublisher
from base_langchain_rag.messaging.rabbitmq import RabbitIngestPublisher, RabbitMQ
from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.graph import build_rag_graph
from base_langchain_rag.rag.retrieval import ChunkRetriever
from base_langchain_rag.settings import ApiSettings
from base_langchain_rag.streaming.routes import threads_router
from base_langchain_rag.streaming.store import RunStore
from base_langchain_rag.streaming.threads import Threads

logger = logging.getLogger(__name__)

API_PREFIX = "/api"
"""Prefix of every route that Caddy proxies to the api."""


def operation_id(route: APIRoute) -> str:
    """Name each operation after its route function, which the generated client's functions use."""
    return route.name


def model_display_name(chat_model: str) -> str:
    """Return the model's name without its provider, as shown to the user."""
    _provider, separator, model = chat_model.partition(":")
    return model if separator else chat_model


GEMINI_PROVIDER = "google_genai"


def chat_model_from(chat_model: str, google_api_key: SecretStr) -> BaseChatModel:
    """Build `chat_model` (`<provider>:<model>`); raise if the provider or its package is unknown.

    A Gemini model gets `google_api_key`; other providers read their own credentials from the
    environment.
    """
    provider, _separator, _model = chat_model.partition(":")
    if provider == GEMINI_PROVIDER:
        return init_chat_model(chat_model, api_key=google_api_key)
    return init_chat_model(chat_model)


def create_app(
    settings: ApiSettings,
    *,
    publisher: IngestPublisher | None = None,
    clock: Clock = utc_now,
    chat_model: BaseChatModel | None = None,
    embeddings: Embeddings | None = None,
) -> FastAPI:
    """Build the application; its connections are closed at shutdown.

    `/readyz` checks the database and that the scheduled Jobs run. Ingest jobs go to RabbitMQ,
    and `/readyz` then also checks the broker and that the worker consumes every queue, unless
    `publisher` replaces it (tests). Questions are answered by `settings.chat_model`, built
    here so that a wrong model setting stops the api at start, unless `chat_model` replaces it;
    `embeddings` replaces the Gemini embeddings. With `FAKE_AI_MODELS` both are deterministic
    fakes, whatever is passed (ADR-0032). The `Conversations` service is
    `app.state.conversations`, and the `Threads` service, which streams Answers (ADR-0017),
    `app.state.threads`.
    """
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    model_name = model_display_name(settings.chat_model)
    if settings.fake_ai_models:
        logger.warning("FAKE_AI_MODELS is on: questions get fake answers, for end-to-end tests")
        chat_model, embeddings = FakeChatModel(), fake_embeddings()
        model_name = FAKE_CHAT_MODEL_NAME
    if chat_model is None:
        chat_model = chat_model_from(settings.chat_model, settings.google_api_key)
    if embeddings is None:
        embeddings = gemini_embeddings(settings.google_api_key)
    checks: dict[str, ReadinessCheck] = {"database": database_check(engine)}
    broker: RabbitMQ | None = None
    if publisher is None:
        broker = RabbitMQ(settings.rabbitmq_url, timeout_seconds=settings.rabbitmq_timeout_seconds)
        publisher = RabbitIngestPublisher(broker)
        checks["broker"] = broker.check
        checks["consumers"] = broker.check_consumers
    checks["scheduled_jobs"] = scheduled_jobs_check(engine, settings.intervals, clock, clock())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    library = Library(
        sessions,
        publisher,
        stuck_after=settings.documents_stuck_after,
        clock=clock,
    )
    retriever = ChunkRetriever(
        engine,
        embeddings,
        min_similarity=settings.retrieval_min_similarity,
        top_k=settings.retrieval_top_k,
    )
    conversations = Conversations(
        sessions,
        build_rag_graph(chat_model, retriever.retrieve, model_name=model_name),
        tracing=settings.langsmith_tracing,
    )
    threads = Threads(conversations, RunStore(sessions), clock=clock)
    limiter = rate_limiter()
    api_limit = RateLimit("api", settings.rate_limit_api, limiter)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        await threads.recover()
        yield
        await threads.close()
        if broker is not None:
            await broker.close()
        await engine.dispose()

    app = FastAPI(
        title="base-langchain-rag",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        generate_unique_id_function=operation_id,
    )
    app.state.conversations = conversations
    app.state.threads = threads
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)
    app.include_router(
        health_router(
            checks,
            timeout_seconds=settings.readiness_timeout_seconds,
        )
    )
    app.include_router(
        library_router(
            library,
            api_limit=api_limit,
            upload_limit=RateLimit("uploads", settings.rate_limit_uploads, limiter),
        ),
        prefix=API_PREFIX,
    )
    app.include_router(passages_router(library, api_limit=api_limit), prefix=API_PREFIX)
    app.include_router(
        conversations_router(conversations, threads, api_limit=api_limit), prefix=API_PREFIX
    )
    app.include_router(threads_router(threads, api_limit=api_limit), prefix=API_PREFIX)
    return app
