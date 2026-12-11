"""The Markdown that the splitter handles correctly, and what it does not handle yet (ADR-0029).

LangChain's `MarkdownHeaderTextSplitter` reads the text line by line: it strips every line,
removes the characters that are not printable and takes any line starting with `#` and a space
for a heading. That is right for plain text with ATX headings and wrong for code blocks, tables,
raw HTML and several other elements. The text is parsed as CommonMark (tables enabled) with
markdown-it-py, and every element outside a short list of supported ones is reported.

Supported: paragraphs, ATX headings outside block quotes and lists, block quotes, lists whose
items hold at most one paragraph, thematic breaks, and any inline Markdown. Syntax outside
CommonMark (footnotes, math, admonitions) is read as the paragraph text it is.
"""

import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any, cast

from markdown_it import MarkdownIt
from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode

FENCED_CODE_BLOCK = "fenced code block"
INDENTED_CODE_BLOCK = "indented code block"
TABLE = "table"
HTML_BLOCK = "HTML block or comment"
UNDERLINED_HEADING = "heading underlined with === or ---"
NESTED_HEADING = "heading inside a block quote or list"
NESTED_LIST = "nested list"
COMPLEX_LIST_ITEM = "list item with more than one paragraph or block"
LINK_REFERENCE_DEFINITION = "link reference definition"
UNREADABLE_TEXT = "text that the splitter cannot read correctly"

MAX_LINES_LISTED = 5
"""Lines named for each kind of element in a message; the others are counted."""

_REJECTED_BLOCKS = {
    "fence": FENCED_CODE_BLOCK,
    "code_block": INDENTED_CODE_BLOCK,
    "table": TABLE,
    "html_block": HTML_BLOCK,
}
_LISTS = frozenset({"bullet_list", "ordered_list"})
_SETEXT_MARKUPS = frozenset({"=", "-"})
_CHARACTER_NAMES = {"\t": "tab"}
"""Names of the characters that have none in the Unicode database."""


@dataclass(frozen=True)
class UnsupportedElement:
    """Markdown that the splitter cannot process correctly yet, at a line counted from 1."""

    name: str
    line: int


class UnsupportedMarkdownError(Exception):
    """The text holds Markdown that the splitter cannot process correctly yet."""

    def __init__(self, elements: Sequence[UnsupportedElement]) -> None:
        """Keep the elements found, in the order of their lines."""
        self.elements = tuple(elements)
        super().__init__(describe(self.elements))


@cache
def _parser() -> MarkdownIt:
    return MarkdownIt("commonmark").enable("table")


def parse(text: str) -> tuple[list[Token], dict[str, Any]]:
    """Parse the text as CommonMark with tables; return its tokens and markdown-it's env."""
    env: dict[str, Any] = {}
    return _parser().parse(text, env), env


def heading_lines(tokens: Iterable[Token]) -> set[int]:
    """Return the indexes (from 0) of the lines that hold a heading."""
    return {
        line
        for token in tokens
        if token.type == "heading_open" and token.map is not None
        for line in range(*token.map)
    }


def _line(node: SyntaxTreeNode) -> int:
    start, _end = node.map or (0, 0)
    return start + 1


def _blocks(
    nodes: Iterable[SyntaxTreeNode], *, in_container: bool, in_list_item: bool
) -> Iterator[UnsupportedElement]:
    """Yield the unsupported blocks among `nodes` and inside them."""
    for node in nodes:
        if node.type in {"paragraph", "hr"}:
            continue
        if node.type == "heading":
            if node.markup in _SETEXT_MARKUPS:
                yield UnsupportedElement(UNDERLINED_HEADING, _line(node))
            elif in_container:
                yield UnsupportedElement(NESTED_HEADING, _line(node))
        elif node.type == "blockquote":
            yield from _blocks(node.children, in_container=True, in_list_item=in_list_item)
        elif node.type in _LISTS:
            if in_list_item:
                yield UnsupportedElement(NESTED_LIST, _line(node))
            else:
                yield from _list_items(node.children)
        else:
            name = _REJECTED_BLOCKS.get(node.type, f"Markdown element `{node.type}`")
            yield UnsupportedElement(name, _line(node))


def _list_items(items: Iterable[SyntaxTreeNode]) -> Iterator[UnsupportedElement]:
    """List items hold at most one block that is not a list; a list inside is a nested list."""
    for item in items:
        if sum(child.type not in _LISTS for child in item.children) > 1:
            yield UnsupportedElement(COMPLEX_LIST_ITEM, _line(item))
        yield from _blocks(item.children, in_container=True, in_list_item=True)


def _references(env: dict[str, Any]) -> Iterator[UnsupportedElement]:
    references = cast("dict[str, dict[str, Any]]", env.get("references", {}))
    for reference in references.values():
        start, _end = reference["map"]
        yield UnsupportedElement(LINK_REFERENCE_DEFINITION, start + 1)


def _character_name(character: str) -> str:
    name = _CHARACTER_NAMES.get(character) or unicodedata.name(character, "control").lower()
    return f"{name} character U+{ord(character):04X}"


def _characters(text: str) -> Iterator[UnsupportedElement]:
    """Characters that the splitter removes: every one that is not printable, but line breaks."""
    for index, line in enumerate(text.split("\n")):
        for character in dict.fromkeys(line):
            if not character.isprintable():
                yield UnsupportedElement(_character_name(character), index + 1)


def find_unsupported(text: str) -> list[UnsupportedElement]:
    r"""Return the Markdown of `text` (lines split on `\n`) the splitter cannot process, by line."""
    tokens, env = parse(text)
    blocks = _blocks(SyntaxTreeNode(tokens).children, in_container=False, in_list_item=False)
    found = [*blocks, *_references(env), *_characters(text)]
    return sorted(found, key=lambda element: element.line)


def _lines(lines: list[int]) -> str:
    listed = ", ".join(str(line) for line in lines[:MAX_LINES_LISTED])
    if len(lines) > MAX_LINES_LISTED:
        listed += f" and {len(lines) - MAX_LINES_LISTED} more"
    return f"line {listed}" if len(lines) == 1 else f"lines {listed}"


def describe(elements: Iterable[UnsupportedElement]) -> str:
    """Name each kind of element with its lines, in the order the kinds first appear."""
    lines: dict[str, list[int]] = {}
    for element in elements:
        kind = lines.setdefault(element.name, [])
        if element.line not in kind:
            kind.append(element.line)
    return ", ".join(f"{name} ({_lines(numbers)})" for name, numbers in lines.items())
