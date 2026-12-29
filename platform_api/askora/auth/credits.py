"""Plan rules. Pure functions so tests can control the clock."""

from datetime import datetime, timedelta

FREE_PLAN = "free"
MIN_RESERVE = 1
MAX_RESERVE = 1000


def effective_plan(plan: str, expires_at: datetime | None, now: datetime) -> str:
    """A paid plan is still active at the exact expiry instant."""
    if plan != FREE_PLAN and expires_at is not None and expires_at < now:
        return FREE_PLAN
    return plan


def plan_expiry(now: datetime, validity_days: int) -> datetime:
    """Validity restarts at the grant; remaining time is not stacked."""
    return now + timedelta(hours=24 * validity_days)
