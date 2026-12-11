"""FM-34: a message that no queue receives raises an error instead of being lost."""

from enum import StrEnum

import pytest

from base_langchain_rag.messaging.publisher import PublishError
from base_langchain_rag.messaging.rabbitmq import RabbitMQ
from base_langchain_rag.settings import BrokerSettings


class MissingQueue(StrEnum):
    """A queue name that the topology does not declare."""

    DOCUMENTS_MISSING = "api.documents.missing"


async def test_an_unroutable_message_raises_publish_error(broker: BrokerSettings) -> None:
    rabbitmq = RabbitMQ(broker.rabbitmq_url)
    try:
        with pytest.raises(PublishError, match="NO_ROUTE"):
            await rabbitmq.publish(MissingQueue.DOCUMENTS_MISSING, b"{}")  # pyright: ignore[reportArgumentType]
    finally:
        await rabbitmq.close()
