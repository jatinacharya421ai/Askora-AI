from datetime import datetime

from pydantic import Field, StrictInt, StrictStr

from askora.shared.http import WireModel, WireTime

from .credits import effective_plan
from .models import User


class LoginIn(WireModel):
    id_token: StrictStr = ""


class ReserveIn(WireModel):
    user_id: StrictStr = ""
    amount: StrictInt = 0
    reason: StrictStr = ""


class GrantIn(WireModel):
    key: StrictStr = ""
    user_id: StrictStr = ""
    amount: StrictInt = 0
    plan: StrictStr = ""
    validity_days: StrictInt = 0


class UserOut(WireModel):
    id: str = Field(alias="_id")
    email: str
    name: str
    avatar: str
    provider: str
    plan: str
    credits: int
    total_credits: int
    plan_expires_at: WireTime | None = None
    created_at: WireTime
    updated_at: WireTime


def user_json(user: User, now: datetime) -> dict:
    out = UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar=user.avatar,
        provider=user.provider,
        plan=effective_plan(user.plan, user.plan_expires_at, now),
        credits=user.credits,
        total_credits=user.total_credits,
        plan_expires_at=user.plan_expires_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    ).wire()
    if out["planExpiresAt"] is None:
        del out["planExpiresAt"]
    return {"user": out}
