"""B1-B5."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError

from askora.shared.errors import ApiError, bad_request, not_found
from askora.shared.http import json_body, read_body
from askora.shared.trust import TrustedUser

from .catalog import PLANS, is_test_mode
from .razorpay import valid_signature
from .schemas import OrderIn, VerifyIn, WebhookEvent, order_json, payment_json, plan_json
from .service import BillingService

router = APIRouter()
WEBHOOK_LIMIT = 256 * 1024


def _service(request: Request) -> BillingService:
    return request.app.state.billing


Service = Annotated[BillingService, Depends(_service)]


@router.get("/plans")
async def plans(request: Request, service: Service):
    return {
        "plans": [plan_json(p) for p in PLANS],
        "testMode": is_test_mode(service.razorpay.key_id),
        "available": request.app.state.settings.payments_enabled,
    }


@router.get("/payments")
async def payments(user_id: TrustedUser, service: Service):
    return [payment_json(p) for p in await service.store.recent(user_id)]


@router.post("/orders", status_code=201)
async def create_order(
    request: Request,
    user_id: TrustedUser,
    service: Service,
    body: Annotated[OrderIn, Depends(json_body(OrderIn, 1024))],
):
    if not request.app.state.settings.payments_enabled:
        raise ApiError(503, "payments_unavailable", "Buying credits is not available yet.")
    order, plan = await service.place_order(user_id, body.plan)
    return {"order": order_json(order), "plan": plan_json(plan), "keyId": service.razorpay.key_id}


@router.post("/verify")
async def verify(
    user_id: TrustedUser, service: Service, body: Annotated[VerifyIn, Depends(json_body(VerifyIn, 2048))]
):
    if not (body.razorpay_order_id and body.razorpay_payment_id and body.razorpay_signature):
        raise bad_request("The payment details are incomplete.")
    await service.verify(user_id, body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature)
    return {"success": True}


@router.post("/webhook")
async def webhook(request: Request, service: Service):
    secret = request.app.state.settings.razorpay_webhook_secret
    if not secret:
        raise not_found()
    # An empty key would let anyone sign, so the check above must come first.
    # The signature covers these exact bytes, so check it before parsing.
    try:
        raw = await read_body(request, WEBHOOK_LIMIT)
    except ApiError:
        raise bad_request() from None
    if not valid_signature(secret, raw, request.headers.get("x-razorpay-signature", "")):
        raise ApiError(400, "invalid_signature", "The webhook signature is not valid.")
    try:
        event = WebhookEvent.model_validate_json(raw)
    except ValidationError:
        raise bad_request() from None
    await service.handle_event(event)
    return {"ok": True}
