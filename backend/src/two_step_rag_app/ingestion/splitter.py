"""Heading-aware splitting of a Document into Chunks (ADR-0010, ADR-0029).

The text is parsed with markdown-it-py (CommonMark with tables). Each heading starts a section,
and a Chunk never spans two sections. Inside a section, consecutive blocks are merged while the
Chunk stays within the size limit. Fenced and indented code blocks, tables and raw HTML blocks
are never cut: an oversized one becomes a Chunk of its own. An oversized list or block quote is
split between its items, an oversized paragraph between its lines, and only a single line longer
than the limit is cut inside the line.

Chunks are exact slices of the source text, so code keeps its indentation and a Citation can
point to the lines it quotes. A heading alone never makes a Chunk.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, override

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter, TextSplitter
from markdown_it import MarkdownIt
from markdown_it.token import Token

CHUNK_SIZE = 1500
"""Characters a Chunk may hold, unless one block that is never cut is longer."""

HEADING_PATH_SEPARATOR = " › "  # noqa: RUF001 - the separator of the glossary
"""Joins the headings above a Chunk, outermost first."""

_NEVER_CUT = frozenset({"fence", "code_block", "table_open", "html_block"})
_SPLIT_BETWEEN_CHILDREN = frozenset(
    {"bullet_list_open", "ordered_list_open", "list_item_open", "blockquote_open"}
)


@dataclass(frozen=True)
class MarkdownChunk:
    """The text of a Chunk with the headings above it and the lines it covers (1-based)."""

    text: str
    headings: tuple[str, ...]
    start_line: int
    end_line: int

    @property
    def heading_path(self) -> str:
        """The headings above the Chunk, outermost first; empty before the first heading."""
        return HEADING_PATH_SEPARATOR.join(self.headings)


@dataclass(frozen=True)
class _Piece:
    """Lines `start` to `end` (0-based, exclusive) of the source, or a cut inside one line."""

    start: int
    end: int
    cut: str | None = None
    heading: bool = False


class MarkdownSplitter(TextSplitter):
    """A LangChain text splitter that follows the headings and blocks of Markdown."""

    def __init__(self, chunk_size: int = CHUNK_SIZE) -> None:
        """Split into Chunks of at most `chunk_size` characters, without overlap."""
        super().__init__(chunk_size=chunk_size, chunk_overlap=0, strip_whitespace=False)
        self._parser = MarkdownIt("commonmark").enable("table")
        self._line_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=0,
            separators=[". ", "; ", ", ", " ", ""],
            keep_separator="end",
        )

    @override
    def split_text(self, text: str) -> list[str]:
        """Return the text of each Chunk."""
        return [chunk.text for chunk in self.split_markdown(text)]

    @override
    def create_documents(
        self, texts: list[str], metadatas: list[dict[Any, Any]] | None = None
    ) -> list[Document]:
        """One LangChain Document per Chunk, with `heading_path`, `start_line`, `end_line`."""
        documents: list[Document] = []
        for index, text in enumerate(texts):
            metadata = metadatas[index] if metadatas is not None else {}
            documents.extend(
                Document(
                    page_content=chunk.text,
                    metadata={
                        **metadata,
                        "heading_path": chunk.heading_path,
                        "start_line": chunk.start_line,
                        "end_line": chunk.end_line,
                    },
                )
                for chunk in self.split_markdown(text)
            )
        return documents

    def split_markdown(self, text: str) -> list[MarkdownChunk]:
        """Split Markdown text into Chunks, in document order."""
        lines = text.split("\n")
        tokens = self._parser.parse(text)
        chunks: list[MarkdownChunk] = []
        headings: list[tuple[int, str]] = []
        section: list[_Piece] = []
        for index in _children(tokens, level=0, start=0, stop=len(tokens)):
            token = tokens[index]
            if token.type == "heading_open":
                chunks.extend(self._merge(section, lines, headings))
                depth = int(token.tag[1:])
                while headings and headings[-1][0] >= depth:
                    headings.pop()
                headings.append((depth, tokens[index + 1].content))
                section = [_Piece(*_lines(token), heading=True)]
            else:
                section.extend(self._pieces(tokens, index, lines))
        chunks.extend(self._merge(section, lines, headings))
        return chunks

    def _pieces(self, tokens: Sequence[Token], index: int, lines: list[str]) -> list[_Piece]:
        """Break a block into pieces that each fit, except blocks that are never cut."""
        token = tokens[index]
        start, end = _lines(token)
        if token.type in _NEVER_CUT or self._fits(lines, start, end):
            return [_Piece(start, end)]
        if token.type in _SPLIT_BETWEEN_CHILDREN:
            close = _closing(tokens, index)
            return [
                piece
                for child in _children(tokens, level=token.level + 1, start=index + 1, stop=close)
                for piece in self._pieces(tokens, child, lines)
            ]
        pieces: list[_Piece] = []
        for line in range(start, end):
            if self._fits(lines, line, line + 1):
                pieces.append(_Piece(line, line + 1))
            else:
                pieces.extend(
                    _Piece(line, line + 1, cut)
                    for cut in self._line_splitter.split_text(lines[line])
                )
        return pieces

    def _merge(
        self, pieces: Iterable[_Piece], lines: list[str], headings: list[tuple[int, str]]
    ) -> list[MarkdownChunk]:
        """Merge consecutive pieces of one section into Chunks that fit.

        A heading that no other piece joins (the section is empty, or its first line is cut)
        makes no Chunk: it is already in the heading path.
        """
        path = tuple(heading for _depth, heading in headings)
        chunks: list[MarkdownChunk] = []
        current: list[_Piece] = []

        def flush() -> None:
            if not all(piece.heading for piece in current):
                chunks.append(_slice(lines, current[0].start, current[-1].end, path))
                current.clear()

        for piece in pieces:
            if piece.cut is not None:
                flush()
                chunks.append(MarkdownChunk(piece.cut, path, piece.start + 1, piece.start + 1))
            else:
                if current and not self._fits(lines, current[0].start, piece.end):
                    flush()
                current.append(piece)
        flush()
        return chunks

    def _fits(self, lines: list[str], start: int, end: int) -> bool:
        return self._length_function("\n".join(lines[start:end]).strip("\n")) <= self._chunk_size


def _lines(token: Token) -> tuple[int, int]:
    """Return the source lines of a block token (markdown-it maps every block token)."""
    start, end = token.map or (0, 0)
    return start, end


def _children(tokens: Sequence[Token], *, level: int, start: int, stop: int) -> list[int]:
    """Indexes of the blocks that open at `level` between `start` and `stop`."""
    return [
        index
        for index in range(start, stop)
        if tokens[index].level == level and tokens[index].nesting >= 0 and tokens[index].block
    ]


def _closing(tokens: Sequence[Token], index: int) -> int:
    """Index of the token that closes the block opened at `index`."""
    level = tokens[index].level
    return next(
        candidate
        for candidate in range(index + 1, len(tokens))
        if tokens[candidate].level == level and tokens[candidate].nesting == -1
    )


def _slice(lines: list[str], start: int, end: int, headings: tuple[str, ...]) -> MarkdownChunk:
    """Make the Chunk of source lines `start` to `end`, without the blank lines that end it.

    A block starts on a line with content, but a list's lines include the blank lines after it.
    """
    while not lines[end - 1].strip():
        end -= 1
    return MarkdownChunk("\n".join(lines[start:end]), headings, start + 1, end)
