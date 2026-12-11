"""FM-31: a client address over its rate limit gets HTTP 429 with a clear message."""

from fakes import library_api, upload

from base_langchain_rag.settings import DatabaseSettings


async def test_requests_over_the_api_limit_are_refused(database: DatabaseSettings) -> None:
    async with library_api(database, rate_limit_api="2/minute") as client:
        allowed = [await client.get("/api/documents") for _ in range(2)]
        refused = await client.get("/api/documents")
        health = await client.get("/healthz")

    assert [response.status_code for response in allowed] == [200, 200]
    assert refused.status_code == 429
    assert refused.json()["code"] == "rate_limited"
    assert refused.json()["message"].startswith("Too many requests. Please wait ")
    assert refused.json()["message"].endswith(" and try again.")
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert health.status_code == 200, "health checks are not rate limited"


async def test_uploads_have_their_own_lower_limit(database: DatabaseSettings) -> None:
    async with library_api(database, rate_limit_uploads="1/minute") as client:
        first = await upload(client, "one.md", "# One\n")
        second = await upload(client, "two.md", "# Two\n")
        listing = await client.get("/api/documents")

    assert first.status_code == 201
    assert second.status_code == 429
    assert listing.status_code == 200
