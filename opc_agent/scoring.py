from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any


def composite_score(
    intent_score: int,
    real_score: int,
    freshness: int,
    weights: dict[str, Any],
) -> float:
    w = weights["weights"]
    score = (
        Decimal(str(w["intent"])) * Decimal(intent_score)
        + Decimal(str(w["real"])) * Decimal(real_score)
        + Decimal(str(w["freshness"])) * Decimal(freshness)
    )
    return float(score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def tier_for(score: float, weights: dict[str, Any]) -> str:
    tiers = weights["tiers"]
    if score >= float(tiers["A"]):
        return "A"
    if score >= float(tiers["B"]):
        return "B"
    return "C"
