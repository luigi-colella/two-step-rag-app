"""The api builds the chat model and the Conversations service, and refuses unanswerable calls."""

import httpx
import pytest
from conftest import serve
from fakes import api_settings
from fastapi import FastAPI
from langchain_google_genai import ChatGoogleGenerativeAI

from base_langchain_rag.api import app as app_module
from base_langchain_rag.api.app import chat_model_from, create_app, model_display_name
from base_langchain_rag.api.errors import install_error_handlers
from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.errors import ConversationNotFoundError, QuestionError
from base_langchain_rag.settings import DatabaseSettings


def test_the_model_name_shown_drops_the_provider() -> None:
    assert model_display_name("google_genai:gemini-3.5-flash-lite") == "gemini-3.5-flash-lite"
    assert model_display_name("gemini-3.5-flash-lite") == "gemini-3.5-flash-lite"


def test_a_gemini_model_gets_the_key_from_the_settings(postgres: DatabaseSettings) -> None:
    settings = api_settings(postgres)
    model = chat_model_from(settings.chat_model, settings.google_api_key)

    assert isinstance(model, ChatGoogleGenerativeAI)
    assert model.model == "gemini-3.5-flash-lite"


def test_a_provider_whose_package_is_missing_stops_the_api_at_start(
    postgres: DatabaseSettings,
) -> None:
    with pytest.raises(ImportError, match="langchain-anthropic"):
        create_app(api_settings(postgres, chat_model="anthropic:claude-model"))


async def test_the_app_exposes_the_conversations_service(postgres: DatabaseSettings) -> None:
    app = create_app(api_settings(postgres))

    async with serve(app):
        assert isinstance(app.state.conversations, Conversations)


def test_the_app_module_names_the_gemini_provider() -> None:
    assert app_module.GEMINI_PROVIDER == "google_genai"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ConversationNotFoundError(), 404, "conversation_not_found"),
        (QuestionError("Something went wrong."), 500, "question_error"),
    ],
)
async def test_unanswered_questions_are_refused_with_a_body(
    error: QuestionError, status: int, code: str
) -> None:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/question")
    async def question() -> None:
        raise error

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://api"
    ) as client:
        response = await client.get("/question")

    assert response.status_code == status
    assert response.json() == {"code": code, "message": error.message, "document": None}
