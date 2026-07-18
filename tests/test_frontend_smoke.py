"""Render-level smoke checks for the complete Streamlit product."""

from __future__ import annotations

from typing import Any

from streamlit.testing.v1 import AppTest

from frontend.api_client import MerchantShieldAPI
from frontend.demo_data import AS_OF, overview_payload


def test_all_streamlit_workflows_render_offline(monkeypatch: Any) -> None:
    """Every navigation destination must remain usable without a running API."""

    def offline_get(
        client: MerchantShieldAPI,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del path, params
        client.used_fallback = True
        return {}

    monkeypatch.setattr(MerchantShieldAPI, "_get", offline_get)
    app = AppTest.from_file("frontend/app.py")
    app.run(timeout=30)
    assert not app.exception

    navigation = app.radio[0]
    destinations = list(navigation.options)
    assert len(destinations) == 10
    for destination in destinations[1:]:
        navigation.set_value(destination)
        app.run(timeout=30)
        assert not app.exception, f"Streamlit view failed to render: {destination}"
        navigation = app.radio[0]


def test_offline_cash_story_is_internally_consistent() -> None:
    payload = overview_payload()
    forecast = payload["cash_forecast"]
    first_negative_index = next(
        index for index, balance in enumerate(forecast["net_cash"]) if balance < 0
    )

    assert forecast["dates"][first_negative_index] == "2026-07-29"
    assert forecast["shortage_date"] == "2026-07-29"
    assert payload["kpis"]["cash_runway_days"] == 12
    assert (AS_OF.replace(day=29) - AS_OF).days == 12
    assert min(forecast["net_cash"]) == -10_887.84
