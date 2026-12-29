from pydantic import BaseModel, Field, StrictStr

from askora.shared.http import WireModel, WireTime

from .catalog import Plan
from .models import Payment
from .razorpay import Order


class OrderIn(WireModel):
    plan: StrictStr = ""


class VerifyIn(WireModel):
    razorpay_order_id: StrictStr = Field(default="", alias="razorpay_order_id")
    razorpay_payment_id: StrictStr = Field(default="", alias="razorpay_payment_id")
    razorpay_signature: StrictStr = Field(default="", alias="razorpay_signature")


# Provider events carry many more fields, so unknown ones are ignored here.
class PaymentEntity(BaseModel):
    id: str = ""
    order_id: str | None = ""
    amount: int = 0


class PaymentHolder(BaseModel):
    entity: PaymentEntity = PaymentEntity()


class EventPayload(BaseModel):
    payment: PaymentHolder = PaymentHolder()


class WebhookEvent(BaseModel):
    event: str = ""
    payload: EventPayload = EventPayload()


class PaymentOut(WireModel):
    id: str = Field(alias="_id")
    order_id: str
    payment_id: str | None = None
    plan: str
    amount: int
    currency: str
    credits: int
    status: str
    created_at: WireTime
    updated_at: WireTime


def plan_json(plan: Plan) -> dict:
    return {
        "id": plan.id,
        "name": plan.name,
        "amount": plan.amount,
        "credits": plan.credits,
        "validityDays": plan.validity_days,
    }


def order_json(order: Order) -> dict:
    return {"id": order.id, "amount": order.amount, "currency": order.currency}


def payment_json(payment: Payment) -> dict:
    out = PaymentOut(
        id=payment.id,
        order_id=payment.order_id,
        payment_id=payment.payment_id,
        plan=payment.plan,
        amount=payment.amount,
        currency=payment.currency,
        credits=payment.credits,
        status=payment.status,
        created_at=payment.created_at,
        updated_at=payment.updated_at,
    ).wire()
    if out["paymentId"] is None:
        del out["paymentId"]
    return out
