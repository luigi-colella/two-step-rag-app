"""Routes of Conversations; their Questions are asked and answered through threads (ADR-0017)."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from two_step_rag_app.api.errors import ErrorBody
from two_step_rag_app.api.rate_limit import RateLimit
from two_step_rag_app.rag.conversations import Conversations


class ConversationSummary(BaseModel):
    """A Conversation as the conversation list shows it."""

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


def conversations_router(conversations: Conversations, *, api_limit: RateLimit) -> APIRouter:
    """Routes of Conversations; every route counts against `api_limit`."""
    router = APIRouter(
        dependencies=[Depends(api_limit)],
        responses={status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorBody}},
        tags=["conversations"],
    )

    @router.get("/conversations")
    async def list_conversations() -> list[ConversationSummary]:  # pyright: ignore[reportUnusedFunction] - registered by the decorator
        """Return the most recently active Conversations with an answered Question."""
        return [
            ConversationSummary(
                id=summary.id,
                title=summary.title,
                created_at=summary.created_at,
                updated_at=summary.updated_at,
            )
            for summary in await conversations.recent()
        ]

    return router
