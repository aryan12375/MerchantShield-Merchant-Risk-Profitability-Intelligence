from __future__ import annotations

from fastapi.testclient import TestClient

from backend import database
from backend.main import create_app


def test_seeded_narrative_endpoint_is_grounded_and_private(tmp_path) -> None:
    database_path = tmp_path / "merchantshield-narrative.db"
    app = create_app(f"sqlite:///{database_path.as_posix()}", auto_seed=True)
    with TestClient(app) as client:
        response = client.get("/api/v1/merchants/M001/narrative")

    if database.engine is not None:
        database.engine.dispose()
        database.engine = None

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["merchant_id"] == "M001"
    assert payload["mode"] == "deterministic"
    assert payload["ai_status"] == "disabled"
    assert "₹97,720" in payload["narrative"]
    assert "2026-07-29" in payload["narrative"]
    assert payload["privacy"]["customer_or_transaction_identifiers_sent"] is False
    assert payload["privacy"]["provider_can_calculate_metrics"] is False
    assert len(payload["grounded_facts"]) >= 8


def test_narrative_uses_selected_dashboard_scope(tmp_path) -> None:
    database_path = tmp_path / "merchantshield-narrative-scope.db"
    app = create_app(f"sqlite:///{database_path.as_posix()}", auto_seed=True)
    params = {"start_date": "2026-06-17", "end_date": "2026-07-17"}
    with TestClient(app) as client:
        overview_response = client.get("/api/v1/merchants/M001/overview", params=params)
        narrative_response = client.get("/api/v1/merchants/M001/narrative", params=params)

    if database.engine is not None:
        database.engine.dispose()
        database.engine = None

    assert overview_response.status_code == 200, overview_response.text
    assert narrative_response.status_code == 200, narrative_response.text
    overview = overview_response.json()
    narrative = narrative_response.json()
    facts = {item["label"]: item["value"] for item in narrative["grounded_facts"]}
    scoped_profit = float(overview["kpis"]["contribution_profit"])
    scoped_margin = float(overview["kpis"]["net_profit_margin"])
    assert facts["Contribution profit"] == f"₹{scoped_profit:,.0f}"
    assert facts["Contribution margin"] == f"{scoped_margin:.1f}%"
    assert "₹97,720" not in narrative["narrative"]


def test_reports_and_settlements_accept_the_same_scope_contract(tmp_path) -> None:
    database_path = tmp_path / "merchantshield-report-scope.db"
    app = create_app(f"sqlite:///{database_path.as_posix()}", auto_seed=True)
    params = {
        "start_date": "2026-06-17",
        "end_date": "2026-07-17",
        "channel": "Shopify",
    }
    with TestClient(app) as client:
        report_response = client.get("/api/v1/merchants/M001/reports/executive.csv", params=params)
        settlement_response = client.get("/api/v1/merchants/M001/settlements", params=params)
        invalid_response = client.get(
            "/api/v1/merchants/M001/reports/executive.csv",
            params={"start_date": "2026-07-18", "end_date": "2026-07-17"},
        )

    if database.engine is not None:
        database.engine.dispose()
        database.engine = None

    assert report_response.status_code == 200, report_response.text
    report_text = report_response.content.decode("utf-8-sig")
    assert "Coverage start,2026-06-17" in report_text
    assert "Coverage end,2026-07-17" in report_text
    assert "Channel,Shopify" in report_text
    assert "Profitability, settlements and order health" in report_text
    assert "2026-06-17 to 2026-07-17 | Shopify" in report_text
    assert "Cash forecast,Merchant-wide; 30 days; anchored to 2026-07-17" in report_text
    assert "channel filter does not apply" in report_text
    assert settlement_response.status_code == 200, settlement_response.text
    assert settlement_response.json()["scope"]["channel"] == "Shopify"
    assert invalid_response.status_code == 422
