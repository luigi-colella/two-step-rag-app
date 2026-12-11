"""FM-38: a file with an HTML block or comment is rejected (ADR-0029).

An HTML block made only of a `<script>` element still asks for confirmation (FM-08): it is
gone once the script is removed.
"""

import pytest
from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize(
    ("content", "named"),
    [
        ('# Page\n\n<div align="center">\nWelcome\n</div>\n', "HTML block or comment (line 3)"),
        ("# Page\n\n<!--\n# Draft notes\n-->\n", "HTML block or comment (line 3)"),
        # Without the script, the blank line left between the tags makes two HTML blocks.
        (
            "# Page\n\n<div>\n<script>x()</script>\n</div>\n",
            "HTML block or comment (lines 3, 5)",
        ),
    ],
    ids=["block", "comment", "block around a script"],
)
async def test_an_html_block_is_rejected(
    database: DatabaseSettings, content: str, named: str
) -> None:
    assert named in await unsupported_markdown_message(database, content)
