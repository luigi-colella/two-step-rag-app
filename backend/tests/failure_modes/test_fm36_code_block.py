"""FM-36: a file with a fenced or indented code block is rejected (ADR-0029)."""

import pytest
from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


async def test_a_fenced_code_block_is_rejected_with_a_clear_message(
    database: DatabaseSettings,
) -> None:
    content = "# Install\n\nRun:\n\n```bash\n  pip install it\n```\n"

    assert await unsupported_markdown_message(database, content) == (
        "This file contains Markdown that is not supported yet: fenced code block (line 5). "
        "Remove or rewrite these parts and upload the file again."
    )


@pytest.mark.parametrize(
    ("content", "named"),
    [
        ("# Install\n\n~~~\npip install it\n~~~\n", "fenced code block (line 3)"),
        ("# Install\n\nRun:\n\n    pip install it\n", "indented code block (line 5)"),
    ],
    ids=["tilde fence", "indented"],
)
async def test_every_kind_of_code_block_is_rejected(
    database: DatabaseSettings, content: str, named: str
) -> None:
    assert named in await unsupported_markdown_message(database, content)
