"""Regression checks preventing demo values from leaking into live workspaces."""

from __future__ import annotations

from typing import Any

from frontend.api_client import MerchantShieldAPI


def test_live_cashflow_uses_empty_scenario_defaults(monkeypatch: Any) -> None:
    client = MerchantShieldAPI("http://merchantshield.test", "M-LIVE")
    raw = {
        "merchant_id": "M-LIVE",
        "horizon_days": 7,
        "opening_balance": 500,
        "expected_inflows": 100,
        "expected_outflows": 80,
        "minimum_balance": 450,
        "cash_runway_days": 7,
        "projected_closing_balance": 520,
        "shortage_date": None,
        "daily": [
            {
                "date": "2026-07-18",
                "total_inflows": 100,
                "total_outflows": 80,
                "closing_balance": 520,
            }
        ],
        "obligations": [],
    }
    monkeypatch.setattr(client, "_get", lambda path, params=None: raw)

    payload = client.cashflow(days=7)

    assert payload["_source"] == "live"
    assert payload["summary"]["available_cash"] == 500
    assert payload["scenario"] == {
        "ad_spend": 0,
        "supplier_payment": 0,
        "refund_reserve": 0,
    }
    assert payload["obligations"] == []


def test_live_data_quality_never_inherits_demo_issues(monkeypatch: Any) -> None:
    client = MerchantShieldAPI("http://merchantshield.test", "M-LIVE")
    raw = {
        "merchant_id": "M-LIVE",
        "summary": {
            "rows_received": 0,
            "rows_accepted": 0,
            "errors": 0,
            "warnings": 0,
            "duplicates_removed": 0,
        },
        "batches": [],
        "issues": [],
    }
    monkeypatch.setattr(client, "_get", lambda path, params=None: raw)

    payload = client.data_quality()

    assert payload["_source"] == "live"
    assert payload["records_processed"] == 0
    assert payload["issues_open"] == 0
    assert payload["sources"] == []
    assert payload["issues"] == []


def test_live_settlements_never_inherit_demo_rows(monkeypatch: Any) -> None:
    client = MerchantShieldAPI("http://merchantshield.test", "M-LIVE")
    raw = {
        "summary": {
            "total_settlements": 0,
            "settled_amount": 0,
            "pending_amount": 0,
            "delayed_count": 0,
            "delayed_amount": 0,
            "average_delay_days": 0,
            "reconciliation_variance": 0,
        },
        "items": [],
    }
    monkeypatch.setattr(client, "_get", lambda path, params=None: raw)

    payload = client.settlements()

    assert payload["_source"] == "live"
    assert payload["settlements"] == []
    assert payload["summary"]["expected"] == 0
    assert payload["summary"]["received"] == 0
