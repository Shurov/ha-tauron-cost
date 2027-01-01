"""Parse effective-date unit prices independently of Home Assistant."""
from __future__ import annotations

import json
import math
from datetime import date


def parse_rates(raw: str) -> list[tuple[date, float]]:
    """Accept a JSON object mapping ISO local dates to non-negative prices."""
    if not raw or not raw.strip():
        return []
    value = json.loads(raw)
    if not isinstance(value, dict) or not value:
        raise ValueError("Rate history must be a non-empty JSON object")
    rates = []
    for day, price in value.items():
        if not isinstance(day, str) or not isinstance(price, (float, int)) or isinstance(price, bool):
            raise ValueError("Use ISO dates and numeric prices")
        parsed = date.fromisoformat(day)
        if parsed.isoformat() != day or not math.isfinite(price) or price < 0:
            raise ValueError("Use ISO dates and finite non-negative prices")
        rates.append((parsed, float(price)))
    return sorted(rates)


def price_on(rates: list[tuple[date, float]], day: date, fallback: float) -> float:
    """Resolve a price, refusing to invent prices before the first entry."""
    if not rates:
        return fallback
    for start, price in reversed(rates):
        if start <= day:
            return price
    raise ValueError(f"No electricity price defined for {day}")
