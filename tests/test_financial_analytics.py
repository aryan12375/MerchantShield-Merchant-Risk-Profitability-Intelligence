"""Tests for true-profit and settlement calculations."""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.models import (
    Customer,
    DailyCashflow,
    Expense,
    Merchant,
    MerchantMetric,
    Order,
    OrderItem,
    Payment,
    Product,
    ReturnRecord,
    Settlement,
)
from backend.services import demo_service
from backend.services.analytics_service import (
    overview_report,
    profitability_report,
    settlement_report,
)
from backend.services.demo_service import seed_demo_data


def _seed_profit_case(db: Session) -> None:
    db.add(Merchant(id="M-PROFIT", name="Profit Test", currency="INR", opening_cash=1000))
    db.add(Customer(id="C-1", merchant_id="M-PROFIT", name="Customer One"))
    db.add(
        Product(
            id="SKU-1",
            merchant_id="M-PROFIT",
            name="Premium Kurta",
            category="Apparel",
            unit_cost=150,
        )
    )
    db.flush()
    db.add(
        Order(
            id="O-1",
            merchant_id="M-PROFIT",
            customer_id="C-1",
            order_date=date(2026, 7, 1),
            delivery_date=date(2026, 7, 4),
            status="delivered",
            marketplace="Direct",
            gross_amount=1000,
            discount_amount=50,
        )
    )
    db.add(
        OrderItem(
            order_id="O-1",
            product_id="SKU-1",
            quantity=2,
            unit_price=500,
            discount_amount=50,
            product_cost=300,
            delivery_cost=40,
        )
    )
    db.add(
        Payment(
            id="PAY-1",
            order_id="O-1",
            payment_date=date(2026, 7, 1),
            method="UPI",
            amount=950,
            status="paid",
        )
    )
    db.flush()
    db.add(
        Settlement(
            id="STL-1",
            payment_id="PAY-1",
            merchant_id="M-PROFIT",
            scheduled_date=date(2026, 7, 3),
            settlement_date=date(2026, 7, 4),
            gross_amount=950,
            platform_fee=50,
            payment_fee=10,
            reserve_held=0,
            settled_amount=890,
            status="settled",
        )
    )
    db.add(
        ReturnRecord(
            id="RET-1",
            order_id="O-1",
            product_id="SKU-1",
            customer_id="C-1",
            return_date=date(2026, 7, 8),
            refund_amount=200,
            status="refunded",
        )
    )
    db.add_all(
        [
            Expense(
                id="EXP-AD",
                merchant_id="M-PROFIT",
                expense_date=date(2026, 7, 2),
                expense_type="advertising",
                amount=100,
                status="paid",
                product_id="SKU-1",
            ),
            Expense(
                id="EXP-RENT",
                merchant_id="M-PROFIT",
                expense_date=date(2026, 7, 2),
                expense_type="rent",
                amount=30,
                status="paid",
            ),
        ]
    )
    db.commit()


def test_contribution_and_operating_profit_have_distinct_bridges(db_session: Session) -> None:
    _seed_profit_case(db_session)

    report = profitability_report(db_session, "M-PROFIT", persist=True)
    summary = report["summary"]

    assert summary["gross_sales"] == 1000
    assert summary["discounts"] == 50
    assert summary["refunds"] == 200
    assert summary["return_adjusted_revenue"] == 750
    assert summary["product_cost"] == 300
    assert summary["platform_fees"] == 50
    assert summary["payment_fees"] == 10
    assert summary["delivery_cost"] == 40
    assert summary["advertising_cost"] == 100
    assert summary["operating_expenses"] == 30
    assert summary["contribution_profit"] == 250
    assert summary["contribution_margin"] == pytest.approx(33.33, abs=0.01)
    assert summary["operating_profit"] == 220
    assert summary["operating_margin"] == pytest.approx(29.33, abs=0.01)
    assert summary["return_rate"] == 100
    assert report["products"][0]["contribution_profit"] == 250


def test_settlement_reconciliation_and_available_cash_are_separated(db_session: Session) -> None:
    _seed_profit_case(db_session)

    settlements = settlement_report(db_session, "M-PROFIT")
    overview = overview_report(db_session, "M-PROFIT")

    assert settlements["summary"]["settled_amount"] == 890
    assert settlements["summary"]["pending_amount"] == 0
    assert settlements["summary"]["average_delay_days"] == 3
    assert settlements["summary"]["reconciliation_variance"] == 0
    assert overview["kpis"]["settled_cash"] == 890
    assert overview["kpis"]["pending_settlements"] == 0
    assert overview["kpis"]["available_cash"] == 1000
    assert overview["kpis"]["cash_runway_days"] is None
    assert overview["last_data_upload_at"] is None
    assert overview["kpis"]["contribution_profit"] == 250
    assert overview["kpis"]["operating_profit"] == 220


def test_unknown_merchant_is_reported_cleanly(db_session: Session) -> None:
    with pytest.raises(LookupError, match="was not found"):
        profitability_report(db_session, "missing")


def test_demo_profitability_reconciles_to_curated_golden_metrics(db_session: Session) -> None:
    seed_demo_data(db_session, force_analysis=False)
    report = profitability_report(db_session, "M001")
    summary = report["summary"]
    settlements = settlement_report(db_session, "M001")["summary"]
    golden_path = (
        Path(__file__).resolve().parents[1] / "sample_data" / "demo" / "merchant_metrics.csv"
    )
    with golden_path.open("r", encoding="utf-8-sig", newline="") as handle:
        golden = next(csv.DictReader(handle))

    assert summary["gross_sales"] == float(golden["gross_sales"])
    assert summary["discounts"] == float(golden["discounts"])
    assert summary["cancellations"] == float(golden["cancellation_value"])
    assert summary["net_sales"] == float(golden["net_sales"])
    assert summary["refunds"] == float(golden["total_refunds"])
    assert summary["contribution_profit"] == float(golden["contribution_profit"])
    assert summary["contribution_margin"] == pytest.approx(
        float(golden["contribution_margin"]) * 100,
        abs=0.01,
    )
    assert summary["operating_expenses"] == float(golden["operating_overhead"])
    assert summary["operating_profit"] == float(golden["operating_profit"])
    assert summary["operating_margin"] == pytest.approx(
        float(golden["operating_margin"]) * 100,
        abs=0.01,
    )
    assert settlements["settled_amount"] == float(golden["settled_cash"])
    assert settlements["pending_amount"] == float(golden["pending_settlements"])
    assert settlements["pending_gross_amount"] == float(golden["pending_settlements_gross"])

    # The bridge is independently asserted so a matching but incorrect golden
    # row cannot mask a double count or missing component.
    expected_contribution = (
        summary["net_sales"]
        - summary["refunds"]
        - summary["product_cost"]
        - summary["delivery_cost"]
        - summary["platform_fees"]
        - summary["payment_fees"]
        - summary["advertising_cost"]
    )
    assert summary["contribution_profit"] == pytest.approx(expected_contribution, abs=0.01)
    assert summary["product_cost"] == 611_690
    assert summary["delivery_cost"] == 58_600
    assert summary["platform_fees"] == 106_151.70
    assert summary["payment_fees"] == 21_889.90
    assert summary["advertising_cost"] == 312_858.94
    assert len(report["daily"]) > 180
    assert sum(day["contribution_profit"] for day in report["daily"]) == pytest.approx(
        summary["contribution_profit"],
        abs=0.1,
    )


def test_demo_seed_uses_checked_in_as_of_date_not_system_date(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    golden_path = (
        Path(__file__).resolve().parents[1] / "sample_data" / "demo" / "merchant_metrics.csv"
    )
    with golden_path.open("r", encoding="utf-8-sig", newline="") as handle:
        expected_as_of = date.fromisoformat(next(csv.DictReader(handle))["last_updated"])

    class FarFutureDate(date):
        @classmethod
        def today(cls) -> date:
            return cls(2099, 12, 31)

    monkeypatch.setattr(demo_service, "date", FarFutureDate)
    result = demo_service.seed_demo_data(db_session, force_analysis=True)
    metric_dates = {
        row.as_of_date
        for row in db_session.query(MerchantMetric)
        .filter(MerchantMetric.merchant_id == "M001")
        .all()
    }
    first_forecast_date = (
        db_session.query(DailyCashflow.forecast_date)
        .filter(DailyCashflow.merchant_id == "M001", DailyCashflow.horizon_days == 30)
        .order_by(DailyCashflow.forecast_date.asc())
        .first()
    )

    assert result["demo_as_of_date"] == expected_as_of.isoformat()
    assert expected_as_of in metric_dates
    assert FarFutureDate.today() not in metric_dates
    assert first_forecast_date is not None
    assert first_forecast_date[0] == expected_as_of + timedelta(days=1)
