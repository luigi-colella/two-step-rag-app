"""Fingerprint of a Document's text, which identifies Duplicates (ADR-0012)."""

import hashlib
import unicodedata

FINGERPRINT_VERSION = 1
"""Version of the normalization rules below; stored with every Fingerprint."""


def fingerprint(text: str) -> str:
    """SHA-256 (hex) of the text after normalizing BOM, line endings, trailing blanks and NFC."""
    text = text.removeprefix("﻿").replace("\r\n", "\n")
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode()).hexdigest()
