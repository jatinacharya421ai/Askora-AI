import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from askora.auth.firebase import Identity
from askora.auth.schemas import user_json
from askora.shared.database import utc_now
from askora.shared.errors import ApiError

pytestmark = pytest.mark.integration


async def expect(status, awaitable, code=None):
    with pytest.raises(ApiError) as error:
        await awaitable
    assert error.value.status == status, error.value
    if code:
        assert error.value.code == code


async def test_login_twice_keeps_one_account(accounts, user, sql):
    await accounts.reserve(user.id, 10, "spend")
    again = await accounts.upsert_login(Identity("uid-1", "new@example.com", "New"))
    assert (again.id, again.email, again.name, again.credits) == (user.id, "new@example.com", "New", 40)
    assert again.total_credits == 50 and again.updated_at >= user.updated_at
    assert await sql("SELECT count(*) FROM auth.users") == [(1,)]


async def test_concurrent_first_logins_converge(accounts, sql):
    users = await asyncio.gather(*(accounts.upsert_login(Identity("race")) for _ in range(10)))
    assert len({u.id for u in users}) == 1
    assert await sql("SELECT credits FROM auth.users") == [(50,)]


async def test_concurrent_reserves_never_overspend(accounts, user, sql):
    await sql("UPDATE auth.users SET credits = 10")
    results = await asyncio.gather(
        *(accounts.reserve(user.id, 1, "race") for _ in range(50)), return_exceptions=True
    )
    failures = [r for r in results if isinstance(r, ApiError)]
    assert len(results) - len(failures) == 10
    assert {(f.status, f.code) for f in failures} == {(402, "insufficient_credits")}
    assert await sql("SELECT credits FROM auth.users") == [(0,)]
    assert await sql("SELECT count(*) FROM auth.credit_reservations") == [(10,)]


async def test_settlement_is_idempotent_and_exclusive(accounts, user):
    first = await accounts.reserve(user.id, 5, "")
    assert first.credits == 45
    assert await accounts.refund(first.id) == 50
    assert await accounts.refund(first.id) == 50
    await expect(409, accounts.commit(first.id), "already_settled")

    second = await accounts.reserve(user.id, 5, "")
    await accounts.commit(second.id)
    await accounts.commit(second.id)
    await expect(409, accounts.refund(second.id), "already_settled")
    assert (await accounts.get(user.id)).credits == 45
    await expect(404, accounts.commit("0" * 24))
    await expect(404, accounts.reserve("0" * 24, 1, ""))


async def test_commit_and_refund_race_has_one_winner(accounts, user):
    for _ in range(10):
        reservation = await accounts.reserve(user.id, 5, "")
        before = reservation.credits
        results = await asyncio.gather(
            accounts.commit(reservation.id), accounts.refund(reservation.id), return_exceptions=True
        )
        errors = [r for r in results if isinstance(r, ApiError)]
        assert [e.code for e in errors] == ["already_settled"]
        refunded = not isinstance(results[1], ApiError)
        assert (await accounts.get(user.id)).credits == before + (5 if refunded else 0)
        if not refunded:
            await accounts.grant(reservation.id, user.id, 5, "starter", 30)


async def test_concurrent_grants_apply_once(accounts, user):
    applied = await asyncio.gather(
        *(accounts.grant("order_1", user.id, 500, "starter", 30) for _ in range(10))
    )
    assert sorted(applied) == [False] * 9 + [True]
    fresh = await accounts.get(user.id)
    assert (fresh.credits, fresh.total_credits, fresh.plan) == (550, 550, "starter")
    await expect(404, accounts.grant("order_1", "0" * 24, 500, "starter", 30))


async def test_same_key_is_separate_per_user(accounts, user, other):
    assert await accounts.grant("k", user.id, 1, "pro", 30)
    assert await accounts.grant("k", other.id, 1, "pro", 30)


async def test_expiry_changes_only_the_displayed_plan(accounts, user, clock):
    start = clock.value = datetime(2026, 1, 1, tzinfo=UTC)
    await accounts.grant("k", user.id, 500, "pro", 30)
    fresh = await accounts.get(user.id)
    assert fresh.plan_expires_at == start + timedelta(days=30)
    at_expiry = user_json(fresh, start + timedelta(days=30))["user"]
    after = user_json(fresh, start + timedelta(days=30, microseconds=1))["user"]
    assert (at_expiry["plan"], after["plan"], after["credits"]) == ("pro", "free", 550)
    clock.value = start + timedelta(days=10)
    await accounts.grant("k2", user.id, 500, "pro", 30)
    assert (await accounts.get(user.id)).plan_expires_at == start + timedelta(days=40)


async def test_unfinished_charges_are_returned_after_an_hour(accounts, user, other, clock):
    start = utc_now()
    clock.value = start
    finished = await accounts.reserve(user.id, 5, "pdf")
    await accounts.commit(finished.id)
    await accounts.reserve(user.id, 3, "search")
    await accounts.reserve(other.id, 3, "search")
    clock.value = start + timedelta(minutes=59)
    await accounts.refund_stale(user.id)
    assert (await accounts.get(user.id)).credits == 42
    clock.value = start + timedelta(minutes=61)
    await asyncio.gather(*(accounts.refund_stale(user.id) for _ in range(4)))
    assert (await accounts.get(user.id)).credits == 45
    assert (await accounts.get(other.id)).credits == 47
