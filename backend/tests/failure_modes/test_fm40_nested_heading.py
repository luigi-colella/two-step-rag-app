"""FM-40: a file with a heading inside a block quote or a list is rejected (ADR-0029)."""

import pytest
from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize(
    "content",
    ["# Guide\n\n> # Quoted heading\n> Text.\n", "# Guide\n\n- # Listed heading\n"],
    ids=["block quote", "list"],
)
async def test_a_heading_inside_a_container_is_rejected(
    database: DatabaseSettings, content: str
) -> None:
    message = await unsupported_markdown_message(database, content)

    assert "heading inside a block quote or list (line 3)" in message
