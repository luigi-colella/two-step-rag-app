"""FM-53: a Question that is empty, too long or not a human message is refused with a message."""

import uuid

import pytest
from fakes import library_api
from streams import question_input

from base_langchain_rag.rag.conversations import MAX_QUESTION_LENGTH
from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize(
    ("run_input", "message"),
    [
        (question_input("  \n "), "Write a question first."),
        (
            question_input("x" * (MAX_QUESTION_LENGTH + 1)),
            "A question can be at most 2,000 characters long.",
        ),
        (
            {"messages": [{"type": "ai", "content": "Hi"}]},
            "Send the question as a human message in `messages`.",
        ),
    ],
)
async def test_an_invalid_question_is_refused_and_starts_nothing(
    database: DatabaseSettings, run_input: dict[str, object], message: str
) -> None:
    thread_id = uuid.uuid4()

    async with library_api(database) as client:
        response = await client.post(
            f"/api/threads/{thread_id}/commands",
            json={"id": 7, "method": "run.start", "params": {"input": run_input}},
        )
        state = await client.get(f"/api/threads/{thread_id}/state")

    assert response.json() == {
        "type": "error",
        "id": 7,
        "error": "invalid_argument",
        "message": message,
    }
    assert state.status_code == 404
