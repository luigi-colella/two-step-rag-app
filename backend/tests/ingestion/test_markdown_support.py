"""Only the Markdown that the splitter handles correctly is supported (ADR-0029)."""

from textwrap import dedent

import pytest

from base_langchain_rag.ingestion.markdown_support import (
    COMPLEX_LIST_ITEM,
    FENCED_CODE_BLOCK,
    HTML_BLOCK,
    INDENTED_CODE_BLOCK,
    LINK_REFERENCE_DEFINITION,
    NESTED_HEADING,
    NESTED_LIST,
    TABLE,
    UNDERLINED_HEADING,
    UnsupportedElement,
    UnsupportedMarkdownError,
    describe,
    find_unsupported,
)


def _found(text: str) -> list[tuple[str, int]]:
    return [(element.name, element.line) for element in find_unsupported(dedent(text).lstrip("\n"))]


def test_plain_text_markdown_is_supported() -> None:
    text = """
        Before any heading, with *emphasis*, **strong**, `code`, a [link](https://example.com),
        an ![image](picture.png), <kbd>inline HTML</kbd> and a hard\\
        line break.

        # Heading ##

        > A quote
        > > nested in a quote, with a list:
        > - one

        1. first item
           that goes on
        2. second item

        - loose item

        -

        ---

        Footnote[^1], $$math$$ and !!! admonition are plain text.

        [^1]: The footnote.
        """
    assert _found(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Intro.\n\n```python\nx = 1\n```\n", [(FENCED_CODE_BLOCK, 3)]),
        ("~~~\ncode\n~~~\n", [(FENCED_CODE_BLOCK, 1)]),
        ("Intro.\n\n    x = 1\n", [(INDENTED_CODE_BLOCK, 3)]),
        ("| a | b |\n|---|---|\n| 1 | 2 |\n", [(TABLE, 1)]),
        ("<div>\ntext\n</div>\n", [(HTML_BLOCK, 1)]),
        ("Intro.\n\n<!-- a comment -->\n", [(HTML_BLOCK, 3)]),
        ("Title\n=====\n", [(UNDERLINED_HEADING, 1)]),
        ("Title\n-----\n", [(UNDERLINED_HEADING, 1)]),
        ("> # Quoted heading\n", [(NESTED_HEADING, 1)]),
        ("- # Listed heading\n", [(NESTED_HEADING, 1)]),
        ("- one\n  - two\n", [(NESTED_LIST, 2)]),
        ("> - one\n>   1. two\n", [(NESTED_LIST, 2)]),
        ("- one\n\n  more about one\n", [(COMPLEX_LIST_ITEM, 1)]),
        ("- one\n  > a quote\n", [(COMPLEX_LIST_ITEM, 1)]),
        (
            "- one\n\n  more\n  - two\n",
            [(COMPLEX_LIST_ITEM, 1), (NESTED_LIST, 4)],
        ),
        (
            "See [the docs][docs].\n\n[docs]: https://example.com\n",
            [(LINK_REFERENCE_DEFINITION, 3)],
        ),
    ],
)
def test_each_unsupported_element_is_found_at_its_first_line(
    text: str, expected: list[tuple[str, int]]
) -> None:
    assert _found(text) == expected


@pytest.mark.parametrize(
    ("character", "name"),
    [
        ("\t", "tab character U+0009"),
        ("\N{NO-BREAK SPACE}", "no-break space character U+00A0"),
        ("\N{IDEOGRAPHIC SPACE}", "ideographic space character U+3000"),
        ("\N{ZERO WIDTH JOINER}", "zero width joiner character U+200D"),
        ("\N{ZERO WIDTH NON-JOINER}", "zero width non-joiner character U+200C"),
        ("\N{SOFT HYPHEN}", "soft hyphen character U+00AD"),
        ("\x07", "control character U+0007"),
    ],
)
def test_a_character_the_splitter_removes_is_found_once_per_line(character: str, name: str) -> None:
    assert _found(f"Fine.\n\nOne{character}two{character}three.\n") == [(name, 3)]


def test_elements_are_listed_by_line() -> None:
    text = "Title\n=====\n\n| a |\n|---|\n\n```\ncode\n```\n\nTab\there.\n"

    assert _found(text) == [
        (UNDERLINED_HEADING, 1),
        (TABLE, 4),
        (FENCED_CODE_BLOCK, 7),
        ("tab character U+0009", 11),
    ]


def test_the_description_names_each_kind_once_with_its_lines() -> None:
    elements = [
        UnsupportedElement(TABLE, 3),
        UnsupportedElement(FENCED_CODE_BLOCK, 5),
        UnsupportedElement(TABLE, 9),
        UnsupportedElement(TABLE, 9),
    ]

    assert describe(elements) == "table (lines 3, 9), fenced code block (line 5)"


def test_the_description_counts_the_lines_past_the_first_five() -> None:
    elements = [UnsupportedElement(TABLE, line) for line in range(1, 9)]

    assert describe(elements) == "table (lines 1, 2, 3, 4, 5 and 3 more)"


def test_the_error_describes_its_elements() -> None:
    error = UnsupportedMarkdownError([UnsupportedElement(TABLE, 2)])

    assert str(error) == "table (line 2)"
    assert error.elements == (UnsupportedElement(TABLE, 2),)
