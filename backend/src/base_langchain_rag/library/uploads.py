"""From uploaded text to what a Document stores: sanitized text, Fingerprint, title."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from base_langchain_rag.ingestion.markdown_support import UnsupportedMarkdownError, describe
from base_langchain_rag.ingestion.splitter import MarkdownSplitter
from base_langchain_rag.library.fingerprint import fingerprint
from base_langchain_rag.library.front_matter import FrontMatter, split_front_matter
from base_langchain_rag.library.scripts import ScriptElement, remove_scripts
from base_langchain_rag.library.validation import Rejection, UploadRejectedError

UNSUPPORTED_MESSAGE = (
    "This file contains Markdown that is not supported yet: {elements}. Remove or rewrite these "
    "parts and upload the file again."
)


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


def _uploaded_line(line: int, scripts: Sequence[ScriptElement]) -> int:
    """Return the line of the uploaded file that is `line` of the text without scripts.

    Removing an element joins the lines it spans into one.
    """
    removed = 0
    for element in scripts:
        if line <= element.start_line - removed:
            break
        removed += element.end_line - element.start_line
    return line + removed


def _refuse_unsupported_markdown(
    sanitized: str, front_matter: FrontMatter, scripts: Sequence[ScriptElement]
) -> None:
    """Refuse the upload if the text to index cannot be split (ADR-0029).

    The splitter reads the text without front matter, as the worker does; the lines it reports
    are turned back into lines of the uploaded file.
    """
    try:
        MarkdownSplitter().split(front_matter.body)
    except UnsupportedMarkdownError as error:
        front_matter_lines = sanitized.count("\n") - front_matter.body.count("\n")
        elements = [
            replace(element, line=_uploaded_line(element.line + front_matter_lines, scripts))
            for element in error.elements
        ]
        message = UNSUPPORTED_MESSAGE.format(elements=describe(elements))
        raise UploadRejectedError(Rejection.UNSUPPORTED_MARKDOWN, message) from None


def prepare_upload(file_name: str, size_bytes: int, text: str) -> PreparedUpload:
    """Remove `<script>` elements, then fingerprint and split the sanitized text.

    Raise `UploadRejectedError` if the text holds Markdown that is not supported yet.
    """
    removal = remove_scripts(text)
    front_matter = split_front_matter(removal.sanitized)
    _refuse_unsupported_markdown(removal.sanitized, front_matter, removal.elements)
    return PreparedUpload(
        file_name=file_name,
        size_bytes=size_bytes,
        text=text,
        scripts=removal.elements,
        sanitized=removal.sanitized,
        fingerprint=fingerprint(removal.sanitized),
        front_matter=front_matter,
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
