"""FM-37: a file with a table is rejected (ADR-0029)."""

from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


async def test_a_table_is_rejected_naming_its_first_line(database: DatabaseSettings) -> None:
    content = "# Prices\n\n| Plan | Price |\n|------|-------|\n| Free | 0 |\n"

    assert "table (line 3)" in await unsupported_markdown_message(database, content)
