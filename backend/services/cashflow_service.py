"""Transparent 7/14/30-day cash-flow forecasting."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    DailyCashflow,
    Expense,
    Merchant,
    MerchantMetric,
    Order,
    Payment,
    ReturnRecord,
    Settlement,
    utcnow,
)
from .analytics_service import (
    ORDER_EXCLUDED_STATUSES,
    PAID_PAYMENT_STATUSES,
    settlement_is_received,
)

ALLOWED_HORIZONS = {7, 14, 30}
RETURN_FORECAST_STATUSES = {"pending", "approved", "processing", "chargeback"}


def forecast_cashflow(
    db: Session,
    merchant_id: str,
    days: int = 30,
    opening_balance: float | None = None,
    as_of_date: date | None = None,
    persist: bool = False,
) -> dict[str, Any]:
    if days not in ALLOWED_HORIZONS:
        raise ValueError("days must be one of 7, 14, or 30")
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")

    orders = (
        db.query(Order)
        .filter(Order.merchant_id == merchant_id, Order.status.notin_(ORDER_EXCLUDED_STATUSES))
        .order_by(Order.order_date.asc())
        .all()
    )
    latest_snapshot = (
        db.query(MerchantMetric.as_of_date)
        .filter(MerchantMetric.merchant_id == merchant_id)
        .order_by(MerchantMetric.as_of_date.desc())
        .first()
    )
    # With no explicit anchor, prefer the latest completed analysis snapshot,
    # then the newest merchant order. This keeps an uploaded demo or portfolio
    # snapshot reproducible instead of advancing it with the wall clock.
    as_of = as_of_date or (
        latest_snapshot[0]
        if latest_snapshot is not None
        else max((order.order_date for order in orders), default=date.today())
    )
    start = as_of + timedelta(days=1)
    end = as_of + timedelta(days=days)
    order_ids = [order.id for order in orders]
    payments = db.query(Payment).filter(Payment.order_id.in_(order_ids)).all() if order_ids else []
    payment_ids = [payment.id for payment in payments]
    settlements = (
        db.query(Settlement).filter(Settlement.payment_id.in_(payment_ids)).all()
        if payment_ids
        else []
    )
    returns = (
        db.query(ReturnRecord).filter(ReturnRecord.order_id.in_(order_ids)).all()
        if order_ids
        else []
    )
    expenses = db.query(Expense).filter(Expense.merchant_id == merchant_id).all()

    historical_end = max(
        (order.order_date for order in orders if order.order_date <= as_of), default=None
    )
    if historical_end is None:
        historical_end = max((order.order_date for order in orders), default=as_of)
    lookback_start = historical_end - timedelta(days=55)
    historical_orders = [
        order for order in orders if lookback_start <= order.order_date <= historical_end
    ]
    historical_order_ids = {order.id for order in historical_orders}
    known_future_order_dates = {order.order_date for order in orders if order.order_date > as_of}

    daily_sales: dict[date, float] = defaultdict(float)
    weekday_sales: dict[int, list[float]] = defaultdict(list)
    for order in historical_orders:
        daily_sales[order.order_date] += max(
            float(order.gross_amount or 0) - float(order.discount_amount or 0), 0
        )
    for offset in range(56):
        observed_date = lookback_start + timedelta(days=offset)
        weekday_sales[observed_date.weekday()].append(daily_sales.get(observed_date, 0.0))
    nonzero_days = [value for value in daily_sales.values() if value > 0]
    overall_daily_sales = mean(nonzero_days) if nonzero_days else 0.0
    weekday_average = {
        weekday: mean(values) if any(values) else overall_daily_sales
        for weekday, values in weekday_sales.items()
    }

    historical_payments = [
        payment for payment in payments if payment.order_id in historical_order_ids
    ]
    successful_payments = [
        payment
        for payment in historical_payments
        if payment.status.lower() in PAID_PAYMENT_STATUSES
    ]
    payment_success_rate = (
        len(successful_payments) / len(historical_payments) if historical_payments else 0.92
    )
    total_settlement_gross = sum(float(item.gross_amount or 0) for item in settlements)
    total_settlement_fees = sum(
        float(item.platform_fee or 0) + float(item.payment_fee or 0) for item in settlements
    )
    fee_rate = total_settlement_fees / total_settlement_gross if total_settlement_gross else 0.045
    historical_sales_total = sum(daily_sales.values())
    recent_refunds = [
        record for record in returns if lookback_start <= record.return_date <= historical_end
    ]
    refund_rate = (
        sum(float(record.refund_amount or 0) for record in recent_refunds) / historical_sales_total
        if historical_sales_total
        else 0.08
    )
    refund_rate = min(max(refund_rate, 0), 0.5)

    scheduled_settlements: dict[date, float] = defaultdict(float)
    for settlement in settlements:
        if (
            settlement_is_received(settlement)
            and settlement.settlement_date
            and settlement.settlement_date <= as_of
        ):
            continue
        due = settlement.scheduled_date or settlement.settlement_date
        if due is None:
            due = start + timedelta(days=2)
        if due < start:
            due = start
        if due <= end:
            expected = float(settlement.settled_amount or 0)
            if expected <= 0:
                expected = max(
                    float(settlement.gross_amount or 0)
                    - float(settlement.platform_fee or 0)
                    - float(settlement.payment_fee or 0)
                    - float(settlement.reserve_held or 0),
                    0,
                )
            scheduled_settlements[due] += expected

    pending_payment_ids = {settlement.payment_id for settlement in settlements}
    average_delay = _average_settlement_delay(payments, settlements)
    for payment in payments:
        if payment.status.lower() not in PAID_PAYMENT_STATUSES or payment.id in pending_payment_ids:
            continue
        due = max(payment.payment_date + timedelta(days=average_delay), start)
        if due <= end:
            scheduled_settlements[due] += float(payment.amount or 0) * (1 - fee_rate)

    scheduled_expenses: dict[date, float] = defaultdict(float)
    for expense in expenses:
        if expense.status.lower() in {"paid", "completed", "cancelled"}:
            continue
        due = expense.due_date or expense.expense_date
        if due < start:
            due = start
        if due <= end:
            scheduled_expenses[due] += float(expense.amount or 0)

    known_refunds: dict[date, float] = defaultdict(float)
    for record in returns:
        if record.status.lower() not in RETURN_FORECAST_STATUSES:
            continue
        due = max(record.return_date, start)
        if due <= end:
            known_refunds[due] += float(record.refund_amount or 0)

    # Merchant.opening_cash is the current bank-available snapshot. Zero is a
    # valid current balance and must not trigger a replay of historical flows.
    starting_cash = (
        float(opening_balance) if opening_balance is not None else float(merchant.opening_cash or 0)
    )

    daily: list[dict[str, Any]] = []
    balance = starting_cash
    for offset in range(1, days + 1):
        forecast_date = as_of + timedelta(days=offset)
        opening = balance
        sale_origin_date = forecast_date - timedelta(days=average_delay)
        # A completed sale is not bank-available cash. Modelled sales become a
        # cash receipt only after the observed average payout lag. Uploaded
        # future orders are excluded from this baseline because their payments
        # and settlements are already handled as known cash movements above.
        if sale_origin_date > as_of and sale_origin_date not in known_future_order_dates:
            base_sales = weekday_average.get(sale_origin_date.weekday(), overall_daily_sales)
            estimated_sales = max(base_sales * payment_success_rate, 0)
        else:
            estimated_sales = 0.0
        fees = estimated_sales * fee_rate
        modelled_refunds = estimated_sales * refund_rate
        refunds_out = known_refunds.get(forecast_date, 0.0) + modelled_refunds
        settlement_in = scheduled_settlements.get(forecast_date, 0.0)
        expense_out = scheduled_expenses.get(forecast_date, 0.0)
        total_inflows = settlement_in + estimated_sales
        total_outflows = refunds_out + expense_out + fees
        balance = opening + total_inflows - total_outflows
        daily.append(
            {
                "date": forecast_date,
                "opening_balance": _round(opening),
                "scheduled_settlements": _round(settlement_in),
                "estimated_sales": _round(estimated_sales),
                "expected_refunds": _round(refunds_out),
                "scheduled_expenses": _round(expense_out),
                "estimated_fees": _round(fees),
                "total_inflows": _round(total_inflows),
                "total_outflows": _round(total_outflows),
                "closing_balance": _round(balance),
            }
        )

    shortage_date = next((item["date"] for item in daily if item["closing_balance"] < 0), None)
    cash_runway_days = (shortage_date - as_of).days if shortage_date else days
    response = {
        "merchant_id": merchant_id,
        "horizon_days": days,
        "opening_balance": _round(starting_cash),
        "expected_inflows": _round(sum(item["total_inflows"] for item in daily)),
        "expected_outflows": _round(sum(item["total_outflows"] for item in daily)),
        "projected_closing_balance": daily[-1]["closing_balance"]
        if daily
        else _round(starting_cash),
        "minimum_balance": min(
            (item["closing_balance"] for item in daily), default=_round(starting_cash)
        ),
        "shortage_date": shortage_date,
        "cash_runway_days": cash_runway_days,
        "confidence": _confidence(len(historical_orders), len(settlements)),
        "assumptions": {
            "as_of_date": as_of.isoformat(),
            "history_days": 56,
            "average_daily_sales": _round(overall_daily_sales),
            "payment_success_rate": _round(payment_success_rate * 100),
            "refund_rate": _round(refund_rate * 100),
            "fee_rate": _round(fee_rate * 100),
            "average_settlement_delay_days": average_delay,
            "modelled_sales_receipt_lag_days": average_delay,
            "estimated_sales_field": (
                "Modelled gross sales receipts recognised as cash only after the average settlement delay; "
                "estimated fees remain a separate outflow."
            ),
            "known_settlements_are_net": True,
            "cash_runway_method": (
                "Calendar days from the forecast as-of date to the first negative closing balance; "
                "the selected horizon when no shortage is forecast."
            ),
            "method": (
                "weekday moving-average sales baseline shifted by the average settlement delay, "
                "plus scheduled known net cash movements"
            ),
        },
        "daily": daily,
    }
    if persist:
        _persist_forecast(db, merchant_id, days, daily)
    return response


def apply_cashflow_context(
    overview: dict[str, Any],
    forecast: dict[str, Any],
) -> dict[str, Any]:
    """Attach one forecast-derived runway and warning to an overview payload."""

    shortage_date = forecast["shortage_date"]
    overview["kpis"]["expected_30_day_cash"] = forecast["projected_closing_balance"]
    overview["kpis"]["cash_runway_days"] = forecast["cash_runway_days"]
    overview["cashflow_warning"] = {
        "shortage_date": shortage_date,
        "minimum_balance": forecast["minimum_balance"],
        "message": (
            f"Projected cash falls below zero on {shortage_date.isoformat()}."
            if shortage_date
            else f"No cash shortage is projected in the next {forecast['horizon_days']} days."
        ),
    }
    overview["cash_position_explanation"] = {
        "available_cash_basis": (
            "Merchant opening_cash is treated as the current bank-available snapshot; historical "
            "payouts and expenses are not replayed into it."
        ),
        "forecast_opening_balance": forecast["opening_balance"],
        "forecast_as_of_date": forecast["assumptions"]["as_of_date"],
        "cash_runway_days": forecast["cash_runway_days"],
        "cash_runway_method": forecast["assumptions"]["cash_runway_method"],
    }
    return overview


def _persist_forecast(
    db: Session, merchant_id: str, days: int, daily: list[dict[str, Any]]
) -> None:
    for item in daily:
        row = (
            db.query(DailyCashflow)
            .filter(
                DailyCashflow.merchant_id == merchant_id,
                DailyCashflow.forecast_date == item["date"],
                DailyCashflow.horizon_days == days,
            )
            .one_or_none()
        )
        if row is None:
            row = DailyCashflow(
                merchant_id=merchant_id, forecast_date=item["date"], horizon_days=days
            )
            db.add(row)
        for field in (
            "opening_balance",
            "scheduled_settlements",
            "estimated_sales",
            "expected_refunds",
            "scheduled_expenses",
            "estimated_fees",
            "closing_balance",
        ):
            setattr(row, field, item[field])
        row.calculated_at = utcnow()
    db.flush()


def _average_settlement_delay(payments: list[Payment], settlements: list[Settlement]) -> int:
    payment_dates = {payment.id: payment.payment_date for payment in payments}
    delays = [
        (settlement.settlement_date - payment_dates[settlement.payment_id]).days
        for settlement in settlements
        if settlement.settlement_date and settlement.payment_id in payment_dates
    ]
    return max(round(mean(delays)), 1) if delays else 3


def _confidence(order_count: int, settlement_count: int) -> str:
    if order_count >= 60 and settlement_count >= 20:
        return "high"
    if order_count >= 20 and settlement_count >= 5:
        return "medium"
    return "low"


def _round(value: float) -> float:
    return round(float(value), 2)


__all__ = ["ALLOWED_HORIZONS", "apply_cashflow_context", "forecast_cashflow"]
