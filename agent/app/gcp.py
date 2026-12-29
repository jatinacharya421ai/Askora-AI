"""Google metadata-server credentials for Cloud Run."""

import base64
import json
import time

import httpx

METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default"
REFRESH_MARGIN_SECONDS = 300


class MetadataTokens:
    """Caches ID tokens per receiving service, and one OAuth token for storage."""

    def __init__(self, http: httpx.AsyncClient):
        self._http = http
        self._cache: dict[str, tuple[str, float]] = {}

    async def id_token(self, audience: str) -> str:
        if (cached := self._fresh(audience)) is not None:
            return cached
        response = await self._get("/identity", {"audience": audience})
        token = response.text.strip()
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self._cache[audience] = (token, float(claims["exp"]))
        return token

    async def access_token(self) -> str:
        if (cached := self._fresh("oauth")) is not None:
            return cached
        body = (await self._get("/token", {})).json()
        self._cache["oauth"] = (body["access_token"], time.time() + body["expires_in"])
        return body["access_token"]

    def _fresh(self, key: str) -> str | None:
        token, expires = self._cache.get(key, ("", 0.0))
        return token if expires - REFRESH_MARGIN_SECONDS > time.time() else None

    async def _get(self, path: str, params: dict[str, str]) -> httpx.Response:
        response = await self._http.get(
            METADATA + path, params=params, headers={"Metadata-Flavor": "Google"}, timeout=10
        )
        response.raise_for_status()
        return response
