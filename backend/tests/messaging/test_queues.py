"""Queue names in code match the topology declared in infra/rabbitmq/definitions.json."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from base_langchain_rag.messaging.queues import Queue

DEFINITIONS = Path(__file__).parents[3] / "infra" / "rabbitmq" / "definitions.json"


@pytest.fixture(scope="module")
def definitions() -> dict[str, Any]:
    return json.loads(DEFINITIONS.read_text(encoding="utf-8"))


def _queues(definitions: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {queue["name"]: queue for queue in definitions["queues"]}


def test_queue_names_state_their_origin() -> None:
    assert [queue.value for queue in Queue] == [
        "api.documents.ingest",
        "scheduler.documents.reconcile",
        "scheduler.uploads.purge-expired",
    ]
    assert Queue.DOCUMENTS_INGEST.dead_letter_queue == "api.documents.ingest.dlq"
    assert not Queue.DOCUMENTS_INGEST.is_scheduled
    assert Queue.DOCUMENTS_RECONCILE.is_scheduled


def test_definitions_declare_every_queue_and_its_dead_letter_queue(
    definitions: dict[str, Any],
) -> None:
    expected = {queue.value for queue in Queue} | {queue.dead_letter_queue for queue in Queue}

    assert set(_queues(definitions)) == expected


def test_every_queue_is_a_durable_quorum_queue(definitions: dict[str, Any]) -> None:
    for queue in _queues(definitions).values():
        assert queue["vhost"] == "/"
        assert queue["durable"] is True
        assert queue["auto_delete"] is False
        assert queue["arguments"]["x-queue-type"] == "quorum"


@pytest.mark.parametrize("queue", list(Queue))
def test_only_scheduler_queues_have_a_single_active_consumer(
    definitions: dict[str, Any], queue: Queue
) -> None:
    arguments = _queues(definitions)[queue.value]["arguments"]

    assert arguments.get("x-single-active-consumer", False) is queue.is_scheduled


def _policy(definitions: dict[str, Any], name: str) -> dict[str, Any]:
    (policy,) = (policy for policy in definitions["policies"] if policy["name"] == name)
    return policy


def test_every_policy_is_known(definitions: dict[str, Any]) -> None:
    assert [policy["name"] for policy in definitions["policies"]] == [
        "job-queues",
        "scheduler-dead-letter-queues",
    ]


@pytest.mark.parametrize("queue", list(Queue))
def test_dead_lettered_messages_reach_the_dead_letter_queue(
    definitions: dict[str, Any], queue: Queue
) -> None:
    policy = _policy(definitions, "job-queues")
    exchange = policy["definition"]["dead-letter-exchange"]

    assert re.fullmatch(policy["pattern"], queue.value)
    assert not re.fullmatch(policy["pattern"], queue.dead_letter_queue)
    assert policy["apply-to"] == "quorum_queues"
    assert policy["definition"]["delivery-limit"] > 0
    assert {
        "source": exchange,
        "vhost": "/",
        "destination": queue.dead_letter_queue,
        "destination_type": "queue",
        "routing_key": queue.value,
        "arguments": {},
    } in definitions["bindings"]


@pytest.mark.parametrize("queue", list(Queue))
def test_only_scheduler_dead_letters_expire(definitions: dict[str, Any], queue: Queue) -> None:
    """Expired scheduled Jobs are dead-lettered too: they leave the DLQ after a week.

    Reconciliation drains the ingest DLQ, whose dead letters must not expire unread.
    """
    policy = _policy(definitions, "scheduler-dead-letter-queues")

    matches = re.fullmatch(policy["pattern"], queue.dead_letter_queue) is not None
    assert matches is queue.is_scheduled
    assert not re.fullmatch(policy["pattern"], queue.value)
    assert policy["apply-to"] == "quorum_queues"
    assert policy["definition"] == {"message-ttl": 7 * 24 * 60 * 60 * 1000}


def test_definitions_contain_no_users_or_credentials(definitions: dict[str, Any]) -> None:
    assert "users" not in definitions
    assert "permissions" not in definitions
