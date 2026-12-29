"""Fixed one-minute windows in Redis. A limiter outage lets requests through."""

import logging
import math
import time
from collections.abc import Callable

from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from askora.shared.errors import ApiError

WINDOW_SECONDS = 60
KEY_TTL_SECONDS = 61
log = logging.getLogger("askora.gateway.limits")


class RateLimiter:
    def __init__(self, redis: Redis, now: Callable[[], float] = time.time):
        self._redis = redis
        self._now = now

    async def check(self, bucket: str, subject: str, limit: int) -> None:
        now = self._now()
        window = int(now) // WINDOW_SECONDS * WINDOW_SECONDS
        key = f"rl:{bucket}:{subject}:{window}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, KEY_TTL_SECONDS)
                count, _ = await pipe.execute()
        except RedisError as exc:
            log.error("rate limiter unavailable, allowing request: %s", type(exc).__name__)
            return
        if count > limit:
            retry_after = max(1, math.ceil(window + WINDOW_SECONDS - now))
            raise ApiError(
                429,
                "rate_limited",
                f"Too many requests. Try again in {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )


def client_ip(request: Request, trust_proxy: bool) -> str:
    """The TCP peer, or the address our own proxy appended last."""
    if trust_proxy:
        forwarded = request.headers.getlist("x-forwarded-for")
        last = ",".join(forwarded).rsplit(",", 1)[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"
