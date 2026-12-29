"""Private account and ledger operations A1-A6."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from askora.shared.errors import ApiError, bad_request
from askora.shared.http import json_body

from .credits import MAX_RESERVE, MIN_RESERVE
from .firebase import InvalidToken
from .schemas import GrantIn, LoginIn, ReserveIn, user_json
from .store import AccountStore

router = APIRouter(prefix="/internal")
log = logging.getLogger("askora.auth")
MAX_INT64 = 2**63 - 1
MAX_VALIDITY_DAYS = 36_500


def _store(request: Request) -> AccountStore:
    return request.app.state.store


Store = Annotated[AccountStore, Depends(_store)]


@router.post("/login")
async def login(
    request: Request, store: Store, body: Annotated[LoginIn, Depends(json_body(LoginIn, 16 * 1024))]
):
    if not body.id_token:
        raise bad_request("idToken is required.")
    try:
        identity = await request.app.state.verifier.verify(body.id_token)
    except InvalidToken as exc:
        log.info("sign-in rejected: %s", exc)
        raise ApiError(401, "invalid_token", "Your sign-in could not be verified.") from None
    return user_json(await store.upsert_login(identity), store.clock())


@router.get("/users/{user_id}")
async def get_user(user_id: str, store: Store):
    await store.refund_stale(user_id)
    return user_json(await store.get(user_id), store.clock())


@router.post("/credits/reserve")
async def reserve(store: Store, body: Annotated[ReserveIn, Depends(json_body(ReserveIn, 4 * 1024))]):
    if not body.user_id or not MIN_RESERVE <= body.amount <= MAX_RESERVE:
        raise bad_request("userId and an amount from 1 to 1000 are required.")
    reserved = await store.reserve(body.user_id, body.amount, body.reason)
    return {"reservationId": reserved.id, "credits": reserved.credits}


@router.post("/credits/grant")
async def grant(store: Store, body: Annotated[GrantIn, Depends(json_body(GrantIn, 4 * 1024))]):
    complete = body.key and body.user_id and body.plan
    in_range = 0 < body.amount <= MAX_INT64 and 0 < body.validity_days <= MAX_VALIDITY_DAYS
    if not complete or not in_range:
        raise bad_request("key, userId, plan, amount and validityDays are required.")
    applied = await store.grant(body.key, body.user_id, body.amount, body.plan, body.validity_days)
    return {"applied": applied}


@router.post("/credits/{reservation_id}/commit")
async def commit(reservation_id: str, store: Store):
    await store.commit(reservation_id)
    return {"ok": True}


@router.post("/credits/{reservation_id}/refund")
async def refund(reservation_id: str, store: Store):
    return {"ok": True, "credits": await store.refund(reservation_id)}
