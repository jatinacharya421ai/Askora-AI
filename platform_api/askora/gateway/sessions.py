"""Opaque browser sessions. Redis holds only the hash of each token."""

import hashlib
import logging
import secrets
from datetime import timedelta

from fastapi import Response
from redis.asyncio import Redis
from redis.exceptions import RedisError

from askora.shared.errors import ApiError, internal, unauthorized

COOKIE = "askora_session"
MAX_TOKEN_LENGTH = 128
log = logging.getLogger("askora.gateway.sessions")


def _key(token: str) -> str:
    return f"session:{hashlib.sha256(token.encode()).hexdigest()}"


class Sessions:
    def __init__(self, redis: Redis, ttl: timedelta, secure: bool):
        self._redis = redis
        self._ttl = int(ttl.total_seconds())
        self._secure = secure

    async def create(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        try:
            await self._redis.set(_key(token), user_id, ex=self._ttl)
        except RedisError as exc:
            raise self._outage(exc) from exc
        return token

    async def resolve(self, token: str | None) -> str:
        """Return the user ID. Reading never extends the fixed lifetime."""
        if not token:
            raise unauthorized()
        user_id = None
        if len(token) <= MAX_TOKEN_LENGTH:
            try:
                user_id = await self._redis.get(_key(token))
            except RedisError as exc:
                raise self._outage(exc) from exc
        if not user_id:
            raise ApiError(
                401,
                "session_expired",
                "Your session has expired. Please sign in again.",
                headers=self.expired_cookie_header(),
            )
        return user_id.decode() if isinstance(user_id, bytes) else user_id

    async def revoke(self, token: str | None) -> None:
        if not token or len(token) > MAX_TOKEN_LENGTH:
            return
        try:
            await self._redis.delete(_key(token))
        except RedisError as exc:
            raise self._outage(exc) from exc

    def set_cookie(self, response: Response, token: str) -> None:
        response.set_cookie(COOKIE, token, max_age=self._ttl, **self._flags())

    def clear_cookie(self, response: Response) -> None:
        response.delete_cookie(COOKIE, **self._flags())

    def expired_cookie_header(self) -> dict[str, str]:
        response = Response()
        self.clear_cookie(response)
        return {"Set-Cookie": response.headers["set-cookie"]}

    def _flags(self) -> dict:
        return {"path": "/", "httponly": True, "samesite": "lax", "secure": self._secure}

    @staticmethod
    def _outage(exc: Exception) -> ApiError:
        log.error("session store failed: %s", type(exc).__name__)
        return internal()
