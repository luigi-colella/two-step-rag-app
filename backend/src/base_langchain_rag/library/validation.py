"""Upload validation (ADR-0003): which files are accepted, checked in a fixed order."""

from enum import Enum
from pathlib import PurePosixPath

MAX_FILE_BYTES = 5 * 1024 * 1024
"""Largest accepted file: 5 MB."""

MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown"})

_UTF8_BOM = b"\xef\xbb\xbf"


class Rejection(Enum):
    """A broken validation rule, with the message shown to the user."""

    NOT_MARKDOWN = "Not a Markdown file"
    TOO_LARGE = "File exceeds 5 MB"
    EMPTY = "File is empty"
    BINARY = "File contains binary data"
    NOT_UTF8 = "File is not UTF-8 encoded"
    UNSUPPORTED_MARKDOWN = "File contains Markdown that is not supported yet"


class UploadRejectedError(Exception):
    """The uploaded file breaks a validation rule."""

    def __init__(self, rejection: Rejection, message: str | None = None) -> None:
        """Record the broken rule; its code is the rule's lower-case name.

        `message` replaces the rule's message when the user needs details, such as lines.
        """
        self.message = message or rejection.value
        super().__init__(self.message)
        self.rejection = rejection
        self.code = rejection.name.lower()


def file_name_of(name: str | None) -> str:
    """Return the file name sent by the browser, without any directory part."""
    return PurePosixPath((name or "").replace("\\", "/")).name


def validate_upload(file_name: str, data: bytes) -> str:
    r"""Check the rules in order and return the text, without BOM and with `\n` line endings.

    Line endings are normalized here, so the stored text and the line numbers reported to the
    user agree with how the Markdown parser counts lines.
    """
    if PurePosixPath(file_name).suffix.lower() not in MARKDOWN_EXTENSIONS:
        raise UploadRejectedError(Rejection.NOT_MARKDOWN)
    if len(data) > MAX_FILE_BYTES:
        raise UploadRejectedError(Rejection.TOO_LARGE)
    if not data.removeprefix(_UTF8_BOM).strip():
        raise UploadRejectedError(Rejection.EMPTY)
    if b"\x00" in data:
        raise UploadRejectedError(Rejection.BINARY)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadRejectedError(Rejection.NOT_UTF8) from None
    return text.replace("\r\n", "\n").replace("\r", "\n")
