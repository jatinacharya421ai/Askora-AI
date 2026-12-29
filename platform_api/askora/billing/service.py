"""Order placement and fulfilment. Both callbacks share one replay-safe grant."""

import logging

from askora.shared.clients import ServiceClient
from askora.shared.errors import ApiError, bad_request, not_found

from .catalog import Plan, find_plan
from .models import Payment
from .razorpay import Order, Razorpay
from .schemas import WebhookEvent
from .store import PaymentStore

log = logging.getLogger("askora.billing")
SUCCESS_EVENTS = frozenset({"payment.captured", "order.paid"})


class BillingService:
    def __init__(self, store: PaymentStore, razorpay: Razorpay, auth: ServiceClient):
        self.store = store
        self.razorpay = razorpay
        self._auth = auth

    async def place_order(self, user_id: str, plan_id: str) -> tuple[Order, Plan]:
        plan = find_plan(plan_id)
        if plan is None:
            raise bad_request("Choose a valid plan.")
        order = await self.razorpay.create_order(user_id, plan)
        await self.store.record_order(user_id, plan, order)
        return order, plan

    async def verify(self, user_id: str, order_id: str, payment_id: str, signature: str) -> None:
        if not self.razorpay.valid_checkout(order_id, payment_id, signature):
            raise ApiError(400, "invalid_signature", "The payment could not be verified.")
        payment = await self.store.find(order_id)
        if payment is None or payment.user_id != user_id:
            raise not_found("Order not found.")
        if payment.status != "paid":
            order = Order(payment.order_id, payment.amount, payment.currency)
            if not await self.razorpay.is_captured(order, payment_id):
                raise ApiError(409, "payment_pending", "Razorpay has not confirmed this payment yet.")
        await self._fulfil(payment, payment_id)

    async def handle_event(self, event: WebhookEvent) -> None:
        entity = event.payload.payment.entity
        if event.event == "payment.failed":
            await self.store.mark_failed(entity.order_id)
            return
        if event.event not in SUCCESS_EVENTS:
            return
        payment = await self.store.find(entity.order_id)
        if payment is None:
            log.warning("webhook for an unknown order")
        elif payment.amount != entity.amount:
            log.warning("webhook amount mismatch", extra={"fields": {"payment": payment.id}})
        else:
            await self._fulfil(payment, entity.id)

    async def _fulfil(self, payment: Payment, payment_id: str) -> None:
        """Mark paid, then grant. Being paid never proves the grant happened, so a
        replay always asks for it again; the order ID makes that safe."""
        await self.store.mark_paid(payment.order_id, payment_id)
        plan = find_plan(payment.plan)
        await self._auth.call(
            "POST",
            "/internal/credits/grant",
            json={
                "key": payment.order_id,
                "userId": payment.user_id,
                "amount": payment.credits,
                "plan": payment.plan,
                "validityDays": plan.validity_days if plan else 30,
            },
        )
