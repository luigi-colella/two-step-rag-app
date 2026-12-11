"""FM-03: an empty file, or one with only a BOM and whitespace, is rejected."""

import pytest
from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings


@pytest.mark.parametrize("content", [b"", b" \r\n\t\n", b"\xef\xbb\xbf", b"\xef\xbb\xbf  \n"])
async def test_an_empty_file_is_rejected(database: DatabaseSettings, content: bytes) -> None:
    async with library_api(database) as client:
        response = await upload(client, "empty.md", content)

    assert response.status_code == 422
    assert response.json()["code"] == "empty"
    assert response.json()["message"] == "File is empty"
