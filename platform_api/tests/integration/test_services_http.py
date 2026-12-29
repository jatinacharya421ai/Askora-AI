"""Auth, chat and billing over HTTP, wired together in process."""

import asyncio
import hashlib
import hmac
import json

import httpx
import pytest

from askora.auth.firebase import Identity, InvalidToken
from askora.auth.main import create_app as create_auth
from askora.billing.main import create_app as create_billing
from askora.chat.main import create_app as create_chat
from askora.shared.settings import AuthSettings, BillingSettings, ChatSettings
from tests.conftest import TOKEN, HostRouter, serve

pytestmark = pytest.mark.integration
INTERNAL = {"X-Internal-Token": TOKEN}
WEBHOOK_SECRET = "hook"


class Verifier:
    async def verify(self, token):
        if not token.startswith("uid:"):
            raise InvalidToken("no")
        return Identity(token[4:], f"{token[4:]}@example.com", "Name", "", "google.com")


@pytest.fixture
async def auth_app(clean_url):
    settings = AuthSettings(
        _env_file=None, internal_token=TOKEN, database_url=clean_url, firebase_project_id="p",
        starting_credits=50,
    )  # fmt: skip
    app = create_auth(settings, Verifier())
    async with serve(app, INTERNAL) as client:
        app.test_client = client
        yield app


@pytest.fixture
def auth(auth_app):
    return auth_app.test_client


@pytest.fixture
async def user_id(auth):
    response = await auth.post("/internal/login", json={"idToken": "uid:one"})
    return response.json()["user"]["_id"]


@pytest.fixture
async def other_id(auth):
    return (await auth.post("/internal/login", json={"idToken": "uid:two"})).json()["user"]["_id"]


@pytest.fixture
def agent():
    state = {"calls": [], "fail": False}

    async def handler(request):
        state["calls"].append((request.method, request.url.path, dict(request.headers)))
        if state["fail"]:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(204)

    state["transport"] = httpx.MockTransport(handler)
    return state


@pytest.fixture
async def chat(clean_url, agent):
    settings = ChatSettings(
        _env_file=None, internal_token=TOKEN, database_url=clean_url, agent_service_url="http://agent"
    )
    async with serve(create_chat(settings, HostRouter({"agent": agent["transport"]})), INTERNAL) as client:
        yield client


@pytest.fixture
def razorpay():
    """`payment` changes what Razorpay reports about any payment."""
    state = {"orders": [], "status": 200, "payment": {}, "captures": 0, "lookups": 0}

    async def handler(request):
        if "/payments/" in request.url.path:
            state["lookups"] += 1
            if state["status"] != 200:
                return httpx.Response(state["status"], json={"error": "x"})
            capturing = request.url.path.endswith("/capture")
            state["captures"] += capturing
            if capturing:
                state["payment"]["status"] = state.get("after_capture", "captured")
            placed = state["orders"][-1][0]
            details = {"order_id": f"order_{len(state['orders'])}", "amount": placed["amount"]}
            return httpx.Response(
                200, json={**details, "currency": "INR", "status": "captured", **state["payment"]}
            )
        body = json.loads(await request.aread())
        state["orders"].append((body, request.headers["authorization"]))
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"error": "x"})
        order = {"id": f"order_{len(state['orders'])}", "amount": body["amount"], "currency": "INR"}
        return httpx.Response(200, json=order)

    state["transport"] = httpx.MockTransport(handler)
    return state


@pytest.fixture
def grants(auth_app):
    """The real auth app, with a switch that breaks the grant call."""

    class Flaky(httpx.AsyncBaseTransport):
        down = False

        async def handle_async_request(self, request):
            if self.down:
                raise httpx.ConnectError("down")
            return await httpx.ASGITransport(app=auth_app).handle_async_request(request)

    return Flaky()


@pytest.fixture
def make_billing(clean_url, razorpay, grants):
    def build(secret=WEBHOOK_SECRET, key_id="rzp_test_key", key_secret="key-secret"):
        settings = BillingSettings(
            _env_file=None, internal_token=TOKEN, database_url=clean_url, auth_service_url="http://auth",
            razorpay_key_id=key_id, razorpay_key_secret=key_secret, razorpay_webhook_secret=secret,
        )  # fmt: skip
        router = HostRouter({"auth": grants, "api.razorpay.com": razorpay["transport"]})
        return serve(create_billing(settings, router), INTERNAL)

    return build


@pytest.fixture
async def billing(make_billing):
    async with make_billing() as client:
        yield client


def as_user(user_id):
    return {"X-User-Id": user_id}


async def test_private_services_need_the_token(auth, chat, billing):
    for client in (auth, chat, billing):
        assert (await client.get("/healthz", headers={"X-Internal-Token": ""})).json() == {"status": "ok"}
        for path in ("/internal/users/x", "/plans", "/openapi.json", "/anything"):
            for token in ("", "wrong"):
                denied = await client.get(path, headers={"X-Internal-Token": token})
                assert (denied.status_code, denied.json()["code"]) == (401, "unauthorized")
        assert (await client.get("/openapi.json")).status_code == 404


async def test_account_contract(auth, user_id):
    user = (await auth.get(f"/internal/users/{user_id}")).json()["user"]
    assert set(user) == {
        "_id", "email", "name", "avatar", "provider", "plan", "credits", "totalCredits",
        "createdAt", "updatedAt",
    }  # fmt: skip
    assert user["createdAt"].endswith("Z") and (user["credits"], user["plan"]) == (50, "free")
    assert (await auth.get("/internal/users/unknown")).status_code == 404
    assert (await auth.post("/internal/login", json={"idToken": ""})).status_code == 400
    bad = await auth.post("/internal/login", json={"idToken": "nope"})
    assert (bad.status_code, bad.json()["code"]) == (401, "invalid_token")


async def test_credit_contract(auth, user_id):
    reserve = "/internal/credits/reserve"
    for body in (
        {}, {"userId": user_id}, {"userId": user_id, "amount": 0}, {"userId": user_id, "amount": 1001},
        {"userId": user_id, "amount": "1"}, {"userId": user_id, "amount": 1, "extra": True}, [],
    ):  # fmt: skip
        assert (await auth.post(reserve, json=body)).status_code == 400, body
    done = (await auth.post(reserve, json={"userId": user_id, "amount": 1})).json()
    assert done["credits"] == 49 and len(done["reservationId"]) == 24
    base = f"/internal/credits/{done['reservationId']}"
    assert (await auth.post(f"{base}/commit")).json() == {"ok": True}
    conflict = await auth.post(f"{base}/refund")
    assert (conflict.status_code, conflict.json()["code"]) == (409, "already_settled")
    poor = await auth.post(reserve, json={"userId": user_id, "amount": 1000})
    assert poor.status_code == 402 and poor.json()["title"]
    assert (await auth.post("/internal/credits/grant", json={"key": "k"})).status_code == 400


async def test_conversation_contract(chat, user_id, other_id):
    mine, theirs = as_user(user_id), as_user(other_id)
    assert (await chat.get("/conversations")).json()["code"] == "unauthorized"
    assert (await chat.get("/conversations", headers=mine)).json() == []
    created = await chat.post("/conversations", headers=mine)
    thread = created.json()
    assert created.status_code == 201
    assert set(thread) == {"_id", "userId", "title", "documents", "createdAt", "updatedAt"}
    assert (thread["title"], thread["documents"]) == ("New Chat", [])
    path = f"/conversations/{thread['_id']}"
    renamed = await chat.patch(path, headers=mine, json={"title": "  My \n chat "})
    assert renamed.json()["title"] == "My chat"
    for title in ("", "x" * 101):
        assert (await chat.patch(path, headers=mine, json={"title": title})).status_code == 400
    assert (await chat.get(f"{path}/messages", headers=mine)).json() == []
    for method, url in (("GET", f"{path}/messages"), ("DELETE", path)):
        assert (await chat.request(method, url, headers=theirs)).status_code == 404
    for bad in ("x", thread["_id"].upper() + "0", "g" * 24):
        assert (await chat.get(f"/conversations/{bad}/messages", headers=mine)).status_code == 404


async def test_internal_chat_contract(chat, user_id):
    thread = (await chat.post("/conversations", headers=as_user(user_id))).json()["_id"]
    base = f"/internal/users/{user_id}/conversations/{thread}"
    assert (await chat.get(f"{base}/")).json()["_id"] == thread
    attachment = {"fileId": f"{user_id}/{thread}/f.pdf", "name": "f", "mime": "application/pdf",
                  "kind": "upload"}  # fmt: skip
    body = {
        "messages": [
            {"_id": "forged", "conversationId": "forged", "createdAt": "2001-01-01T00:00:00Z",
             "role": "user", "content": "hi", "attachments": [attachment], "images": None},
            {"role": "assistant", "content": "yo", "agent": "coding",
             "artifacts": [{"id": "1", "type": "project", "title": "t", "files": [{"name": "a"}]}],
             "sources": [{"title": "s", "url": "u"}]},
        ]
    }  # fmt: skip
    created = await chat.post(f"{base}/messages", json=body)
    assert created.status_code == 201
    first, second = created.json()
    assert first["_id"] != "forged" and first["conversationId"] == thread
    assert first["createdAt"] > "2026" and "agent" not in first and first["images"] == []
    assert first["attachments"] == [attachment]
    assert second["artifacts"][0]["files"] == [{"name": "a", "content": ""}]
    assert (await chat.get(f"{base}/messages?limit=1")).json() == [second]
    assert (await chat.get(f"{base}/messages?limit=zero")).json() == [first, second]
    listed = await chat.get(f"/conversations/{thread}/messages", headers=as_user(user_id))
    assert listed.json() == [first, second]
    for bad in ({"messages": []}, {"messages": [{"role": "x"}]}, {"messages": [{"role": "user", "z": 1}]}):
        assert (await chat.post(f"{base}/messages", json=bad)).status_code == 400

    document = {"fileId": attachment["fileId"], "name": "f.pdf", "pages": 2, "chunks": 3}
    assert (await chat.post(f"{base}/documents", json=document)).json() == {"ok": True}
    for change in ({"name": ""}, {"fileId": "other/x"}):
        assert (await chat.post(f"{base}/documents", json={**document, **change})).status_code == 400
    stored = (await chat.get(f"{base}/")).json()["documents"][0]
    assert stored.pop("createdAt") and stored == document
    assert (await chat.get("/internal/keepalive")).json() == {"mongodb": "ok"}


async def test_failed_cleanup_is_retried_until_it_works(chat, agent, user_id):
    agent["fail"] = True
    thread = (await chat.post("/conversations", headers=as_user(user_id))).json()["_id"]
    await chat.delete(f"/conversations/{thread}", headers=as_user(user_id))
    assert (await chat.get("/internal/keepalive")).status_code == 200
    assert len(agent["calls"]) == 2
    agent["fail"] = False
    for _ in range(2):  # the second call finds nothing left to do
        await chat.get("/internal/keepalive")
    assert [path.rsplit("/", 1)[-1] for _, path, _ in agent["calls"]] == [thread] * 3


async def test_delete_calls_cleanup_and_survives_its_failure(chat, agent, user_id):
    for fail in (False, True):
        agent["fail"] = fail
        thread = (await chat.post("/conversations", headers=as_user(user_id))).json()["_id"]
        response = await chat.delete(f"/conversations/{thread}", headers=as_user(user_id))
        assert (response.status_code, response.content) == (204, b"")
        method, path, headers = agent["calls"][-1]
        assert (method, path) == ("DELETE", f"/internal/users/{user_id}/conversations/{thread}")
        assert headers["x-internal-token"] == TOKEN
        again = await chat.delete(f"/conversations/{thread}", headers=as_user(user_id))
        assert again.status_code == 404


def checkout(order_id, payment_id="pay_1", secret="key-secret"):
    signature = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return {
        "razorpay_order_id": order_id,
        "razorpay_payment_id": payment_id,
        "razorpay_signature": signature,
    }


async def send_event(billing, event, order_id, amount=19_900, payment_id="pay_1", secret=WEBHOOK_SECRET):
    entity = {"id": payment_id, "order_id": order_id, "amount": amount, "method": "upi"}
    raw = json.dumps({"event": event, "payload": {"payment": {"entity": entity}}, "extra": 1}).encode()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return await billing.post("/webhook", content=raw, headers={"X-Razorpay-Signature": signature})


async def place(billing, user_id, plan="starter"):
    response = await billing.post("/orders", json={"plan": plan}, headers=as_user(user_id))
    assert response.status_code == 201, response.text
    return response.json()


async def credits(auth, user_id):
    return (await auth.get(f"/internal/users/{user_id}")).json()["user"]["credits"]


async def test_catalog_and_server_side_price(billing, razorpay, user_id):
    catalog = (await billing.get("/plans")).json()
    assert (catalog["testMode"], catalog["available"]) == (True, True)
    assert catalog["plans"][0] == {
        "id": "starter", "name": "Starter", "amount": 199, "credits": 500, "validityDays": 30,
    }  # fmt: skip
    placed = await place(billing, user_id)
    assert placed["order"] == {"id": "order_1", "amount": 19_900, "currency": "INR"}
    assert placed["keyId"] == "rzp_test_key"
    await place(billing, user_id, "pro")
    assert [o[0]["amount"] for o in razorpay["orders"]] == [19_900, 49_900]
    assert razorpay["orders"][0][0]["receipt"].startswith("cx_")
    assert razorpay["orders"][0][0]["notes"] == {"userId": user_id, "plan": "starter"}
    assert razorpay["orders"][0][1].startswith("Basic ")
    for body in ({"plan": "gold"}, {"plan": "pro", "amount": 1}):
        rejected = await billing.post("/orders", json=body, headers=as_user(user_id))
        assert rejected.status_code == 400
    razorpay["status"] = 500
    failed = await billing.post("/orders", json={"plan": "pro"}, headers=as_user(user_id))
    assert (failed.status_code, failed.json()["code"]) == (500, "internal")


async def test_verify_rules(billing, auth, user_id, other_id):
    order = (await place(billing, user_id))["order"]["id"]
    verify = lambda body, who=user_id: billing.post("/verify", json=body, headers=as_user(who))  # noqa: E731
    assert (await verify({})).json()["code"] == "bad_request"
    forged = await verify(checkout(order, secret="wrong"))
    assert (forged.status_code, forged.json()["code"]) == (400, "invalid_signature")
    assert (await verify(checkout(order), other_id)).status_code == 404
    assert (await verify(checkout("order_missing"))).status_code == 404
    assert await credits(auth, user_id) == 50
    for _ in range(2):
        assert (await verify(checkout(order))).json() == {"success": True}
    assert await credits(auth, user_id) == 550
    history = (await billing.get("/payments", headers=as_user(user_id))).json()
    assert (history[0]["status"], history[0]["paymentId"]) == ("paid", "pay_1")
    assert (await billing.get("/payments", headers=as_user(other_id))).json() == []


async def test_only_a_captured_payment_adds_credits(billing, razorpay, auth, user_id):
    order = (await place(billing, user_id))["order"]["id"]
    verify = lambda: billing.post("/verify", json=checkout(order), headers=as_user(user_id))  # noqa: E731
    for wrong in (
        {"status": "created"}, {"status": "failed"}, {"status": "refunded"}, {"amount": 1},
        {"currency": "USD"}, {"order_id": "order_other"},
    ):  # fmt: skip
        razorpay["payment"] = wrong
        reply = await verify()
        assert (reply.status_code, reply.json()["code"]) == (409, "payment_pending"), wrong
    razorpay["status"] = 500
    assert (await verify()).status_code == 500
    assert razorpay["captures"] == 0 and await credits(auth, user_id) == 50
    razorpay.update(status=200, payment={"status": "authorized"}, after_capture="failed")
    assert (await verify()).status_code == 409
    razorpay.update(payment={"status": "authorized"}, after_capture="captured")
    assert (await verify()).json() == {"success": True}
    assert razorpay["captures"] == 2 and await credits(auth, user_id) == 550
    lookups = razorpay["lookups"]
    assert (await verify()).json() == {"success": True}  # already paid, so no need to ask again
    assert razorpay["lookups"] == lookups and await credits(auth, user_id) == 550


async def test_buying_stays_off_until_it_is_safe(make_billing, user_id):
    for options in (
        {"key_id": "", "key_secret": ""}, {"key_secret": ""}, {"key_id": "rzp_live_key", "secret": ""},
    ):  # fmt: skip
        async with make_billing(**options) as client:
            catalog = (await client.get("/plans")).json()
            assert catalog["available"] is False and len(catalog["plans"]) == 2
            refused = await client.post("/orders", json={"plan": "pro"}, headers=as_user(user_id))
            assert (refused.status_code, refused.json()["code"]) == (503, "payments_unavailable")
    async with make_billing(key_secret="") as client:
        forged = await client.post("/verify", json=checkout("order_1", secret=""), headers=as_user(user_id))
        assert forged.json()["code"] == "invalid_signature"
    async with make_billing(key_id="rzp_live_key") as client:
        assert (await client.get("/plans")).json()["available"] is True


async def test_webhook_and_verify_race_grants_once(billing, auth, user_id):
    order = (await place(billing, user_id))["order"]["id"]
    replies = await asyncio.gather(
        *(send_event(billing, "payment.captured", order) for _ in range(3)),
        *(billing.post("/verify", json=checkout(order), headers=as_user(user_id)) for _ in range(3)),
        send_event(billing, "order.paid", order, payment_id="pay_2"),
    )
    assert {r.status_code for r in replies} == {200}
    assert await credits(auth, user_id) == 550


async def test_webhook_rules(billing, make_billing, auth, user_id):
    order = (await place(billing, user_id))["order"]["id"]
    forged = await send_event(billing, "payment.captured", order, secret="wrong")
    assert (forged.status_code, forged.json()["code"]) == (400, "invalid_signature")
    assert (await send_event(billing, "payment.captured", order, amount=1)).json() == {"ok": True}
    assert (await send_event(billing, "payment.captured", "order_unknown")).json() == {"ok": True}
    assert (await send_event(billing, "refund.created", order)).json() == {"ok": True}
    assert await credits(auth, user_id) == 50
    # failed -> paid is allowed, paid -> failed is not
    await send_event(billing, "payment.failed", order)
    status = lambda rows: rows.json()[0]["status"]  # noqa: E731
    assert status(await billing.get("/payments", headers=as_user(user_id))) == "failed"
    await send_event(billing, "payment.captured", order)
    await send_event(billing, "payment.failed", order)
    assert status(await billing.get("/payments", headers=as_user(user_id))) == "paid"
    assert await credits(auth, user_id) == 550
    async with make_billing(secret="") as disabled:
        assert (await send_event(disabled, "payment.captured", order)).status_code == 404


async def test_replay_recovers_a_grant_that_failed(billing, auth, grants, user_id):
    order = (await place(billing, user_id))["order"]["id"]
    grants.down = True
    assert (await send_event(billing, "payment.captured", order)).status_code == 500
    assert (await billing.get("/payments", headers=as_user(user_id))).json()[0]["status"] == "paid"
    assert await credits(auth, user_id) == 50
    grants.down = False
    assert (await send_event(billing, "payment.captured", order)).status_code == 200
    assert await credits(auth, user_id) == 550


async def test_payment_history_is_capped(billing, user_id):
    for _ in range(51):
        await place(billing, user_id)
    rows = (await billing.get("/payments", headers=as_user(user_id))).json()
    assert len(rows) == 50 and rows[0]["orderId"] == "order_51" and "paymentId" not in rows[0]
