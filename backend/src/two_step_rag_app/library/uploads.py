"""From uploaded text to what a Document stores: sanitized text, Fingerprint, title."""

from dataclasses import dataclass

from two_step_rag_app.library.fingerprint import fingerprint
from two_step_rag_app.library.front_matter import FrontMatter, split_front_matter
from two_step_rag_app.library.scripts import ScriptElement, remove_scripts


@dataclass(frozen=True)
class PreparedUpload:
    """A validated upload, analysed but not stored yet."""

    file_name: str
    size_bytes: int
    text: str
    """The uploaded text, `<script>` elements included."""
    scripts: tuple[ScriptElement, ...]
    sanitized: str
    """The text without `<script>` elements: what a Document stores, front matter included."""
    fingerprint: str
    front_matter: FrontMatter

    @property
    def title(self) -> str:
        """The display title of the Document."""
        return self.front_matter.display_title(self.file_name)


def prepare_upload(file_name: str, size_bytes: int, text: str) -> PreparedUpload:
    """Remove `<script>` elements, then fingerprint and split the sanitized text."""
    removal = remove_scripts(text)
    return PreparedUpload(
        file_name=file_name,
        size_bytes=size_bytes,
        text=text,
        scripts=removal.elements,
        sanitized=removal.sanitized,
        fingerprint=fingerprint(removal.sanitized),
        front_matter=split_front_matter(removal.sanitized),
    )


def _line_range(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}-{last}"


def _affected_lines(element: ScriptElement) -> str:
    if element.line_count == 1:
        return f"line {element.start_line}"
    return f"lines {element.start_line}-{element.end_line} ({element.line_count} lines)"


def confirmation_message(elements: tuple[ScriptElement, ...]) -> str:
    """Return the question asked before `<script>` elements are removed (ADR-0013)."""
    count = len(elements)
    if count == 1:
        label = "line" if elements[0].line_count == 1 else "lines"
        found = f"This file contains 1 <script> element ({label} "
        removed = "It will be removed before upload."
    else:
        found = f"This file contains {count} <script> elements (lines "
        removed = "They will be removed before upload."
    ranges = ", ".join(_line_range(element.start_line, element.end_line) for element in elements)
    sentences = [f"{found}{ranges}).", removed]
    sentences.extend(
        f"The <script> element at line {element.start_line} is not closed, so everything up to "
        f"the end of its block will be removed: {_affected_lines(element)}."
        for element in elements
        if not element.closed
    )
    sentences.append("Continue?")
    return " ".join(sentences)
