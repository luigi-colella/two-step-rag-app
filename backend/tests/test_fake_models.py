"""With `FAKE_AI_MODELS` the api answers with deterministic fakes, for end-to-end tests."""

import logging
import math

import pytest
from conftest import serve
from fakes import FakePublisher, api_settings
from langchain_core.messages import HumanMessage
from rag_fakes import index_document

from base_langchain_rag.api.app import create_app
from base_langchain_rag.db.models import AnswerStatus
from base_langchain_rag.fake_models import (
    FAKE_ANSWER,
    FAKE_CHAT_MODEL_NAME,
    FakeChatModel,
    fake_embeddings,
    fake_reply,
)
from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.prompts import Turn, answer_prompt, rewrite_prompt
from base_langchain_rag.settings import ApiSettings, DatabaseSettings

GUIDE = """# Guide

The quokka gate opens at nine.
"""


def test_the_rewrite_step_gets_the_last_question_back() -> None:
    prompt = rewrite_prompt("And the quokka gate?", [Turn("When?", "At nine [1].")])

    assert fake_reply(prompt) == "And the quokka gate?"


def test_the_answer_step_gets_an_answer_citing_the_first_source() -> None:
    assert fake_reply(answer_prompt("When?", [])) == FAKE_ANSWER
    assert fake_reply([HumanMessage("Anything")]) == FAKE_ANSWER
    assert FAKE_ANSWER.endswith("[1].")


async def test_the_fake_chat_model_streams_its_reply_word_by_word() -> None:
    model = FakeChatModel()

    chunks = [chunk.text async for chunk in model.astream([HumanMessage("When?")])]
    tokens = [token for token in chunks if token]

    assert len(tokens) == len(FAKE_ANSWER.split(" "))
    assert "".join(tokens) == FAKE_ANSWER
    assert model.invoke([HumanMessage("When?")]).text == FAKE_ANSWER


def test_equal_texts_get_equal_fake_vectors_and_others_unrelated_ones() -> None:
    embeddings = fake_embeddings()

    first, again, other = embeddings.embed_documents(["quokka", "quokka", "capital of Australia"])

    assert first == again
    assert len(first) == 768
    cosine = sum(a * b for a, b in zip(first, other, strict=True)) / (
        math.hypot(*first) * math.hypot(*other)
    )
    assert abs(cosine) < 0.2


def _fake_settings(database: DatabaseSettings) -> ApiSettings:
    return api_settings(database, fake_ai_models=True)


async def test_the_api_answers_with_the_fake_models(
    database: DatabaseSettings, caplog: pytest.LogCaptureFixture
) -> None:
    await index_document(database, GUIDE)
    app = create_app(_fake_settings(database), publisher=FakePublisher())

    with caplog.at_level(logging.WARNING):
        async with serve(app):
            conversations = app.state.conversations
            assert isinstance(conversations, Conversations)
            found = await conversations.ask("When does the quokka gate open?")
            follow_up = await conversations.ask("quokka gate", found.conversation_id)
            missing = await conversations.ask("What is the capital of Australia?")

    assert "FAKE_AI_MODELS is on" in caplog.text
    assert found.answer.status is AnswerStatus.SUPPORTED
    assert found.answer.content == FAKE_ANSWER
    assert found.answer.model_name == FAKE_CHAT_MODEL_NAME
    assert follow_up.answer.status is AnswerStatus.SUPPORTED
    assert missing.answer.status is AnswerStatus.NOT_FOUND
    assert missing.answer.model_name is None
