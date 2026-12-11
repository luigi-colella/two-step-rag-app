"""FM-04: a file containing NUL bytes is rejected as binary data."""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings


async def test_a_file_with_nul_bytes_is_rejected(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await upload(client, "image.md", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

    assert response.status_code == 422
    assert response.json()["code"] == "binary"
    assert response.json()["message"] == "File contains binary data"
