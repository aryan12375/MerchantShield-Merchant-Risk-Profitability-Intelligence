from __future__ import annotations

from typing import Any

from backend.services.narrative_service import build_executive_narrative


def _inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    overview = {
        "merchant": {"currency": "INR"},
        "kpis": {
            "contribution_profit": 55000,
            "net_profit_margin": 12.5,
            "available_cash": 80000,
            "pending_settlements": 70000,
            "total_refunds": 45000,
            "refund_risk_score": 68,
        },
    }
    forecast = {
        "shortage_date": "2026-07-29",
        "minimum_balance": -12000,
        "cash_runway_days": 12,
    }
    risks = {"summary": {"open": 4}, "items": []}
    recommendations = {
        "items": [
            {"rule_code": "CASH_RUNWAY_WARNING"},
            {"rule_code": "HIGH_RETURN_PRODUCT"},
        ]
    }
    return overview, forecast, risks, recommendations


def test_deterministic_narrative_keeps_exact_grounded_facts() -> None:
    overview, forecast, risks, recommendations = _inputs()
    result = build_executive_narrative(
        "M001", overview, forecast, risks, recommendations, enable_ai=False
    )
    assert result["mode"] == "deterministic"
    assert "₹55,000" in result["narrative"]
    assert "2026-07-29" in result["narrative"]
    assert result["privacy"]["customer_or_transaction_identifiers_sent"] is False
    assert {fact["label"] for fact in result["grounded_facts"]} >= {
        "Contribution profit",
        "Minimum forecast cash",
    }


def test_ai_provider_gets_aggregate_bands_only_and_cannot_add_numbers() -> None:
    overview, forecast, risks, recommendations = _inputs()
    seen: dict[str, Any] = {}

    def provider(context: dict[str, Any]) -> str:
        seen.update(context)
        return "Profitability is positive, but near-term liquidity and refund patterns need review."

    result = build_executive_narrative(
        "M001",
        overview,
        forecast,
        risks,
        recommendations,
        enable_ai=True,
        provider=provider,
    )
    assert result["mode"] == "ai_assisted"
    assert result["ai_status"] == "used"
    assert "merchant_id" not in seen
    assert "available_cash" not in seen
    assert "55000" not in str(seen)
    assert "2026-07-29" not in str(seen)

    rejected = build_executive_narrative(
        "M001",
        overview,
        forecast,
        risks,
        recommendations,
        enable_ai=True,
        provider=lambda _: "Keep 45000 aside for refunds.",
    )
    assert rejected["mode"] == "deterministic"
    assert rejected["ai_status"] == "rejected_or_unavailable"
