"""The Fingerprint ignores BOM, line endings, trailing blanks and Unicode normalization form."""

import hashlib

from base_langchain_rag.library.fingerprint import fingerprint

TEXT = "# Café\n\nSome text.\n"


def test_the_fingerprint_is_the_sha256_of_the_normalized_text() -> None:
    assert fingerprint(TEXT) == hashlib.sha256(TEXT.encode()).hexdigest()


def test_a_leading_bom_is_ignored() -> None:
    assert fingerprint("﻿" + TEXT) == fingerprint(TEXT)


def test_crlf_line_endings_are_ignored() -> None:
    assert fingerprint(TEXT.replace("\n", "\r\n")) == fingerprint(TEXT)


def test_trailing_spaces_and_tabs_are_ignored() -> None:
    assert fingerprint("# Café \t\n\nSome text.  \n") == fingerprint(TEXT)


def test_decomposed_unicode_matches_composed_unicode() -> None:
    assert fingerprint(TEXT.replace("é", "é")) == fingerprint(TEXT)


def test_leading_whitespace_and_content_changes_count() -> None:
    assert fingerprint("  " + TEXT) != fingerprint(TEXT)
    assert fingerprint(TEXT + "More.\n") != fingerprint(TEXT)
