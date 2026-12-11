"""FM-02: a file larger than 5 MB is rejected."""

from fakes import library_api, upload

from base_langchain_rag.library.validation import MAX_FILE_BYTES
from base_langchain_rag.settings import DatabaseSettings


async def test_a_file_over_5_mb_is_rejected(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        too_large = await upload(client, "big.md", b"a" * (MAX_FILE_BYTES + 1))
        at_limit = await upload(client, "limit.md", b"a" * MAX_FILE_BYTES)

    assert too_large.status_code == 413
    assert too_large.json()["code"] == "too_large"
    assert too_large.json()["message"] == "File exceeds 5 MB"
    assert at_limit.status_code == 201
    assert at_limit.json()["size_bytes"] == MAX_FILE_BYTES
