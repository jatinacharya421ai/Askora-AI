from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from askora.shared.database import Clock, Database, new_id, retry_id_conflict, utc_now

from .catalog import Plan
from .models import Payment
from .razorpay import Order

HISTORY_LIMIT = 50


class PaymentStore:
    def __init__(self, database: Database, clock: Clock = utc_now):
        self._db = database
        self._clock = clock

    async def record_order(self, user_id: str, plan: Plan, order: Order) -> None:
        async def run() -> None:
            now = self._clock()
            async with self._db.transaction() as session:
                await session.execute(
                    insert(Payment).values(
                        id=new_id(),
                        user_id=user_id,
                        order_id=order.id,
                        plan=plan.id,
                        amount=order.amount,
                        currency=order.currency,
                        credits=plan.credits,
                        status="created",
                        created_at=now,
                        updated_at=now,
                    )
                )

        await retry_id_conflict(run)

    async def recent(self, user_id: str) -> list[Payment]:
        async with self._db.transaction() as session:
            rows = await session.scalars(
                select(Payment)
                .where(Payment.user_id == user_id)
                .order_by(Payment.created_at.desc(), Payment.id.desc())
                .limit(HISTORY_LIMIT)
            )
            return list(rows)

    async def find(self, order_id: str) -> Payment | None:
        async with self._db.transaction() as session:
            return await session.scalar(select(Payment).where(Payment.order_id == order_id))

    async def mark_paid(self, order_id: str, payment_id: str) -> None:
        """Any unpaid state can become paid. The first payment ID is kept."""
        async with self._db.transaction() as session:
            await session.execute(
                update(Payment)
                .where(Payment.order_id == order_id, Payment.status != "paid")
                .values(
                    status="paid",
                    payment_id=func.coalesce(Payment.payment_id, payment_id),
                    updated_at=self._clock(),
                )
            )

    async def mark_failed(self, order_id: str) -> None:
        """A late failure event never undoes a payment."""
        async with self._db.transaction() as session:
            await session.execute(
                update(Payment)
                .where(Payment.order_id == order_id, Payment.status == "created")
                .values(status="failed", updated_at=self._clock())
            )
