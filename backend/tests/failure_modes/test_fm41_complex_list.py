"""FM-41: a file with a nested list or a list item of several blocks is rejected (ADR-0029)."""

from fakes import unsupported_markdown_message

from base_langchain_rag.settings import DatabaseSettings


async def test_a_nested_list_is_rejected(database: DatabaseSettings) -> None:
    content = "# Steps\n\n- Install\n  - on Linux\n  - on macOS\n- Run\n"

    assert "nested list (line 4)" in await unsupported_markdown_message(database, content)


async def test_a_list_item_with_two_paragraphs_is_rejected(database: DatabaseSettings) -> None:
    content = "# Steps\n\n- Install\n\n  Then restart.\n- Run\n"

    message = await unsupported_markdown_message(database, content)

    assert "list item with more than one paragraph or block (line 3)" in message
