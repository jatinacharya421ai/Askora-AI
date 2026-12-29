"""Razorpay order creation and signature checks."""

import hashlib
import hmac
import logging
import time
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from askora.shared.errors import internal

from .catalog import CURRENCY, Plan

ORDERS_URL = "https://api.razorpay.com/v1/orders"
PAYMENTS_URL = "https://api.razorpay.com/v1/payments"
log = logging.getLogger("askora.billing.razorpay")


@dataclass(frozen=True)
class Order:
    id: str
    amount: int
    currency: str


class Razorpay:
    def __init__(self, key_id: str, key_secret: str, http: httpx.AsyncClient):
        self.key_id = key_id
        self._key_secret = key_secret
        self._http = http

    async def create_order(self, user_id: str, plan: Plan) -> Order:
        """Create one order. Never retried: a lost reply may still have created it."""
        try:
            response = await self._http.post(
                ORDERS_URL,
                auth=(self.key_id, self._key_secret),
                json={
                    "amount": plan.paise,
                    "currency": CURRENCY,
                    "receipt": f"cx_{time.time_ns()}",
                    "notes": {"userId": user_id, "plan": plan.id},
                },
                timeout=15,
            )
            if response.status_code != 200:
                log.error("order creation rejected: %s", response.status_code)
                raise internal()
            body = response.json()
            order = Order(str(body["id"]), int(body["amount"]), str(body["currency"]))
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.error("order creation failed: %s", type(exc).__name__)
            raise internal() from exc
        if order.amount != plan.paise or order.currency != CURRENCY:
            log.error("provider returned a different price")
            raise internal()
        return order

    async def is_captured(self, order: Order, payment_id: str) -> bool:
        """Ask Razorpay whether this exact order was paid. A signature alone also covers a
        payment that is only authorized, which the bank can still return to the customer."""
        url = f"{PAYMENTS_URL}/{quote(payment_id, safe='')}"
        payment = await self._payment("GET", url)
        if payment is None:
            raise internal()
        details = (payment.get("order_id"), payment.get("amount"), payment.get("currency"))
        if details != (order.id, order.amount, order.currency):
            log.error("payment does not match its order")
            return False
        if payment.get("status") == "authorized":
            wanted = {"amount": order.amount, "currency": order.currency}
            # Razorpay refuses this if it captured the payment by itself a moment ago.
            payment = await self._payment("POST", f"{url}/capture", wanted) or await self._payment("GET", url)
        return payment is not None and payment.get("status") == "captured"

    async def _payment(self, method: str, url: str, body: dict | None = None) -> dict | None:
        try:
            response = await self._http.request(
                method, url, auth=(self.key_id, self._key_secret), json=body, timeout=15
            )
            reply = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.error("payment lookup failed: %s", type(exc).__name__)
            return None
        if response.status_code != 200 or not isinstance(reply, dict):
            log.warning("payment lookup rejected: %s", response.status_code)
            return None
        return reply

    def valid_checkout(self, order_id: str, payment_id: str, signature: str) -> bool:
        # HMAC accepts an empty key, so an unset secret must never verify anything.
        return bool(self._key_secret) and valid_signature(
            self._key_secret, f"{order_id}|{payment_id}".encode(), signature
        )


def valid_signature(secret: str, message: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())
