"""Account and ledger statements. Every method is one transaction."""

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from askora.shared.database import Clock, Database, new_id, retry_id_conflict, utc_now
from askora.shared.errors import ApiError, not_found

from .credits import FREE_PLAN, plan_expiry
from .firebase import Identity
from .models import Grant, Reservation, User

log = logging.getLogger("askora.auth.store")
# Far longer than any answer can take, so a charge this old belongs to a service that stopped.
STALE_AFTER = timedelta(hours=1)


@dataclass(frozen=True)
class Reserved:
    id: str
    credits: int


class AccountStore:
    def __init__(self, database: Database, starting_credits: int, clock: Clock = utc_now):
        self._db = database
        self._starting_credits = starting_credits
        self.clock = clock

    async def upsert_login(self, identity: Identity) -> User:
        profile = {
            "email": identity.email,
            "name": identity.name,
            "avatar": identity.avatar,
            "provider": identity.provider,
        }

        async def run() -> User:
            now = self.clock()
            statement = (
                insert(User)
                .values(
                    id=new_id(),
                    firebase_uid=identity.uid,
                    plan=FREE_PLAN,
                    credits=self._starting_credits,
                    total_credits=self._starting_credits,
                    created_at=now,
                    updated_at=now,
                    **profile,
                )
                .on_conflict_do_update(
                    index_elements=[User.firebase_uid], set_={**profile, "updated_at": now}
                )
                .returning(User)
            )
            async with self._db.transaction() as session:
                return (await session.scalars(statement)).one()

        return await retry_id_conflict(run)

    async def get(self, user_id: str) -> User:
        async with self._db.transaction() as session:
            user = await session.get(User, user_id)
        if user is None:
            raise _no_user()
        return user

    async def refund_stale(self, user_id: str) -> None:
        """Return credits held by answers that never finished."""
        async with self._db.transaction() as session:
            stale = (
                await session.scalars(
                    select(Reservation.id).where(
                        Reservation.user_id == user_id,
                        Reservation.status == "reserved",
                        Reservation.created_at < self.clock() - STALE_AFTER,
                    )
                )
            ).all()
        for reservation_id in stale:
            try:
                await self.refund(reservation_id)
                log.warning(
                    "refunded an unfinished charge", extra={"fields": {"reservation": reservation_id}}
                )
            except ApiError:
                pass  # settled by another request in the meantime

    async def reserve(self, user_id: str, amount: int, reason: str) -> Reserved:
        async def run() -> Reserved:
            now = self.clock()
            async with self._db.transaction() as session:
                # The balance test and the debit are one statement, so concurrent
                # turns cannot spend the same credits.
                balance = await session.scalar(
                    update(User)
                    .where(User.id == user_id, User.credits >= amount)
                    .values(credits=User.credits - amount, updated_at=now)
                    .returning(User.credits)
                )
                if balance is None:
                    if await session.scalar(select(User.id).where(User.id == user_id)) is None:
                        raise _no_user()
                    raise ApiError(
                        402,
                        "insufficient_credits",
                        "You do not have enough credits for this. Add credits to continue.",
                        "Not enough credits",
                    )
                reservation_id = new_id()
                await session.execute(
                    insert(Reservation).values(
                        id=reservation_id,
                        user_id=user_id,
                        amount=amount,
                        reason=reason,
                        status="reserved",
                        created_at=now,
                        updated_at=now,
                    )
                )
            return Reserved(reservation_id, balance)

        return await retry_id_conflict(run)

    async def commit(self, reservation_id: str) -> None:
        await self._settle(reservation_id, "committed")

    async def refund(self, reservation_id: str) -> int:
        return await self._settle(reservation_id, "refunded")

    async def _settle(self, reservation_id: str, outcome: str) -> int:
        """Move a reserved row to its outcome once and return the balance."""
        now = self.clock()
        async with self._db.transaction() as session:
            settled = (
                await session.execute(
                    update(Reservation)
                    .where(Reservation.id == reservation_id, Reservation.status == "reserved")
                    .values(status=outcome, updated_at=now)
                    .returning(Reservation.user_id, Reservation.amount)
                )
            ).one_or_none()
            if settled is not None:
                user_id = settled.user_id
                if outcome == "refunded":
                    await session.execute(
                        update(User)
                        .where(User.id == user_id)
                        .values(credits=User.credits + settled.amount, updated_at=now)
                    )
            else:
                existing = (
                    await session.execute(
                        select(Reservation.user_id, Reservation.status).where(
                            Reservation.id == reservation_id
                        )
                    )
                ).one_or_none()
                if existing is None:
                    raise not_found("Reservation not found.")
                if existing.status != outcome:
                    raise ApiError(409, "already_settled", f"This reservation was already {existing.status}.")
                user_id = existing.user_id
            return await session.scalar(select(User.credits).where(User.id == user_id))

    async def grant(self, key: str, user_id: str, amount: int, plan: str, validity_days: int) -> bool:
        """Apply a purchase once per user and key. False means it was already applied."""
        now = self.clock()
        async with self._db.transaction() as session:
            owner = await session.scalar(select(User.id).where(User.id == user_id).with_for_update())
            if owner is None:
                raise _no_user()
            inserted = await session.scalar(
                insert(Grant)
                .values(
                    user_id=user_id, grant_key=key, amount=amount, plan=plan, applied=True, created_at=now
                )
                .on_conflict_do_nothing()
                .returning(Grant.grant_key)
            )
            if inserted is None:
                return False
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(
                    credits=User.credits + amount,
                    total_credits=User.total_credits + amount,
                    plan=plan,
                    plan_expires_at=plan_expiry(now, validity_days),
                    updated_at=now,
                )
            )
        return True


def _no_user() -> ApiError:
    return not_found("User not found.")
