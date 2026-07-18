"""Forecasting, explainable risk, and recommendation tests."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from backend.models import (
    Customer,
    Expense,
    Merchant,
    Order,
    OrderItem,
    Payment,
    Product,
    ReturnRecord,
    Settlement,
)
from backend.services.analytics_service import overview_report
from backend.services.cashflow_service import forecast_cashflow
from backend.services.demo_service import seed_demo_data
from backend.services.recommendation_service import (
    generate_recommendations,
    recommendations_report,
    update_recommendation_status,
)
from backend.services.risk_service import (
    generate_risk_alerts,
    risk_alerts_report,
    update_alert_status,
)


def test_forecast_applies_known_due_cash_and_marks_first_shortage(db_session: Session) -> None:
    as_of = date(2026, 1, 31)
    db_session.add(Merchant(id="M-CASH", name="Cash Test", opening_cash=100))
    db_session.add(Customer(id="C-CASH", merchant_id="M-CASH"))
    db_session.add(Product(id="SKU-CASH", merchant_id="M-CASH", name="Cash SKU", unit_cost=0))
    db_session.flush()
    db_session.add(
        Order(
            id="O-CASH",
            merchant_id="M-CASH",
            customer_id="C-CASH",
            order_date=as_of,
            status="delivered",
            marketplace="Direct",
            gross_amount=210,
            discount_amount=0,
        )
    )
    db_session.add(
        OrderItem(
            order_id="O-CASH",
            product_id="SKU-CASH",
            quantity=1,
            unit_price=210,
            product_cost=0,
            delivery_cost=0,
        )
    )
    db_session.add(
        Payment(
            id="PAY-CASH",
            order_id="O-CASH",
            payment_date=as_of,
            method="Card",
            amount=210,
            status="failed",
        )
    )
    db_session.flush()
    db_session.add(
        Settlement(
            id="STL-CASH",
            payment_id="PAY-CASH",
            merchant_id="M-CASH",
            scheduled_date=as_of + timedelta(days=2),
            gross_amount=210,
            platform_fee=10,
            payment_fee=0,
            reserve_held=0,
            settled_amount=0,
            status="pending",
        )
    )
    db_session.add(
        Expense(
            id="EXP-CASH",
            merchant_id="M-CASH",
            expense_date=as_of,
            due_date=as_of + timedelta(days=1),
            expense_type="supplier",
            amount=150,
            status="pending",
        )
    )
    db_session.commit()

    result = forecast_cashflow(db_session, "M-CASH", days=7, opening_balance=100, as_of_date=as_of)

    assert result["horizon_days"] == 7
    assert len(result["daily"]) == 7
    assert result["daily"][0]["scheduled_expenses"] == 150
    assert result["daily"][0]["closing_balance"] == -50
    assert result["daily"][1]["scheduled_settlements"] == 200
    assert result["daily"][1]["closing_balance"] == 150
    assert result["shortage_date"] == date(2026, 2, 1)
    assert result["cash_runway_days"] == 1
    assert result["minimum_balance"] == -50
    assert "weekday moving-average" in result["assumptions"]["method"]

    with pytest.raises(ValueError, match="7, 14, or 30"):
        forecast_cashflow(db_session, "M-CASH", days=10)


def test_modelled_sales_are_not_available_before_the_settlement_lag(db_session: Session) -> None:
    as_of = date(2026, 3, 20)
    order_date = as_of - timedelta(days=5)
    db_session.add(Merchant(id="M-LAG", name="Lag Test", opening_cash=0))
    db_session.add(Customer(id="C-LAG", merchant_id="M-LAG"))
    db_session.add(Product(id="SKU-LAG", merchant_id="M-LAG", name="Lag SKU", unit_cost=10))
    db_session.flush()
    db_session.add(
        Order(
            id="O-LAG",
            merchant_id="M-LAG",
            customer_id="C-LAG",
            order_date=order_date,
            status="delivered",
            marketplace="Direct",
            gross_amount=100,
            discount_amount=0,
        )
    )
    db_session.add(
        OrderItem(
            order_id="O-LAG",
            product_id="SKU-LAG",
            quantity=1,
            unit_price=100,
            product_cost=10,
            delivery_cost=0,
        )
    )
    db_session.add(
        Payment(
            id="PAY-LAG",
            order_id="O-LAG",
            payment_date=order_date,
            method="UPI",
            amount=100,
            status="paid",
        )
    )
    db_session.flush()
    db_session.add(
        Settlement(
            id="STL-LAG",
            payment_id="PAY-LAG",
            merchant_id="M-LAG",
            settlement_date=order_date + timedelta(days=3),
            scheduled_date=order_date + timedelta(days=3),
            gross_amount=100,
            platform_fee=5,
            payment_fee=0,
            reserve_held=0,
            settled_amount=95,
            status="settled",
        )
    )
    db_session.commit()

    result = forecast_cashflow(
        db_session,
        "M-LAG",
        days=7,
        opening_balance=0,
        as_of_date=as_of,
    )

    assert result["assumptions"]["modelled_sales_receipt_lag_days"] == 3
    assert result["assumptions"]["known_settlements_are_net"] is True
    assert [day["estimated_sales"] for day in result["daily"][:3]] == [0, 0, 0]
    assert result["daily"][3]["estimated_sales"] > 0
    assert result["cash_runway_days"] == 7
    assert "recognised as cash only after" in result["assumptions"]["estimated_sales_field"]


def _seed_review_case(db: Session) -> None:
    today = date.today()
    db.add(Merchant(id="M-RISK", name="Risk Test", opening_cash=50_000))
    db.add(Customer(id="C-RISK", merchant_id="M-RISK"))
    db.add(
        Product(
            id="SKU-RISK",
            merchant_id="M-RISK",
            name="Return Magnet",
            category="Apparel",
            unit_cost=100,
        )
    )
    db.flush()
    for index in range(3):
        order_id = f"O-RISK-{index}"
        db.add(
            Order(
                id=order_id,
                merchant_id="M-RISK",
                customer_id="C-RISK",
                order_date=today - timedelta(days=12 - index),
                delivery_date=today - timedelta(days=9 - index),
                status="delivered",
                marketplace="Direct",
                gross_amount=100,
                discount_amount=0,
            )
        )
        db.add(
            OrderItem(
                order_id=order_id,
                product_id="SKU-RISK",
                quantity=1,
                unit_price=100,
                product_cost=100,
                delivery_cost=10,
            )
        )
        db.add(
            Payment(
                id=f"PAY-RISK-{index}",
                order_id=order_id,
                payment_date=today - timedelta(days=12 - index),
                method="Card",
                amount=100,
                status="paid",
            )
        )
        db.add(
            ReturnRecord(
                id=f"RET-RISK-{index}",
                order_id=order_id,
                product_id="SKU-RISK",
                customer_id="C-RISK",
                return_date=today - timedelta(days=8 - index),
                refund_amount=150 if index == 0 else 100,
                status="refunded",
            )
        )
    db.add(Customer(id="C-CANCEL", merchant_id="M-RISK"))
    db.flush()
    for index in range(4):
        order_id = f"O-CANCEL-{index}"
        cancelled = index < 3
        db.add(
            Order(
                id=order_id,
                merchant_id="M-RISK",
                customer_id="C-CANCEL",
                order_date=today - timedelta(days=2),
                status="cancelled" if cancelled else "delivered",
                marketplace="Direct",
                gross_amount=120,
                discount_amount=0,
                device_id="DEVICE-CYCLE",
            )
        )
        db.add(
            OrderItem(
                order_id=order_id,
                product_id="SKU-RISK",
                quantity=1,
                unit_price=120,
                product_cost=20,
                delivery_cost=5,
            )
        )
        db.add(
            Payment(
                id=f"PAY-CANCEL-{index}",
                order_id=order_id,
                payment_date=today - timedelta(days=2),
                method="Card",
                amount=120,
                status="failed" if cancelled else "paid",
            )
        )
    db.commit()


def test_risk_rules_are_explainable_and_reviewable(db_session: Session) -> None:
    _seed_review_case(db_session)

    alerts = generate_risk_alerts(db_session, "M-RISK")
    db_session.commit()
    report = risk_alerts_report(db_session, "M-RISK", status="open")
    codes = {alert.rule_code for alert in alerts}

    assert "REFUND_EXCEEDS_ORDER" in codes
    assert "REPEATED_CUSTOMER_REFUNDS" in codes
    assert "RAPID_CANCELLATION_CYCLE" in codes
    assert "ORDER_VELOCITY_CLUSTER" in codes
    assert report["summary"]["open"] >= 4
    assert all(item["reasons"] for item in report["items"])
    assert all(item["recommended_action"] for item in report["items"])
    assert all(0 <= item["risk_score"] <= 100 for item in report["items"])

    reviewed = update_alert_status(db_session, report["items"][0]["id"], "reviewed")
    assert reviewed["status"] == "reviewed"
    with pytest.raises(ValueError, match="status must be one of"):
        update_alert_status(db_session, report["items"][0]["id"], "accused")


def test_settlement_risk_uses_schedule_lateness_before_payment_lead(
    db_session: Session,
) -> None:
    payment_date = date(2026, 7, 1)
    db_session.add(Merchant(id="M-SETTLEMENT-RISK", name="Settlement Risk Test"))
    db_session.add(Customer(id="C-SETTLEMENT-RISK", merchant_id="M-SETTLEMENT-RISK"))
    db_session.add(
        Product(
            id="SKU-SETTLEMENT-RISK",
            merchant_id="M-SETTLEMENT-RISK",
            name="Settlement Risk SKU",
        )
    )
    db_session.flush()

    cases = [
        ("NORMAL", payment_date + timedelta(days=8), payment_date + timedelta(days=8), "settled"),
        ("LATE", payment_date + timedelta(days=3), payment_date + timedelta(days=9), "settled"),
        (
            "STATUS-DELAYED",
            payment_date + timedelta(days=8),
            payment_date + timedelta(days=8),
            "delayed",
        ),
        ("ON-HOLD", payment_date + timedelta(days=8), None, "on_hold"),
        ("NO-SCHEDULE", None, payment_date + timedelta(days=7), "settled"),
    ]
    for index, (suffix, scheduled_date, settlement_date, status) in enumerate(cases):
        order_id = f"O-SETTLEMENT-{suffix}"
        payment_id = f"PAY-SETTLEMENT-{suffix}"
        db_session.add(
            Order(
                id=order_id,
                merchant_id="M-SETTLEMENT-RISK",
                customer_id="C-SETTLEMENT-RISK",
                order_date=payment_date,
                status="delivered",
                marketplace="Direct",
                gross_amount=100 + index,
                discount_amount=0,
            )
        )
        db_session.add(
            OrderItem(
                order_id=order_id,
                product_id="SKU-SETTLEMENT-RISK",
                quantity=1,
                unit_price=100 + index,
                product_cost=10,
                delivery_cost=0,
            )
        )
        db_session.add(
            Payment(
                id=payment_id,
                order_id=order_id,
                payment_date=payment_date,
                method="Card",
                amount=100 + index,
                status="paid",
            )
        )
        db_session.flush()
        db_session.add(
            Settlement(
                id=f"STL-SETTLEMENT-{suffix}",
                payment_id=payment_id,
                merchant_id="M-SETTLEMENT-RISK",
                settlement_date=settlement_date,
                scheduled_date=scheduled_date,
                gross_amount=100 + index,
                platform_fee=0,
                payment_fee=0,
                reserve_held=0,
                settled_amount=100 + index if settlement_date else 0,
                status=status,
            )
        )
    db_session.commit()

    alerts = generate_risk_alerts(db_session, "M-SETTLEMENT-RISK")
    settlement_alerts = [
        alert for alert in alerts if alert.rule_code == "ABNORMAL_SETTLEMENT_DELAY"
    ]

    assert len(settlement_alerts) == 1
    evidence = settlement_alerts[0].supporting_values
    assert evidence["delayed_settlements"] == 4
    assert evidence["average_delay_days"] == pytest.approx(3.25)
    assert evidence["schedule_based_settlements"] == 3
    assert evidence["payment_lead_fallback_settlements"] == 1
    assert evidence["status_flagged_settlements"] == 2
    assert evidence["settlement_ids"] == [
        "STL-SETTLEMENT-LATE",
        "STL-SETTLEMENT-NO-SCHEDULE",
        "STL-SETTLEMENT-ON-HOLD",
        "STL-SETTLEMENT-STATUS-DELAYED",
    ]
    assert "STL-SETTLEMENT-NORMAL" not in evidence["settlement_ids"]


def test_unusually_large_order_uses_a_robust_review_threshold(db_session: Session) -> None:
    today = date.today()
    db_session.add(Merchant(id="M-LARGE", name="Large Order Test", opening_cash=10_000))
    db_session.add(Customer(id="C-LARGE", merchant_id="M-LARGE"))
    db_session.add(
        Product(
            id="SKU-LARGE",
            merchant_id="M-LARGE",
            name="Large Order SKU",
            unit_cost=100,
        )
    )
    db_session.flush()
    for index in range(11):
        amount = 60_000 if index == 10 else 1_000
        order_id = f"O-LARGE-{index}"
        db_session.add(
            Order(
                id=order_id,
                merchant_id="M-LARGE",
                customer_id="C-LARGE",
                order_date=today - timedelta(days=index),
                status="delivered",
                marketplace="Direct",
                gross_amount=amount,
                discount_amount=0,
            )
        )
        db_session.add(
            OrderItem(
                order_id=order_id,
                product_id="SKU-LARGE",
                quantity=1,
                unit_price=amount,
                product_cost=100,
                delivery_cost=0,
            )
        )
    db_session.commit()

    alerts = generate_risk_alerts(db_session, "M-LARGE")
    large_alerts = [alert for alert in alerts if alert.rule_code == "UNUSUALLY_LARGE_ORDER"]

    assert len(large_alerts) == 1
    alert = large_alerts[0]
    assert alert.entity_id == "O-LARGE-10"
    assert alert.supporting_values["median_order_amount"] == 1_000
    assert alert.supporting_values["threshold"] == 50_000
    assert alert.supporting_values["sample_size"] == 11
    assert len(alert.reasons) == 2
    assert "manually" in alert.recommended_action
    assert "not evidence of fraud" in alert.recommended_action


def test_recommendations_link_actions_to_calculated_metrics(db_session: Session) -> None:
    _seed_review_case(db_session)

    generated = generate_recommendations(db_session, "M-RISK")
    db_session.commit()
    report = recommendations_report(db_session, "M-RISK", status="open")
    codes = {item.rule_code for item in generated}

    assert "NEGATIVE_PRODUCT_MARGIN" in codes
    assert "HIGH_RETURN_PRODUCT" in codes
    assert report["summary"]["open"] >= 2
    assert all(item["action"] for item in report["items"])
    assert all(item["supporting_metric"] for item in report["items"])

    updated = update_recommendation_status(db_session, report["items"][0]["id"], "in_progress")
    assert updated["status"] == "in_progress"
    with pytest.raises(ValueError, match="status must be one of"):
        update_recommendation_status(db_session, report["items"][0]["id"], "automatic")


def test_demo_refund_risk_blends_base_with_strongest_open_alert(db_session: Session) -> None:
    seed_demo_data(db_session, force_analysis=False)
    alerts = generate_risk_alerts(db_session, "M001")
    db_session.commit()

    overview = overview_report(db_session, "M001")
    explanation = overview["risk_score_explanation"]
    strongest = max(alert.risk_score for alert in alerts)

    assert explanation["strongest_open_alert_score"] == strongest
    assert overview["kpis"]["refund_risk_score"] == round(
        (explanation["merchant_base_score"] + strongest) / 2
    )
    assert overview["kpis"]["refund_risk_score"] == 68
    health = overview["health_score_explanation"]
    assert overview["health_score"] == health["score"] == 74
    assert health["raw_score"] == pytest.approx(
        health["starting_score"] - sum(health["deductions"].values()),
        abs=0.01,
    )
