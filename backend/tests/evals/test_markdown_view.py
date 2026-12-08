"""Markdown is rendered as a reader sees it, and quoted passages are highlighted in it."""

from rich.text import Text

from two_step_rag_app.evals.evidence import locate_evidence
from two_step_rag_app.evals.markdown_view import (
    CODE_STYLE,
    HEADING_STYLES,
    HIGHLIGHT_STYLE,
    QUOTE_PREFIX,
    RULE,
    RenderedBlock,
    render_markdown,
)

DOCUMENT = """\
---
title: The Guide
description: How the office works.
---

# Office

The office opens at **nine** every _weekday_, see the
[opening hours](https://example.com/hours) and `SECURITY.md`.\\
Closed on <a href="/holidays">public holidays</a>. AT&amp;T ![map](map.png)

## Lists

* First item
* Second item

  Second paragraph
  * Nested item

3. Third
4. Fourth

> Quoted text

---

```
code block
```
Last line"""


def plain(blocks: list[RenderedBlock]) -> list[str]:
    return [block.text.plain for block in blocks]


def styles_of(text: Text, fragment: str) -> set[str]:
    start = text.plain.index(fragment)
    return {
        str(span.style)
        for span in text.spans
        if span.start <= start and span.end >= start + len(fragment)
    }


def test_markdown_is_rendered_without_its_syntax() -> None:
    assert plain(render_markdown(DOCUMENT)) == [
        "The Guide",
        "How the office works.",
        "Office",
        (
            "The office opens at nine every weekday, see the opening hours and SECURITY.md.\n"
            "Closed on public holidays. AT&T [image: map]"
        ),
        "Lists",
        "• First item",
        "• Second item",
        "  Second paragraph",
        "  • Nested item",
        "3. Third",
        "4. Fourth",
        f"{QUOTE_PREFIX}Quoted text",
        RULE,
        "code block",
        "Last line",
    ]


def test_headings_and_inline_markup_keep_their_style() -> None:
    blocks = render_markdown(DOCUMENT)
    paragraph = blocks[3].text

    assert styles_of(blocks[2].text, "Office") == {HEADING_STYLES["h1"]}
    assert styles_of(blocks[4].text, "Lists") == {HEADING_STYLES["h2"]}
    assert "bold" in styles_of(paragraph, "nine")
    assert "italic" in styles_of(paragraph, "weekday")
    assert "underline blue" in styles_of(paragraph, "opening hours")
    assert CODE_STYLE in styles_of(paragraph, "SECURITY.md")


def test_a_file_without_front_matter_starts_with_its_first_block() -> None:
    assert plain(render_markdown("Just text.")) == ["Just text."]


def test_every_rendered_character_knows_its_offset_in_the_file() -> None:
    blocks = render_markdown(DOCUMENT)
    paragraph = blocks[3]

    for index, character in enumerate(paragraph.text.plain):
        source = paragraph.sources[index]
        if source is not None:
            assert DOCUMENT[source] == character
    assert paragraph.sources[paragraph.text.plain.index("AT&T")] is None
    assert blocks[0].sources == [None] * len("The Guide")


def test_a_quote_is_highlighted_in_the_rendered_text() -> None:
    quote = "opens at nine every weekday, see the opening hours"
    span = locate_evidence(DOCUMENT, quote)
    assert span is not None
    paragraph = render_markdown(DOCUMENT)[3]

    text, quoted = paragraph.highlighted([span])

    highlighted = [
        text.plain[part.start : part.end] for part in text.spans if part.style == HIGHLIGHT_STYLE
    ]
    assert quoted
    assert " ".join(highlighted) == "opens at nine every weekday, see the opening hours"
    assert paragraph.highlighted([]) == (paragraph.text, False)
