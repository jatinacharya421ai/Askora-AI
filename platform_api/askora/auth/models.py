from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from askora.shared.database import Base, CreatedAt, Timestamps, id_check


class User(Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        id_check(),
        CheckConstraint("credits >= 0", name="credits_nonnegative"),
        CheckConstraint("total_credits >= 0", name="total_credits_nonnegative"),
        {"schema": "auth"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    firebase_uid: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    avatar: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    plan: Mapped[str] = mapped_column(Text, server_default="free")
    credits: Mapped[int] = mapped_column(BigInteger)
    total_credits: Mapped[int] = mapped_column(BigInteger)
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Reservation(Timestamps, Base):
    __tablename__ = "credit_reservations"
    __table_args__ = (
        id_check(),
        CheckConstraint("amount BETWEEN 1 AND 1000", name="amount_range"),
        CheckConstraint("status IN ('reserved', 'committed', 'refunded')", name="status_allowed"),
        Index("ix_credit_reservations_user_created", "user_id", text("created_at DESC")),
        {"schema": "auth"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("auth.users.id", ondelete="RESTRICT"))
    amount: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(Text, server_default="")
    status: Mapped[str] = mapped_column(Text)


class Grant(CreatedAt, Base):
    __tablename__ = "credit_grants"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_credit_grants_grant_key", "grant_key"),
        {"schema": "auth"},
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("auth.users.id"), primary_key=True)
    grant_key: Mapped[str] = mapped_column(Text, primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    plan: Mapped[str] = mapped_column(Text)
    applied: Mapped[bool]
