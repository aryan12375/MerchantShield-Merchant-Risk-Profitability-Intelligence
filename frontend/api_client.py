"""Small, resilient client for the MerchantShield FastAPI service."""

from __future__ import annotations

import os
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from typing import Any, BinaryIO

import requests

from frontend.demo_data import (
    cashflow_payload,
    data_quality_payload,
    overview_payload,
    profitability_payload,
    recommendations_payload,
    refund_risk_payload,
    settlements_payload,
)


@dataclass(frozen=True)
class ServiceState:
    online: bool
    label: str
    detail: str


def _merge(default: dict[str, Any], incoming: dict[str, Any] | None) -> dict[str, Any]:
    """Deep-merge an API payload over a complete UI fallback payload."""
    merged = deepcopy(default)
    if not isinstance(incoming, dict):
        return merged
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        elif value is not None:
            merged[key] = value
    return merged


def _empty_live_template(value: Any) -> Any:
    """Preserve a payload's shape without copying its demonstration values.

    Offline requests intentionally return the complete Acme demonstration
    story. A successful live request, however, must never inherit an Acme
    amount, record, trend, or scenario merely because an optional API field is
    absent. Empty lists and zero/blank scalar defaults keep the UI resilient
    while making missing live evidence visibly empty.
    """

    if isinstance(value, dict):
        return {key: _empty_live_template(item) for key, item in value.items()}
    if isinstance(value, list):
        return []
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return 0
    if isinstance(value, str):
        return ""
    return None


def _merge_live(template: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    return _merge(_empty_live_template(template), incoming)


def _pick(mapping: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _impact_number(value: Any) -> float:
    """Extract a comparable INR amount from a recommendation impact label."""
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"(?:INR|₹)\s*([\d,]+(?:\.\d+)?)", str(value), flags=re.IGNORECASE)
    return float(match.group(1).replace(",", "")) if match else 0.0


def _recommendation_category(item: dict[str, Any]) -> str:
    explicit = item.get("category")
    if explicit:
        return str(explicit)
    code = str(item.get("rule_code", "")).upper()
    for tokens, label in (
        (("SETTLEMENT", "PAYOUT"), "Settlements"),
        (("CASH", "RUNWAY"), "Cash flow"),
        (("PROFIT", "MARGIN", "AD_", "LOW_RETURN_ON_AD_SPEND"), "Profitability"),
        (("REFUND", "HIGH_RETURN_PRODUCT"), "Refund risk"),
        (("RESTOCK", "REORDER", "INVENTORY", "STOCK"), "Inventory"),
        (("PAYMENT", "CHARGEBACK"), "Payments"),
    ):
        if any(token in code for token in tokens):
            return label
    return str(item.get("entity_type") or "Business health").replace("_", " ").title()


class MerchantShieldAPI:
    """Typed convenience wrapper with portfolio-safe demo fallbacks.

    Set ``MERCHANTSHIELD_API_URL`` to point the UI at any deployed backend.
    The default is the local FastAPI server used by the included compose file.
    """

    def __init__(self, base_url: str | None = None, merchant_id: str | None = None) -> None:
        self.base_url = (
            base_url or os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
        ).rstrip("/")
        self.merchant_id = merchant_id or os.getenv("MERCHANTSHIELD_MERCHANT_ID", "M001")
        self.session = requests.Session()
        self.session.headers.update(
            {"Accept": "application/json", "User-Agent": "MerchantShield-Streamlit/1.0"}
        )
        self.last_error: str | None = None
        self.used_fallback = False
        self.request_errors: dict[str, str] = {}
        self.merchant_list_source = "live"

    def _get(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = self.session.get(f"{self.base_url}{path}", params=params, timeout=(0.7, 4.0))
            response.raise_for_status()
            payload = response.json()
            self.request_errors.pop(path, None)
            return payload if isinstance(payload, dict) else {}
        except (requests.RequestException, ValueError) as exc:
            self.last_error = str(exc)
            self.request_errors[path] = str(exc)
            self.used_fallback = True
            return {}

    def _fallback(self, payload: dict[str, Any], path: str) -> dict[str, Any]:
        """Label built-in demo values so the UI can never present them as live."""

        result = deepcopy(payload)
        result["_source"] = "demo"
        result["_fallback_components"] = [path]
        result["_source_error"] = self.request_errors.get(path, self.last_error or "No live data")
        return result

    @staticmethod
    def _live(payload: dict[str, Any]) -> dict[str, Any]:
        result = payload
        result["_source"] = "live"
        result.pop("_fallback_components", None)
        result.pop("_source_error", None)
        return result

    @staticmethod
    def _combine_source(payload: dict[str, Any], *dependencies: dict[str, Any]) -> dict[str, Any]:
        """Mark a live aggregate as mixed when a supporting endpoint fell back."""

        fallback_components: list[str] = []
        errors: list[str] = []
        for dependency in dependencies:
            if dependency.get("_source") != "live":
                fallback_components.extend(dependency.get("_fallback_components", []))
                if dependency.get("_source_error"):
                    errors.append(str(dependency["_source_error"]))
        if fallback_components:
            payload["_source"] = "mixed"
            payload["_fallback_components"] = list(dict.fromkeys(fallback_components))
            payload["_source_error"] = "; ".join(dict.fromkeys(errors))
        else:
            payload["_source"] = "live"
        return payload

    def _post(
        self,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: Any = None,
    ) -> dict[str, Any]:
        try:
            response = self.session.post(
                f"{self.base_url}{path}", json=json, data=data, files=files, timeout=(2.0, 45.0)
            )
            response.raise_for_status()
            self.last_error = None
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("The API returned a non-object JSON payload")
            return payload
        except (requests.RequestException, ValueError) as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"MerchantShield API request failed: {exc}") from exc

    def service_state(self) -> ServiceState:
        payload = self._get("/health")
        if payload.get("status") in {"ok", "healthy", "ready"}:
            db = payload.get("database", "connected")
            db_label = (
                db
                if isinstance(db, str)
                else db.get("status", "connected")
                if isinstance(db, dict)
                else "connected"
            )
            return ServiceState(True, "Live data", f"API online · database {db_label}")
        return ServiceState(
            False, "Demo data", "API offline · showing the built-in Acme Merchants dataset"
        )

    def merchants(self) -> list[dict[str, Any]]:
        path = "/api/v1/merchants"
        payload = self._get(path)
        items = payload.get("items", []) if payload else []
        self.merchant_list_source = "live" if items else "demo"
        return items or [
            {"id": "M001", "name": "Acme Merchants", "currency": "INR", "opening_cash": 286400}
        ]

    def channels(self) -> list[str]:
        payload = self._get(f"/api/v1/merchants/{self.merchant_id}/channels")
        return [str(item) for item in payload.get("items", []) if str(item).strip()]

    def settings(self) -> dict[str, Any]:
        path = f"/api/v1/merchants/{self.merchant_id}/settings"
        payload = self._get(path)
        if payload:
            return self._live(payload)
        return self._fallback(
            {
                "merchant_id": self.merchant_id,
                "business_name": "Acme Merchants",
                "currency": "INR",
                "opening_cash": 286400,
                "refund_rate_threshold": 15.0,
                "repeated_refund_count": 3,
                "large_refund_threshold": 25000.0,
            },
            path,
        )

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self.session.patch(
                f"{self.base_url}/api/v1/merchants/{self.merchant_id}/settings",
                json=updates,
                timeout=(0.7, 10.0),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("The settings API returned an invalid response")
            return payload
        except (requests.RequestException, ValueError) as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"Could not save settings: {exc}") from exc

    def overview(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        params = {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "channel": channel,
        }
        path = f"/api/v1/merchants/{self.merchant_id}/overview"
        raw = self._get(
            path,
            params={k: v for k, v in params.items() if v},
        )
        if not raw:
            return self._fallback(overview_payload(), path)

        normal = dict(raw)
        # The backend intentionally uses profitability_series; the visual layer
        # consumes a richer but compatible profitability object.
        series = raw.get("profitability_series")
        if isinstance(series, list) and series:
            normal["profitability"] = {
                "dates": [_pick(item, "date", "period", default="") for item in series],
                "revenue": [
                    _pick(item, "revenue", "sales", "gmv", "gross_sales", default=0)
                    for item in series
                ],
                "net_profit": [
                    _pick(item, "net_profit", "profit", "contribution_profit", default=0)
                    for item in series
                ],
                "margin": [
                    _pick(item, "net_profit_margin", "margin", "contribution_margin", default=0)
                    for item in series
                ],
            }
        backend_kpis = raw.get("kpis", {})
        if isinstance(backend_kpis, dict):
            normal["kpis"] = {
                **backend_kpis,
                "gmv": _pick(backend_kpis, "gmv", "gross_sales", default=0),
                "net_profit": _pick(backend_kpis, "net_profit", "contribution_profit", default=0),
                "delayed_settlements": _pick(
                    backend_kpis,
                    "delayed_settlements",
                    "settlement_delays_amount",
                    default=0,
                ),
                "healthy_orders_pct": _pick(
                    backend_kpis,
                    "healthy_orders_pct",
                    "healthy_orders_percent",
                    default=0,
                ),
                "pending_cash": _pick(
                    backend_kpis,
                    "pending_cash",
                    "pending_settlements",
                    default=0,
                ),
            }
            normal["changes"] = {
                "gmv": 0,
                "net_profit": 0,
                "net_profit_margin": 0,
                "cash_runway_days": 0,
                "delayed_settlements": 0,
                "refund_risk_score": 0,
                "healthy_orders_pct": 0,
            }
        data_summary = raw.get("data_summary")
        if isinstance(data_summary, dict):
            normal["data_summary"] = [
                {
                    "label": label.title(),
                    "value": (
                        f"₹{float(item.get('value', 0)):,.0f}"
                        if label != "orders"
                        else f"{int(item.get('count', 0)):,}"
                    ),
                    "change": 0,
                    "icon": label,
                    "count": int(item.get("count", 0) or 0),
                    "amount": float(item.get("value", 0) or 0),
                }
                for label, item in data_summary.items()
                if isinstance(item, dict)
            ]
        if "merchant" in raw and isinstance(raw["merchant"], str):
            normal["merchant"] = {"name": raw["merchant"]}

        # The overview endpoint intentionally stays compact. Pull its three
        # supporting panels from their canonical endpoints so a live dashboard
        # never mixes current KPIs with the built-in illustrative records.
        settlement_payload = self.settlements(start_date, end_date, channel)
        settlement_summary = settlement_payload.get("summary", {})
        normal["settlements_preview"] = settlement_payload.get("settlements", [])[:6]
        if settlement_summary:
            normal["settlement_issues"] = [
                {
                    "type": "Delayed settlements",
                    "detail": f"{int(settlement_summary.get('delayed_count', 0))} settlements delayed more than 2 days",
                    "amount": settlement_summary.get("delayed", 0),
                    "severity": "warning",
                },
                {
                    "type": "Payouts on hold",
                    "detail": "Recorded payout batches awaiting release",
                    "amount": settlement_summary.get("on_hold_amount", 0),
                    "severity": "caution",
                },
                {
                    "type": "Reconciliation variance",
                    "detail": "Difference between expected and recorded payout values",
                    "amount": settlement_summary.get("reconciliation_variance", 0),
                    "severity": "danger",
                },
            ]
        risk_payload = self.refund_risk(
            start_date=start_date,
            end_date=end_date,
            channel=channel,
        )
        overview_risk = dict(risk_payload.get("risk", {}))
        overall_risk_score = (
            float(backend_kpis.get("refund_risk_score", 0) or 0)
            if isinstance(backend_kpis, dict)
            else 0.0
        )
        overview_risk["score"] = overall_risk_score
        overview_risk["level"] = (
            "High risk"
            if overall_risk_score >= 60
            else "Medium risk"
            if overall_risk_score >= 40
            else "Low risk"
        )
        normal["risk"] = overview_risk
        # Overview is an active decision surface, not the workflow-history page.
        # Dismissed/completed rules remain available in Recommendations but must
        # never displace current open actions in this four-item preview.
        recommendation_payload = self.recommendations(status="open")
        normal["recommendations"] = recommendation_payload.get("recommendations", [])[:4]
        available_cash = (
            float(backend_kpis.get("available_cash", 0) or 0)
            if isinstance(backend_kpis, dict)
            else None
        )
        cash_payload = self.cashflow(30, available_cash, as_of_date=end_date)
        normal["cash_forecast"] = cash_payload.get("forecast", {})
        cash_summary = cash_payload.get("summary", {})
        if isinstance(normal.get("kpis"), dict) and isinstance(cash_summary, dict):
            normal["kpis"]["cash_runway_days"] = cash_summary.get("cash_runway_days")
        merged = _merge_live(overview_payload(), normal)
        return self._combine_source(
            self._live(merged),
            settlement_payload,
            risk_payload,
            recommendation_payload,
            cash_payload,
        )

    def cashflow(
        self,
        days: int = 30,
        opening_balance: float | None = None,
        as_of_date: date | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"days": days}
        if opening_balance is not None:
            params["opening_balance"] = opening_balance
        if as_of_date is not None:
            params["as_of_date"] = as_of_date.isoformat()
        path = f"/api/v1/merchants/{self.merchant_id}/cashflow"
        raw = self._get(path, params=params)
        if not raw:
            return self._fallback(cashflow_payload(), path)
        daily = raw.get("daily", [])
        normal: dict[str, Any] = dict(raw)
        if daily:
            normal["forecast"] = {
                "dates": [item.get("date") for item in daily],
                "cash_in": [item.get("total_inflows", 0) for item in daily],
                "cash_out": [item.get("total_outflows", 0) for item in daily],
                "net_cash": [item.get("closing_balance", 0) for item in daily],
                "shortage_date": raw.get("shortage_date"),
            }
        runway = len(daily)
        for index, item in enumerate(daily, start=1):
            if float(item.get("closing_balance", 0) or 0) < 0:
                runway = index - 1
                break
        normal["summary"] = {
            "available_cash": raw.get("opening_balance"),
            "expected_7d": raw.get("expected_inflows"),
            "upcoming_7d": raw.get("expected_outflows"),
            "minimum_cash": raw.get("minimum_balance"),
            "cash_runway_days": raw.get("cash_runway_days", runway),
        }
        return self._live(_merge_live(cashflow_payload(), normal))

    def profitability(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        params = {
            k: v
            for k, v in {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "channel": channel,
            }.items()
            if v
        }
        path = f"/api/v1/merchants/{self.merchant_id}/profitability"
        raw = self._get(path, params=params)
        if not raw:
            return self._fallback(profitability_payload(), path)
        normal = dict(raw)
        summary = raw.get("summary", {})
        if isinstance(summary, dict):
            return_adjusted = float(summary.get("return_adjusted_revenue", 0) or 0)
            product_cost = float(summary.get("product_cost", 0) or 0)
            normal["summary"] = {
                **summary,
                "revenue": _pick(summary, "revenue", "gross_sales", default=0),
                "gross_profit": _pick(
                    summary,
                    "gross_profit",
                    default=return_adjusted - product_cost,
                ),
                "net_profit": _pick(
                    summary,
                    "net_profit",
                    "contribution_profit",
                    default=0,
                ),
                "margin": _pick(
                    summary,
                    "margin",
                    "contribution_margin",
                    default=0,
                ),
                "refund_loss": _pick(summary, "refund_loss", "refunds", default=0),
            }
            normal["breakdown"] = {
                "Sales": float(summary.get("gross_sales", 0) or 0),
                "Discounts & cancellations": -abs(
                    float(summary.get("discounts", 0) or 0)
                    + float(summary.get("cancellations", 0) or 0)
                ),
                "Refunds": -abs(float(summary.get("refunds", 0) or 0)),
                "Product cost": -abs(product_cost),
                "Advertising": -abs(float(summary.get("advertising_cost", 0) or 0)),
                "Platform fees": -abs(
                    float(summary.get("platform_fees", 0) or 0)
                    + float(summary.get("payment_fees", 0) or 0)
                ),
                "Delivery": -abs(float(summary.get("delivery_cost", 0) or 0)),
            }
        products = raw.get("products", [])
        if isinstance(products, list):
            normal["products"] = [
                {
                    **item,
                    "product": _pick(item, "product", "product_name", default="Unknown product"),
                    "revenue": _pick(item, "revenue", "gross_revenue", default=0),
                    "net_profit": _pick(
                        item,
                        "net_profit",
                        "contribution_profit",
                        default=0,
                    ),
                    "margin": _pick(
                        item,
                        "margin",
                        "contribution_margin",
                        default=0,
                    ),
                    "fees_delivery": (
                        float(item.get("platform_fees", 0) or 0)
                        + float(item.get("payment_fees", 0) or 0)
                        + float(item.get("delivery_cost", 0) or 0)
                    ),
                }
                for item in products
                if isinstance(item, dict)
            ]
        monthly = raw.get("monthly", [])
        if isinstance(monthly, list):
            normal["trend"] = {
                "dates": [_pick(item, "date", "period", default="") for item in monthly],
                "net_profit": [
                    _pick(item, "net_profit", "contribution_profit", default=0) for item in monthly
                ],
                "revenue": [
                    _pick(item, "revenue", "gross_sales", "net_sales", default=0)
                    for item in monthly
                ],
                "margin": [
                    _pick(item, "margin", "contribution_margin", default=0) for item in monthly
                ],
            }
        return self._live(_merge_live(profitability_payload(), normal))

    def settlements(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        path = f"/api/v1/merchants/{self.merchant_id}/settlements"
        params = {
            key: value
            for key, value in {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "channel": channel,
            }.items()
            if value
        }
        raw = self._get(path, params=params)
        if not raw:
            return self._fallback(settlements_payload(), path)
        normal = dict(raw)
        summary = raw.get("summary", {})
        items = [item for item in raw.get("items", []) if isinstance(item, dict)]
        if isinstance(summary, dict):
            received_expected = float(
                summary.get("received_expected_amount", summary.get("settled_amount", 0)) or 0
            )
            expected = received_expected + float(summary.get("pending_amount", 0) or 0)
            variance = float(summary.get("reconciliation_variance", 0) or 0)
            normal["summary"] = {
                **summary,
                "expected": expected,
                "received": summary.get("settled_amount", 0),
                "delayed": summary.get("delayed_amount", 0),
                "avg_delay": summary.get("average_delay_days", 0),
                "reconciled_pct": max(
                    0.0,
                    100.0
                    - (variance / received_expected * 100 if received_expected else 0.0),
                ),
            }
        normal["settlements"] = [
            {
                **item,
                "platform": _pick(item, "platform", "payment_method", default="Marketplace"),
                "order_date": _pick(item, "order_date", "payment_date", default=""),
                "expected_date": _pick(item, "expected_date", "scheduled_date", default=""),
                "gross": _pick(item, "gross", "gross_amount", default=0),
                "net_payout": _pick(item, "net_payout", "settled_amount", default=0),
            }
            for item in items
        ]
        aging_counts = {"Pending / on hold": 0, "0–2 days": 0, "3–5 days": 0, "6+ days": 0}
        for item in items:
            if not bool(item.get("is_received")):
                aging_counts["Pending / on hold"] += 1
                continue
            delay = max(int(item.get("delay_days", 0) or 0), 0)
            bucket = (
                "0–2 days"
                if delay <= 2
                else "3–5 days"
                if delay <= 5
                else "6+ days"
            )
            aging_counts[bucket] += 1
        total = len(items)
        normal["aging"] = {
            label: round(count / total * 100, 1) if total else 0
            for label, count in aging_counts.items()
        }
        normal["fees"] = {
            "Marketplace fee": sum(float(item.get("platform_fee", 0) or 0) for item in items),
            "Payment fee": sum(float(item.get("payment_fee", 0) or 0) for item in items),
            "Reserve held": sum(float(item.get("reserve_held", 0) or 0) for item in items),
        }
        return self._live(_merge_live(settlements_payload(), normal))

    def refund_risk(
        self,
        *,
        status: str | None = None,
        level: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        params = {k: v for k, v in {"status": status, "level": level}.items() if v}
        path = f"/api/v1/merchants/{self.merchant_id}/risk-alerts"
        raw = self._get(path, params=params)
        if not raw:
            return self._fallback(refund_risk_payload(), path)
        profitability: dict[str, Any] | None = None
        if raw and "items" in raw:
            items = [item for item in raw.get("items", []) if isinstance(item, dict)]
            raw["alerts"] = items
            active_items = [
                item for item in items if str(item.get("status", "open")).lower() == "open"
            ]
            summary = raw.get("summary", {})
            profitability = self.profitability(start_date, end_date, channel)
            profit_summary = profitability.get("summary", {})
            score_values = [float(item.get("risk_score", 0) or 0) for item in active_items]
            score = sum(score_values) / len(score_values) if score_values else 0
            raw["summary"] = {
                **summary,
                "score": _pick(summary, "average_score", "risk_score", default=score),
                "flagged_orders": _pick(summary, "open", default=len(active_items)),
                "refund_rate": _pick(
                    summary,
                    "refund_rate",
                    default=_pick(profit_summary, "return_rate", default=0),
                ),
                "refund_amount": _pick(
                    summary,
                    "refund_amount",
                    default=_pick(profit_summary, "refunds", "refund_loss", default=0),
                ),
                "repeat_refunders": sum(
                    "repeat" in str(item.get("rule_code", "")).lower() for item in active_items
                ),
            }
            grouped: dict[str, dict[str, Any]] = {}
            trend_by_date: dict[str, list[float]] = {}
            for item in active_items:
                rule_code = str(item.get("rule_code", "Risk signal"))
                driver = grouped.setdefault(
                    rule_code,
                    {
                        "name": str(item.get("title") or rule_code.replace("_", " ").title()),
                        "points": 0,
                        "hits": 0,
                    },
                )
                driver["hits"] = int(driver["hits"]) + 1
                driver["points"] = min(30, int(driver["points"]) + 6)
                created = str(item.get("created_at", ""))[:10]
                if created:
                    trend_by_date.setdefault(created, []).append(
                        float(item.get("risk_score", 0) or 0)
                    )
            raw["risk"] = {
                "score": score,
                "level": "High risk"
                if score >= 60
                else "Medium risk"
                if score >= 40
                else "Low risk",
                "drivers": sorted(
                    grouped.values(),
                    key=lambda item: int(item["points"]),
                    reverse=True,
                )[:4],
                "trend_dates": sorted(trend_by_date),
                "trend": [
                    sum(trend_by_date[key]) / len(trend_by_date[key])
                    for key in sorted(trend_by_date)
                ],
            }
            product_rows = [
                row
                for row in profitability.get("products", [])
                if isinstance(row, dict) and float(row.get("return_rate", 0) or 0) > 0
            ]
            raw["products"] = [
                {
                    "product": row.get("product_name") or row.get("product_id"),
                    "sku": row.get("product_id"),
                    "return_rate": float(row.get("return_rate", 0) or 0),
                    "refund_amount": float(row.get("refunds", 0) or 0),
                    "returns": round(
                        float(row.get("orders", 0) or 0)
                        * float(row.get("return_rate", 0) or 0)
                        / 100
                    ),
                    "risk": ("High" if float(row.get("return_rate", 0) or 0) >= 15 else "Watch"),
                    "reason": "High return concentration"
                    if float(row.get("return_rate", 0) or 0) >= 15
                    else "Monitor return-adjusted margin",
                }
                for row in sorted(
                    product_rows,
                    key=lambda row: float(row.get("return_rate", 0) or 0),
                    reverse=True,
                )[:8]
            ]
            raw["customers"] = [
                {
                    "customer": item.get("entity_id"),
                    "orders": item.get("supporting_values", {}).get("customer_orders", 0),
                    "refunds": item.get("supporting_values", {}).get("customer_refunds", 0),
                    "refund_rate": item.get("supporting_values", {}).get("customer_refund_rate", 0),
                    "pattern": item.get("title"),
                    "score": item.get("risk_score", 0),
                }
                for item in active_items
                if item.get("entity_type") == "customer"
            ]
            raw["rules"] = [
                {
                    "rule": code.replace("_", " ").title(),
                    "condition": "See alert evidence",
                    "hits": sum(item.get("rule_code") == code for item in active_items),
                    "enabled": True,
                }
                for code in grouped
            ]
        merged = self._live(_merge_live(refund_risk_payload(), raw))
        return self._combine_source(merged, profitability) if profitability else merged

    def recommendations(
        self, *, status: str | None = None, severity: str | None = None
    ) -> dict[str, Any]:
        params = {k: v for k, v in {"status": status, "severity": severity}.items() if v}
        path = f"/api/v1/merchants/{self.merchant_id}/recommendations"
        raw = self._get(path, params=params)
        if not raw:
            return self._fallback(recommendations_payload(), path)
        if raw and "items" in raw:
            raw["recommendations"] = [
                {
                    **item,
                    "priority": _pick(item, "priority", "severity", default="Medium"),
                    "category": _recommendation_category(item),
                    "description": item.get("description")
                    or " ".join(
                        str(value).strip()
                        for value in (item.get("rationale"), item.get("action"))
                        if value
                    )
                    or "Review the supporting evidence.",
                    "impact": _pick(
                        item,
                        "impact",
                        "estimated_impact",
                        default=_impact_number(item.get("potential_impact")),
                    ),
                    "impact_label": (
                        str(item.get("potential_impact"))
                        if item.get("potential_impact")
                        else "Improve merchant health"
                    ),
                }
                for item in raw.get("items", [])
                if isinstance(item, dict)
            ]
        return self._live(_merge_live(recommendations_payload(), raw))

    def narrative(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        path = f"/api/v1/merchants/{self.merchant_id}/narrative"
        params = {
            key: value
            for key, value in {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "channel": channel,
            }.items()
            if value
        }
        raw = self._get(path, params=params)
        if raw:
            return self._live(raw)
        demo = overview_payload()
        kpis = demo.get("kpis", {})
        fallback = {
            "merchant_id": "M001",
            "mode": "deterministic",
            "ai_status": "offline_demo",
            "narrative": (
                "The built-in demonstration merchant is contribution-profitable, but its cash "
                "forecast briefly turns negative before later payouts restore liquidity. Review "
                "refund concentration, delayed settlements and near-term commitments first."
            ),
            "grounded_facts": [
                {
                    "label": "Contribution profit",
                    "value": f"INR {float(kpis.get('net_profit', 0)):,.0f}",
                    "explanation": "Built-in demo value after refunds and variable costs",
                },
                {
                    "label": "Cash runway",
                    "value": f"{int(kpis.get('cash_runway_days', 0))} days",
                    "explanation": "Built-in demo forecast",
                },
                {
                    "label": "Refund risk score",
                    "value": f"{int(kpis.get('refund_risk_score', 0))} / 100",
                    "explanation": "Human-review prioritisation only",
                },
            ],
            "action_themes": ["cash preservation", "refund review", "settlement follow-up"],
            "privacy": {
                "provider_payload": "none in offline demo",
                "customer_or_transaction_identifiers_sent": False,
                "provider_can_calculate_metrics": False,
                "human_review_required": True,
            },
        }
        return self._fallback(fallback, path)

    def data_quality(self, batch_id: str | None = None) -> dict[str, Any]:
        path = f"/api/v1/merchants/{self.merchant_id}/data-quality"
        raw = self._get(
            path,
            params={"batch_id": batch_id} if batch_id else None,
        )
        if not raw:
            return self._fallback(data_quality_payload(), path)
        normal = dict(raw)
        summary = raw.get("summary", {}) if isinstance(raw.get("summary"), dict) else {}
        received = float(summary.get("rows_received", 0) or 0)
        accepted = float(summary.get("rows_accepted", 0) or 0)
        accepted_pct = float(
            summary.get("accepted_percent", accepted / received * 100 if received else 100.0)
        )
        normal["score"] = float(summary.get("health_score", accepted_pct) or 0)
        normal["records_processed"] = received
        normal["matched_pct"] = accepted_pct
        normal["issues_open"] = int(summary.get("open_issues", 0) or 0)
        normal["resolved_warnings"] = int(summary.get("resolved_warnings", 0) or 0)
        normal["sources"] = [
            {
                **source,
                "completeness": source.get("complete", 0),
                "match_rate": source.get("matched", 0),
            }
            for source in raw.get("sources", [])
            if isinstance(source, dict)
        ]
        normal["issues"] = [
            {
                **issue,
                "source": issue.get("dataset", "Unknown"),
                "issue": issue.get("message", issue.get("code", "Validation issue")),
                "records": 1,
                "resolution": (
                    f"Review {issue.get('field')}" if issue.get("field") else "Review source row"
                ),
            }
            for issue in raw.get("issues", [])
            if isinstance(issue, dict)
        ]
        normal["checks"] = {
            str(item.get("name")): float(item.get("score", 0) or 0)
            for item in raw.get("checks", [])
            if isinstance(item, dict) and item.get("name")
        }
        return self._live(_merge_live(data_quality_payload(), normal))

    def download_data_quality(self, batch_id: str | None = None) -> tuple[bytes, str]:
        try:
            response = self.session.get(
                f"{self.base_url}/api/v1/merchants/{self.merchant_id}/data-quality.csv",
                params={"batch_id": batch_id} if batch_id else None,
                timeout=(0.7, 10.0),
            )
            response.raise_for_status()
            return response.content, response.headers.get("content-type", "text/csv")
        except requests.RequestException as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"Could not download data-quality evidence: {exc}") from exc

    def upload_bundle(
        self, uploaded: dict[str, BinaryIO], merchant_name: str | None = None
    ) -> dict[str, Any]:
        files: list[tuple[str, tuple[str, Any, str]]] = []
        for dataset, file_obj in uploaded.items():
            file_obj.seek(0)
            filename = getattr(file_obj, "name", f"{dataset}.csv")
            content_type = getattr(file_obj, "type", "text/csv") or "application/octet-stream"
            files.append((dataset.lower(), (filename, file_obj, content_type)))
        data = {"merchant_id": self.merchant_id}
        if merchant_name:
            data["merchant_name"] = merchant_name
        return self._post("/api/v1/uploads", data=data, files=files)

    def run_analysis(
        self, *, as_of_date: date | None = None, opening_balance: float | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"merchant_id": self.merchant_id}
        if as_of_date:
            body["as_of_date"] = as_of_date.isoformat()
        if opening_balance is not None:
            body["opening_balance"] = opening_balance
        return self._post("/api/v1/analysis/run", json=body)

    def set_recommendation_status(self, recommendation_id: str, status: str) -> dict[str, Any]:
        allowed = {"open", "in_progress", "completed", "dismissed"}
        if status not in allowed:
            raise ValueError(f"Recommendation status must be one of {', '.join(sorted(allowed))}")
        try:
            response = self.session.patch(
                f"{self.base_url}/api/v1/recommendations/{recommendation_id}/status",
                json={"status": status},
                timeout=(0.7, 5.0),
            )
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"Could not update recommendation: {exc}") from exc

    def set_risk_alert_status(self, alert_id: str, status: str) -> dict[str, Any]:
        allowed = {"open", "reviewed", "dismissed"}
        if status not in allowed:
            raise ValueError(f"Risk alert status must be one of {', '.join(sorted(allowed))}")
        try:
            response = self.session.patch(
                f"{self.base_url}/api/v1/risk-alerts/{alert_id}/status",
                json={"status": status},
                timeout=(0.7, 5.0),
            )
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"Could not update risk alert: {exc}") from exc

    def download_report(
        self,
        extension: str = "csv",
        start_date: date | None = None,
        end_date: date | None = None,
        channel: str | None = None,
    ) -> tuple[bytes, str]:
        extension = extension.lower().lstrip(".")
        if extension not in {"csv", "pdf"}:
            raise ValueError("Report format must be CSV or PDF")
        params = {
            key: value
            for key, value in {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "channel": channel,
            }.items()
            if value
        }
        try:
            response = self.session.get(
                f"{self.base_url}/api/v1/merchants/{self.merchant_id}/reports/executive.{extension}",
                params=params,
                timeout=(1.0, 20.0),
            )
            response.raise_for_status()
            return response.content, response.headers.get(
                "content-type", "application/octet-stream"
            )
        except requests.RequestException as exc:
            self.last_error = str(exc)
            raise RuntimeError(f"Could not download report: {exc}") from exc
