"""The time a message was dead-lettered is read from RabbitMQ's `x-death` header."""

from datetime import UTC, datetime

import pytest

from base_langchain_rag.messaging.dead_letters import died_at

RECEIVED_AT = datetime(2026, 12, 5, 12, 0, 30, tzinfo=UTC)
DIED_AT = datetime(2026, 12, 5, 12, 0, 10, tzinfo=UTC)


def test_the_death_time_is_the_time_of_the_latest_death() -> None:
    headers: dict[str, object] = {
        "x-death": [
            {"reason": "delivery_limit", "time": DIED_AT},
            {"reason": "expired", "time": datetime(2026, 12, 5, 11, 0, tzinfo=UTC)},
        ]
    }

    assert died_at(headers, RECEIVED_AT) == DIED_AT


def test_a_naive_death_time_is_utc() -> None:
    headers: dict[str, object] = {"x-death": [{"time": DIED_AT.replace(tzinfo=None)}]}

    assert died_at(headers, RECEIVED_AT) == DIED_AT


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"x-death": "not a list"},
        {"x-death": []},
        {"x-death": ["not a table"]},
        {"x-death": [{"reason": "rejected"}]},
        {"x-death": [{"time": "12:00"}]},
    ],
)
def test_without_a_readable_death_time_the_message_died_when_received(
    headers: dict[str, object],
) -> None:
    assert died_at(headers, RECEIVED_AT) == RECEIVED_AT
