"""The gateway against recording upstreams and an in-memory Redis."""

import hashlib
import json
from datetime import timedelta

import fakeredis
import httpx
import pytest
from fastapi import Request
from redis.exceptions import ConnectionError as RedisDown

from askora.gateway.main import create_app
from askora.gateway.proxy import check_path
from askora.shared.errors import ApiError
from askora.shared.settings import GatewaySettings
from tests.conftest import TOKEN, HostRouter, serve

USER = {"_id": "a" * 24, "email": "person@example.com", "credits": 50}
XHR = {"X-Requested-With": "XMLHttpRequest"}


def settings(**overrides):
    values = {
        "internal_token": TOKEN,
        "redis_url": "redis://unused",
        "auth_service_url": "http://auth",
        "chat_service_url": "http://chat",
        "billing_service_url": "http://billing",
        "agent_service_url": "http://agent",
        "cookie_secure": True,
        "trust_proxy": True,
        "session_ttl": timedelta(hours=1),
        "rate_limit_login_per_min": 10,
        "rate_limit_api_per_min": 120,
        "rate_limit_agent_per_min": 20,
        "static_dir": "",
        "service_auth": "off",
        "log_level": "INFO",
    }
    return GatewaySettings(_env_file=None, **{**values, **overrides})


class Upstreams:
    def __init__(self):
        self.requests = []
        self.user_status = 200

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        body = await request.aread()
        self.requests.append((request, body))
        if request.url.host == "auth":
            if request.url.path == "/internal/login":
                if json.loads(body)["idToken"] == "bad":
                    return httpx.Response(401, json={"code": "invalid_token", "message": "no"})
                return httpx.Response(200, json={"user": USER})
            if self.user_status != 200:
                return httpx.Response(404, json={"code": "not_found", "message": "User not found."})
            return httpx.Response(200, json={"user": USER})
        if request.url.path == "/down":
            raise httpx.ConnectError("refused")
        if request.url.path == "/empty":
            return httpx.Response(204)

        async def body():
            yield b'{"ok": '
            yield b"true}"

        return httpx.Response(200, content=body(), headers={"X-Request-Id": "spoof", "Connection": "x"})

    @property
    def last(self):
        return self.requests[-1]


@pytest.fixture
def upstreams():
    return Upstreams()


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


@pytest.fixture
def make_client(upstreams, redis):
    def build(**overrides):
        transport = httpx.MockTransport(upstreams)
        router = HostRouter(dict.fromkeys(("auth", "chat", "billing", "agent"), transport))
        return serve(create_app(settings(**overrides), redis, router), base_url="https://test")

    return build


@pytest.fixture
async def client(make_client):
    async with make_client() as instance:
        yield instance


async def sign_in(client):
    response = await client.post("/api/auth/login", json={"idToken": "good"}, headers=XHR)
    assert response.status_code == 200, response.text
    return response


async def test_login_sets_hashed_session_and_rotates(client, redis):
    response = await sign_in(client)
    assert response.json() == {"user": USER}
    cookie = response.headers["set-cookie"]
    for flag in ("HttpOnly", "Path=/", "SameSite=lax", "Secure", "Max-Age=3600"):
        assert flag in cookie
    first = client.cookies["askora_session"]
    assert len(first) == 43
    keys = [k.decode() for k in await redis.keys("session:*")]
    assert keys == [f"session:{hashlib.sha256(first.encode()).hexdigest()}"]
    assert 0 < await redis.ttl(keys[0]) <= 3600

    await sign_in(client)
    assert client.cookies["askora_session"] != first
    assert len(await redis.keys("session:*")) == 1
    stale = await client.get("/api/me", headers={"Cookie": f"askora_session={first}"})
    assert stale.status_code == 401


@pytest.mark.parametrize(
    ("kwargs", "status", "code"),
    [
        ({"json": {"idToken": "good"}}, 403, "csrf"),
        ({"json": {}, "headers": XHR}, 400, "bad_request"),
        ({"json": {"idToken": None}, "headers": XHR}, 400, "bad_request"),
        ({"json": {"idToken": "x", "more": 1}, "headers": XHR}, 400, "bad_request"),
        ({"content": '{"idToken":"x"} {}', "headers": XHR}, 400, "bad_request"),
        ({"json": {"idToken": "bad"}, "headers": XHR}, 401, "invalid_token"),
        ({"json": {"idToken": "x" * 17000}, "headers": XHR}, 413, "too_large"),
    ],
)
async def test_login_rejections(client, kwargs, status, code):
    response = await client.post("/api/auth/login", **kwargs)
    assert (response.status_code, response.json()["code"]) == (status, code)


async def test_missing_and_expired_sessions_differ(client, redis):
    missing = await client.get("/api/me")
    assert (missing.status_code, missing.json()["code"]) == (401, "unauthorized")
    assert "set-cookie" not in missing.headers
    await sign_in(client)
    await redis.flushall()
    expired = await client.get("/api/me")
    assert (expired.status_code, expired.json()["code"]) == (401, "session_expired")
    assert "Max-Age=0" in expired.headers["set-cookie"] and "HttpOnly" in expired.headers["set-cookie"]


async def test_me_is_fresh_and_handles_a_deleted_account(client, upstreams):
    await sign_in(client)
    assert (await client.get("/api/me")).json() == {"user": USER}
    upstreams.user_status = 404
    gone = await client.get("/api/me")
    assert (gone.status_code, gone.json()["code"]) == (401, "unauthorized")
    assert "Max-Age=0" in gone.headers["set-cookie"]


async def test_logout_is_repeatable(client, redis):
    await sign_in(client)
    for _ in range(2):
        response = await client.post("/api/auth/logout", headers=XHR)
        assert (response.status_code, response.json()) == (200, {"success": True})
    assert await redis.keys("session:*") == []


async def test_proxy_replaces_spoofed_identity(client, upstreams):
    await sign_in(client)
    response = await client.post(
        "/api/chat/conversations?a=1&b=%20x",
        content=b'{"title": "raw  bytes"}',
        headers={
            **XHR,
            "X-User-Id": "someone-else",
            "X-User-Email": "x@y",
            "X-Internal-Token": "guess",
            "X-Request-Id": "mine",
            "Authorization": "Bearer stolen",
            "X-Forwarded-For": "1.2.3.4",
        },
    )
    assert response.status_code == 200
    request, body = upstreams.last
    assert request.url.host == "chat" and request.url.raw_path == b"/conversations?a=1&b=%20x"
    assert body == b'{"title": "raw  bytes"}'
    assert request.headers["x-user-id"] == USER["_id"]
    assert request.headers["x-internal-token"] == TOKEN
    for name in ("cookie", "authorization", "x-user-email", "x-forwarded-for"):
        assert name not in request.headers
    request_id = response.headers["x-request-id"]
    assert request_id not in ("mine", "spoof")
    assert request.headers["x-request-id"] == request_id
    assert response.headers.get_list("x-request-id") == [request_id]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("path", "host", "target"),
    [
        ("/api/billing/plans", "billing", "/plans"),
        ("/api/agent/openapi.json", "agent", "/openapi.json"),
        ("/api/files/u/c/f.pdf", "agent", "/files/u/c/f.pdf"),
        ("/api/chat/healthz", "chat", "/healthz"),
    ],
)
async def test_prefix_rewrites(client, upstreams, path, host, target):
    await sign_in(client)
    assert (await client.get(path)).status_code == 200
    assert (upstreams.last[0].url.host, upstreams.last[0].url.path) == (host, target)
    assert (await client.get(path)).json() == {"ok": True}


@pytest.mark.parametrize(
    "path",
    [
        b"/api/chat/internal/keepalive",
        b"/api/chat/INTERNAL/keepalive",
        b"/api/chat/%69nternal/keepalive",
        b"/api/files/a/../internal",
        b"/api/files/a/%2e%2e/b",
        b"/api/files/a%5cb",
        b"/api/files/a\\b",
        b"/api/unknown/x",
        b"/api/chat",
        b"/api/nope",
    ],
)
async def test_private_and_odd_paths_are_404(client, upstreams, path):
    await sign_in(client)
    before = len(upstreams.requests)
    response = await client.get(httpx.URL("https://test").copy_with(raw_path=path))
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert len(upstreams.requests) == before


@pytest.mark.parametrize(
    "path", [b"/api/files/./a", b"/api/files/../a", b"/api/files/a/.", b"/api/files/\xc3\xa9"]
)
def test_dot_segments_and_raw_bytes_are_404(path):
    # HTTP clients normalize these away, so check the rule on the raw path itself.
    with pytest.raises(ApiError) as error:
        check_path(Request({"type": "http", "path": path.decode("latin-1"), "raw_path": path, "headers": []}))
    assert error.value.status == 404


async def test_upstream_failures_and_empty_replies(client):
    await sign_in(client)
    down = await client.get("/api/chat/down")
    assert (down.status_code, down.json()["code"]) == (502, "upstream_unavailable")
    empty = await client.delete("/api/chat/empty", headers=XHR)
    assert (empty.status_code, empty.content) == (204, b"")


async def test_write_guards(client, upstreams):
    await sign_in(client)
    assert (await client.post("/api/chat/conversations")).status_code == 403
    big = b"x" * (1024 * 1024 + 1)
    declared = await client.post("/api/chat/conversations", content=big, headers=XHR)
    assert (declared.status_code, declared.json()["code"]) == (413, "too_large")

    async def chunks():
        for _ in range(17):
            yield b"x" * 65536

    counted = await client.post("/api/chat/conversations", content=chunks(), headers=XHR)
    assert counted.status_code == 413


async def test_webhook_needs_no_session_and_keeps_bytes(client, upstreams):
    raw = b'{ "event" : "x" }\n'
    response = await client.post("/api/billing/webhook", content=raw, headers={"X-Razorpay-Signature": "abc"})
    assert response.status_code == 200
    request, body = upstreams.last
    assert (request.url.path, body) == ("/webhook", raw)
    assert request.headers["x-razorpay-signature"] == "abc" and "x-user-id" not in request.headers
    huge = await client.post("/api/billing/webhook", content=b"x" * (256 * 1024 + 1))
    assert huge.status_code == 413


async def test_login_and_webhook_share_an_ip_window(make_client):
    async with make_client(rate_limit_login_per_min=3) as client:
        ip = {"X-Forwarded-For": "9.9.9.9, 5.5.5.5"}
        for _ in range(2):
            await client.post("/api/auth/login", json={"idToken": "good"}, headers={**XHR, **ip})
        assert (await client.post("/api/billing/webhook", content=b"{}", headers=ip)).status_code == 200
        limited = await client.post("/api/billing/webhook", content=b"{}", headers=ip)
        assert (limited.status_code, limited.json()["code"]) == (429, "rate_limited")
        assert 1 <= int(limited.headers["retry-after"]) <= 60
        # Only the last hop is ours; the client-supplied part does not matter.
        other = {"X-Forwarded-For": "5.5.5.5, 6.6.6.6"}
        assert (await client.post("/api/billing/webhook", content=b"{}", headers=other)).status_code == 200


async def test_user_windows(make_client):
    async with make_client(rate_limit_api_per_min=5, rate_limit_agent_per_min=2) as client:
        await sign_in(client)
        codes = [(await client.post("/api/agent/chat", headers=XHR)).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        assert [(await client.get("/api/chat/x")).status_code for _ in range(3)] == [200, 200, 429]


async def test_limiter_outage_allows_but_session_outage_fails(client, redis, monkeypatch):
    await sign_in(client)

    def broken(*args, **kwargs):
        raise RedisDown("down")

    monkeypatch.setattr(redis, "pipeline", broken)
    assert (await client.get("/api/chat/x")).status_code == 200
    monkeypatch.setattr(redis, "get", broken)
    failed = await client.get("/api/chat/x")
    assert (failed.status_code, failed.json()["code"]) == (500, "internal")
    monkeypatch.setattr(redis, "delete", broken)
    logout = await client.post("/api/auth/logout", headers=XHR)
    assert logout.status_code == 500 and "set-cookie" not in logout.headers


async def test_security_headers(client, make_client):
    response = await client.get("/healthz")
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "microphone=(self)" in response.headers["permissions-policy"]
    assert response.headers["strict-transport-security"] == "max-age=31536000"


async def test_single_page_app(make_client, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "app-123.js").write_text("js")
    (tmp_path / "icon.svg").write_text("<svg/>")
    async with make_client(static_dir=str(tmp_path), cookie_secure=False) as client:
        asset = await client.get("/assets/app-123.js")
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert (await client.get("/icon.svg")).headers["cache-control"] == "public, max-age=3600"
        for path in ("/", "/some/page", "/assets", "/index.html", "/%2e%2e/%2e%2e/secret"):
            page = await client.get(path)
            assert (page.text, page.headers["cache-control"]) == ("<html>app</html>", "no-cache")
        assert (await client.head("/")).status_code == 200
        miss = await client.get("/api/nope")
        assert miss.status_code == 404 and miss.json()["code"] == "not_found"
        assert "strict-transport-security" not in asset.headers
