"""Orchestrates a complete, repeatable merchant analysis run."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from ..models import MerchantMetric, utcnow
from .analytics_service import overview_report, profitability_report, settlement_report
from .cashflow_service import apply_cashflow_context, forecast_cashflow
from .recommendation_service import generate_recommendations
from .risk_service import generate_risk_alerts


def run_analysis(
    db: Session,
    merchant_id: str,
    as_of_date: date | None = None,
    opening_balance: float | None = None,
) -> dict[str, Any]:
    calculated_at = utcnow()
    profitability = profitability_report(db, merchant_id, end_date=as_of_date, persist=True)
    forecasts = {
        days: forecast_cashflow(
            db,
            merchant_id,
            days=days,
            opening_balance=opening_balance,
            as_of_date=as_of_date,
            persist=True,
        )
        for days in (7, 14, 30)
    }
    alerts = generate_risk_alerts(db, merchant_id)
    recommendations = generate_recommendations(db, merchant_id, as_of_date=as_of_date)
    overview = overview_report(db, merchant_id, end_date=as_of_date)
    apply_cashflow_context(overview, forecasts[30])

    as_of = as_of_date or profitability["period"]["end_date"] or date.today()
    metric = (
        db.query(MerchantMetric)
        .filter(MerchantMetric.merchant_id == merchant_id, MerchantMetric.as_of_date == as_of)
        .one_or_none()
    )
    if metric is None:
        metric = MerchantMetric(merchant_id=merchant_id, as_of_date=as_of)
        db.add(metric)
    settlement = settlement_report(db, merchant_id)["summary"]
    summary = profitability["summary"]
    metric.gross_sales = summary["gross_sales"]
    metric.net_sales = summary["net_sales"]
    metric.refunds = summary["refunds"]
    metric.contribution_profit = summary["contribution_profit"]
    metric.contribution_margin = summary["contribution_margin"]
    metric.settled_cash = settlement["settled_amount"]
    metric.pending_settlements = settlement["pending_amount"]
    metric.health_score = overview["health_score"]
    metric.calculated_at = calculated_at
    db.commit()
    return {
        "merchant_id": merchant_id,
        "calculated_at": calculated_at,
        "overview": overview,
        "risk_alerts_generated": len(alerts),
        "recommendations_generated": len(recommendations),
        "forecast_days": [7, 14, 30],
    }


__all__ = ["run_analysis"]
