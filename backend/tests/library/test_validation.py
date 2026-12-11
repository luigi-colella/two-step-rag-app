"""Upload validation follows ADR-0003: rules in order, each with its message."""

import pytest

from base_langchain_rag.library.validation import (
    MAX_FILE_BYTES,
    Rejection,
    UploadRejectedError,
    file_name_of,
    validate_upload,
)


def _rejection(file_name: str, data: bytes) -> Rejection:
    with pytest.raises(UploadRejectedError) as raised:
        validate_upload(file_name, data)
    return raised.value.rejection


@pytest.mark.parametrize("file_name", ["notes.md", "notes.markdown", "NOTES.MD", "a.b.Markdown"])
def test_markdown_extensions_are_accepted_in_any_case(file_name: str) -> None:
    assert validate_upload(file_name, b"# Notes\n") == "# Notes\n"


@pytest.mark.parametrize("file_name", ["notes.txt", "notes", "notes.md.txt", ".md", ""])
def test_other_extensions_are_not_markdown(file_name: str) -> None:
    assert _rejection(file_name, b"# Notes\n") is Rejection.NOT_MARKDOWN


def test_the_size_limit_is_inclusive() -> None:
    assert len(validate_upload("big.md", b"a" * MAX_FILE_BYTES)) == MAX_FILE_BYTES
    assert _rejection("big.md", b"a" * (MAX_FILE_BYTES + 1)) is Rejection.TOO_LARGE


@pytest.mark.parametrize("data", [b"", b"   \n\t\r\n", b"\xef\xbb\xbf", b"\xef\xbb\xbf \n"])
def test_a_file_with_only_a_bom_and_whitespace_is_empty(data: bytes) -> None:
    assert _rejection("empty.md", data) is Rejection.EMPTY


def test_nul_bytes_mean_binary_data() -> None:
    assert _rejection("image.md", b"# Title\x00\x01") is Rejection.BINARY


@pytest.mark.parametrize("data", [b"caf\xe9", b"\xed\xa0\x80", b"# T\xc3"])
def test_invalid_utf8_is_rejected(data: bytes) -> None:
    assert _rejection("latin1.md", data) is Rejection.NOT_UTF8


def test_rules_are_checked_in_the_order_of_the_adr() -> None:
    assert _rejection("big.txt", b"\x00" * (MAX_FILE_BYTES + 1)) is Rejection.NOT_MARKDOWN
    assert _rejection("big.md", b"\x00" * (MAX_FILE_BYTES + 1)) is Rejection.TOO_LARGE
    assert _rejection("empty.md", b" \n") is Rejection.EMPTY
    assert _rejection("both.md", b"\xe9\x00") is Rejection.BINARY


def test_the_error_carries_a_code_and_the_message_of_the_adr() -> None:
    error = UploadRejectedError(Rejection.NOT_UTF8)

    assert (error.code, error.message, str(error)) == (
        "not_utf8",
        "File is not UTF-8 encoded",
        "File is not UTF-8 encoded",
    )


def test_the_text_loses_its_bom_and_gets_unix_line_endings() -> None:
    data = "\ufeff# Café\r\nline\rlast\n".encode()

    assert validate_upload("notes.md", data) == "# Café\nline\nlast\n"


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ("notes.md", "notes.md"),
        ("C:\\Users\\someone\\notes.md", "notes.md"),
        ("../../etc/notes.md", "notes.md"),
        (None, ""),
    ],
)
def test_the_file_name_drops_any_directory(sent: str | None, expected: str) -> None:
    assert file_name_of(sent) == expected
