"""FM-05: a file that is not valid UTF-8 is rejected."""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings


async def test_a_latin1_file_is_rejected(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await upload(client, "notes.md", "# Café\n".encode("latin-1"))

    assert response.status_code == 422
    assert response.json()["code"] == "not_utf8"
    assert response.json()["message"] == "File is not UTF-8 encoded"


async def test_a_utf8_file_with_a_bom_is_accepted(database: DatabaseSettings) -> None:
    async with library_api(database) as client:
        response = await upload(client, "notes.md", "﻿# Café\n".encode())
        document = await client.get(f"/api/documents/{response.json()['id']}")

    assert response.status_code == 201
    assert document.json()["content"] == "# Café\n"
