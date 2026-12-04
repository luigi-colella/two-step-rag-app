"""Finding and removing `<script>` elements in raw HTML (ADR-0013).

The file is parsed as CommonMark with markdown-it-py. Only raw HTML counts: HTML blocks and
inline HTML tags. A `<script>` shown inside a code block or an inline code span is text and is
left untouched. Matching is case-insensitive and accepts attributes and the self-closing form.

An element runs from its opening tag to the next closing tag in the same block. A `<script>`
that is never closed extends, as in CommonMark, to the end of its block: for an HTML block that
is the end of the document or of the enclosing block quote or list item.
"""

import re
from dataclasses import dataclass
from functools import cache

from markdown_it import MarkdownIt
from markdown_it.rules_inline.html_inline import html_inline
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token

_OPEN_TAG = re.compile(r"<script(?![^\s/>])[^>]*(?:>|\Z)", re.IGNORECASE)
"""An opening tag; one that never ends runs to the end of the text searched."""

_CLOSE_TAG = re.compile(r"</script\s*>", re.IGNORECASE)

_SPAN = "span"
"""`Token.meta` key holding the `(start, end)` offsets of an inline HTML tag in its block."""


@dataclass(frozen=True)
class ScriptElement:
    """A `<script>` element of the file, by line numbers counted from 1."""

    start_line: int
    end_line: int
    closed: bool

    @property
    def line_count(self) -> int:
        """Number of lines the element touches."""
        return self.end_line - self.start_line + 1


@dataclass(frozen=True)
class ScriptRemoval:
    """The `<script>` elements of a text, and the text without them."""

    elements: tuple[ScriptElement, ...]
    sanitized: str


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    closed: bool


def _html_inline_with_span(state: StateInline, silent: bool) -> bool:  # noqa: FBT001 - markdown-it's rule signature
    """Run the standard inline HTML rule, also recording where the tag is in the block's text."""
    start = state.pos
    matched = html_inline(state, silent)
    if matched and not silent:
        state.tokens[-1].meta[_SPAN] = (start, state.pos)
    return matched


@cache
def _parser() -> MarkdownIt:
    parser = MarkdownIt("commonmark")
    parser.inline.ruler.at("html_inline", _html_inline_with_span)
    return parser


class _Lines:
    r"""Offsets of the lines of a text split on `\n`, as markdown-it counts them."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.lines = text.split("\n")
        self.starts: list[int] = []
        offset = 0
        for line in self.lines:
            self.starts.append(offset)
            offset += len(line) + 1

    def end_of(self, line: int) -> int:
        """Offset of the end of `line`, before its line break."""
        return self.starts[line] + len(self.lines[line])

    def line_at(self, offset: int) -> int:
        """Index of the line that holds `offset`."""
        low, high = 0, len(self.starts) - 1
        while low < high:
            middle = (low + high + 1) // 2
            if self.starts[middle] <= offset:
                low = middle
            else:
                high = middle - 1
        return low


def _spans_in_html_block(lines: _Lines, block: Token) -> list[_Span]:
    """Script elements in an HTML block, whose source lines are raw HTML from end to end."""
    first, last = block.map or (0, 0)
    region_start, region_end = lines.starts[first], lines.end_of(last - 1)
    spans: list[_Span] = []
    position = region_start
    while opening := _OPEN_TAG.search(lines.text, position, region_end):
        if opening.group().endswith("/>"):
            span = _Span(opening.start(), opening.end(), closed=True)
        elif closing := _CLOSE_TAG.search(lines.text, opening.end(), region_end):
            span = _Span(opening.start(), closing.end(), closed=True)
        else:
            span = _Span(opening.start(), region_end, closed=False)
        spans.append(span)
        position = span.end
    return spans


def _inline_tag_spans(inline: Token) -> list[_Span]:
    """Script elements among the inline HTML tags of a block, as offsets in its content."""
    spans: list[_Span] = []
    tags = [child for child in inline.children or [] if child.type == "html_inline"]
    index = 0
    while index < len(tags):
        tag = tags[index]
        index += 1
        if not _OPEN_TAG.match(tag.content):
            continue
        start, end = tag.meta[_SPAN]
        if tag.content.endswith("/>"):
            spans.append(_Span(start, end, closed=True))
            continue
        closing = next(
            (i for i in range(index, len(tags)) if _CLOSE_TAG.fullmatch(tags[i].content)), None
        )
        if closing is None:
            spans.append(_Span(start, len(inline.content), closed=False))
            break
        spans.append(_Span(start, tags[closing].meta[_SPAN][1], closed=True))
        index = closing + 1
    return spans


def _content_to_source(lines: _Lines, inline: Token, *, atx_heading: bool) -> list[int]:
    """Source offset of every offset of an inline token's content (and of its end).

    Each line of the content is the end of a source line with the container markers
    (`>`, list indentation, `#`) and surrounding blanks removed, so it maps line by line.
    """
    first_line = (inline.map or (0, 0))[0]
    mapping: list[int] = []
    for index, content_line in enumerate(inline.content.split("\n")):
        line = first_line + index
        source = lines.lines[line]
        core = content_line.strip()
        lead = len(content_line) - len(content_line.lstrip())
        if atx_heading:
            after_markers = source.index("#")
            after_markers += len(source[after_markers:]) - len(source[after_markers:].lstrip("#"))
            column = source.index(core, after_markers)
        else:
            column = len(source.rstrip()) - len(core)
        base = lines.starts[line] + column
        mapping.extend(
            base + min(max(offset - lead, 0), len(core))
            for offset in range(len(content_line) + 1)  # + 1: the line break, or the end
        )
    return mapping


def _spans_in_inline(lines: _Lines, inline: Token, *, atx_heading: bool) -> list[_Span]:
    tag_spans = _inline_tag_spans(inline)
    if not tag_spans:
        return []
    to_source = _content_to_source(lines, inline, atx_heading=atx_heading)
    return [_Span(to_source[span.start], to_source[span.end], span.closed) for span in tag_spans]


def _find_spans(text: str) -> tuple[_Lines, list[_Span]]:
    lines = _Lines(text)
    spans: list[_Span] = []
    tokens = _parser().parse(text)
    for index, token in enumerate(tokens):
        if token.type == "html_block":
            spans.extend(_spans_in_html_block(lines, token))
        elif token.type == "inline":
            atx_heading = tokens[index - 1].markup.startswith("#")
            spans.extend(_spans_in_inline(lines, token, atx_heading=atx_heading))
    return lines, sorted(spans, key=lambda span: span.start)


def _without(text: str, spans: list[_Span]) -> str:
    kept: list[str] = []
    position = 0
    for span in spans:
        kept.append(text[position : span.start])
        position = span.end
    kept.append(text[position:])
    return "".join(kept)


def remove_scripts(text: str) -> ScriptRemoval:
    r"""Find the `<script>` elements of a Markdown text (lines split on `\n`) and remove them.

    Removal repeats until no element is left, because removing one element can join the
    pieces of another (`<scr<script></script>ipt>`). The elements reported are those of the
    text as given.
    """
    lines, spans = _find_spans(text)
    elements = tuple(
        ScriptElement(
            start_line=lines.line_at(span.start) + 1,
            end_line=lines.line_at(span.end - 1) + 1,
            closed=span.closed,
        )
        for span in spans
    )
    sanitized = text
    while spans:
        sanitized = _without(sanitized, spans)
        _, spans = _find_spans(sanitized)
    return ScriptRemoval(elements=elements, sanitized=sanitized)
