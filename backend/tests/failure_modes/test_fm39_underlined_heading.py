"""FM-39: a file with a heading underlined with `===` or `---` is rejected (ADR-0029)."""

import pytest
from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize("underline", ["=====", "-----"])
async def test_an_underlined_heading_is_rejected(
    database: DatabaseSettings, underline: str
) -> None:
    content = f"Guide\n{underline}\n\nText.\n"

    message = await unsupported_markdown_message(database, content)

    assert "heading underlined with === or --- (line 1)" in message
