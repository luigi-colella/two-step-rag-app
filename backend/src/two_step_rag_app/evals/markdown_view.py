"""Markdown rendered for the terminal, keeping track of where each character comes from.

The review tool shows the corpus files as a reader sees them: headings without `#`, lists with
bullets, emphasis as bold or italic, links as their text, no HTML tags. markdown-it-py parses
the text (CommonMark, as the upload checks do), and every rendered character remembers its
offset in the file, so that a passage quoted as evidence can be highlighted in the rendered
text (`RenderedBlock.highlighted`).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from markdown_it import MarkdownIt
from markdown_it.token import Token
from rich.text import Text

from two_step_rag_app.library.front_matter import split_front_matter

_PARSER = MarkdownIt("commonmark")

HEADING_STYLES = {
    "h1": "bold underline magenta",
    "h2": "bold magenta",
    "h3": "bold cyan",
    "h4": "bold",
    "h5": "bold",
    "h6": "bold",
}

_INLINE_STYLES = {
    "strong_open": "bold",
    "em_open": "italic",
    "link_open": "underline blue",
}
_CLOSING = {"strong_close", "em_close", "link_close"}

CODE_STYLE = "bold green"
QUOTE_PREFIX = "▌ "
HIGHLIGHT_STYLE = "bold black on yellow"
RULE = "─" * 40


@dataclass
class RenderedBlock:
    """One block of a rendered file (a heading, a paragraph, a list item).

    `sources[i]` is the offset in the file of the character `text.plain[i]`, or `None` for
    characters the rendering added, such as bullets and line breaks.
    """

    text: Text = field(default_factory=Text)
    sources: list[int | None] = field(default_factory=list[int | None])

    def append(self, text: str, style: str = "", source: int | None = None) -> None:
        """Add `text`; with `source`, its characters come from the file from that offset on."""
        self.text.append(text, style=style)
        if source is None:
            self.sources.extend([None] * len(text))
        else:
            self.sources.extend(range(source, source + len(text)))

    def highlighted(self, spans: Iterable[tuple[int, int]]) -> tuple[Text, bool]:
        """Return the text with the characters of the file spans highlighted, and whether any is."""
        ranges = list(spans)
        marked = [
            source is not None and any(start <= source < end for start, end in ranges)
            for source in self.sources
        ]
        text = self.text.copy()
        start: int | None = None
        for index, mark in enumerate([*marked, False]):
            if mark and start is None:
                start = index
            elif not mark and start is not None:
                text.stylize(HIGHLIGHT_STYLE, start, index)
                start = None
        return text, any(marked)


def _inline(
    block: RenderedBlock, children: list[Token], source: str, base: int, style: str
) -> None:
    """Render inline tokens, finding each piece of text in `source` (the block's lines)."""
    styles = [style] if style else []
    cursor = 0
    for token in children:
        if token.type in _INLINE_STYLES:
            styles.append(_INLINE_STYLES[token.type])
        elif token.type in _CLOSING:
            styles.pop()
        elif token.type in {"text", "code_inline"}:
            found = source.find(token.content, cursor)
            current = " ".join(styles + ([CODE_STYLE] if token.type == "code_inline" else []))
            block.append(token.content, current, None if found < 0 else base + found)
            cursor = cursor if found < 0 else found + len(token.content)
        elif token.type == "hardbreak":
            block.append("\n")
        elif token.type == "softbreak":
            block.append(" ")
        elif token.type == "image":
            block.append(f"[image: {token.content}]", "dim")
        # html_inline: tags are not shown


class _Renderer:
    """Walks the block tokens of a Markdown text, keeping list and quote nesting."""

    def __init__(self, body: str, offset: int) -> None:
        self.body = body
        self.offset = offset
        self.line_starts = [0] + [n + 1 for n, character in enumerate(body) if character == "\n"]
        self.blocks: list[RenderedBlock] = []
        self.lists: list[int | None] = []
        """For each open list, the next number of an ordered one; `None` for a bullet list."""
        self.quotes = 0
        self.marker: str | None = None
        """The bullet or number of a list item, until its first block is rendered."""
        self.style = ""

    def _line_start(self, line: int) -> int:
        return self.line_starts[line] if line < len(self.line_starts) else len(self.body)

    def _prefix(self, block: RenderedBlock) -> None:
        if self.quotes:
            block.append(QUOTE_PREFIX * self.quotes, "dim")
        if self.lists:
            indent = "  " * (len(self.lists) - 1)
            marker, self.marker = self.marker, None
            block.append(indent + (marker or "  "), "bold")

    def _open(self, token: Token) -> None:
        match token.type:
            case "bullet_list_open":
                self.lists.append(None)
            case "ordered_list_open":
                self.lists.append(int(token.attrGet("start") or 1))
            case "bullet_list_close" | "ordered_list_close":
                self.lists.pop()
            case "list_item_open":
                number = self.lists[-1]
                self.marker = "• " if number is None else f"{number}. "
                if number is not None:
                    self.lists[-1] = number + 1
            case "blockquote_open":
                self.quotes += 1
            case "blockquote_close":
                self.quotes -= 1
            case "heading_open":
                self.style = HEADING_STYLES[token.tag]
            case "heading_close" | "paragraph_close":
                self.style = ""
            case _:
                pass

    def render(self, tokens: list[Token]) -> list[RenderedBlock]:
        for token in tokens:
            if token.type == "inline" and token.map is not None:
                start, end = (self._line_start(line) for line in token.map)
                block = RenderedBlock()
                self._prefix(block)
                _inline(
                    block,
                    token.children or [],
                    self.body[start:end],
                    self.offset + start,
                    self.style,
                )
                self.blocks.append(block)
            elif token.type == "hr":
                block = RenderedBlock()
                block.append(RULE, "dim")
                self.blocks.append(block)
            elif token.type in {"fence", "code_block", "html_block"}:
                block = RenderedBlock()
                self._prefix(block)
                block.append(token.content.rstrip("\n"), "dim")
                self.blocks.append(block)
            else:
                self._open(token)
        return self.blocks


def _front_matter_blocks(data: Mapping[str, object]) -> list[RenderedBlock]:
    blocks: list[RenderedBlock] = []
    title, description = data.get("title"), data.get("description")
    if isinstance(title, str):
        block = RenderedBlock()
        block.append(title, "bold reverse")
        blocks.append(block)
    if isinstance(description, str):
        block = RenderedBlock()
        block.append(description, "italic dim")
        blocks.append(block)
    return blocks


def render_markdown(content: str) -> list[RenderedBlock]:
    """Render a Markdown file: its front matter's title and description, then its blocks."""
    front_matter = split_front_matter(content)
    body = front_matter.body
    header = _front_matter_blocks(front_matter.data or {})
    return header + _Renderer(body, len(content) - len(body)).render(_PARSER.parse(body))
