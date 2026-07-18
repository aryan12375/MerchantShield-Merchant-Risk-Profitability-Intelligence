"""Pure presentation models shared by Streamlit views and focused tests."""

from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Any

CONFIDENCE_MULTIPLIERS = {
    "Expected": 1.0,
    "Conservative": 0.88,
    "Optimistic": 1.08,
}


def cash_confidence_view(
    payload: dict[str, Any], confidence: str, *, as_of_date: date | None = None
) -> dict[str, Any]:
    """Return one internally consistent cash forecast for the selected confidence.

    The first version changes forecast inflows only: conservative reduces each
    expected inflow by 12%, optimistic increases it by 8%, and known outflows
    remain unchanged. Every dependent signal is recalculated from that same
    adjusted daily balance series.
    """

    if confidence not in CONFIDENCE_MULTIPLIERS:
        raise ValueError(f"Unknown confidence scenario: {confidence}")

    result = deepcopy(payload)
    forecast = dict(result.get("forecast", {}))
    summary = dict(result.get("summary", {}))
    multiplier = CONFIDENCE_MULTIPLIERS[confidence]

    dates = list(forecast.get("dates", []))
    inflows = [_number(value) for value in forecast.get("cash_in", [])]
    baseline_balances = [_number(value) for value in forecast.get("net_cash", [])]
    adjusted_inflows = [round(value * multiplier, 2) for value in inflows]

    cumulative_delta = 0.0
    balances: list[float] = []
    for index, balance in enumerate(baseline_balances):
        if index < len(inflows):
            cumulative_delta += inflows[index] * (multiplier - 1.0)
        balances.append(round(balance + cumulative_delta, 2))

    first_negative = next((index for index, value in enumerate(balances) if value < 0), None)
    shortage_date = (
        dates[first_negative]
        if first_negative is not None and first_negative < len(dates)
        else None
    )
    if first_negative is None:
        runway = len(dates)
    elif as_of_date is not None:
        try:
            runway = max((date.fromisoformat(str(shortage_date)[:10]) - as_of_date).days, 0)
        except (TypeError, ValueError):
            runway = first_negative + 1
    else:
        runway = first_negative + 1

    forecast["cash_in"] = adjusted_inflows
    forecast["net_cash"] = balances
    forecast["shortage_date"] = shortage_date
    summary["expected_7d"] = round(
        _number(summary.get("expected_7d", sum(inflows))) * multiplier, 2
    )
    summary["minimum_cash"] = min(balances) if balances else _number(summary.get("available_cash"))
    summary["cash_runway_days"] = runway
    summary["projected_closing_balance"] = (
        balances[-1] if balances else _number(summary.get("available_cash"))
    )

    result["forecast"] = forecast
    result["summary"] = summary
    result["confidence"] = {
        "name": confidence,
        "inflow_multiplier": multiplier,
        "method": "Expected inflows adjusted client-side; scheduled outflows unchanged",
    }
    return result


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


__all__ = ["CONFIDENCE_MULTIPLIERS", "cash_confidence_view"]
