"""Rate limits count requests per client address and scope (ADR-0028)."""

import pytest
from fastapi import Request
from pydantic import SecretStr, ValidationError

from base_langchain_rag.api.rate_limit import RateLimit, RateLimitExceededError, rate_limiter
from base_langchain_rag.settings import ApiSettings


def _request(client: tuple[str, int] | None) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "client": client})


async def test_each_client_address_has_its_own_window() -> None:
    limit = RateLimit("api", "1/minute", rate_limiter())

    await limit(_request(("10.0.0.1", 1000)))
    await limit(_request(("10.0.0.2", 1000)))
    with pytest.raises(RateLimitExceededError) as raised:
        await limit(_request(("10.0.0.1", 2000)))

    assert 1 <= raised.value.retry_after <= 60


async def test_scopes_sharing_a_limiter_count_separately() -> None:
    limiter = rate_limiter()
    api, uploads = RateLimit("api", "1/minute", limiter), RateLimit("uploads", "1/minute", limiter)

    await api(_request(("10.0.0.1", 1000)))
    await uploads(_request(("10.0.0.1", 1000)))


async def test_requests_without_a_client_address_share_one_window() -> None:
    limit = RateLimit("api", "1/minute", rate_limiter())

    await limit(_request(None))
    with pytest.raises(RateLimitExceededError):
        await limit(_request(None))


def test_the_settings_accept_only_rate_limit_notation() -> None:
    secret = SecretStr("x")

    settings = ApiSettings(
        postgres_password=secret,
        rabbitmq_password=secret,
        google_api_key=secret,
        rate_limit_api="10 per second",
    )

    assert (settings.rate_limit_api, settings.rate_limit_uploads) == ("10 per second", "30/minute")
    with pytest.raises(ValidationError, match="not a rate limit such as '30/minute'"):
        ApiSettings(
            postgres_password=secret,
            rabbitmq_password=secret,
            google_api_key=secret,
            rate_limit_uploads="often",
        )
