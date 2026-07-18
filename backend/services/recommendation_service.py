"""Deterministic recommendations grounded in calculated merchant metrics."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    Inventory,
    Merchant,
    Order,
    Payment,
    Recommendation,
    ReturnRecord,
    utcnow,
)
from .analytics_service import RETURN_INCLUDED_STATUSES, profitability_report, settlement_report
from .cashflow_service import forecast_cashflow


def generate_recommendations(
    db: Session,
    merchant_id: str,
    as_of_date: date | None = None,
) -> list[Recommendation]:
    if db.get(Merchant, merchant_id) is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")
    profitability = profitability_report(db, merchant_id)
    settlements = settlement_report(db, merchant_id)
    forecast = forecast_cashflow(db, merchant_id, days=30, as_of_date=as_of_date)
    candidates: list[dict[str, Any]] = []

    for product in profitability["products"]:
        if product["contribution_profit"] < 0:
            recoverable = abs(product["contribution_profit"])
            candidates.append(
                _candidate(
                    "product",
                    product["product_id"],
                    "NEGATIVE_PRODUCT_MARGIN",
                    "high",
                    f"Protect margin on {product['product_name']}",
                    f"Return-adjusted contribution margin is {product['contribution_margin']:.1f}% and the product lost INR {recoverable:,.0f}.",
                    "Pause discretionary advertising and review price, product cost, delivery cost, and return reasons before scaling sales.",
                    {
                        "contribution_margin": product["contribution_margin"],
                        "contribution_profit": product["contribution_profit"],
                        "advertising_cost": product["advertising_cost"],
                    },
                    f"Recover up to INR {recoverable:,.0f} of current-period loss",
                )
            )
        elif product["advertising_cost"] > 10_000 and product["contribution_margin"] < 8:
            candidates.append(
                _candidate(
                    "product",
                    product["product_id"],
                    "LOW_RETURN_ON_AD_SPEND",
                    "medium",
                    f"Reduce inefficient advertising for {product['product_name']}",
                    f"Advertising spend is INR {product['advertising_cost']:,.0f} while contribution margin is only {product['contribution_margin']:.1f}%.",
                    "Reduce bids or budget, then restore spend only after return-adjusted margin improves.",
                    {
                        "advertising_cost": product["advertising_cost"],
                        "contribution_margin": product["contribution_margin"],
                    },
                    f"Protect INR {product['advertising_cost']:,.0f} of ad spend",
                )
            )
        if product["return_rate"] >= 18 and product["orders"] >= 3:
            candidates.append(
                _candidate(
                    "product",
                    product["product_id"],
                    "HIGH_RETURN_PRODUCT",
                    "high" if product["return_rate"] >= 30 else "medium",
                    f"Review high-return SKU {product['product_name']}",
                    f"The product's return rate is {product['return_rate']:.1f}% and refunds total INR {product['refunds']:,.0f}.",
                    "Inspect quality, sizing, listing images, description accuracy, and the most common return reasons.",
                    {
                        "return_rate": product["return_rate"],
                        "refunds": product["refunds"],
                        "orders": product["orders"],
                    },
                    f"Reduce avoidable refunds from INR {product['refunds']:,.0f}",
                )
            )

    merchant_order_ids = [
        order_id
        for (order_id,) in db.query(Order.id).filter(Order.merchant_id == merchant_id).all()
    ]
    merchant_returns = (
        db.query(ReturnRecord).filter(ReturnRecord.order_id.in_(merchant_order_ids)).all()
        if merchant_order_ids
        else []
    )
    chargebacks = [
        record
        for record in merchant_returns
        if record.status.lower() in RETURN_INCLUDED_STATUSES
        and record.status.lower() == "chargeback"
    ]
    if chargebacks:
        chargeback_amount = sum(float(record.refund_amount or 0) for record in chargebacks)
        candidates.append(
            _candidate(
                "merchant",
                merchant_id,
                "REVIEW_CHARGEBACKS",
                "high",
                "Review open chargeback evidence",
                f"{len(chargebacks)} chargeback(s) reduced return-adjusted revenue by INR {chargeback_amount:,.0f}.",
                "Prioritise processor deadlines, reconcile the payout reversal, and review delivery and customer evidence manually; do not infer fraud from status alone.",
                {
                    "chargeback_count": len(chargebacks),
                    "chargeback_amount": round(chargeback_amount, 2),
                    "return_ids": sorted(record.id for record in chargebacks),
                },
                f"Reconcile INR {chargeback_amount:,.0f} of chargeback exposure",
            )
        )

    settlement_summary = settlements["summary"]
    if settlement_summary["delayed_count"] > 0:
        candidates.append(
            _candidate(
                "merchant",
                merchant_id,
                "FOLLOW_UP_DELAYED_SETTLEMENTS",
                "high" if settlement_summary["delayed_amount"] > 50_000 else "medium",
                "Follow up on delayed settlements",
                f"{settlement_summary['delayed_count']} settlements representing INR {settlement_summary['delayed_amount']:,.0f} are delayed.",
                "Reconcile payment references and contact the affected marketplace or acquirer with the delayed settlement IDs.",
                {
                    "delayed_count": settlement_summary["delayed_count"],
                    "delayed_amount": settlement_summary["delayed_amount"],
                    "average_delay_days": settlement_summary["average_delay_days"],
                },
                f"Accelerate access to INR {settlement_summary['delayed_amount']:,.0f}",
            )
        )
    if settlement_summary["reconciliation_variance"] > 100:
        candidates.append(
            _candidate(
                "merchant",
                merchant_id,
                "RECONCILIATION_VARIANCE",
                "medium",
                "Reconcile payout exceptions",
                f"Expected and recorded settlement values differ by INR {settlement_summary['reconciliation_variance']:,.0f} in aggregate.",
                "Compare gross payments, fees, reserves, and payout references before closing the accounting period.",
                {"variance": settlement_summary["reconciliation_variance"]},
                f"Explain INR {settlement_summary['reconciliation_variance']:,.0f} of payout variance",
            )
        )

    if forecast["shortage_date"]:
        shortage = abs(min(forecast["minimum_balance"], 0))
        days_until = (
            forecast["shortage_date"] - date.fromisoformat(forecast["assumptions"]["as_of_date"])
        ).days
        candidates.append(
            _candidate(
                "merchant",
                merchant_id,
                "CASH_SHORTAGE_FORECAST",
                "critical",
                f"Prepare for a cash shortfall in {days_until} days",
                f"Forecast cash becomes negative on {forecast['shortage_date'].isoformat()}, reaching a minimum of INR {forecast['minimum_balance']:,.0f}.",
                "Delay non-essential advertising or inventory purchases, accelerate delayed settlements, and review supplier payment timing. Seek human financial advice before using credit.",
                {
                    "shortage_date": forecast["shortage_date"].isoformat(),
                    "minimum_balance": forecast["minimum_balance"],
                    "expected_outflows": forecast["expected_outflows"],
                },
                f"Avoid an estimated INR {shortage:,.0f} cash gap",
            )
        )
    else:
        expected_refunds_14 = sum(day["expected_refunds"] for day in forecast["daily"][:14])
        if expected_refunds_14 > 0:
            candidates.append(
                _candidate(
                    "merchant",
                    merchant_id,
                    "REFUND_CASH_RESERVE",
                    "medium",
                    "Keep cash aside for expected refunds",
                    f"The forecast includes INR {expected_refunds_14:,.0f} of refunds over the next 14 days.",
                    f"Ring-fence at least INR {expected_refunds_14:,.0f} until the next payout cycle is reconciled.",
                    {
                        "expected_refunds_14_days": round(expected_refunds_14, 2),
                        "projected_closing_balance": forecast["projected_closing_balance"],
                    },
                    f"Protect INR {expected_refunds_14:,.0f} of refund liquidity",
                )
            )

    candidates.extend(_inventory_recommendations(db, merchant_id, profitability))
    candidates.extend(_payment_recommendations(db, merchant_id))
    return _upsert_candidates(db, merchant_id, candidates)


def recommendations_report(
    db: Session,
    merchant_id: str,
    status: str | None = None,
    severity: str | None = None,
) -> dict[str, Any]:
    query = db.query(Recommendation).filter(Recommendation.merchant_id == merchant_id)
    if status:
        query = query.filter(Recommendation.status == status)
    if severity:
        query = query.filter(Recommendation.severity == severity)
    severity_order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    items = query.order_by(Recommendation.generated_at.desc()).all()
    items.sort(
        key=lambda item: (severity_order.get(item.severity, 0), item.generated_at), reverse=True
    )
    return {
        "summary": {
            "total": len(items),
            "critical": sum(item.severity == "critical" for item in items),
            "high": sum(item.severity == "high" for item in items),
            "medium": sum(item.severity == "medium" for item in items),
            "open": sum(item.status == "open" for item in items),
        },
        "items": [_recommendation_dict(item) for item in items],
    }


def update_recommendation_status(
    db: Session, recommendation_id: str, status: str
) -> dict[str, Any]:
    allowed = {"open", "in_progress", "completed", "dismissed"}
    if status not in allowed:
        raise ValueError(f"status must be one of {', '.join(sorted(allowed))}")
    recommendation = db.get(Recommendation, recommendation_id)
    if recommendation is None:
        raise LookupError(f"Recommendation {recommendation_id} was not found.")
    recommendation.status = status
    recommendation.updated_at = utcnow()
    db.commit()
    return _recommendation_dict(recommendation)


def _inventory_recommendations(
    db: Session,
    merchant_id: str,
    profitability: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = (
        db.query(Inventory)
        .filter(Inventory.merchant_id == merchant_id)
        .order_by(Inventory.snapshot_date.desc())
        .all()
    )
    latest: dict[str, Inventory] = {}
    for row in rows:
        latest.setdefault(row.product_id, row)
    product_lookup = {row["product_id"]: row for row in profitability["products"]}
    history_days = _analysis_days(profitability)
    candidates: list[dict[str, Any]] = []
    for product_id, inventory in latest.items():
        product = product_lookup.get(product_id)
        if not product:
            continue
        daily_units = product["units_sold"] / history_days if history_days else 0
        days_cover = inventory.closing_stock / daily_units if daily_units > 0 else 999
        if days_cover >= 36 and (
            product["contribution_margin"] < 10 or product["return_rate"] >= 15
        ):
            candidates.append(
                _candidate(
                    "product",
                    product_id,
                    "DELAY_RESTOCK",
                    "medium",
                    f"Delay restocking {product['product_name']}",
                    f"Current inventory covers about {round(days_cover)} days while return-adjusted margin is {product['contribution_margin']:.1f}%.",
                    "Use existing stock before placing another supplier order; reassess demand and returns first.",
                    {
                        "inventory_days": round(days_cover, 1),
                        "closing_stock": inventory.closing_stock,
                        "contribution_margin": product["contribution_margin"],
                    },
                    "Avoid tying additional cash up in slow or weak-margin stock",
                )
            )
        elif (
            inventory.closing_stock <= inventory.reorder_point
            and product["contribution_margin"] >= 15
            and product["return_rate"] < 12
        ):
            candidates.append(
                _candidate(
                    "product",
                    product_id,
                    "REORDER_HEALTHY_PRODUCT",
                    "low",
                    f"Consider replenishing {product['product_name']}",
                    f"Stock is {inventory.closing_stock}, at or below the reorder point of {inventory.reorder_point}, with a {product['contribution_margin']:.1f}% margin.",
                    "Confirm supplier lead time and forecast cash headroom before placing a measured reorder.",
                    {
                        "closing_stock": inventory.closing_stock,
                        "reorder_point": inventory.reorder_point,
                        "contribution_margin": product["contribution_margin"],
                    },
                    "Reduce the risk of a profitable SKU stocking out",
                )
            )
    return candidates


def _payment_recommendations(db: Session, merchant_id: str) -> list[dict[str, Any]]:
    orders = db.query(Order).filter(Order.merchant_id == merchant_id).all()
    order_ids = [order.id for order in orders]
    payments = db.query(Payment).filter(Payment.order_id.in_(order_ids)).all() if order_ids else []
    by_method: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "failed": 0})
    for payment in payments:
        by_method[payment.method]["total"] += 1
        by_method[payment.method]["failed"] += payment.status.lower() == "failed"
    candidates: list[dict[str, Any]] = []
    for method, values in by_method.items():
        rate = values["failed"] / values["total"] * 100 if values["total"] else 0
        if values["failed"] >= 3 and rate >= 15:
            candidates.append(
                _candidate(
                    "payment_method",
                    method,
                    "PAYMENT_FAILURE_RATE",
                    "medium",
                    f"Investigate {method} payment failures",
                    f"{values['failed']} of {values['total']} attempts failed ({rate:.1f}%).",
                    "Review gateway failure codes and checkout friction; separate technical declines from risk decisions.",
                    {
                        "failed_payments": values["failed"],
                        "total_payments": values["total"],
                        "failure_rate": round(rate, 2),
                    },
                    "Recover legitimate sales currently lost at payment",
                )
            )
    return candidates


def _candidate(
    entity_type: str,
    entity_id: str | None,
    rule_code: str,
    severity: str,
    title: str,
    rationale: str,
    action: str,
    supporting_metric: dict[str, Any],
    potential_impact: str,
) -> dict[str, Any]:
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "rule_code": rule_code,
        "severity": severity,
        "title": title,
        "rationale": rationale,
        "action": action,
        "supporting_metric": supporting_metric,
        "potential_impact": potential_impact,
    }


def _upsert_candidates(
    db: Session, merchant_id: str, candidates: list[dict[str, Any]]
) -> list[Recommendation]:
    existing = db.query(Recommendation).filter(Recommendation.merchant_id == merchant_id).all()
    by_key = {(item.rule_code, item.entity_type, item.entity_id or ""): item for item in existing}
    active_keys: set[tuple[str, str, str]] = set()
    active: list[Recommendation] = []
    for candidate in candidates:
        key = (candidate["rule_code"], candidate["entity_type"], candidate["entity_id"] or "")
        active_keys.add(key)
        recommendation = by_key.get(key)
        if recommendation is None:
            recommendation = Recommendation(merchant_id=merchant_id, status="open")
            db.add(recommendation)
        for field, value in candidate.items():
            setattr(recommendation, field, value)
        recommendation.updated_at = utcnow()
        active.append(recommendation)
    for key, recommendation in by_key.items():
        if key not in active_keys and recommendation.status == "open":
            recommendation.status = "dismissed"
            recommendation.updated_at = utcnow()
    db.flush()
    return active


def _recommendation_dict(item: Recommendation) -> dict[str, Any]:
    return {
        "id": item.id,
        "entity_type": item.entity_type,
        "entity_id": item.entity_id,
        "rule_code": item.rule_code,
        "severity": item.severity,
        "title": item.title,
        "rationale": item.rationale,
        "action": item.action,
        "supporting_metric": item.supporting_metric or {},
        "potential_impact": item.potential_impact,
        "status": item.status,
        "generated_at": item.generated_at,
    }


def _analysis_days(profitability: dict[str, Any]) -> int:
    start = profitability["period"]["start_date"]
    end = profitability["period"]["end_date"]
    if not start or not end:
        return 30
    return max((end - start).days + 1, 1)


__all__ = ["generate_recommendations", "recommendations_report", "update_recommendation_status"]
