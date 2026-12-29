"""Streaming reverse proxy to the private services."""

import logging

import httpx
from fastapi import Request, Response
from starlette.requests import ClientDisconnect

from askora.shared.clients import ServiceClient
from askora.shared.errors import ApiError, not_found, too_large
from askora.shared.http import ManagedStreamingResponse, declared_length, limited_stream

log = logging.getLogger("askora.gateway.proxy")
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
# Everything a browser could use to claim an identity it does not have.
UNTRUSTED = frozenset({"host", "cookie", "authorization", "x-internal-token", "x-request-id"})
UNTRUSTED_PREFIXES = ("x-user-", "x-serverless-", "x-forwarded-")
# The longest quiet period allowed between two chunks of an upstream reply.
TIMEOUT = httpx.Timeout(connect=5, read=300, write=60, pool=10)


def check_path(request: Request) -> bytes:
    """Return the raw path, or 404 for anything that could reach a private route.

    Proxied paths are plain ASCII by construction, so an escape is never needed."""
    raw: bytes = request.scope.get("raw_path") or request.scope["path"].encode()
    raw = raw.split(b"?", 1)[0]
    if b"%" in raw or b"\\" in raw or not raw.isascii():
        raise not_found()
    if any(segment.lower() in (b"internal", b".", b"..") for segment in raw.split(b"/")):
        raise not_found()
    return raw


def _forward_headers(request: Request) -> list[tuple[bytes, bytes]]:
    dropped = HOP_BY_HOP | UNTRUSTED
    for value in request.headers.getlist("connection"):
        dropped |= {name.strip().lower() for name in value.split(",")}
    headers = []
    for name, value in request.headers.raw:
        lower = name.decode("latin-1").lower()
        if lower not in dropped and not lower.startswith(UNTRUSTED_PREFIXES):
            headers.append((name, value))
    if "accept-encoding" not in request.headers:
        headers.append((b"accept-encoding", b"identity"))
    return headers


async def forward(
    request: Request, upstream: ServiceClient, path: bytes, *, user_id: str | None, limit: int
) -> Response:
    if declared_length(request) > limit:
        raise too_large()
    headers = httpx.Headers(_forward_headers(request))
    headers.update(await upstream.trusted_headers(user_id))
    has_body = declared_length(request) > 0 or "transfer-encoding" in request.headers
    query = request.scope.get("query_string", b"")
    outgoing = upstream.http.build_request(
        request.method,
        httpx.URL(upstream.base_url).copy_with(raw_path=path + (b"?" + query if query else b"")),
        headers=headers,
        content=limited_stream(request, limit) if has_body else None,
        timeout=TIMEOUT,
    )
    try:
        reply = await upstream.http.send(outgoing, stream=True)
    except httpx.HTTPError as exc:
        log.error("upstream unavailable: %s", type(exc).__name__)
        raise ApiError(
            502, "upstream_unavailable", "This service is temporarily unavailable. Please try again."
        ) from exc
    except ClientDisconnect:
        return Response(status_code=499)

    response = ManagedStreamingResponse(
        reply.aiter_raw(), status_code=reply.status_code, on_close=reply.aclose
    )
    response.raw_headers = [
        (name.lower(), value)
        for name, value in reply.headers.raw
        if name.decode("latin-1").lower() not in HOP_BY_HOP | {"x-request-id", "server", "date"}
    ]
    return response
