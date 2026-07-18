"""Privacy-bounded executive wording built on deterministic MerchantShield facts."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx

from ..config import settings

Provider = Callable[[dict[str, Any]], str]


def build_executive_narrative(
    merchant_id: str,
    overview: dict[str, Any],
    forecast: dict[str, Any],
    risks: dict[str, Any],
    recommendations: dict[str, Any],
    *,
    enable_ai: bool | None = None,
    provider: Provider | None = None,
) -> dict[str, Any]:
    """Return exact grounded facts plus an optional aggregate-only rewrite.

    Calculations never come from the narrative provider.  The optional provider
    receives bands and action themes only, and provider text containing digits
    is rejected so it cannot introduce an unverified amount, date, or score.
    """

    kpis = overview.get("kpis", {})
    merchant = overview.get("merchant", {})
    currency = str(merchant.get("currency") or "INR")
    profit = _number(kpis.get("contribution_profit"))
    margin = _number(kpis.get("net_profit_margin"))
    available = _number(kpis.get("available_cash"))
    pending = _number(kpis.get("pending_settlements"))
    refunds = _number(kpis.get("total_refunds"))
    risk_score = int(round(_number(kpis.get("refund_risk_score"))))
    open_risk_count = int(risks.get("summary", {}).get("open") or 0)
    shortage = forecast.get("shortage_date")
    minimum = _number(forecast.get("minimum_balance"))
    runway = int(forecast.get("cash_runway_days") or forecast.get("horizon_days") or 0)

    facts = [
        _fact("Contribution profit", _money(profit, currency), "After refunds and variable costs"),
        _fact("Contribution margin", f"{margin:.1f}%", "Return-adjusted revenue basis"),
        _fact("Available cash", _money(available, currency), "Current bank-available snapshot"),
        _fact("Pending settlements", _money(pending, currency), "Not yet bank-available"),
        _fact("Refunds", _money(refunds, currency), "Included in the profitability bridge"),
        _fact("Refund risk score", f"{risk_score} / 100", "Human-review prioritisation only"),
        _fact("Cash runway", f"{runway} days", "Calendar days to first negative balance"),
        _fact(
            "Minimum forecast cash",
            _money(minimum, currency),
            f"First shortage: {shortage}" if shortage else "No shortage in the selected horizon",
        ),
    ]

    action_themes = _action_themes(recommendations)
    deterministic = _deterministic_summary(
        profit=profit,
        margin=margin,
        available=available,
        pending=pending,
        shortage=shortage,
        minimum=minimum,
        runway=runway,
        risk_score=risk_score,
        currency=currency,
        action_themes=action_themes,
    )
    result = {
        "merchant_id": merchant_id,
        "mode": "deterministic",
        "ai_status": "disabled",
        "narrative": deterministic,
        "grounded_facts": facts,
        "action_themes": action_themes,
        "privacy": {
            "provider_payload": "aggregate bands and action themes only",
            "customer_or_transaction_identifiers_sent": False,
            "provider_can_calculate_metrics": False,
            "human_review_required": True,
        },
    }

    should_use_ai = settings.ai_summaries_enabled if enable_ai is None else enable_ai
    if not should_use_ai:
        return result

    aggregate_context = {
        "profitability": _band(profit, negative="negative", positive="positive"),
        "margin": _margin_band(margin),
        "liquidity": "shortage forecast" if shortage else "no shortage in selected horizon",
        "refund_risk": _risk_band(risk_score),
        "review_queue": "active" if open_risk_count else "clear",
        "pending_cash": "material" if pending > max(available * 0.25, 0) else "manageable",
        "action_themes": action_themes,
        "instruction": (
            "Write two concise executive sentences in plain language. Use no digits, dates, "
            "currency amounts, names, identifiers, accusations, or lending decisions. Do not add facts."
        ),
    }
    if provider is None and (not settings.narrative_api_url or not settings.narrative_api_key):
        result["ai_status"] = "not_configured"
        return result

    try:
        rewritten = (provider or _call_provider)(aggregate_context).strip()
        if not rewritten:
            raise ValueError("The narrative provider returned empty text.")
        if re.search(r"\d", rewritten):
            raise ValueError("The narrative provider introduced an ungrounded numeric claim.")
        result.update(mode="ai_assisted", ai_status="used", narrative=rewritten)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        result["ai_status"] = "rejected_or_unavailable"
    return result


def _call_provider(context: dict[str, Any]) -> str:
    response = httpx.post(
        settings.narrative_api_url,
        headers={"Authorization": f"Bearer {settings.narrative_api_key}"},
        json={
            "model": settings.narrative_model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You rewrite aggregate merchant-health themes only. Never calculate, "
                        "infer, accuse, approve credit, or introduce a number."
                    ),
                },
                {"role": "user", "content": str(context)},
            ],
        },
        timeout=settings.narrative_timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload.get("text"), str):
        return payload["text"]
    return str(payload["choices"][0]["message"]["content"])


def _deterministic_summary(
    *,
    profit: float,
    margin: float,
    available: float,
    pending: float,
    shortage: Any,
    minimum: float,
    runway: int,
    risk_score: int,
    currency: str,
    action_themes: list[str],
) -> str:
    profit_word = "profitable" if profit >= 0 else "loss-making"
    liquidity = (
        f"Cash is projected to fall to {_money(minimum, currency)} on {shortage}, "
        f"leaving {runway} days of runway."
        if shortage
        else f"No cash shortage is projected in the next {runway} days."
    )
    themes = ", ".join(action_themes[:3]) if action_themes else "review the ranked actions"
    return (
        f"The selected period is {profit_word}: contribution profit is {_money(profit, currency)} "
        f"at a {margin:.1f}% return-adjusted margin. Available cash is {_money(available, currency)}, "
        f"while {_money(pending, currency)} is still pending settlement. {liquidity} "
        f"Refund risk is {risk_score}/100, so the next review should focus on {themes}."
    )


def _action_themes(recommendations: dict[str, Any]) -> list[str]:
    themes: list[str] = []
    for item in recommendations.get("items", []):
        code = str(item.get("rule_code") or "").upper()
        theme = (
            "settlement follow-up"
            if "SETTLEMENT" in code or "PAYOUT" in code
            else "refund review"
            if "REFUND" in code or "RETURN" in code
            else "cash preservation"
            if "CASH" in code or "RUNWAY" in code
            else "inventory discipline"
            if "RESTOCK" in code or "INVENTORY" in code
            else "advertising efficiency"
            if "AD" in code or "MARGIN" in code or "PROFIT" in code
            else "merchant review"
        )
        if theme not in themes:
            themes.append(theme)
    return themes[:5]


def _fact(label: str, value: str, explanation: str) -> dict[str, Any]:
    return {"label": label, "value": value, "explanation": explanation}


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _money(value: float, currency: str) -> str:
    symbol = "₹" if currency.upper() == "INR" else f"{currency.upper()} "
    sign = "-" if value < 0 else ""
    return f"{sign}{symbol}{abs(value):,.0f}"


def _band(value: float, *, negative: str, positive: str) -> str:
    return negative if value < 0 else positive


def _margin_band(value: float) -> str:
    return "negative" if value < 0 else "thin" if value < 10 else "healthy"


def _risk_band(value: int) -> str:
    return "high" if value >= 70 else "medium" if value >= 40 else "low"


__all__ = ["build_executive_narrative"]
