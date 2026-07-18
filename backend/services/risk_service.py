"""Explainable merchant-risk rules for human review."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean, median, pstdev
from typing import Any

from sqlalchemy.orm import Session

from ..models import Merchant, Order, Payment, ReturnRecord, RiskAlert, Settlement, utcnow
from .analytics_service import RETURN_INCLUDED_STATUSES, profitability_report
from .settings_service import merchant_settings


def generate_risk_alerts(db: Session, merchant_id: str) -> list[RiskAlert]:
    if db.get(Merchant, merchant_id) is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")
    controls = merchant_settings(db, merchant_id)
    refund_rate_threshold = float(controls["refund_rate_threshold"])
    repeated_refund_count = int(controls["repeated_refund_count"])
    configured_large_refund = float(controls["large_refund_threshold"])
    orders = db.query(Order).filter(Order.merchant_id == merchant_id).all()
    order_ids = [order.id for order in orders]
    payments = db.query(Payment).filter(Payment.order_id.in_(order_ids)).all() if order_ids else []
    returns = (
        db.query(ReturnRecord).filter(ReturnRecord.order_id.in_(order_ids)).all()
        if order_ids
        else []
    )
    returns = [record for record in returns if record.status.lower() in RETURN_INCLUDED_STATUSES]
    payment_ids = [payment.id for payment in payments]
    settlements = (
        db.query(Settlement).filter(Settlement.payment_id.in_(payment_ids)).all()
        if payment_ids
        else []
    )
    order_map = {order.id: order for order in orders}
    candidates: list[dict[str, Any]] = []

    # A chargeback is a realised negative merchant outcome and a high-priority
    # review event, not merely a rejected/requested return and never an automatic
    # accusation against the customer.
    for record in returns:
        if record.status.lower() != "chargeback":
            continue
        candidates.append(
            _candidate(
                "return",
                record.id,
                "CHARGEBACK_REVIEW",
                88,
                "Chargeback requires evidence review",
                [
                    f"A chargeback of ₹{float(record.refund_amount or 0):,.0f} reduced the merchant outcome for order {record.order_id}.",
                    "The status records a payout reversal; it does not by itself establish customer fraud.",
                ],
                {
                    "order_id": record.order_id,
                    "refund_amount": round(float(record.refund_amount or 0), 2),
                    "return_status": "chargeback",
                },
                "Review the dispute reason, delivery evidence, customer communication, and processor deadline manually.",
            )
        )

    # Refund amount exceeds the original order's net value.
    for record in returns:
        order = order_map.get(record.order_id)
        if not order:
            continue
        order_value = float(order.gross_amount or 0) - float(order.discount_amount or 0)
        refund = float(record.refund_amount or 0)
        if refund > order_value + 0.01:
            candidates.append(
                _candidate(
                    "return",
                    record.id,
                    "REFUND_EXCEEDS_ORDER",
                    92,
                    "Refund exceeds original order value",
                    [
                        f"Refund ₹{refund:,.0f} is greater than the order's ₹{order_value:,.0f} net value."
                    ],
                    {
                        "refund_amount": round(refund, 2),
                        "order_value": round(order_value, 2),
                        "order_id": order.id,
                    },
                    "Pause payout adjustment and manually verify the refund and original payment.",
                )
            )

    # Large refund outliers.
    refund_amounts = [float(record.refund_amount or 0) for record in returns]
    refund_average = mean(refund_amounts) if refund_amounts else 0
    refund_sigma = pstdev(refund_amounts) if len(refund_amounts) > 1 else 0
    statistical_threshold = refund_average + 2 * refund_sigma
    large_threshold = min(
        value for value in (configured_large_refund, statistical_threshold) if value > 0
    ) if configured_large_refund > 0 and statistical_threshold > 0 else max(
        configured_large_refund, statistical_threshold
    )
    for record in returns:
        amount = float(record.refund_amount or 0)
        if amount >= large_threshold and len(refund_amounts) >= 3:
            candidates.append(
                _candidate(
                    "return",
                    record.id,
                    "UNUSUALLY_LARGE_REFUND",
                    min(88, 60 + round(amount / max(refund_average, 1) * 5)),
                    "Unusually large refund",
                    [
                        f"₹{amount:,.0f} is materially above the merchant's ₹{refund_average:,.0f} average refund."
                    ],
                    {
                        "refund_amount": round(amount, 2),
                        "merchant_average": round(refund_average, 2),
                        "threshold": round(large_threshold, 2),
                    },
                    "Verify the return evidence, approval history, and payout deduction before closing the alert.",
                )
            )

    # Repeat-refund customers compared with the merchant baseline.
    customer_orders: dict[str, set[str]] = defaultdict(set)
    customer_returns: dict[str, list[ReturnRecord]] = defaultdict(list)
    for order in orders:
        customer_orders[order.customer_id].add(order.id)
    for record in returns:
        order = order_map.get(record.order_id)
        customer_id = record.customer_id or (order.customer_id if order else None)
        if customer_id:
            customer_returns[customer_id].append(record)
    merchant_rate = len({record.order_id for record in returns}) / len(orders) if orders else 0
    for customer_id, customer_refunds in customer_returns.items():
        order_count = len(customer_orders[customer_id])
        refund_count = len({record.order_id for record in customer_refunds})
        customer_rate = refund_count / order_count if order_count else 0
        multiplier = (
            customer_rate / merchant_rate if merchant_rate else (4 if refund_count >= 3 else 0)
        )
        if refund_count >= repeated_refund_count and (multiplier >= 3 or customer_rate >= 0.65):
            score = min(95, 55 + refund_count * 5 + round(min(multiplier, 6) * 4))
            span = (
                max(record.return_date for record in customer_refunds)
                - min(record.return_date for record in customer_refunds)
            ).days + 1
            candidates.append(
                _candidate(
                    "customer",
                    customer_id,
                    "REPEATED_CUSTOMER_REFUNDS",
                    score,
                    "Repeated refunds from one customer",
                    [
                        f"{refund_count} refunded orders were linked to this customer across {span} days.",
                        f"Refund rate is {multiplier:.1f}× the merchant average."
                        if merchant_rate
                        else "Refund activity is high despite no stable merchant baseline.",
                    ],
                    {
                        "customer_orders": order_count,
                        "customer_refunds": refund_count,
                        "customer_refund_rate": round(customer_rate * 100, 2),
                        "merchant_refund_rate": round(merchant_rate * 100, 2),
                        "multiple": round(multiplier, 2),
                    },
                    "Review the customer's order history, return reasons, and delivery evidence manually.",
                )
            )

    # Product concentration and category-relative return spikes.
    profitability = profitability_report(db, merchant_id)
    product_rows = profitability["products"]
    category_rates: dict[str, list[float]] = defaultdict(list)
    for row in product_rows:
        category_rates[row["category"]].append(float(row["return_rate"]))
    for row in product_rows:
        baseline = mean(category_rates[row["category"]]) if category_rates[row["category"]] else 0
        multiple = row["return_rate"] / baseline if baseline else 0
        if row["orders"] >= 3 and row["return_rate"] >= refund_rate_threshold:
            score = min(90, round(48 + row["return_rate"] * 0.45 + max(multiple - 1, 0) * 8))
            candidates.append(
                _candidate(
                    "product",
                    row["product_id"],
                    "PRODUCT_RETURN_SPIKE",
                    score,
                    "Product return rate exceeds the configured threshold",
                    [
                        f"{row['product_name']} has a {row['return_rate']:.1f}% return rate across {row['orders']} orders.",
                        f"The merchant review threshold is {refund_rate_threshold:.1f}%; the category baseline is {baseline:.1f}%.",
                    ],
                    {
                        "product_return_rate": row["return_rate"],
                        "category_return_rate": round(baseline, 2),
                        "multiple": round(multiple, 2),
                        "configured_threshold": refund_rate_threshold,
                    },
                    "Review product quality, listing accuracy, sizing, and recent return reasons.",
                )
            )

    # Repeated failed payments by customer.
    failed_by_customer: dict[str, list[Payment]] = defaultdict(list)
    for payment in payments:
        if payment.status.lower() == "failed" and payment.order_id in order_map:
            failed_by_customer[order_map[payment.order_id].customer_id].append(payment)
    for customer_id, failures in failed_by_customer.items():
        if len(failures) >= 3:
            candidates.append(
                _candidate(
                    "customer",
                    customer_id,
                    "REPEATED_PAYMENT_FAILURES",
                    min(85, 45 + len(failures) * 7),
                    "Repeated failed-payment activity",
                    [f"{len(failures)} failed attempts are linked to this customer."],
                    {
                        "failed_payments": len(failures),
                        "methods": sorted({payment.method for payment in failures}),
                    },
                    "Check failure reasons and velocity; do not block a legitimate customer without manual review.",
                )
            )

    # Repeated cancellations can indicate checkout friction, inventory issues,
    # or review-worthy order behaviour. The signal is deliberately framed for
    # human investigation rather than as a fraud conclusion.
    cancelled_statuses = {"cancelled", "canceled"}
    merchant_cancellation_rate = (
        sum(order.status.lower() in cancelled_statuses for order in orders) / len(orders)
        if orders
        else 0
    )
    orders_by_customer: dict[str, list[Order]] = defaultdict(list)
    for order in orders:
        orders_by_customer[order.customer_id].append(order)
    for customer_id, customer_order_rows in orders_by_customer.items():
        cancelled = [
            order for order in customer_order_rows if order.status.lower() in cancelled_statuses
        ]
        cancellation_rate = len(cancelled) / len(customer_order_rows) if customer_order_rows else 0
        if len(cancelled) >= 3 and (
            cancellation_rate >= 0.5
            or cancellation_rate >= max(merchant_cancellation_rate * 2.5, 0.3)
        ):
            span_days = (
                max(order.order_date for order in cancelled)
                - min(order.order_date for order in cancelled)
            ).days + 1
            candidates.append(
                _candidate(
                    "customer",
                    customer_id,
                    "RAPID_CANCELLATION_CYCLE",
                    min(88, round(50 + len(cancelled) * 6 + cancellation_rate * 20)),
                    "Repeated order cancellations need review",
                    [
                        f"{len(cancelled)} of {len(customer_order_rows)} orders were cancelled ({cancellation_rate * 100:.1f}%).",
                        f"The cancellations occurred across {span_days} days; the merchant baseline is {merchant_cancellation_rate * 100:.1f}%.",
                    ],
                    {
                        "customer_orders": len(customer_order_rows),
                        "cancelled_orders": len(cancelled),
                        "cancellation_rate": round(cancellation_rate * 100, 2),
                        "merchant_cancellation_rate": round(merchant_cancellation_rate * 100, 2),
                        "span_days": span_days,
                    },
                    "Review cancellation reasons, fulfilment availability, and payment outcomes before changing customer access.",
                )
            )

    # Same-day order velocity grouped by pseudonymous device. This is useful
    # supporting evidence only when paired with cancellations or failures.
    device_days: dict[tuple[str, Any], list[Order]] = defaultdict(list)
    failed_order_ids = {
        payment.order_id for payment in payments if payment.status.lower() == "failed"
    }
    for order in orders:
        if order.device_id:
            device_days[(order.device_id, order.order_date)].append(order)
    velocity_by_device: dict[str, tuple[Any, list[Order]]] = {}
    for (device_id, order_date), day_orders in device_days.items():
        existing = velocity_by_device.get(device_id)
        if existing is None or len(day_orders) > len(existing[1]):
            velocity_by_device[device_id] = (order_date, day_orders)
    for device_id, (order_date, day_orders) in velocity_by_device.items():
        cancellations = sum(order.status.lower() in cancelled_statuses for order in day_orders)
        failures = sum(order.id in failed_order_ids for order in day_orders)
        if len(day_orders) >= 4 and cancellations + failures >= 2:
            candidates.append(
                _candidate(
                    "device",
                    device_id,
                    "ORDER_VELOCITY_CLUSTER",
                    min(86, 45 + len(day_orders) * 5 + (cancellations + failures) * 4),
                    "Same-day order velocity cluster",
                    [
                        f"{len(day_orders)} orders shared this device on {order_date.isoformat()}.",
                        f"The cluster includes {cancellations} cancellations and {failures} failed payments.",
                    ],
                    {
                        "order_date": order_date.isoformat(),
                        "orders": len(day_orders),
                        "cancellations": cancellations,
                        "failed_payments": failures,
                        "order_ids": sorted(order.id for order in day_orders),
                    },
                    "Review order timing, payment outcomes, and fulfilment evidence; allow for shared household or business devices.",
                )
            )

    # Orders followed very quickly by a return.
    quick_returns_by_customer: dict[str, list[str]] = defaultdict(list)
    for record in returns:
        order = order_map.get(record.order_id)
        if not order:
            continue
        comparison_date = order.delivery_date or order.order_date
        turnaround = (record.return_date - comparison_date).days
        if 0 <= turnaround <= 2:
            quick_returns_by_customer[order.customer_id].append(order.id)
    for customer_id, quick_orders in quick_returns_by_customer.items():
        if len(quick_orders) >= 3:
            candidates.append(
                _candidate(
                    "customer",
                    customer_id,
                    "RAPID_RETURN_CYCLE",
                    min(88, 55 + len(quick_orders) * 6),
                    "Several orders were returned unusually quickly",
                    [
                        f"{len(quick_orders)} returns were requested within two days of delivery or order creation."
                    ],
                    {"rapid_returns": len(quick_orders), "order_ids": sorted(quick_orders)},
                    "Review timestamps, delivery confirmation, and return reasons for this sequence.",
                )
            )

    # Delayed settlements grouped by payment method. A marketplace's ordinary
    # payout lead time is not itself a delay: compare the actual payout with its
    # expected schedule whenever that schedule is known.
    payment_map = {payment.id: payment for payment in payments}
    delays_by_method: dict[str, list[tuple[Settlement, int, str, bool]]] = defaultdict(list)
    for settlement in settlements:
        payment = payment_map.get(settlement.payment_id)
        if not payment:
            continue
        status_flagged = settlement.status.lower() in {"delayed", "on_hold", "held"}
        if settlement.scheduled_date is not None:
            delay_basis = "scheduled_date"
            delay = (
                max((settlement.settlement_date - settlement.scheduled_date).days, 0)
                if settlement.settlement_date is not None
                else 0
            )
            exceeds_delay_threshold = settlement.settlement_date is not None and delay > 5
        else:
            delay_basis = "payment_date_fallback"
            delay = (
                max((settlement.settlement_date - payment.payment_date).days, 0)
                if settlement.settlement_date is not None
                else 0
            )
            exceeds_delay_threshold = settlement.settlement_date is not None and delay > 5
        if status_flagged or exceeds_delay_threshold:
            delays_by_method[payment.method].append(
                (settlement, delay, delay_basis, status_flagged)
            )
    for method, delayed in delays_by_method.items():
        amount = sum(
            max(
                float(item.gross_amount or 0)
                - float(item.platform_fee or 0)
                - float(item.payment_fee or 0),
                0,
            )
            for item, _, _, _ in delayed
        )
        average_delay = mean(delay for _, delay, _, _ in delayed)
        schedule_based = sum(basis == "scheduled_date" for _, _, basis, _ in delayed)
        payment_lead_fallbacks = len(delayed) - schedule_based
        status_flagged = sum(flagged for _, _, _, flagged in delayed)
        timing_evidence = (
            f"Measured lateness averages {average_delay:.1f} days across the flagged batches; "
            "payment lead is used only when no expected settlement date exists."
            if average_delay > 0
            else "The batches are status-flagged as delayed or on hold; no additional "
            "schedule-based lateness was measurable."
        )
        candidates.append(
            _candidate(
                "payment_method",
                method,
                "ABNORMAL_SETTLEMENT_DELAY",
                min(90, round(45 + len(delayed) * 4 + average_delay * 3)),
                "Settlement delays or holds require reconciliation",
                [
                    f"{len(delayed)} {method} settlements show delay or hold evidence.",
                    timing_evidence,
                ],
                {
                    "delayed_settlements": len(delayed),
                    "average_delay_days": round(average_delay, 2),
                    "affected_amount": round(amount, 2),
                    "schedule_based_settlements": schedule_based,
                    "payment_lead_fallback_settlements": payment_lead_fallbacks,
                    "status_flagged_settlements": status_flagged,
                    "settlement_ids": sorted(item.id for item, _, _, _ in delayed),
                },
                "Reconcile payout references and follow up with the payment or marketplace channel.",
            )
        )

    # Unusually large order values (review, never accusation).
    order_values = [
        float(order.gross_amount or 0) - float(order.discount_amount or 0) for order in orders
    ]
    median_order = median(order_values) if order_values else 0
    median_absolute_deviation = (
        median(abs(value - median_order) for value in order_values) if order_values else 0
    )
    order_threshold = max(
        50_000,
        median_order * 5,
        median_order + 6 * median_absolute_deviation,
    )
    if len(order_values) >= 10:
        for order, value in zip(orders, order_values, strict=True):
            if value > order_threshold:
                candidates.append(
                    _candidate(
                        "order",
                        order.id,
                        "UNUSUALLY_LARGE_ORDER",
                        58,
                        "Order amount is an outlier",
                        [
                            f"INR {value:,.0f} exceeds the review threshold of INR {order_threshold:,.0f}.",
                            f"The merchant median is INR {median_order:,.0f} across {len(order_values)} orders.",
                        ],
                        {
                            "order_amount": round(value, 2),
                            "median_order_amount": round(median_order, 2),
                            "median_absolute_deviation": round(median_absolute_deviation, 2),
                            "threshold": round(order_threshold, 2),
                            "multiple_of_median": round(value / median_order, 2)
                            if median_order
                            else None,
                            "sample_size": len(order_values),
                        },
                        "Review the order, payment, delivery, and customer context manually; a high value alone is not evidence of fraud.",
                    )
                )

    return _upsert_candidates(db, merchant_id, candidates)


def risk_alerts_report(
    db: Session,
    merchant_id: str,
    status: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    query = db.query(RiskAlert).filter(RiskAlert.merchant_id == merchant_id)
    if status:
        query = query.filter(RiskAlert.status == status)
    if level:
        query = query.filter(RiskAlert.risk_level == level)
    alerts = query.order_by(RiskAlert.risk_score.desc(), RiskAlert.created_at.desc()).all()
    return {
        "summary": {
            "total": len(alerts),
            "high": sum(alert.risk_level == "high" for alert in alerts),
            "medium": sum(alert.risk_level == "medium" for alert in alerts),
            "low": sum(alert.risk_level == "low" for alert in alerts),
            "open": sum(alert.status == "open" for alert in alerts),
        },
        "items": [_alert_dict(alert) for alert in alerts],
    }


def update_alert_status(db: Session, alert_id: str, status: str) -> dict[str, Any]:
    allowed = {"open", "reviewed", "dismissed"}
    if status not in allowed:
        raise ValueError(f"status must be one of {', '.join(sorted(allowed))}")
    alert = db.get(RiskAlert, alert_id)
    if alert is None:
        raise LookupError(f"Risk alert {alert_id} was not found.")
    alert.status = status
    alert.updated_at = utcnow()
    db.commit()
    return _alert_dict(alert)


def _candidate(
    entity_type: str,
    entity_id: str | None,
    rule_code: str,
    score: int,
    title: str,
    reasons: list[str],
    supporting_values: dict[str, Any],
    action: str,
) -> dict[str, Any]:
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "rule_code": rule_code,
        "risk_score": max(0, min(100, int(score))),
        "risk_level": _risk_level(score),
        "title": title,
        "reasons": reasons,
        "supporting_values": supporting_values,
        "recommended_action": action,
    }


def _upsert_candidates(
    db: Session, merchant_id: str, candidates: list[dict[str, Any]]
) -> list[RiskAlert]:
    existing = db.query(RiskAlert).filter(RiskAlert.merchant_id == merchant_id).all()
    by_key = {(item.rule_code, item.entity_type, item.entity_id or ""): item for item in existing}
    active_keys: set[tuple[str, str, str]] = set()
    active: list[RiskAlert] = []
    for candidate in candidates:
        key = (candidate["rule_code"], candidate["entity_type"], candidate["entity_id"] or "")
        active_keys.add(key)
        alert = by_key.get(key)
        if alert is None:
            alert = RiskAlert(merchant_id=merchant_id, status="open")
            db.add(alert)
        for field, value in candidate.items():
            setattr(alert, field, value)
        alert.updated_at = utcnow()
        active.append(alert)
    for key, alert in by_key.items():
        if key not in active_keys and alert.status == "open":
            alert.status = "dismissed"
            alert.updated_at = utcnow()
    db.flush()
    return sorted(active, key=lambda item: item.risk_score, reverse=True)


def _alert_dict(alert: RiskAlert) -> dict[str, Any]:
    return {
        "id": alert.id,
        "entity_type": alert.entity_type,
        "entity_id": alert.entity_id,
        "rule_code": alert.rule_code,
        "risk_score": alert.risk_score,
        "risk_level": alert.risk_level,
        "title": alert.title,
        "reasons": alert.reasons or [],
        "supporting_values": alert.supporting_values or {},
        "recommended_action": alert.recommended_action,
        "status": alert.status,
        "created_at": alert.created_at,
    }


def _risk_level(score: int) -> str:
    if score >= 60:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


__all__ = ["generate_risk_alerts", "risk_alerts_report", "update_alert_status"]
