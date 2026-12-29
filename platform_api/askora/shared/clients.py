"""Typed HTTP calls to the other private services."""

import logging
from typing import Any

import httpx

from .errors import ApiError, internal
from .http import REQUEST_ID_HEADER, request_id_var
from .trust import INTERNAL_TOKEN_HEADER, USER_ID_HEADER, GoogleIdentity, NoIdentity

log = logging.getLogger("askora.clients")


class ServiceClient:
    def __init__(
        self,
        base_url: str,
        http: httpx.AsyncClient,
        token: str,
        identity: NoIdentity | GoogleIdentity,
    ):
        self.base_url = base_url
        self.http = http
        self._token = token
        self._identity = identity

    async def trusted_headers(self, user_id: str | None = None) -> dict[str, str]:
        headers = {INTERNAL_TOKEN_HEADER: self._token, REQUEST_ID_HEADER: request_id_var.get()}
        headers.update(await self._identity.headers(self.base_url))
        if user_id:
            headers[USER_ID_HEADER] = user_id
        return headers

    async def call(self, method: str, path: str, *, json: Any = None, timeout: float = 15) -> Any:
        """Return decoded JSON. Typed upstream errors pass through, the rest become 500."""
        try:
            response = await self.http.request(
                method, self.base_url + path, json=json, headers=await self.trusted_headers(), timeout=timeout
            )
        except httpx.HTTPError as exc:
            log.error("service call failed: %s %s: %s", method, path, type(exc).__name__)
            raise internal() from exc
        if response.is_success:
            return response.json() if response.content else None
        raise _typed_error(response)


def _typed_error(response: httpx.Response) -> ApiError:
    try:
        body = response.json()
        return ApiError(response.status_code, body["code"], body["message"], body.get("title"))
    except (ValueError, KeyError, TypeError):
        log.error("untyped upstream error: %s", response.status_code)
        return internal()
