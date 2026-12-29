"""Per-specialist minute windows and the shared daily budget."""

import time
from collections.abc import Callable
from datetime import UTC, datetime

from redis.asyncio import Redis

from .costs import per_minute
from .errors import AgentError

MINUTE_TTL = 61
DAY_TTL = 26 * 3600


class Limiter:
    def __init__(self, redis: Redis, daily_cap: int, now: Callable[[], float] = time.time):
        self._redis = redis
        self._daily_cap = daily_cap
        self._now = now

    async def check(self, name: str, user_id: str) -> None:
        now = self._now()
        if await self._hit(f"agent-rl:{name}:{user_id}:{int(now // 60)}", MINUTE_TTL) > per_minute(name):
            raise AgentError(
                429,
                "rate_limited",
                "Slow down a little",
                "You are sending these too fast. Try again in a minute.",
            )
        day = datetime.fromtimestamp(now, UTC).strftime("%Y%m%d")
        if await self._hit(f"daily-budget:{day}", DAY_TTL) > self._daily_cap:
            raise AgentError(
                503,
                "daily_cap",
                "Daily limit reached",
                "Askora AI has reached its limit for today. Try tomorrow.",
            )

    async def _hit(self, key: str, ttl: int) -> int:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, ttl)
            count, _ = await pipe.execute()
        return count
