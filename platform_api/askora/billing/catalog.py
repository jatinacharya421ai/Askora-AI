"""The price list. Amounts are whole rupees; orders use paise."""

from dataclasses import dataclass

CURRENCY = "INR"


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    amount: int
    credits: int
    validity_days: int

    @property
    def paise(self) -> int:
        return self.amount * 100


PLANS = (
    Plan("starter", "Starter", 199, 500, 30),
    Plan("pro", "Pro", 499, 1000, 30),
)
_BY_ID = {plan.id: plan for plan in PLANS}


def find_plan(plan_id: str) -> Plan | None:
    return _BY_ID.get(plan_id)


def is_test_mode(key_id: str) -> bool:
    return key_id.startswith("rzp_test_") and len(key_id) > len("rzp_test_")
