"""The OpenAPI document that the frontend's API client is generated from (ADR-0022)."""

import json
import runpy
import sys
import warnings
from pathlib import Path

import pytest

from base_langchain_rag.api.openapi import main, openapi_document, write_openapi_document


def test_operations_are_named_after_their_route_functions() -> None:
    document = openapi_document()

    operations = {
        f"{method.upper()} {path}": operation["operationId"]
        for path, methods in document["paths"].items()
        for method, operation in methods.items()
    }
    assert operations["GET /api/documents"] == "list_documents"
    assert operations["POST /api/documents/{document_id}/replace"] == "replace_document"
    assert operations["POST /api/pending-uploads/{pending_upload_id}/confirm"] == (
        "confirm_pending_upload"
    )


def test_the_document_is_written_as_indented_json_with_unix_line_endings(tmp_path: Path) -> None:
    path = tmp_path / "openapi.json"

    write_openapi_document(path)

    data = path.read_bytes()
    assert b"\r\n" not in data
    assert data.endswith(b"}\n")
    assert json.loads(data) == openapi_document()
    assert data.startswith(b'{\n  "openapi"')


def test_the_module_writes_the_document_to_the_path_it_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "openapi.json"
    monkeypatch.setattr(sys, "argv", ["openapi", str(path)])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the module is already imported
        runpy.run_module("base_langchain_rag.api.openapi", run_name="__main__")

    assert json.loads(path.read_text(encoding="utf-8"))["info"]["title"] == "base-langchain-rag"


def test_the_module_needs_exactly_one_path() -> None:
    with pytest.raises(SystemExit, match=r"usage: python -m base_langchain_rag.api.openapi PATH"):
        main([])
