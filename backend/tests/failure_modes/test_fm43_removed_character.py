"""FM-43: a file with a character that the splitter would remove is rejected (ADR-0029).

The splitter removes every character that is not printable: tabs, no-break and ideographic
spaces, and invisible ones such as the joiners of emoji sequences and of Persian or Indic text.
"""

import pytest
from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize(
    ("character", "named"),
    [
        ("\t", "tab character U+0009"),
        ("\N{NO-BREAK SPACE}", "no-break space character U+00A0"),
        ("\N{IDEOGRAPHIC SPACE}", "ideographic space character U+3000"),
        ("\N{ZERO WIDTH JOINER}", "zero width joiner character U+200D"),
        ("\N{ZERO WIDTH NON-JOINER}", "zero width non-joiner character U+200C"),
    ],
    ids=["tab", "no-break space", "ideographic space", "zero width joiner", "non-joiner"],
)
async def test_the_character_and_its_line_are_named(
    database: DatabaseSettings, character: str, named: str
) -> None:
    content = f"# Notes\n\nIt is 10{character}km away.\n"

    assert f"{named} (line 3)" in await unsupported_markdown_message(database, content)
