"""FastAPI integration tests using real multipart uploads and demo seeding."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend import database
from backend.main import create_app


@pytest.fixture
def client(tmp_path) -> Generator[TestClient, None, None]:
    database_path = tmp_path / "merchantshield-api.db"
    app = create_app(f"sqlite:///{database_path.as_posix()}", auto_seed=False)
    with TestClient(app) as test_client:
        yield test_client
    if database.engine is not None:
        database.engine.dispose()
        database.engine = None


def test_health_and_missing_merchant_contracts(client: TestClient) -> None:
    health = client.get("/health")
    api_health = client.get("/api/v1/health")
    missing = client.get("/api/v1/merchants/does-not-exist/overview")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["database"] == "sqlite"
    assert api_health.status_code == 200
    assert missing.status_code == 404


def test_upload_runs_analysis_and_preserves_data_quality_audit(client: TestClient) -> None:
    order_date = date.today() - timedelta(days=10)
    settlement_date = order_date + timedelta(days=3)
    orders = (
        "order_id,order_date,product_id,product_name,category,quantity,sale_price,discount,"
        "product_cost,delivery_cost,customer_id,status,marketplace\n"
        f"O-API,{order_date},SKU-API,API Kurta,Apparel,1,1000,100,400,50,C-API,delivered,Direct\n"
    )
    payments = (
        "payment_id,order_id,payment_date,method,amount,payment_status\n"
        f"PAY-API,O-API,{order_date},UPI,900,paid\n"
    )
    settlements = (
        "settlement_id,payment_id,settlement_date,scheduled_date,gross_amount,platform_fee,"
        "payment_fee,reserve_held,settled_amount,status\n"
        f"STL-API,PAY-API,{settlement_date},{settlement_date},900,45,9,0,846,settled\n"
    )
    expenses = (
        "expense_id,expense_date,expense_type,amount,status,product_id\n"
        f"EXP-API,{order_date},advertising,50,paid,SKU-API\n"
    )

    response = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-API", "merchant_name": "API Merchant"},
        files={
            "orders": ("orders.csv", orders.encode(), "text/csv"),
            "payments": ("payments.csv", payments.encode(), "text/csv"),
            "settlements": ("settlements.csv", settlements.encode(), "text/csv"),
            "expenses": ("expenses.csv", expenses.encode(), "text/csv"),
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "validated"
    assert payload["rows_received"] == 4
    assert payload["rows_accepted"] == 4
    assert payload["errors"] == 0

    overview = client.get("/api/v1/merchants/M-API/overview")
    profitability = client.get("/api/v1/merchants/M-API/profitability")
    cashflow = client.get("/api/v1/merchants/M-API/cashflow", params={"days": 14})
    quality = client.get("/api/v1/merchants/M-API/data-quality")
    batch = client.get(f"/api/v1/uploads/{payload['batch_id']}")
    report = client.get("/api/v1/merchants/M-API/reports/executive.csv")
    pdf_report = client.get("/api/v1/merchants/M-API/reports/executive.pdf")

    assert overview.status_code == 200
    assert overview.json()["merchant"]["name"] == "API Merchant"
    assert overview.json()["last_data_upload_at"] is not None
    assert profitability.status_code == 200
    assert profitability.json()["summary"]["contribution_profit"] == 346
    assert cashflow.status_code == 200
    assert cashflow.json()["horizon_days"] == 14
    assert quality.json()["summary"]["rows_accepted"] == 4
    assert batch.json()["batch"]["batch_id"] == payload["batch_id"]
    assert report.status_code == 200
    assert report.content.startswith(b"\xef\xbb\xbfMerchantShield Executive Report")
    assert pdf_report.status_code == 200
    assert pdf_report.headers["content-type"] == "application/pdf"
    assert pdf_report.content.startswith(b"%PDF-")
    assert len(pdf_report.content) > 2_000

    invalid_horizon = client.get("/api/v1/merchants/M-API/cashflow", params={"days": 10})
    invalid_period = client.get(
        "/api/v1/merchants/M-API/profitability",
        params={"start_date": "2026-07-20", "end_date": "2026-07-01"},
    )
    assert invalid_horizon.status_code == 422
    assert invalid_period.status_code == 422


def test_demo_seed_is_idempotent_and_exposes_complete_dashboard_data(client: TestClient) -> None:
    seeded = client.post("/api/v1/demo/seed")
    seeded_again = client.post("/api/v1/demo/seed")

    assert seeded.status_code == 200, seeded.text
    assert seeded.json()["seeded"] is True
    assert seeded.json()["rows_accepted"] > 1000
    assert seeded_again.status_code == 200
    assert seeded_again.json() == {
        "merchant_id": "M001",
        "seeded": False,
        "reason": "already_present",
    }

    merchants = client.get("/api/v1/merchants").json()
    overview = client.get("/api/v1/merchants/M001/overview")
    dense_overview = client.get(
        "/api/v1/merchants/M001/overview",
        params={
            "start_date": (date.today() - timedelta(days=29)).isoformat(),
            "end_date": date.today().isoformat(),
        },
    )
    risks = client.get("/api/v1/merchants/M001/risk-alerts")
    recommendations = client.get("/api/v1/merchants/M001/recommendations")

    assert merchants["total"] == 1
    assert overview.status_code == 200
    assert overview.json()["kpis"]["gross_sales"] > 1_000_000
    assert overview.json()["kpis"]["available_cash"] == 286_400
    assert overview.json()["kpis"]["cash_runway_days"] == 12
    assert (
        "current bank-available snapshot"
        in overview.json()["cash_position_explanation"]["available_cash_basis"]
    )
    assert dense_overview.status_code == 200
    daily_series = dense_overview.json()["profitability_series"]
    assert len(daily_series) == 30
    assert {"date", "gross_sales", "revenue", "contribution_profit", "contribution_margin"} <= set(
        daily_series[0]
    )
    assert risks.status_code == 200
    assert risks.json()["summary"]["total"] > 0
    assert recommendations.status_code == 200
    assert recommendations.json()["summary"]["total"] > 0


def test_xlsx_upload_reports_cross_file_orphans_and_refund_exceptions(client: TestClient) -> None:
    order_date = date.today() - timedelta(days=4)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(
        [
            "order_id",
            "order_date",
            "product_id",
            "product_name",
            "quantity",
            "sale_price",
            "product_cost",
            "customer_id",
            "status",
        ]
    )
    sheet.append(
        ["O-XLSX", order_date, "SKU-XLSX", "Workbook Product", 1, 100, 40, "C-XLSX", "delivered"]
    )
    xlsx_buffer = BytesIO()
    workbook.save(xlsx_buffer)

    orphan_payment = (
        "payment_id,order_id,payment_date,method,amount,payment_status\n"
        f"PAY-ORPHAN,O-NOT-FOUND,{order_date},UPI,100,paid\n"
    )
    oversized_refund = (
        "return_id,order_id,return_date,refund_amount,status,product_id,customer_id\n"
        f"RET-XLSX,O-XLSX,{order_date + timedelta(days=2)},150,approved,SKU-XLSX,C-XLSX\n"
    )
    response = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-XLSX", "merchant_name": "Workbook Merchant"},
        files={
            "orders": (
                "orders.xlsx",
                xlsx_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            "payments": ("payments.csv", orphan_payment.encode(), "text/csv"),
            "returns": ("returns.csv", oversized_refund.encode(), "text/csv"),
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "validated_with_warnings"
    assert payload["rows_received"] == 3
    assert payload["rows_accepted"] == 2
    assert payload["errors"] == 1
    assert payload["warnings"] == 1
    quality = client.get("/api/v1/merchants/M-XLSX/data-quality").json()
    assert {issue["code"] for issue in quality["issues"]} == {
        "payment_without_order",
        "refund_exceeds_order",
    }


def test_cross_merchant_source_id_collisions_are_rejected(client: TestClient) -> None:
    order_date = date.today() - timedelta(days=2)

    def upload(merchant_id: str, rows: str):
        return client.post(
            "/api/v1/uploads",
            data={"merchant_id": merchant_id, "merchant_name": merchant_id},
            files={"orders": ("orders.csv", rows.encode(), "text/csv")},
        )

    header = (
        "order_id,order_date,product_id,product_name,quantity,sale_price,product_cost,"
        "customer_id,status\n"
    )
    first = upload(
        "M-OWNER",
        header + f"O-SHARED,{order_date},SKU-SHARED,Owner Product,1,500,200,C-OWNER,delivered\n",
    )
    collision_rows = header + "".join(
        [
            f"O-SHARED,{order_date},SKU-B,Other Product,1,700,250,C-B,delivered\n",
            f"O-B,{order_date},SKU-SHARED,Other Product,1,700,250,C-B,delivered\n",
        ]
    )
    second = upload("M-OTHER", collision_rows)

    assert first.status_code == 200
    assert first.json()["rows_accepted"] == 1
    assert second.status_code == 200
    assert second.json()["status"] == "rejected"
    assert second.json()["rows_accepted"] == 0
    assert second.json()["errors"] == 2
    quality = client.get("/api/v1/merchants/M-OTHER/data-quality").json()
    assert {issue["code"] for issue in quality["issues"]} == {"cross_merchant_id_collision"}
    assert all("unique to the selected merchant" in issue["message"] for issue in quality["issues"])

    owner = client.get("/api/v1/merchants/M-OWNER/profitability").json()
    assert owner["summary"]["gross_sales"] == 500
    assert owner["products"][0]["product_name"] == "Owner Product"


def test_chargeback_upload_reduces_profit_and_creates_review_evidence(
    client: TestClient,
) -> None:
    order_date = date(2026, 7, 1)
    orders = (
        "order_id,order_date,product_id,product_name,quantity,sale_price,product_cost,"
        "delivery_cost,customer_id,status,marketplace\n"
        f"O-CB,{order_date},SKU-CB,Chargeback Product,1,1000,400,50,C-CB,delivered,Direct\n"
    )
    order_upload = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-CB", "merchant_name": "Chargeback Merchant"},
        files={"orders": ("orders.csv", orders.encode(), "text/csv")},
    )
    assert order_upload.status_code == 200
    before = client.get("/api/v1/merchants/M-CB/profitability").json()

    chargeback = (
        "return_id,order_id,return_date,refund_amount,status,product_id,customer_id\n"
        "RET-CB,O-CB,2026-07-05,300,charge back,SKU-CB,C-CB\n"
    )
    return_upload = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-CB"},
        files={"returns": ("returns.csv", chargeback.encode(), "text/csv")},
    )

    assert return_upload.status_code == 200
    assert return_upload.json()["rows_accepted"] == 1
    after = client.get("/api/v1/merchants/M-CB/profitability").json()
    assert before["summary"]["contribution_profit"] == 550
    assert after["summary"]["refunds"] == 300
    assert after["summary"]["return_rate"] == 100
    assert after["summary"]["contribution_profit"] == 250
    assert after["summary"]["contribution_profit"] == (
        before["summary"]["contribution_profit"] - 300
    )
    cashflow = client.get(
        "/api/v1/merchants/M-CB/cashflow",
        params={"days": 7, "as_of_date": "2026-07-17"},
    ).json()
    assert cashflow["daily"][0]["expected_refunds"] == 300

    risks = client.get("/api/v1/merchants/M-CB/risk-alerts").json()["items"]
    chargeback_risk = next(item for item in risks if item["rule_code"] == "CHARGEBACK_REVIEW")
    assert chargeback_risk["supporting_values"]["return_status"] == "chargeback"
    assert "does not by itself establish customer fraud" in chargeback_risk["reasons"][1]

    recommendations = client.get("/api/v1/merchants/M-CB/recommendations").json()["items"]
    chargeback_action = next(
        item for item in recommendations if item["rule_code"] == "REVIEW_CHARGEBACKS"
    )
    assert chargeback_action["supporting_metric"]["chargeback_amount"] == 300


def test_upload_quarantines_unknown_status_without_losing_raw_audit(
    client: TestClient,
) -> None:
    orders = (
        "order_id,order_date,product_id,product_name,quantity,sale_price,product_cost,"
        "customer_id,status\n"
        "O-GOOD,2026-07-01,SKU-GOOD,Good Product,1,500,200,C-GOOD,delivered\n"
        "O-BAD,2026-07-01,SKU-BAD,Bad Status Product,1,900,300,C-BAD,mystery-status\n"
    )
    response = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-STATUS", "merchant_name": "Status Merchant"},
        files={"orders": ("orders.csv", orders.encode(), "text/csv")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "validated_with_warnings"
    assert payload["rows_received"] == 2
    assert payload["rows_accepted"] == 1
    assert payload["rows_rejected"] == 1
    assert payload["errors"] == 1
    quality = client.get("/api/v1/merchants/M-STATUS/data-quality").json()
    issue = next(item for item in quality["issues"] if item["code"] == "unknown_status")
    assert issue["field"] == "status"
    assert issue["raw_value"] == "mystery-status"
    profitability = client.get("/api/v1/merchants/M-STATUS/profitability").json()
    assert profitability["summary"]["gross_sales"] == 500
    assert {item["product_id"] for item in profitability["products"]} == {"SKU-GOOD"}


def test_channel_filter_scopes_every_analytics_breakdown_and_discloses_allocation(
    client: TestClient,
) -> None:
    orders = (
        "order_id,order_date,product_id,product_name,category,quantity,sale_price,product_cost,"
        "delivery_cost,customer_id,status,marketplace\n"
        "O-AMZ,2026-07-01,SKU-CH,Channel Product,Home,1,1000,300,50,C-AMZ,delivered,Amazon\n"
        "O-SHP,2026-07-01,SKU-CH,Channel Product,Home,1,2000,600,100,C-SHP,delivered,Shopify\n"
    )
    payments = (
        "payment_id,order_id,payment_date,method,amount,payment_status\n"
        "PAY-AMZ,O-AMZ,2026-07-01,UPI,1000,paid\n"
        "PAY-SHP,O-SHP,2026-07-01,Card,2000,paid\n"
    )
    settlements = (
        "settlement_id,payment_id,settlement_date,scheduled_date,gross_amount,platform_fee,"
        "payment_fee,reserve_held,settled_amount,status\n"
        "STL-AMZ,PAY-AMZ,2026-07-03,2026-07-03,1000,50,10,0,940,settled\n"
        "STL-SHP,PAY-SHP,2026-07-03,2026-07-03,2000,100,20,0,1880,settled\n"
    )
    returns = (
        "return_id,order_id,return_date,refund_amount,status,product_id,customer_id\n"
        "RET-AMZ,O-AMZ,2026-07-05,100,approved,SKU-CH,C-AMZ\n"
    )
    expenses = (
        "expense_id,expense_date,expense_type,amount,status,product_id\n"
        "EXP-SHARED,2026-07-01,advertising,300,paid,\n"
        "EXP-PRODUCT,2026-07-01,advertising,90,paid,SKU-CH\n"
    )
    upload = client.post(
        "/api/v1/uploads",
        data={"merchant_id": "M-CHANNEL", "merchant_name": "Channel Merchant"},
        files={
            "orders": ("orders.csv", orders.encode(), "text/csv"),
            "payments": ("payments.csv", payments.encode(), "text/csv"),
            "settlements": ("settlements.csv", settlements.encode(), "text/csv"),
            "returns": ("returns.csv", returns.encode(), "text/csv"),
            "expenses": ("expenses.csv", expenses.encode(), "text/csv"),
        },
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["errors"] == 0

    merchant = client.get("/api/v1/merchants/M-CHANNEL/profitability").json()
    amazon = client.get(
        "/api/v1/merchants/M-CHANNEL/profitability", params={"channel": "amazon"}
    ).json()
    shopify = client.get(
        "/api/v1/merchants/M-CHANNEL/profitability", params={"channel": "Shopify"}
    ).json()

    assert merchant["summary"]["contribution_profit"] == 1280
    assert amazon["summary"]["contribution_profit"] == 360
    assert shopify["summary"]["contribution_profit"] == 920
    for metric in (
        "gross_sales",
        "refunds",
        "product_cost",
        "advertising_cost",
        "platform_fees",
        "payment_fees",
        "delivery_cost",
        "contribution_profit",
    ):
        assert amazon["summary"][metric] + shopify["summary"][metric] == pytest.approx(
            merchant["summary"][metric], abs=0.01
        )

    assert amazon["scope"]["channel"] == "amazon"
    assert amazon["scope"]["expense_allocation"]["method"] == "active_gross_sales_share"
    assert amazon["scope"]["expense_allocation"]["shared_expense_factor"] == pytest.approx(
        0.33, abs=0.01
    )
    assert shopify["scope"]["expense_allocation"]["shared_expense_factor"] == pytest.approx(
        0.67, abs=0.01
    )
    assert sum(item["contribution_profit"] for item in amazon["monthly"]) == pytest.approx(
        amazon["summary"]["contribution_profit"], abs=0.01
    )
    assert sum(item["contribution_profit"] for item in shopify["daily"]) == pytest.approx(
        shopify["summary"]["contribution_profit"], abs=0.01
    )
    assert {item["customer_id"] for item in amazon["customers"]} == {"C-AMZ"}
    assert {item["payment_method"] for item in amazon["payment_methods"]} == {"UPI"}
    assert {item["customer_id"] for item in shopify["customers"]} == {"C-SHP"}
    assert {item["payment_method"] for item in shopify["payment_methods"]} == {"Card"}
    assert len(amazon["products"]) == len(amazon["categories"]) == 1
    assert len(shopify["products"]) == len(shopify["categories"]) == 1

    amazon_overview = client.get(
        "/api/v1/merchants/M-CHANNEL/overview", params={"channel": "AMAZON"}
    ).json()
    shopify_overview = client.get(
        "/api/v1/merchants/M-CHANNEL/overview", params={"channel": "shopify"}
    ).json()
    assert amazon_overview["data_summary"] == {
        "orders": {"count": 1, "value": 1000.0},
        "payments": {"count": 1, "value": 1000.0},
        "refunds": {"count": 1, "value": 100.0},
        "settlements": {"count": 1, "value": 940.0},
    }
    assert shopify_overview["data_summary"] == {
        "orders": {"count": 1, "value": 2000.0},
        "payments": {"count": 1, "value": 2000.0},
        "refunds": {"count": 0, "value": 0.0},
        "settlements": {"count": 1, "value": 1880.0},
    }
    assert "merchant-wide" in amazon_overview["scope"]["cash_scope"]
