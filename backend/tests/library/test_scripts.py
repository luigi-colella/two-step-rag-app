"""`<script>` elements are found only in raw HTML and removed whole (ADR-0013)."""

import pytest

from base_langchain_rag.library.scripts import ScriptElement, remove_scripts


def _elements(text: str) -> list[tuple[int, int, bool]]:
    return [
        (element.start_line, element.end_line, element.closed)
        for element in remove_scripts(text).elements
    ]


def test_text_without_scripts_is_unchanged() -> None:
    text = "# Title\n\nA paragraph with <b>bold</b> HTML.\n"

    removal = remove_scripts(text)

    assert removal.elements == ()
    assert removal.sanitized == text


def test_a_script_html_block_is_removed_and_its_lines_reported() -> None:
    text = "Intro\n\n<script>\nalert(1)\n</script>\n\nOutro\n"

    removal = remove_scripts(text)

    assert removal.elements == (ScriptElement(start_line=3, end_line=5, closed=True),)
    assert removal.sanitized == "Intro\n\n\n\nOutro\n"


@pytest.mark.parametrize(
    "script",
    [
        "<SCRIPT>x</SCRIPT>",
        '<script type="module" src="x.js"></script>',
        "<Script\n  src='x.js'>\n</sCrIpT >",
        '<script src="x.js"/>',
        "<script/>",
    ],
)
def test_matching_ignores_case_and_accepts_attributes_and_self_closing_tags(script: str) -> None:
    removal = remove_scripts(f"Before\n\n{script}\n\nAfter\n")

    assert len(removal.elements) == 1
    assert removal.sanitized == "Before\n\n\n\nAfter\n"


def test_similar_tag_names_are_not_scripts() -> None:
    text = "<scripts>x</scripts>\n\n<noscript>y</noscript>\n"

    assert remove_scripts(text).sanitized == text


def test_inline_scripts_are_removed_from_their_paragraph() -> None:
    text = "Text <script>alert(1)</script> and <script src=x /> more.\n"

    removal = remove_scripts(text)

    assert _elements(text) == [(1, 1, True), (1, 1, True)]
    assert removal.sanitized == "Text  and  more.\n"


def test_an_inline_script_can_span_lines() -> None:
    text = "Para <script>\nalert(1)\n</script> end.\n"

    assert _elements(text) == [(1, 3, True)]
    assert remove_scripts(text).sanitized == "Para  end.\n"


def test_scripts_in_headings_are_removed() -> None:
    text = "# Title <script>a</script> #\n\nSub <script>b</script>\n---\n"

    assert remove_scripts(text).sanitized == "# Title  #\n\nSub \n---\n"


def test_scripts_inside_containers_are_removed() -> None:
    text = (
        "> Quote <script>a</script>\n>\n> <script>\n> b\n> </script>\n\n- item <script>c</script>\n"
    )

    removal = remove_scripts(text)

    assert _elements(text) == [(1, 1, True), (3, 5, True), (7, 7, True)]
    assert removal.sanitized == "> Quote \n>\n> \n\n- item \n"


def test_a_script_inside_another_html_block_is_removed() -> None:
    text = "<div>\n<script>x</script>\n</div>\n"

    assert remove_scripts(text).sanitized == "<div>\n\n</div>\n"


@pytest.mark.parametrize(
    "text",
    [
        "```html\n<script>alert(1)</script>\n```\n",
        "~~~\n<script>\n~~~\n",
        "    <script>alert(1)</script>\n",
        "Use `<script>alert(1)</script>` in pages.\n",
        "Use ``<script>`` and `</script>`.\n",
        "\\<script>escaped\n",
        "![<script>x</script>](image.png)\n",
    ],
)
def test_scripts_shown_as_code_or_text_are_left_untouched(text: str) -> None:
    removal = remove_scripts(text)

    assert removal.elements == ()
    assert removal.sanitized == text


def test_only_the_raw_html_script_on_a_line_with_inline_code_is_removed() -> None:
    text = "Code `<script>` then <script>real()</script>.\n"

    assert remove_scripts(text).sanitized == "Code `<script>` then .\n"


def test_an_unclosed_script_block_extends_to_the_end_of_the_document() -> None:
    text = "Intro\n\n<script>\nalert(1)\n\n# Not a heading\n\nmore\n"

    removal = remove_scripts(text)

    assert removal.elements == (ScriptElement(start_line=3, end_line=8, closed=False),)
    assert removal.elements[0].line_count == 6
    assert removal.sanitized == "Intro\n\n\n"


def test_an_unclosed_script_in_a_block_quote_extends_to_the_end_of_the_quote() -> None:
    text = "> <script>\n> alert(1)\n\nAfter\n"

    assert _elements(text) == [(1, 2, False)]
    assert remove_scripts(text).sanitized == "> \n\nAfter\n"


def test_an_unclosed_opening_tag_extends_to_the_end_of_its_block() -> None:
    text = "<div>\n<script src=x\n</div>\n\nAfter\n"

    assert _elements(text) == [(2, 3, False)]
    assert remove_scripts(text).sanitized == "<div>\n\n\nAfter\n"


def test_an_unclosed_inline_script_extends_to_the_end_of_its_paragraph() -> None:
    text = "Para <script>alert(1)\nstill script\n\nNext paragraph\n"

    assert _elements(text) == [(1, 2, False)]
    assert remove_scripts(text).sanitized == "Para \n\nNext paragraph\n"


def test_a_stray_closing_tag_is_not_an_element() -> None:
    text = "Text </script> only.\n"

    assert remove_scripts(text).elements == ()


def test_removal_repeats_until_no_script_is_left() -> None:
    text = "<scr<script></script>ipt>alert(1)</script>\n"

    removal = remove_scripts(text)

    assert len(removal.elements) == 1
    assert "<script" not in removal.sanitized.lower()


def test_crafted_text_that_rebuilds_a_script_block_is_cleaned_too() -> None:
    text = "<div>\n<scr<script>x</script>ipt>alert(1)</script>\n</div>\n"

    assert "<script" not in remove_scripts(text).sanitized.lower()
