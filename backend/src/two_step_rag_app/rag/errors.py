"""Why a Question was not answered; every message is written for the user."""

from http import HTTPStatus

from google.genai.errors import APIError
from langchain_core.exceptions import ModelRateLimitError


class QuestionError(Exception):
    """A Question not answered, with a machine-readable `code` and a user-facing `message`."""

    code: str = "question_error"

    def __init__(self, message: str) -> None:
        """Keep the message shown to the user."""
        super().__init__(message)
        self.message = message


class ConversationNotFoundError(QuestionError):
    """No Conversation has this id."""

    code = "conversation_not_found"

    def __init__(self) -> None:
        """Explain that the Conversation is gone."""
        super().__init__("This conversation does not exist. It may have been deleted.")


class ConversationDeletedError(QuestionError):
    """The Conversation was deleted: only its id is kept (ADR-0036)."""

    code = "conversation_deleted"

    def __init__(self) -> None:
        """Explain that the Conversation was deleted."""
        super().__init__("This conversation was deleted.")


class InvalidQuestionError(QuestionError):
    """The Question is empty, too long, or not sent as a question."""

    code = "invalid_question"


class QuestionInProgressError(QuestionError):
    """Another Question of the Conversation is still being answered."""

    code = "question_in_progress"

    def __init__(self) -> None:
        """Ask the user to wait for the answer."""
        super().__init__(
            "A question is already being answered in this conversation. "
            "Wait for its answer, then ask again."
        )


class AiQuotaExhaustedError(QuestionError):
    """The AI service refused a request for lack of quota (FM-32)."""

    code = "ai_quota_exhausted"

    def __init__(self) -> None:
        """Ask the user to come back later."""
        super().__init__("The AI service quota is exhausted, try again later")


def is_quota_exhausted(error: BaseException) -> bool:
    """Tell whether `error`, or an error that caused it, is a rate limit of the AI service.

    LangChain chat models raise `ModelRateLimitError`; the Gemini embeddings wrap the
    `google-genai` client error with HTTP status 429.
    """
    seen: set[int] = set()
    pending: list[BaseException] = [error]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, ModelRateLimitError):
            return True
        if isinstance(current, APIError) and current.code == HTTPStatus.TOO_MANY_REQUESTS:
            return True
        pending.extend(cause for cause in (current.__cause__, current.__context__) if cause)
    return False
