"""Financial analytics and payout reconciliation.

All calculations are deterministic and traceable to persisted records. The
frontend receives already-calculated numbers and never performs finance logic.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ..models import (
    Expense,
    Merchant,
    MerchantMetric,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductProfitability,
    ReturnRecord,
    RiskAlert,
    Settlement,
    UploadBatch,
    utcnow,
)

ORDER_EXCLUDED_STATUSES = {"cancelled", "failed", "rejected"}
RETURN_INCLUDED_STATUSES = {
    "approved",
    "refunded",
    "completed",
    "processed",
    "pending",
    "chargeback",
}
PAID_PAYMENT_STATUSES = {"paid", "refunded", "partially_refunded"}
SETTLED_STATUSES = {"settled", "paid", "completed"}


def settlement_is_received(settlement: Settlement) -> bool:
    """Return whether a payout is proven bank cash rather than merely expected.

    A nonstandard label such as `delayed` can describe either an overdue unpaid
    payout or one that eventually arrived late. A recorded date and positive
    received amount prove the latter regardless of the provider's status text.
    """

    status = settlement.status.lower()
    return status in SETTLED_STATUSES or (
        settlement.settlement_date is not None and _num(settlement.settled_amount) > 0
    )


def profitability_report(
    db: Session,
    merchant_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    persist: bool = False,
    channel: str | None = None,
) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")

    channel_key = _normalise_channel(channel)
    order_query = (
        db.query(Order)
        .options(joinedload(Order.items).joinedload(OrderItem.product), joinedload(Order.payments))
        .filter(Order.merchant_id == merchant_id)
    )
    if start_date:
        order_query = order_query.filter(Order.order_date >= start_date)
    if end_date:
        order_query = order_query.filter(Order.order_date <= end_date)
    all_scope_orders = order_query.order_by(Order.order_date.asc()).all() if channel_key else []
    if channel_key:
        order_query = order_query.filter(
            func.lower(func.trim(Order.marketplace)) == channel_key.lower()
        )
    orders = order_query.order_by(Order.order_date.asc()).all()
    active_orders = [
        order for order in orders if order.status.lower() not in ORDER_EXCLUDED_STATUSES
    ]
    order_ids = [order.id for order in active_orders]
    active_order_ids = set(order_ids)

    returns_query = (
        db.query(ReturnRecord).filter(ReturnRecord.order_id.in_(order_ids)) if order_ids else None
    )
    returns = returns_query.all() if returns_query is not None else []
    returns = [record for record in returns if record.status.lower() in RETURN_INCLUDED_STATUSES]

    settlement_query = (
        db.query(Settlement)
        .join(Payment, Settlement.payment_id == Payment.id)
        .filter(Payment.order_id.in_(order_ids))
        if order_ids
        else None
    )
    settlements = settlement_query.all() if settlement_query is not None else []

    expense_query = db.query(Expense).filter(Expense.merchant_id == merchant_id)
    if start_date:
        expense_query = expense_query.filter(Expense.expense_date >= start_date)
    if end_date:
        expense_query = expense_query.filter(Expense.expense_date <= end_date)
    expenses = expense_query.all()

    expense_amounts, allocation_details = _allocate_expenses_to_channel(
        expenses,
        orders,
        all_scope_orders,
        channel_key,
    )

    products: dict[str, dict[str, Any]] = {}
    order_product_revenue: dict[str, dict[str, float]] = defaultdict(dict)
    order_fees: dict[str, dict[str, float]] = defaultdict(lambda: {"platform": 0.0, "payment": 0.0})
    order_refunds: dict[str, float] = defaultdict(float)

    for settlement in settlements:
        payment = db.get(Payment, settlement.payment_id)
        if payment:
            order_fees[payment.order_id]["platform"] += _num(settlement.platform_fee)
            order_fees[payment.order_id]["payment"] += _num(settlement.payment_fee)

    for record in returns:
        order_refunds[record.order_id] += _num(record.refund_amount)

    # Keep booked demand visible, then reverse cancelled/failed orders explicitly.
    # Costs, delivery, refunds, and payout fees are attributed only to active
    # orders so a cancellation cannot create phantom COGS or double-count a
    # refund. This makes the contribution bridge auditable:
    # booked value - discounts - cancellations - refunds - variable costs.
    for order in orders:
        is_active = order.id in active_order_ids
        for item in order.items:
            product = item.product
            gross = int(item.quantity) * _num(item.unit_price)
            order_product_revenue[order.id][item.product_id] = gross
            bucket = products.setdefault(item.product_id, _empty_product(product))
            bucket["gross_revenue"] += gross
            bucket["discounts"] += _num(item.discount_amount)
            if not is_active:
                bucket["cancellations"] += gross - _num(item.discount_amount)
                continue
            bucket["units_sold"] += int(item.quantity)
            bucket["orders"] += 1
            stored_cost = _num(item.product_cost)
            bucket["product_cost"] += (
                stored_cost if stored_cost else _num(product.unit_cost) * int(item.quantity)
            )
            stored_delivery = _num(item.delivery_cost)
            bucket["delivery_cost"] += (
                stored_delivery
                if stored_delivery
                else _num(product.delivery_cost) * int(item.quantity)
            )

        if not is_active:
            continue
        order_line_total = sum(order_product_revenue[order.id].values())
        for product_id, revenue in order_product_revenue[order.id].items():
            share = revenue / order_line_total if order_line_total else 0
            products[product_id]["platform_fees"] += order_fees[order.id]["platform"] * share
            products[product_id]["payment_fees"] += order_fees[order.id]["payment"] * share

    # Attribute refunds to the supplied product; otherwise allocate over order lines.
    for record in returns:
        if record.product_id and record.product_id in products:
            products[record.product_id]["refunds"] += _num(record.refund_amount)
            products[record.product_id]["returned_orders"].add(record.order_id)
            continue
        line_revenue = order_product_revenue.get(record.order_id, {})
        line_total = sum(line_revenue.values())
        for product_id, revenue in line_revenue.items():
            share = (
                revenue / line_total
                if line_total
                else (1 / len(line_revenue) if line_revenue else 0)
            )
            products[product_id]["refunds"] += _num(record.refund_amount) * share
            products[product_id]["returned_orders"].add(record.order_id)

    ad_shared = 0.0
    inventory_shared = 0.0
    delivery_shared = 0.0
    operating_expenses = 0.0
    fee_expenses = {"platform": 0.0, "payment": 0.0}
    for expense in expenses:
        amount = expense_amounts[expense.id]
        kind = expense.expense_type.lower().replace(" ", "_")
        target = products.get(expense.product_id) if expense.product_id else None
        if _is_advertising(kind):
            if target:
                target["advertising_cost"] += amount
            else:
                ad_shared += amount
        elif _is_inventory(kind):
            if target:
                target["inventory_expenses"] += amount
            else:
                inventory_shared += amount
        elif _is_delivery(kind):
            if target:
                target["delivery_cost"] += amount
            else:
                delivery_shared += amount
        elif "platform" in kind or "marketplace" in kind:
            fee_expenses["platform"] += amount
        elif "payment" in kind or "gateway" in kind:
            fee_expenses["payment"] += amount
        else:
            operating_expenses += amount

    total_gross = sum(product["gross_revenue"] for product in products.values())
    direct_product_cost = sum(product["product_cost"] for product in products.values())
    for product in products.values():
        share = product["gross_revenue"] / total_gross if total_gross else 0
        product["advertising_cost"] += ad_shared * share
        product["delivery_cost"] += delivery_shared * share
        product["platform_fees"] += fee_expenses["platform"] * share
        product["payment_fees"] += fee_expenses["payment"] * share
        # Inventory purchases are a COGS fallback only when uploaded order lines
        # do not already contain product costs, avoiding double-counting.
        if direct_product_cost <= 0:
            product["product_cost"] += product["inventory_expenses"] + inventory_shared * share

    product_rows: list[dict[str, Any]] = []
    for product_id, product in products.items():
        return_adjusted_revenue = (
            product["gross_revenue"]
            - product["discounts"]
            - product["cancellations"]
            - product["refunds"]
        )
        contribution_profit = (
            return_adjusted_revenue
            - product["product_cost"]
            - product["platform_fees"]
            - product["payment_fees"]
            - product["delivery_cost"]
            - product["advertising_cost"]
        )
        contribution_margin = _percent(contribution_profit, return_adjusted_revenue)
        return_rate = _percent(len(product["returned_orders"]), product["orders"])
        row = {
            "product_id": product_id,
            "product_name": product["product_name"],
            "category": product["category"],
            "units_sold": product["units_sold"],
            "orders": product["orders"],
            "gross_revenue": _round(product["gross_revenue"]),
            "discounts": _round(product["discounts"]),
            "cancellations": _round(product["cancellations"]),
            "refunds": _round(product["refunds"]),
            "return_adjusted_revenue": _round(return_adjusted_revenue),
            "product_cost": _round(product["product_cost"]),
            "platform_fees": _round(product["platform_fees"]),
            "payment_fees": _round(product["payment_fees"]),
            "delivery_cost": _round(product["delivery_cost"]),
            "advertising_cost": _round(product["advertising_cost"]),
            "contribution_profit": _round(contribution_profit),
            "contribution_margin": _round(contribution_margin),
            "return_rate": _round(return_rate),
        }
        product_rows.append(row)
    product_rows.sort(key=lambda item: item["contribution_profit"], reverse=True)

    gross_sales = sum(row["gross_revenue"] for row in product_rows)
    discounts = sum(row["discounts"] for row in product_rows)
    cancellations = sum(row["cancellations"] for row in product_rows)
    refunds = sum(row["refunds"] for row in product_rows)
    product_cost = sum(row["product_cost"] for row in product_rows)
    platform_fees = sum(row["platform_fees"] for row in product_rows)
    payment_fees = sum(row["payment_fees"] for row in product_rows)
    delivery_cost = sum(row["delivery_cost"] for row in product_rows)
    advertising = sum(row["advertising_cost"] for row in product_rows)
    net_sales = gross_sales - discounts - cancellations
    return_adjusted = net_sales - refunds
    contribution_profit = (
        return_adjusted - product_cost - platform_fees - payment_fees - delivery_cost - advertising
    )
    contribution_margin = _percent(contribution_profit, return_adjusted)
    operating_profit = contribution_profit - operating_expenses
    operating_margin = _percent(operating_profit, return_adjusted)
    return_rate = _percent(len({record.order_id for record in returns}), len(active_orders))

    categories = _group_products(product_rows, "category")
    monthly = _monthly_series(orders, returns, expenses, settlements, expense_amounts)
    daily = _daily_series(
        orders,
        returns,
        expenses,
        settlements,
        expense_amounts,
        requested_start=start_date,
        requested_end=end_date,
    )
    customers = _customer_summary(active_orders, returns)
    payment_methods = _payment_method_summary(active_orders, settlements)

    summary = {
        "currency": merchant.currency,
        "gross_sales": _round(gross_sales),
        "discounts": _round(discounts),
        "cancellations": _round(cancellations),
        "net_sales": _round(net_sales),
        "refunds": _round(refunds),
        "return_adjusted_revenue": _round(return_adjusted),
        "product_cost": _round(product_cost),
        "advertising_cost": _round(advertising),
        "platform_fees": _round(platform_fees),
        "payment_fees": _round(payment_fees),
        "delivery_cost": _round(delivery_cost),
        "operating_expenses": _round(operating_expenses),
        "contribution_profit": _round(contribution_profit),
        "contribution_margin": _round(contribution_margin),
        "operating_profit": _round(operating_profit),
        "operating_margin": _round(operating_margin),
        "return_rate": _round(return_rate),
        "order_count": len(active_orders),
        "cancelled_orders": len(orders) - len(active_orders),
    }

    if persist and not channel_key:
        as_of = end_date or max((order.order_date for order in orders), default=date.today())
        _persist_profitability(db, merchant_id, as_of, summary, product_rows)

    return {
        "merchant_id": merchant_id,
        "period": {
            "start_date": start_date or min((order.order_date for order in orders), default=None),
            "end_date": end_date or max((order.order_date for order in orders), default=None),
        },
        "summary": summary,
        "products": product_rows,
        "categories": categories,
        "monthly": monthly,
        "daily": daily,
        "customers": customers,
        "payment_methods": payment_methods,
        "scope": {
            "channel": channel_key,
            "expense_allocation": allocation_details,
            "persistence": (
                "Channel-filtered calculations are returned on demand and do not overwrite the "
                "merchant-wide persisted snapshot."
                if channel_key
                else "Merchant-wide results may be persisted when requested."
            ),
        },
    }


def settlement_report(
    db: Session,
    merchant_id: str,
    channel: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    channel_key = _normalise_channel(channel)
    query = (
        db.query(Settlement, Payment, Order)
        .join(Payment, Settlement.payment_id == Payment.id)
        .join(Order, Payment.order_id == Order.id)
        .filter(Order.merchant_id == merchant_id)
    )
    if channel_key:
        query = query.filter(func.lower(func.trim(Order.marketplace)) == channel_key.lower())
    if start_date:
        query = query.filter(Order.order_date >= start_date)
    if end_date:
        query = query.filter(Order.order_date <= end_date)
    rows = query.order_by(Settlement.settlement_date.desc(), Settlement.id.desc()).all()
    items: list[dict[str, Any]] = []
    delayed_count = 0
    delayed_amount = 0.0
    on_hold_amount = 0.0
    delays: list[int] = []
    for settlement, payment, order in rows:
        effective_date = settlement.settlement_date or settlement.scheduled_date
        payout_lead_days = (effective_date - payment.payment_date).days if effective_date else None
        schedule_delay_days = (
            max((settlement.settlement_date - settlement.scheduled_date).days, 0)
            if settlement.settlement_date and settlement.scheduled_date
            else None
        )
        expected_net = (
            _num(settlement.gross_amount)
            - _num(settlement.platform_fee)
            - _num(settlement.payment_fee)
            - _num(settlement.reserve_held)
        )
        received = settlement_is_received(settlement)
        variance = expected_net - _num(settlement.settled_amount) if received else 0.0
        delayed = settlement.status.lower() == "delayed" or (
            schedule_delay_days is not None and schedule_delay_days > 2
        )
        if delayed:
            delayed_count += 1
            delayed_amount += max(expected_net, _num(settlement.settled_amount))
        if settlement.status.lower() in {"on_hold", "held"}:
            on_hold_amount += expected_net
        if payout_lead_days is not None:
            delays.append(payout_lead_days)
        items.append(
            {
                "settlement_id": settlement.id,
                "payment_id": payment.id,
                "order_id": order.id,
                "payment_method": payment.method,
                "payment_date": payment.payment_date,
                "scheduled_date": settlement.scheduled_date,
                "settlement_date": settlement.settlement_date,
                "gross_amount": _round(_num(settlement.gross_amount)),
                "platform_fee": _round(_num(settlement.platform_fee)),
                "payment_fee": _round(_num(settlement.payment_fee)),
                "reserve_held": _round(_num(settlement.reserve_held)),
                "settled_amount": _round(_num(settlement.settled_amount)),
                "expected_net_amount": _round(expected_net),
                "outstanding_amount": _round(expected_net if not received else 0),
                "reconciliation_variance": _round(variance),
                "delay_days": payout_lead_days,
                "schedule_delay_days": schedule_delay_days,
                "status": settlement.status,
                "is_received": received,
                "is_delayed": delayed,
            }
        )
    pending_amount = sum(
        max(
            item["gross_amount"]
            - item["platform_fee"]
            - item["payment_fee"]
            - item["reserve_held"],
            0,
        )
        for item in items
        if not item["is_received"]
    )
    pending_gross_amount = sum(item["gross_amount"] for item in items if not item["is_received"])
    return {
        "scope": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "channel": channel_key,
            "merchant_wide": not any((start_date, end_date, channel_key)),
        },
        "summary": {
            "total_settlements": len(items),
            "settled_amount": _round(
                sum(item["settled_amount"] for item in items if item["is_received"])
            ),
            "received_expected_amount": _round(
                sum(item["expected_net_amount"] for item in items if item["is_received"])
            ),
            "pending_amount": _round(pending_amount),
            "pending_gross_amount": _round(pending_gross_amount),
            "delayed_count": delayed_count,
            "delayed_amount": _round(delayed_amount),
            "on_hold_amount": _round(on_hold_amount),
            "average_delay_days": _round(sum(delays) / len(delays) if delays else 0),
            "reconciliation_variance": _round(
                sum(
                    abs(item["reconciliation_variance"])
                    for item in items
                    if item["is_received"]
                )
            ),
        },
        "items": items,
    }


def overview_report(
    db: Session,
    merchant_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    channel: str | None = None,
) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")
    channel_key = _normalise_channel(channel)
    profitability = profitability_report(
        db,
        merchant_id,
        start_date,
        end_date,
        channel=channel_key,
    )
    settlement = settlement_report(
        db,
        merchant_id,
        channel=channel_key,
        start_date=start_date,
        end_date=end_date,
    )
    summary = profitability["summary"]

    orders_query = db.query(Order).filter(Order.merchant_id == merchant_id)
    if start_date:
        orders_query = orders_query.filter(Order.order_date >= start_date)
    if end_date:
        orders_query = orders_query.filter(Order.order_date <= end_date)
    if channel_key:
        orders_query = orders_query.filter(
            func.lower(func.trim(Order.marketplace)) == channel_key.lower()
        )
    orders = orders_query.all()
    order_ids = [order.id for order in orders]
    payments = db.query(Payment).filter(Payment.order_id.in_(order_ids)).all() if order_ids else []
    returns = (
        db.query(ReturnRecord).filter(ReturnRecord.order_id.in_(order_ids)).all()
        if order_ids
        else []
    )
    returns = [record for record in returns if record.status.lower() in RETURN_INCLUDED_STATUSES]
    settlements = (
        db.query(Settlement)
        .join(Payment, Settlement.payment_id == Payment.id)
        .filter(Payment.order_id.in_(order_ids))
        .all()
        if order_ids
        else []
    )
    paid_payment_total = sum(
        _num(payment.amount)
        for payment in payments
        if payment.status.lower() in PAID_PAYMENT_STATUSES
    )
    covered_payment_ids = {settlement.payment_id for settlement in settlements}
    unsettled_payments = sum(
        _num(payment.amount)
        for payment in payments
        if payment.status.lower() in PAID_PAYMENT_STATUSES and payment.id not in covered_payment_ids
    )
    settled_cash = settlement["summary"]["settled_amount"]
    pending = settlement["summary"]["pending_amount"] + unsettled_payments

    # `opening_cash` is a current bank-available snapshot for the prototype,
    # not a historical period-opening balance. Replaying all historical payouts
    # and expenses here would double count activity already reflected in it.
    available_cash = _num(merchant.opening_cash)

    refunded_orders = {
        record.order_id for record in returns if record.status.lower() in RETURN_INCLUDED_STATUSES
    }
    healthy_base = [
        order for order in orders if order.status.lower() not in ORDER_EXCLUDED_STATUSES
    ]
    healthy_orders = [order for order in healthy_base if order.id not in refunded_orders]
    healthy_percent = _percent(len(healthy_orders), len(healthy_base))
    failed_payments = sum(payment.status.lower() == "failed" for payment in payments)
    failed_rate = _percent(failed_payments, len(payments))
    base_risk_score = min(
        100,
        round(
            summary["return_rate"] * 2.2
            + failed_rate * 1.2
            + settlement["summary"]["average_delay_days"] * 4
        ),
    )
    strongest_open_alert = None
    if not channel_key:
        strongest_open_alert = (
            db.query(RiskAlert)
            .filter(RiskAlert.merchant_id == merchant_id, RiskAlert.status == "open")
            .order_by(RiskAlert.risk_score.desc())
            .first()
        )
    strongest_alert_score = strongest_open_alert.risk_score if strongest_open_alert else None
    risk_score = (
        round((base_risk_score + strongest_alert_score) / 2)
        if strongest_alert_score is not None
        else base_risk_score
    )
    health_score_explanation = _health_score_breakdown(
        summary,
        pending,
        failed_rate,
        settlement["summary"],
    )
    health_score = health_score_explanation["score"]
    latest_upload = (
        db.query(UploadBatch)
        .filter(UploadBatch.merchant_id == merchant_id)
        .order_by(UploadBatch.created_at.desc())
        .first()
    )
    last_data_upload_at = (
        latest_upload.completed_at or latest_upload.created_at if latest_upload else None
    )

    urgent_alert: dict[str, Any] | None = None
    if available_cash < 0:
        urgent_alert = {
            "level": "high",
            "title": "Available cash is below zero",
            "message": f"The current bank-cash snapshot is below zero by ₹{abs(available_cash):,.0f}.",
        }
    elif summary["contribution_profit"] < 0:
        urgent_alert = {
            "level": "high",
            "title": "Return-adjusted profit is negative",
            "message": f"The selected period produced a ₹{abs(summary['contribution_profit']):,.0f} contribution loss.",
        }
    elif pending > settled_cash * 0.4 and pending > 0:
        urgent_alert = {
            "level": "medium",
            "title": "A large share of cash is still pending",
            "message": f"₹{pending:,.0f} remains unsettled and is not yet bank-available cash.",
        }

    recent_order_value = sum(_num(order.gross_amount) for order in orders)
    data_summary = {
        "orders": {"count": len(orders), "value": _round(recent_order_value)},
        "payments": {"count": len(payments), "value": _round(paid_payment_total)},
        "refunds": {"count": len(returns), "value": _round(summary["refunds"])},
        "settlements": {"count": len(settlements), "value": _round(settled_cash)},
    }
    return {
        "merchant": {"id": merchant.id, "name": merchant.name, "currency": merchant.currency},
        "last_data_upload_at": last_data_upload_at,
        "period": profitability["period"],
        "kpis": {
            "gross_sales": summary["gross_sales"],
            "net_sales": summary["net_sales"],
            "settled_cash": _round(settled_cash),
            "pending_settlements": _round(pending),
            "total_refunds": summary["refunds"],
            "cancellation_value": summary["cancellations"],
            "contribution_profit": summary["contribution_profit"],
            "net_profit_margin": summary["contribution_margin"],
            "operating_expenses": summary["operating_expenses"],
            "operating_profit": summary["operating_profit"],
            "operating_margin": summary["operating_margin"],
            "available_cash": _round(available_cash),
            "cash_runway_days": None,
            "settlement_delays_amount": settlement["summary"]["delayed_amount"],
            "refund_risk_score": int(risk_score),
            "healthy_orders_percent": _round(healthy_percent),
        },
        "health_score": health_score,
        "health_label": _health_label(health_score),
        "health_score_explanation": health_score_explanation,
        "risk_score_explanation": {
            "merchant_base_score": int(base_risk_score),
            "strongest_open_alert_score": strongest_alert_score,
            "method": (
                "Channel-filtered refund/payment/settlement base score; merchant-wide alerts are not "
                "mixed into a channel view."
                if channel_key
                else "Average of the merchant-wide refund/payment/settlement base score and the "
                "strongest open explainable alert; base score only when no alert is open."
            ),
        },
        "urgent_alert": urgent_alert,
        "profitability_series": profitability["daily"],
        "data_summary": data_summary,
        "scope": {
            **profitability["scope"],
            "cash_scope": (
                "Available cash and the attached forecast remain merchant-wide because bank cash is "
                "not reliably attributable to one sales channel."
                if channel_key
                else "Merchant-wide"
            ),
        },
    }


def _persist_profitability(
    db: Session,
    merchant_id: str,
    as_of: date,
    summary: dict[str, Any],
    products: list[dict[str, Any]],
) -> None:
    metric = (
        db.query(MerchantMetric)
        .filter(MerchantMetric.merchant_id == merchant_id, MerchantMetric.as_of_date == as_of)
        .one_or_none()
    )
    if metric is None:
        metric = MerchantMetric(merchant_id=merchant_id, as_of_date=as_of)
        db.add(metric)
    metric.gross_sales = summary["gross_sales"]
    metric.net_sales = summary["net_sales"]
    metric.refunds = summary["refunds"]
    metric.contribution_profit = summary["contribution_profit"]
    metric.contribution_margin = summary["contribution_margin"]
    metric.calculated_at = utcnow()

    for row in products:
        snapshot = (
            db.query(ProductProfitability)
            .filter(
                ProductProfitability.merchant_id == merchant_id,
                ProductProfitability.product_id == row["product_id"],
                ProductProfitability.as_of_date == as_of,
            )
            .one_or_none()
        )
        if snapshot is None:
            snapshot = ProductProfitability(
                merchant_id=merchant_id, product_id=row["product_id"], as_of_date=as_of
            )
            db.add(snapshot)
        for field in (
            "units_sold",
            "gross_revenue",
            "discounts",
            "refunds",
            "product_cost",
            "platform_fees",
            "payment_fees",
            "delivery_cost",
            "advertising_cost",
            "contribution_profit",
            "contribution_margin",
            "return_rate",
        ):
            setattr(snapshot, field, row[field])
        snapshot.calculated_at = utcnow()
    db.flush()


def _empty_product(product: Product) -> dict[str, Any]:
    return {
        "product_name": product.name,
        "category": product.category,
        "units_sold": 0,
        "orders": 0,
        "gross_revenue": 0.0,
        "discounts": 0.0,
        "cancellations": 0.0,
        "refunds": 0.0,
        "product_cost": 0.0,
        "platform_fees": 0.0,
        "payment_fees": 0.0,
        "delivery_cost": 0.0,
        "advertising_cost": 0.0,
        "inventory_expenses": 0.0,
        "returned_orders": set(),
    }


def _group_products(products: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for product in products:
        name = str(product[field])
        for metric in (
            "gross_revenue",
            "discounts",
            "cancellations",
            "refunds",
            "product_cost",
            "advertising_cost",
            "platform_fees",
            "payment_fees",
            "delivery_cost",
            "contribution_profit",
        ):
            grouped[name][metric] += float(product[metric])
        grouped[name]["orders"] += int(product["orders"])
    rows: list[dict[str, Any]] = []
    for name, metrics in grouped.items():
        revenue = (
            metrics["gross_revenue"]
            - metrics["discounts"]
            - metrics["cancellations"]
            - metrics["refunds"]
        )
        rows.append(
            {
                field: name,
                **{key: _round(value) for key, value in metrics.items()},
                "contribution_margin": _round(_percent(metrics["contribution_profit"], revenue)),
            }
        )
    return sorted(rows, key=lambda item: item["contribution_profit"], reverse=True)


def _allocate_expenses_to_channel(
    expenses: list[Expense],
    selected_orders: list[Order],
    all_scope_orders: list[Order],
    channel: str | None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Allocate period expenses without pretending shared spend is channel-native.

    Uploaded expenses do not currently carry a marketplace dimension. For a
    channel view, shared expenses therefore use the selected channel's share of
    active booked gross sales. Product-tagged expenses use that product's own
    channel sales share. The response exposes the method and factors so the
    resulting contribution bridge is reviewable rather than silently allocated.
    """

    if channel is None:
        return (
            {expense.id: _num(expense.amount) for expense in expenses},
            {
                "method": "merchant_wide_actuals",
                "description": "Uploaded expenses are included at their recorded merchant-wide value.",
                "shared_expense_factor": 1.0,
            },
        )

    selected_gross, selected_product_gross = _active_sales_basis(selected_orders)
    all_gross, all_product_gross = _active_sales_basis(all_scope_orders)
    shared_factor = selected_gross / all_gross if all_gross else 0.0
    amounts: dict[str, float] = {}
    product_factors: dict[str, float] = {}
    for expense in expenses:
        if expense.product_id:
            factor = product_factors.setdefault(
                expense.product_id,
                (
                    selected_product_gross.get(expense.product_id, 0.0)
                    / all_product_gross[expense.product_id]
                    if all_product_gross.get(expense.product_id, 0.0)
                    else 0.0
                ),
            )
        else:
            factor = shared_factor
        amounts[expense.id] = _num(expense.amount) * factor

    return (
        amounts,
        {
            "method": "active_gross_sales_share",
            "description": (
                "Expenses have no source channel field. Shared expenses are allocated by the selected "
                "channel's share of active booked gross sales in the period; product-tagged expenses "
                "use that product's channel sales share."
            ),
            "shared_expense_factor": _round(shared_factor),
            "selected_channel_gross_basis": _round(selected_gross),
            "merchant_gross_basis": _round(all_gross),
            "product_specific_factors": {
                product_id: _round(factor) for product_id, factor in sorted(product_factors.items())
            },
        },
    )


def _active_sales_basis(orders: list[Order]) -> tuple[float, dict[str, float]]:
    total = 0.0
    by_product: dict[str, float] = defaultdict(float)
    for order in orders:
        if order.status.lower() in ORDER_EXCLUDED_STATUSES:
            continue
        order_total = 0.0
        for item in order.items:
            gross = int(item.quantity) * _num(item.unit_price)
            order_total += gross
            by_product[item.product_id] += gross
        total += order_total or _num(order.gross_amount)
    return total, dict(by_product)


def _normalise_channel(channel: str | None) -> str | None:
    if channel is None:
        return None
    value = channel.strip()
    return value or None


def _monthly_series(
    orders: list[Order],
    returns: list[ReturnRecord],
    expenses: list[Expense],
    settlements: list[Settlement],
    expense_amounts: dict[str, float],
) -> list[dict[str, Any]]:
    series: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for order in orders:
        key = order.order_date.strftime("%Y-%m")
        series[key]["gross_sales"] += _num(order.gross_amount)
        series[key]["discounts"] += _num(order.discount_amount)
        if order.status.lower() in ORDER_EXCLUDED_STATUSES:
            series[key]["cancellations"] += max(
                _num(order.gross_amount) - _num(order.discount_amount),
                0,
            )
            continue
        series[key]["product_cost"] += sum(
            _num(item.product_cost) or _num(item.product.unit_cost) * int(item.quantity)
            for item in order.items
        )
        series[key]["delivery_cost"] += sum(
            _num(item.delivery_cost) or _num(item.product.delivery_cost) * int(item.quantity)
            for item in order.items
        )
    for record in returns:
        series[record.return_date.strftime("%Y-%m")]["refunds"] += _num(record.refund_amount)
    for expense in expenses:
        key = expense.expense_date.strftime("%Y-%m")
        kind = expense.expense_type.lower().replace(" ", "_")
        amount = expense_amounts[expense.id]
        if _is_advertising(kind):
            series[key]["advertising_cost"] += amount
        elif _is_delivery(kind):
            series[key]["delivery_cost"] += amount
        elif "platform" in kind or "marketplace" in kind:
            series[key]["platform_fees"] += amount
        elif "payment" in kind or "gateway" in kind:
            series[key]["payment_fees"] += amount
        elif not _is_inventory(kind):
            series[key]["operating_expenses"] += amount
    for settlement in settlements:
        payment_date = (
            settlement.payment.payment_date if settlement.payment else settlement.settlement_date
        )
        if payment_date is None:
            continue
        key = payment_date.strftime("%Y-%m")
        series[key]["platform_fees"] += _num(settlement.platform_fee)
        series[key]["payment_fees"] += _num(settlement.payment_fee)
    rows: list[dict[str, Any]] = []
    for month, values in sorted(series.items()):
        net_sales = values["gross_sales"] - values["discounts"] - values["cancellations"]
        return_adjusted_revenue = net_sales - values["refunds"]
        contribution_profit = (
            return_adjusted_revenue
            - values["product_cost"]
            - values["delivery_cost"]
            - values["advertising_cost"]
            - values["platform_fees"]
            - values["payment_fees"]
        )
        operating_profit = contribution_profit - values["operating_expenses"]
        rows.append(
            {
                "period": month,
                "gross_sales": _round(values["gross_sales"]),
                "cancellations": _round(values["cancellations"]),
                "net_sales": _round(net_sales),
                "refunds": _round(values["refunds"]),
                "contribution_profit": _round(contribution_profit),
                "contribution_margin": _round(
                    _percent(contribution_profit, return_adjusted_revenue)
                ),
                "operating_expenses": _round(values["operating_expenses"]),
                "operating_profit": _round(operating_profit),
                "operating_margin": _round(_percent(operating_profit, return_adjusted_revenue)),
            }
        )
    return rows


def _daily_series(
    orders: list[Order],
    returns: list[ReturnRecord],
    expenses: list[Expense],
    settlements: list[Settlement],
    expense_amounts: dict[str, float],
    requested_start: date | None,
    requested_end: date | None,
) -> list[dict[str, Any]]:
    """Build a continuous daily contribution bridge for the overview chart.

    Refunds and settlement fees are attributed to the originating order/payment
    date so a selected order cohort remains inside the requested chart range.
    Monthly detail retains its operational transaction-date view.
    """

    series: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    order_dates = {order.id: order.order_date for order in orders}
    for order in orders:
        values = series[order.order_date]
        values["gross_sales"] += _num(order.gross_amount)
        values["discounts"] += _num(order.discount_amount)
        if order.status.lower() in ORDER_EXCLUDED_STATUSES:
            values["cancellations"] += max(
                _num(order.gross_amount) - _num(order.discount_amount),
                0,
            )
            continue
        values["product_cost"] += sum(
            _num(item.product_cost) or _num(item.product.unit_cost) * int(item.quantity)
            for item in order.items
        )
        values["delivery_cost"] += sum(
            _num(item.delivery_cost) or _num(item.product.delivery_cost) * int(item.quantity)
            for item in order.items
        )
    for record in returns:
        economic_date = order_dates.get(record.order_id, record.return_date)
        series[economic_date]["refunds"] += _num(record.refund_amount)
    for expense in expenses:
        values = series[expense.expense_date]
        kind = expense.expense_type.lower().replace(" ", "_")
        amount = expense_amounts[expense.id]
        if _is_advertising(kind):
            values["advertising_cost"] += amount
        elif _is_delivery(kind):
            values["delivery_cost"] += amount
        elif "platform" in kind or "marketplace" in kind:
            values["platform_fees"] += amount
        elif "payment" in kind or "gateway" in kind:
            values["payment_fees"] += amount
        elif not _is_inventory(kind):
            values["operating_expenses"] += amount
    for settlement in settlements:
        payment_date = (
            settlement.payment.payment_date if settlement.payment else settlement.settlement_date
        )
        if payment_date is None:
            continue
        series[payment_date]["platform_fees"] += _num(settlement.platform_fee)
        series[payment_date]["payment_fees"] += _num(settlement.payment_fee)

    if not series and not (requested_start and requested_end):
        return []
    start = requested_start or min(series)
    end = requested_end or max(series)
    if start > end:
        return []

    rows: list[dict[str, Any]] = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        values = series[day]
        net_sales = values["gross_sales"] - values["discounts"] - values["cancellations"]
        return_adjusted_revenue = net_sales - values["refunds"]
        contribution_profit = (
            return_adjusted_revenue
            - values["product_cost"]
            - values["delivery_cost"]
            - values["advertising_cost"]
            - values["platform_fees"]
            - values["payment_fees"]
        )
        operating_profit = contribution_profit - values["operating_expenses"]
        rows.append(
            {
                "date": day,
                "gross_sales": _round(values["gross_sales"]),
                "revenue": _round(values["gross_sales"]),
                "cancellations": _round(values["cancellations"]),
                "refunds": _round(values["refunds"]),
                "contribution_profit": _round(contribution_profit),
                "contribution_margin": _round(
                    _percent(contribution_profit, return_adjusted_revenue)
                ),
                "operating_profit": _round(operating_profit),
            }
        )
    return rows


def _customer_summary(orders: list[Order], returns: list[ReturnRecord]) -> list[dict[str, Any]]:
    by_customer: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"orders": 0, "gross_sales": 0.0, "refunds": 0, "refund_amount": 0.0}
    )
    order_customer = {order.id: order.customer_id for order in orders}
    for order in orders:
        bucket = by_customer[order.customer_id]
        bucket["orders"] += 1
        bucket["gross_sales"] += _num(order.gross_amount) - _num(order.discount_amount)
    for record in returns:
        customer_id = record.customer_id or order_customer.get(record.order_id)
        if customer_id:
            by_customer[customer_id]["refunds"] += 1
            by_customer[customer_id]["refund_amount"] += _num(record.refund_amount)
    rows = [
        {
            "customer_id": customer_id,
            **{
                key: _round(value) if isinstance(value, float) else value
                for key, value in values.items()
            },
            "refund_rate": _round(_percent(values["refunds"], values["orders"])),
        }
        for customer_id, values in by_customer.items()
    ]
    return sorted(rows, key=lambda item: (item["refund_rate"], item["refund_amount"]), reverse=True)


def _payment_method_summary(
    orders: list[Order], settlements: list[Settlement]
) -> list[dict[str, Any]]:
    order_map = {order.id: order for order in orders}
    grouped: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"payments": 0, "paid_amount": 0.0, "settled_amount": 0.0, "delays": []}
    )
    payment_map: dict[str, Payment] = {}
    for order in orders:
        for payment in order.payments:
            payment_map[payment.id] = payment
            bucket = grouped[payment.method]
            bucket["payments"] += 1
            bucket["paid_amount"] += _num(payment.amount)
    for settlement in settlements:
        payment = payment_map.get(settlement.payment_id)
        if not payment or payment.order_id not in order_map:
            continue
        bucket = grouped[payment.method]
        bucket["settled_amount"] += _num(settlement.settled_amount)
        if settlement.settlement_date:
            bucket["delays"].append((settlement.settlement_date - payment.payment_date).days)
    return [
        {
            "payment_method": method,
            "payments": values["payments"],
            "paid_amount": _round(values["paid_amount"]),
            "settled_amount": _round(values["settled_amount"]),
            "average_settlement_delay_days": _round(
                sum(values["delays"]) / len(values["delays"]) if values["delays"] else 0
            ),
        }
        for method, values in sorted(grouped.items())
    ]


def _health_score(
    summary: dict[str, Any],
    pending: float,
    failed_rate: float,
    settlement_summary: dict[str, Any],
) -> int:
    return _health_score_breakdown(summary, pending, failed_rate, settlement_summary)["score"]


def _health_score_breakdown(
    summary: dict[str, Any],
    pending: float,
    failed_rate: float,
    settlement_summary: dict[str, Any],
) -> dict[str, Any]:
    deductions: dict[str, float] = {}
    margin = summary["contribution_margin"]
    if margin < 0:
        deductions["contribution_margin"] = 35
    elif margin < 8:
        deductions["contribution_margin"] = 18
    elif margin < 15:
        deductions["contribution_margin"] = 8
    else:
        deductions["contribution_margin"] = 0
    deductions["return_rate"] = min(summary["return_rate"] * 0.8, 25)
    deductions["failed_payment_rate"] = min(failed_rate * 0.5, 12)
    deductions["settlement_lead_time"] = min(
        settlement_summary["average_delay_days"] * 2,
        15,
    )
    if pending > summary["gross_sales"] * 0.35 and pending > 0:
        deductions["high_pending_cash"] = 10
    else:
        deductions["high_pending_cash"] = 0
    raw_score = 100 - sum(deductions.values())
    return {
        "score": max(0, min(100, round(raw_score))),
        "raw_score": _round(raw_score),
        "starting_score": 100,
        "deductions": {key: _round(value) for key, value in deductions.items()},
        "method": "100 minus deterministic margin, return, failed-payment, payout-lead, and pending-cash deductions.",
    }


def _health_label(score: int) -> str:
    if score >= 80:
        return "Healthy"
    if score >= 60:
        return "Needs attention"
    if score >= 40:
        return "At risk"
    return "Critical"


def _is_advertising(value: str) -> bool:
    return any(token in value for token in ("ad", "advert", "marketing", "promotion"))


def _is_inventory(value: str) -> bool:
    return any(
        token in value for token in ("inventory", "supplier", "purchase", "cost_of_goods", "cogs")
    )


def _is_delivery(value: str) -> bool:
    return any(token in value for token in ("delivery", "shipping", "courier", "logistics"))


def _num(value: Any) -> float:
    return float(value or 0)


def _round(value: float) -> float:
    return round(float(value), 2)


def _percent(numerator: float, denominator: float) -> float:
    return (float(numerator) / float(denominator) * 100) if denominator else 0.0


__all__ = [
    "ORDER_EXCLUDED_STATUSES",
    "PAID_PAYMENT_STATUSES",
    "RETURN_INCLUDED_STATUSES",
    "SETTLED_STATUSES",
    "overview_report",
    "profitability_report",
    "settlement_is_received",
    "settlement_report",
]
