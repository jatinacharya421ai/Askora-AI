"""The only public surface: sign-in, the webhook exception and guarded proxying."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import StrictStr

from askora.shared.clients import ServiceClient
from askora.shared.errors import ApiError, bad_request, internal, not_found, unauthorized
from askora.shared.http import WireModel, json_body, read_body

from .limits import client_ip
from .proxy import check_path, forward
from .sessions import COOKIE

router = APIRouter()
log = logging.getLogger("askora.gateway")
KIB = 1024
MIB = 1024 * 1024
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ALL_METHODS = ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]


class LoginIn(WireModel):
    id_token: StrictStr = ""


def require_xhr(request: Request) -> None:
    """A custom header cannot be sent cross-site without a CORS approval we never give."""
    if request.method not in SAFE_METHODS and request.headers.get("x-requested-with") != "XMLHttpRequest":
        raise ApiError(403, "csrf", "This request was blocked for your security.")


async def _login_window(request: Request) -> None:
    state = request.app.state
    ip = client_ip(request, state.settings.trust_proxy)
    await state.limiter.check("login", ip, state.settings.rate_limit_login_per_min)


async def _signed_in(request: Request) -> str:
    state = request.app.state
    user_id = await state.sessions.resolve(request.cookies.get(COOKIE))
    await state.limiter.check("api", user_id, state.settings.rate_limit_api_per_min)
    return user_id


@router.post("/api/auth/login", dependencies=[Depends(require_xhr), Depends(_login_window)])
async def login(request: Request, body: Annotated[LoginIn, Depends(json_body(LoginIn, 16 * KIB))]):
    if not body.id_token:
        raise bad_request("idToken is required.")
    state = request.app.state
    account = await state.auth.call("POST", "/internal/login", json={"idToken": body.id_token})
    user_id = ((account or {}).get("user") or {}).get("_id")
    if not user_id:
        log.error("login reply had no user")
        raise internal()
    try:
        await state.sessions.revoke(request.cookies.get(COOKIE))
    except ApiError:
        log.warning("previous session could not be revoked")
    response = JSONResponse({"user": account["user"]})
    state.sessions.set_cookie(response, await state.sessions.create(user_id))
    return response


@router.post("/api/auth/logout", dependencies=[Depends(require_xhr)])
async def logout(request: Request):
    await read_body(request, KIB)
    sessions = request.app.state.sessions
    await sessions.revoke(request.cookies.get(COOKIE))
    response = JSONResponse({"success": True})
    sessions.clear_cookie(response)
    return response


@router.get("/api/me")
async def me(request: Request, user_id: Annotated[str, Depends(_signed_in)]):
    state = request.app.state
    try:
        account = await state.auth.call("GET", f"/internal/users/{user_id}")
    except ApiError as exc:
        if exc.status == 404:
            raise unauthorized(headers=state.sessions.expired_cookie_header()) from None
        raise
    return {"user": account["user"]}


@router.post("/api/billing/webhook", dependencies=[Depends(_login_window)])
async def webhook(request: Request):
    # No session or browser header: the provider signs the raw body instead.
    return await forward(request, request.app.state.billing, b"/webhook", user_id=None, limit=256 * KIB)


def _upstream(request: Request, path: bytes) -> tuple[ServiceClient, bytes, int]:
    state = request.app.state
    routes = {
        b"chat": (state.chat, b"", MIB),
        b"billing": (state.billing, b"", MIB),
        b"agent": (state.agent, b"", 25 * MIB),
        b"files": (state.agent, b"/files", MIB),
    }
    prefix, _, rest = path.removeprefix(b"/api/").partition(b"/")
    if prefix not in routes or not rest:
        raise not_found()
    client, base, limit = routes[prefix]
    return client, base + b"/" + rest, limit


@router.api_route("/api/{path:path}", methods=ALL_METHODS)
async def proxy(request: Request):
    raw_path = check_path(request)
    upstream, target, limit = _upstream(request, raw_path)
    require_xhr(request)
    user_id = await _signed_in(request)
    if raw_path.startswith(b"/api/agent/"):
        state = request.app.state
        await state.limiter.check("agent", user_id, state.settings.rate_limit_agent_per_min)
    return await forward(request, upstream, target, user_id=user_id, limit=limit)


@router.api_route("/{path:path}", methods=["GET", "HEAD"])
async def site(request: Request, path: str):
    static = request.app.state.static
    if static is None or path.split("/", 1)[0].lower() == "api":
        raise not_found()
    return static.response(path)
