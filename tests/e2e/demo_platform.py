"""Demo stand-ins for Google sign-in and Razorpay. The services themselves are the real ones."""

import itertools
import json
import time

import httpx

from askora.auth.firebase import Identity, InvalidToken
from askora.auth.main import create_app as create_auth
from askora.billing.main import create_app as create_billing


class DemoVerifier:
    """Accepts "demo:<name>" and signs in one account for each name."""

    async def verify(self, token: str) -> Identity:
        prefix, _, name = token.partition(":")
        if prefix != "demo" or not name.isalnum():
            raise InvalidToken("not a demo token")
        return Identity(f"demo-{name}", f"{name.lower()}@example.com", f"{name} Demo", "", "demo")


class DemoRazorpay(httpx.AsyncBaseTransport):
    """Creates sample orders. Calls between services still use the network."""

    def __init__(self):
        self._network = httpx.AsyncHTTPTransport()
        self._numbers = itertools.count(time.time_ns())
        self._orders = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.razorpay.com":
            return await self._network.handle_async_request(request)
        if request.method == "GET":  # payment "pay_<order>" always paid that order
            order = self._orders.get(request.url.path.rpartition("/pay_")[2])
            if order is None:
                return httpx.Response(400, json={"error": {"code": "BAD_REQUEST_ERROR"}})
            paid = {"order_id": order["id"], "amount": order["amount"], "currency": order["currency"]}
            return httpx.Response(200, json={**paid, "status": "captured"})
        wanted = json.loads(await request.aread())
        order = {
            "id": f"order_demo{next(self._numbers)}",
            "amount": wanted["amount"],
            "currency": wanted["currency"],
        }
        self._orders[order["id"]] = order
        return httpx.Response(200, json=order)

    async def aclose(self) -> None:
        await self._network.aclose()


def auth():
    return create_auth(verifier=DemoVerifier())


def billing():
    return create_billing(transport=DemoRazorpay())
