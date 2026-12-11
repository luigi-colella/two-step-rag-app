"""Routes of Conversations; their Questions are asked and answered through threads (ADR-0017).

A Conversation is deleted here (ADR-0036): its thread's running run is stopped and its event
streams end.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from base_langchain_rag.api.errors import ErrorBody
from base_langchain_rag.api.rate_limit import RateLimit
from base_langchain_rag.rag.conversations import Conversations
from base_langchain_rag.rag.conversations import ConversationSummary as StoredSummary
from base_langchain_rag.streaming.threads import Threads


class ConversationSummary(BaseModel):
    """A Conversation as the conversation list shows it."""

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


def _summary(summary: StoredSummary) -> ConversationSummary:
    return ConversationSummary(
        id=summary.id,
        title=summary.title,
        created_at=summary.created_at,
        updated_at=summary.updated_at,
    )


_NOT_FOUND: dict[int | str, dict[str, object]] = {status.HTTP_404_NOT_FOUND: {"model": ErrorBody}}
"""`conversation_not_found`, or `conversation_deleted` once the Conversation is deleted."""


def conversations_router(
    conversations: Conversations, threads: Threads, *, api_limit: RateLimit
) -> APIRouter:
    """Routes of Conversations; every route counts against `api_limit`."""
    router = APIRouter(
        dependencies=[Depends(api_limit)],
        responses={status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorBody}},
        tags=["conversations"],
    )

    @router.get("/conversations")
    async def list_conversations() -> list[ConversationSummary]:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Return the most recently active Conversations with an answered Question."""
        return [_summary(summary) for summary in await conversations.recent()]

    @router.get("/conversations/{conversation_id}", responses=_NOT_FOUND)
    async def get_conversation(conversation_id: uuid.UUID) -> ConversationSummary:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Return a Conversation's title and dates; it exists once its first Question is asked."""
        return _summary(await conversations.summary(conversation_id))

    @router.delete(
        "/conversations/{conversation_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        responses=_NOT_FOUND,
    )
    async def delete_conversation(conversation_id: uuid.UUID) -> None:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Delete a Conversation's Questions, Answers, Citations and runs, in one transaction.

        A Question being answered is stopped first. Only the id stays, marked as deleted.
        """
        await threads.delete(conversation_id)

    return router
