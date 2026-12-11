"""Where a Chunk's text lies in its Document's text, to highlight a cited passage.

A Chunk's text is not an exact passage of its Document (FM-46): the splitter strips lines, drops
blank lines and joins blocks with hard line breaks. It keeps every other character in order
(ADR-0029), so a Chunk is found by its characters that are not whitespace.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PassageSpan:
    """A passage of a text: from `start` (included) to `end` (excluded), in code points."""

    start: int
    end: int


def locate_passage(content: str, passage: str) -> PassageSpan | None:
    """Return the first span of `content` with the characters of `passage`, whitespace aside.

    The span starts at the passage's first character that is not whitespace and ends after its
    last one. `None` when `passage` has no such character or is not in `content`.
    """
    positions = [index for index, character in enumerate(content) if not character.isspace()]
    squeezed = "".join(content[index] for index in positions)
    needle = "".join(character for character in passage if not character.isspace())
    found = squeezed.find(needle) if needle else -1
    if found < 0:
        return None
    return PassageSpan(start=positions[found], end=positions[found + len(needle) - 1] + 1)
