from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from askora.auth import models as _auth_models  # noqa: F401 - resolves the auth.users foreign key
from askora.shared.database import Base, Timestamps, id_check


class Payment(Timestamps, Base):
    __tablename__ = "payments"
    __table_args__ = (
        id_check(),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("credits > 0", name="credits_positive"),
        CheckConstraint("status IN ('created', 'paid', 'failed')", name="status_allowed"),
        Index("ix_payments_user_created", "user_id", text("created_at DESC")),
        {"schema": "billing"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("auth.users.id"))
    order_id: Mapped[str] = mapped_column(Text, unique=True)
    payment_id: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str] = mapped_column(Text)
    amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(Text)
    credits: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text)
