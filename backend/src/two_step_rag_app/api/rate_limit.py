"""Per-IP rate limits (ADR-0028): a moving window kept in the api process's memory.

The client address is the peer of the connection, or the address that Caddy puts in
`X-Forwarded-For` when uvicorn trusts the peer (`FORWARDED_ALLOW_IPS`).
"""

import math
import time

from fastapi import Request
from limits import parse
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import MovingWindowRateLimiter


class RateLimitExceededError(Exception):
    """The client sent too many requests; it may try again after `retry_after` seconds."""

    def __init__(self, retry_after: int) -> None:
        """Keep the number of seconds until the window has room again."""
        super().__init__(f"rate limit exceeded, retry after {retry_after} s")
        self.retry_after = retry_after


def rate_limiter() -> MovingWindowRateLimiter:
    """Return a limiter whose counters live in this process."""
    return MovingWindowRateLimiter(MemoryStorage())


class RateLimit:
    """A FastAPI dependency that counts the requests of each client address in one scope."""

    def __init__(self, scope: str, limit: str, limiter: MovingWindowRateLimiter) -> None:
        """Allow `limit` (such as `30/minute`) requests per client address in `scope`."""
        self._scope = scope
        self._item = parse(limit)
        self._limiter = limiter

    async def __call__(self, request: Request) -> None:
        """Count the request; raise `RateLimitExceededError` when the limit is reached."""
        client = request.client.host if request.client is not None else "unknown"
        if await self._limiter.hit(self._item, self._scope, client):
            return
        window = await self._limiter.get_window_stats(self._item, self._scope, client)
        raise RateLimitExceededError(retry_after=max(1, math.ceil(window.reset_time - time.time())))
