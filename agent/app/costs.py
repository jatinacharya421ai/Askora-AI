"""Prices and per-minute allowances, the single source for both."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tariff:
    credits: int
    per_minute: int


TARIFFS = {
    "chat": Tariff(1, 20),
    "search": Tariff(3, 8),
    "coding": Tariff(5, 6),
    "pdf": Tariff(5, 4),
    "ppt": Tariff(5, 4),
    "image": Tariff(5, 3),
    "vision": Tariff(3, 6),
    "rag": Tariff(2, 10),
}
UPLOAD_PER_MINUTE = 5
UPLOAD = "upload"


def per_minute(name: str) -> int:
    return UPLOAD_PER_MINUTE if name == UPLOAD else TARIFFS[name].per_minute
