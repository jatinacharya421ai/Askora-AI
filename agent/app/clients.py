"""Private calls to the auth and chat services."""

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from .errors import AgentError, internal
from .gcp import MetadataTokens
from .logs import request_id_var

log = logging.getLogger("app.clients")


class ServiceClient:
    def __init__(self, base_url: str, http: httpx.AsyncClient, token: str, tokens: MetadataTokens | None):
        self._base_url = base_url
        self._http = http
        self._token = token
        self._tokens = tokens

    async def call(self, method: str, path: str, *, json: Any = None, params: dict | None = None) -> Any:
        headers = {"X-Internal-Token": self._token, "X-Request-Id": request_id_var.get()}
        try:
            if self._tokens:
                headers["Authorization"] = f"Bearer {await self._tokens.id_token(self._base_url)}"
            response = await self._http.request(
                method, self._base_url + path, json=json, params=params, headers=headers
            )
        except httpx.HTTPError as exc:
            log.error("service call failed: %s %s", method, type(exc).__name__)
            raise internal() from exc
        if response.is_success:
            return response.json() if response.content else None
        try:
            body = response.json()
            code, message = str(body["code"]), str(body["message"])
        except (ValueError, KeyError, TypeError):
            log.error("untyped upstream error: %s", response.status_code)
            raise internal() from None
        if response.status_code >= 500:
            raise internal()
        raise AgentError(response.status_code, code, body.get("title") or "Request failed", message)


@dataclass(frozen=True)
class Reservation:
    id: str
    credits: int


class AuthClient:
    def __init__(self, service: ServiceClient):
        self._service = service

    async def reserve(self, user_id: str, amount: int, reason: str) -> Reservation:
        body = {"userId": user_id, "amount": amount, "reason": reason}
        reply = await self._service.call("POST", "/internal/credits/reserve", json=body)
        return Reservation(reply["reservationId"], reply["credits"])

    async def balance(self, user_id: str) -> int:
        reply = await self._service.call("GET", f"/internal/users/{user_id}")
        return reply["user"]["credits"]

    async def commit(self, reservation_id: str) -> None:
        await self._service.call("POST", f"/internal/credits/{reservation_id}/commit")

    async def refund(self, reservation_id: str) -> int:
        reply = await self._service.call("POST", f"/internal/credits/{reservation_id}/refund")
        return reply["credits"]


class ChatClient:
    def __init__(self, service: ServiceClient):
        self._service = service

    async def conversation(self, user_id: str, conversation_id: str) -> dict:
        return await self._service.call("GET", self._path(user_id, conversation_id) + "/")

    async def recent(self, user_id: str, conversation_id: str, limit: int) -> list[dict]:
        path = self._path(user_id, conversation_id) + "/messages"
        return await self._service.call("GET", path, params={"limit": limit})

    async def append(self, user_id: str, conversation_id: str, messages: list[dict]) -> list[dict]:
        path = self._path(user_id, conversation_id) + "/messages"
        return await self._service.call("POST", path, json={"messages": messages})

    async def add_document(self, user_id: str, conversation_id: str, document: dict) -> None:
        await self._service.call("POST", self._path(user_id, conversation_id) + "/documents", json=document)

    async def ping(self) -> None:
        await self._service.call("GET", "/internal/keepalive")

    @staticmethod
    def _path(user_id: str, conversation_id: str) -> str:
        return f"/internal/users/{user_id}/conversations/{conversation_id}"
