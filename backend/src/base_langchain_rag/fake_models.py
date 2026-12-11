"""Deterministic stand-ins for the AI models, for end-to-end tests only (ADR-0032).

With `FAKE_AI_MODELS=true` the api and the worker embed with `fake_embeddings()` and the api
answers with `FakeChatModel`: no network, no credentials, the same results on every run. The
fake vectors of two different texts are nearly orthogonal, so a Chunk passes the retrieval
cutoff only through full-text search (every word of the Question in the Chunk, ADR-0030):
such a Question gets a Supported Answer citing `[1]`, any other one is Not found.
"""

import re
from collections.abc import AsyncIterator, Sequence
from typing import Any, override

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from base_langchain_rag.db.models import EMBEDDING_DIMENSIONS
from base_langchain_rag.rag.prompts import LAST_QUESTION_LABEL, REWRITE_INSTRUCTIONS

FAKE_CHAT_MODEL_NAME = "fake-chat-model"
"""The model name shown with the fake model's Answers."""

FAKE_ANSWER = "This answer was written by the fake chat model of the end-to-end tests [1]."
"""The fake model's Answer to every Question that reaches it: it cites the first source."""


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Vectors drawn from a generator seeded with the text: equal texts, equal vectors."""
    return DeterministicFakeEmbedding(size=EMBEDDING_DIMENSIONS)


def fake_reply(messages: Sequence[BaseMessage]) -> str:
    """Return the last Question unchanged to the rewrite step, `FAKE_ANSWER` to the answer step."""
    first, last = messages[0], messages[-1]
    if isinstance(first, SystemMessage) and first.content == REWRITE_INSTRUCTIONS:
        return last.text.rpartition(LAST_QUESTION_LABEL)[2].strip()
    return FAKE_ANSWER


class FakeChatModel(BaseChatModel):
    """A chat model that replies with `fake_reply`, streamed word by word."""

    @property
    @override
    def _llm_type(self) -> str:
        return FAKE_CHAT_MODEL_NAME

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(fake_reply(messages)))])

    @override
    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        # LangChain reports each chunk to the callbacks (and so to the stream) itself.
        for token in re.split(r"(?<= )", fake_reply(messages)):
            yield ChatGenerationChunk(message=AIMessageChunk(content=token))
