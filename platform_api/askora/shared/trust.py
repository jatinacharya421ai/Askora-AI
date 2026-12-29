"""Service-to-service trust: the shared token, trusted identity and Cloud Run IAM."""

import base64
import hmac
import json
import time
from typing import Annotated

import httpx
from fastapi import Depends, Header

from .errors import error_response, unauthorized

INTERNAL_TOKEN_HEADER = "x-internal-token"  # noqa: S105 - header name
USER_ID_HEADER = "x-user-id"
METADATA_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
REFRESH_MARGIN_SECONDS = 300


class InternalTokenMiddleware:
    """Refuses every path except health unless the shared token matches."""

    def __init__(self, app, exempt: frozenset[str] = frozenset({"/healthz"})):
        self.app = app
        self.exempt = exempt

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in self.exempt:
            return await self.app(scope, receive, send)
        expected = scope["app"].state.settings.internal_token.encode()
        supplied = dict(scope["headers"]).get(INTERNAL_TOKEN_HEADER.encode(), b"")
        if not hmac.compare_digest(supplied, expected):
            error = unauthorized("This service is private.")
            return await error_response(error)(scope, receive, send)
        await self.app(scope, receive, send)


async def _trusted_user(x_user_id: Annotated[str, Header()] = "") -> str:
    if not x_user_id:
        raise unauthorized()
    return x_user_id


TrustedUser = Annotated[str, Depends(_trusted_user)]


class NoIdentity:
    async def headers(self, audience: str) -> dict[str, str]:
        return {}


class GoogleIdentity:
    """ID tokens from the metadata server, cached per receiving service."""

    def __init__(self, http: httpx.AsyncClient):
        self._http = http
        self._cache: dict[str, tuple[str, float]] = {}

    async def headers(self, audience: str) -> dict[str, str]:
        token, expires = self._cache.get(audience, ("", 0.0))
        if expires - REFRESH_MARGIN_SECONDS <= time.time():
            response = await self._http.get(
                METADATA_URL, params={"audience": audience}, headers={"Metadata-Flavor": "Google"}, timeout=10
            )
            response.raise_for_status()
            token = response.text.strip()
            self._cache[audience] = (token, _expiry(token))
        return {"Authorization": f"Bearer {token}"}


def _expiry(token: str) -> float:
    payload = token.split(".")[1]
    return float(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"])


def service_identity(mode: str, http: httpx.AsyncClient) -> NoIdentity | GoogleIdentity:
    return GoogleIdentity(http) if mode == "google" else NoIdentity()
