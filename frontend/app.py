"""MerchantShield — merchant financial health and risk intelligence.

Run locally with:
    streamlit run frontend/app.py
"""

from __future__ import annotations

import html
import os
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from frontend.api_client import MerchantShieldAPI, ServiceState
from frontend.components import (
    CHART_CONFIG,
    INK,
    MUTED,
    NAVY,
    ORANGE,
    RED,
    TEAL,
    badge,
    callout,
    footer,
    inject_theme,
    logo_html,
    metric_card,
    money,
    page_title,
    plot_layout,
)
from frontend.demo_data import (
    AS_OF,
    orders_table,
    upload_templates,
)
from frontend.view_models import CONFIDENCE_MULTIPLIERS, cash_confidence_view

st.set_page_config(
    page_title="MerchantShield · Merchant Intelligence",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={"About": "MerchantShield — merchant risk and profitability intelligence."},
)
inject_theme()


PAGE_OPTIONS = [
    "⌂  Overview",
    "⇧  Upload Data",
    "✓  Data Quality",
    "▥  Profitability",
    "◫  Cash Flow",
    "▤  Settlements",
    "◷  Refund Risk",
    "↗  Recommendations",
    "▧  Reports",
    "⚙  Settings",
]
PAGE_NAMES = {
    "⌂  Overview": "Overview",
    "⇧  Upload Data": "Upload Data",
    "✓  Data Quality": "Data Quality",
    "▥  Profitability": "Profitability",
    "◫  Cash Flow": "Cash Flow",
    "▤  Settlements": "Settlements",
    "◷  Refund Risk": "Refund Risk",
    "↗  Recommendations": "Recommendations",
    "▧  Reports": "Reports",
    "⚙  Settings": "Settings",
}


def _api() -> MerchantShieldAPI:
    base_url = st.session_state.get(
        "api_url", os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
    )
    merchant_id = st.session_state.get(
        "merchant_id", os.getenv("MERCHANTSHIELD_MERCHANT_ID", "M001")
    )
    return MerchantShieldAPI(base_url=base_url, merchant_id=merchant_id)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _payload_is_live(payload: dict[str, Any]) -> bool:
    return payload.get("_source") == "live"


def _source_notice(payload: dict[str, Any], subject: str) -> None:
    """Make demo or partial fallback data impossible to mistake for live data."""

    source = payload.get("_source")
    if source == "demo":
        st.warning(
            f"Demo snapshot — live {subject.lower()} could not be loaded. "
            "Every value in this view is from the built-in Acme Merchants demonstration dataset, "
            "not the selected merchant's records."
        )
    elif source == "mixed":
        components = (
            ", ".join(
                str(item).rsplit("/", 1)[-1] for item in payload.get("_fallback_components", [])
            )
            or "supporting panels"
        )
        st.error(
            f"Partial live view — {components} could not be loaded and are clearly separated as "
            "demo support data. Do not treat those fallback panels as selected-merchant evidence."
        )


def _merchant_initials(name: str) -> str:
    parts = [part for part in name.replace("&", " ").split() if part]
    return "".join(part[0].upper() for part in parts[:2]) or "MS"


def _channel_value(channel: str) -> str | None:
    return None if channel == "All channels" else channel


def _period() -> tuple[date, date]:
    value = st.session_state.get("global_period")
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return value[0], value[1]
    return AS_OF - timedelta(days=30), AS_OF


def _upload_freshness(value: Any, *, live: bool) -> str:
    if not live:
        return "Demo dataset"
    if value is None or value == "":
        return "Upload time unavailable"
    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(parsed):
        return "Upload recorded"
    local_time = parsed.tz_convert("Asia/Kolkata")
    return f"Last upload · {local_time:%d %b, %H:%M} IST"


def _html_report(
    page_name: str,
    start: date,
    end: date,
    merchant_name: str,
    kpis: dict[str, Any],
    *,
    channel: str | None = None,
    source_label: str = "live MerchantShield API",
) -> bytes:
    generated = datetime.now().strftime("%d %b %Y, %H:%M")
    content = f"""<!doctype html>
    <html><head><meta charset="utf-8"><title>MerchantShield — {html.escape(page_name)}</title>
    <style>body{{font-family:Arial,sans-serif;color:#14213D;margin:40px;max-width:900px}}
    h1{{color:#071E3D}} .brand{{color:#0B315E;font-weight:800}} .note{{color:#64748B}}
    .box{{border:1px solid #E5EAF0;border-radius:10px;padding:20px;margin-top:24px}}</style></head>
    <body><div class="brand">🛡 MerchantShield</div><h1>{html.escape(page_name)} report</h1>
    <p class="note">Workspace: {html.escape(merchant_name)} · source: {html.escape(source_label)} · {start:%d %b %Y} – {end:%d %b %Y} · {html.escape(channel or "All channels")} · generated {generated}</p>
    <div class="box"><h2>Executive financial-health snapshot</h2>
    <ul><li>Return-adjusted contribution profit: {money(kpis.get("net_profit", kpis.get("contribution_profit", 0)))}</li>
    <li>Contribution margin: {_safe_float(kpis.get("net_profit_margin")):.1f}%</li>
    <li>Cash runway: {int(_safe_float(kpis.get("cash_runway_days")))} days (merchant-wide)</li>
    <li>Delayed settlements: {money(kpis.get("delayed_settlements", kpis.get("settlement_delays_amount", 0)))}</li>
    <li>Refund risk score: {int(_safe_float(kpis.get("refund_risk_score")))} / 100 (merchant-wide)</li></ul></div>
    <p class="note">Financial decision-support only. Review flagged activity before taking action.</p></body></html>"""
    return content.encode("utf-8")


def _sidebar(
    state: ServiceState,
    api: MerchantShieldAPI,
    merchants: list[dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    merchant_by_id = {
        str(item.get("id")): item for item in merchants if isinstance(item, dict) and item.get("id")
    }
    merchant_ids = list(merchant_by_id) or [api.merchant_id]
    if st.session_state.get("merchant_selector") not in merchant_ids:
        st.session_state.pop("merchant_selector", None)
    current_index = merchant_ids.index(api.merchant_id) if api.merchant_id in merchant_ids else 0
    with st.sidebar:
        st.markdown(logo_html(), unsafe_allow_html=True)
        selected = st.radio(
            "Navigation",
            PAGE_OPTIONS,
            key="navigation",
            label_visibility="collapsed",
        )
        st.markdown('<div class="ms-sidebar-spacer"></div>', unsafe_allow_html=True)
        live_class = "" if state.online else " demo"
        status_meta = (
            "Last checked · just now" if state.online else f"Dataset as of · {AS_OF:%d %b %Y}"
        )
        st.markdown(
            f"""
            <div class="ms-data-status">
              <div class="ms-data-status__title">Data status</div>
              <div class="ms-data-status__line"><span class="ms-live-dot{live_class}"></span>{html.escape(state.label)}</div>
              <div class="ms-data-status__meta">{html.escape(state.detail)}<br/>{html.escape(status_meta)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.button(
            "View data health",
            width="stretch",
            key="sidebar_health",
            on_click=lambda: st.session_state.__setitem__("navigation", PAGE_OPTIONS[2]),
        )
        selected_merchant_id = st.selectbox(
            "Merchant workspace",
            merchant_ids,
            index=current_index,
            format_func=lambda merchant_id: str(
                merchant_by_id.get(merchant_id, {}).get("name", merchant_id)
            ),
            key="merchant_selector",
        )
        selected_merchant = merchant_by_id.get(
            selected_merchant_id,
            {
                "id": selected_merchant_id,
                "name": selected_merchant_id,
                "currency": "INR",
                "opening_cash": 0,
            },
        )
        merchant_name = str(selected_merchant.get("name") or selected_merchant_id)
        currency = str(selected_merchant.get("currency") or "INR")
        initials = _merchant_initials(merchant_name)
        st.markdown(
            f"""
            <div class="ms-account">
              <div class="ms-avatar">{html.escape(initials)}</div>
              <div><div class="ms-account__name">{html.escape(merchant_name)}</div><div class="ms-account__plan">Selected workspace · {html.escape(currency)}</div></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if api.merchant_list_source != "live":
            st.caption("Merchant list unavailable · showing the offline demo workspace")

    if selected_merchant_id != api.merchant_id:
        for key in list(st.session_state):
            if key.startswith(("executive_pdf_", "api_pdf_report_", "risk_status_", "rec_status_")):
                del st.session_state[key]
        for key in {
            "resolved_recommendations",
            "global_channel",
            "cash_opening",
            "cash_horizon",
            "cash_confidence",
            "scenario_ads",
            "scenario_supplier",
            "scenario_refund",
            "profit_category",
            "settlement_status",
            "settlement_platform",
            "risk_alert_filter",
            "rec_priority",
            "rec_category",
            "rec_status_filter",
        }:
            st.session_state.pop(key, None)
        st.session_state.merchant_id = selected_merchant_id
        st.session_state.business_name = merchant_name
        st.session_state.opening_cash = int(_safe_float(selected_merchant.get("opening_cash"), 0))
        st.rerun()

    st.session_state.selected_merchant = selected_merchant
    return PAGE_NAMES[selected], selected_merchant


def _top_controls(
    page_name: str,
    api: MerchantShieldAPI,
    state: ServiceState,
    merchant: dict[str, Any],
) -> tuple[date, date, str]:
    current_start, current_end = _period()
    range_pages = {"Overview", "Profitability", "Settlements", "Refund Risk", "Reports"}
    show_range = page_name in range_pages
    show_as_of = page_name == "Cash Flow"
    show_channel = page_name in range_pages
    weights = [3.8]
    if show_range or show_as_of:
        weights.append(1.7)
    if show_channel:
        weights.append(1.05)
    weights.append(1.35)
    cols = st.columns(weights)
    col_index = 0
    with cols[0]:
        merchant_name = str(merchant.get("name") or api.merchant_id)
        currency = str(merchant.get("currency") or "INR")
        st.markdown(
            f'<div style="padding:.55rem 0 .15rem;color:{MUTED};font-size:.68rem;font-weight:700">'
            f'{html.escape(merchant_name.upper())}&nbsp;&nbsp;·&nbsp;&nbsp;{html.escape(currency)}&nbsp;&nbsp; / &nbsp;&nbsp;<span style="color:{NAVY}">{html.escape(page_name.upper())}</span></div>',
            unsafe_allow_html=True,
        )
    col_index += 1
    start, end = current_start, current_end
    if show_range:
        with cols[col_index]:
            picked = st.date_input(
                "Reporting period",
                value=(current_start, current_end),
                max_value=date.today() + timedelta(days=30),
                label_visibility="collapsed",
                key="period_picker",
            )
        if isinstance(picked, (tuple, list)) and len(picked) == 2:
            start, end = picked[0], picked[1]
        col_index += 1
    elif show_as_of:
        with cols[col_index]:
            end = st.date_input(
                "Forecast as of",
                value=current_end,
                max_value=date.today() + timedelta(days=30),
                label_visibility="collapsed",
                key="forecast_as_of_picker",
            )
        start = end - timedelta(days=30)
        col_index += 1
    st.session_state.global_period = (start, end)
    channel = str(st.session_state.get("global_channel") or "All channels")
    if show_channel:
        available_channels = api.channels() if state.online else []
        channel_options = ["All channels", *available_channels]
        if channel not in channel_options:
            channel = "All channels"
        with cols[col_index]:
            channel = st.selectbox(
                "Channel",
                channel_options,
                index=channel_options.index(channel),
                label_visibility="collapsed",
                key="global_channel",
            )
        col_index += 1
    scoped_channel = _channel_value(channel)
    overview = api.overview(start, end, scoped_channel)
    report_data = _html_report(
        "Executive",
        start,
        end,
        merchant_name,
        overview.get("kpis", {}),
        channel=scoped_channel,
        source_label=(
            "live MerchantShield API"
            if overview.get("_source") == "live"
            else "clearly labelled built-in demo"
        ),
    )
    report_mime = "text/html"
    report_extension = "html"
    report_is_demo = True
    if state.online:
        try:
            cached_pdf, _ = api.download_report("pdf", start, end, scoped_channel)
        except RuntimeError:
            cached_pdf = None
        if cached_pdf:
            report_data = cached_pdf
            report_mime = "application/pdf"
            report_extension = "pdf"
            report_is_demo = False
    with cols[col_index]:
        st.download_button(
            "⇩  Executive PDF" if not report_is_demo else "⇩  Demo HTML",
            data=report_data,
            file_name=f"merchantshield-executive-{end.isoformat()}{'-demo' if report_is_demo else ''}.{report_extension}",
            mime=report_mime,
            type="primary",
            width="stretch",
            key=f"top_export_{page_name}",
        )
    if state.online and report_is_demo:
        st.error(
            "The live PDF export could not be prepared. The available HTML export is explicitly "
            "labeled as a built-in demo and contains no selected-merchant figures."
        )
    st.markdown('<div class="ms-top-rule"></div>', unsafe_allow_html=True)
    return start, end, channel


def _workflow_strip() -> None:
    st.markdown(
        """
        <div class="ms-workflow"><div class="ms-flow">
          <div class="ms-flow__item"><div class="ms-flow__icon">⇧</div><div><div class="ms-flow__title">Upload business data</div><div class="ms-flow__copy">CSV / Excel / payment exports</div></div></div>
          <div class="ms-flow__arrow">›</div>
          <div class="ms-flow__item"><div class="ms-flow__icon">✦</div><div><div class="ms-flow__title">We clean &amp; validate</div><div class="ms-flow__copy">Standardize, match and deduplicate</div></div></div>
          <div class="ms-flow__arrow">›</div>
          <div class="ms-flow__item"><div class="ms-flow__icon">▥</div><div><div class="ms-flow__title">We analyse &amp; score</div><div class="ms-flow__copy">Profit, cash flow, settlements and risk</div></div></div>
          <div class="ms-flow__arrow">›</div>
          <div class="ms-flow__item"><div class="ms-flow__icon">✓</div><div><div class="ms-flow__title">You act with confidence</div><div class="ms-flow__copy">Clear evidence and recommendations</div></div></div>
        </div></div>
        """,
        unsafe_allow_html=True,
    )


def _chart_header(title: str, subtitle: str | None = None, action: str | None = None) -> None:
    sub = f'<div class="ms-card__subtitle">{html.escape(subtitle)}</div>' if subtitle else ""
    right = f'<span class="ms-card__action">{html.escape(action)}</span>' if action else ""
    st.markdown(
        f'<div class="ms-card__head"><div><div class="ms-card__title">{html.escape(title)}</div>{sub}</div>{right}</div>',
        unsafe_allow_html=True,
    )


def _profitability_chart(payload: dict[str, Any], *, height: int = 260) -> go.Figure:
    data = payload.get("profitability", {})
    dates = pd.to_datetime(data.get("dates", []))
    profit = data.get("net_profit", [])
    revenue = data.get("revenue", [])
    margin = data.get("margin", [])
    # Daily expense recognition can create a truthful but unreadable one-day
    # margin spike (for example, an advertising invoice posted on a low-sales
    # day). Keep the daily contribution-profit bars exact, while presenting a
    # clearly labelled seven-day rolling margin when revenue is available.
    if profit and len(profit) == len(revenue):
        profit_series = pd.Series([_safe_float(value) for value in profit], dtype=float)
        revenue_series = pd.Series([_safe_float(value) for value in revenue], dtype=float)
        rolling_profit = profit_series.rolling(7, min_periods=1).sum()
        rolling_revenue = revenue_series.rolling(7, min_periods=1).sum()
        margin = [
            round(rolling_value / revenue_value * 100, 2) if abs(revenue_value) > 1e-9 else 0
            for rolling_value, revenue_value in zip(rolling_profit, rolling_revenue, strict=True)
        ]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=dates,
            y=profit,
            name="Contribution profit",
            marker_color=NAVY,
            hovertemplate="%{x|%d %b}<br>Contribution profit ₹%{y:,.0f}<extra></extra>",
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=margin,
            name="7-day rolling margin",
            mode="lines+markers",
            line={"color": TEAL, "width": 2},
            marker={"size": 4, "color": TEAL},
            hovertemplate="%{x|%d %b}<br>7-day rolling margin %{y:.1f}%<extra></extra>",
        ),
        secondary_y=True,
    )
    layout = plot_layout(height=height)
    layout["yaxis"].update({"tickprefix": "₹", "tickformat": "~s"})
    margin_values = [_safe_float(value) for value in margin]
    margin_low = min(margin_values or [0])
    margin_high = max(margin_values or [25])
    margin_padding = max((margin_high - margin_low) * 0.12, 2)
    layout["yaxis2"] = {
        "showgrid": False,
        "ticksuffix": "%",
        "range": [
            min(0, margin_low - margin_padding),
            max(0, margin_high + margin_padding),
        ],
        "tickfont": {"size": 9},
    }
    fig.update_layout(**layout, bargap=0.35)
    return fig


def _cash_chart(payload: dict[str, Any], *, height: int = 260) -> go.Figure:
    forecast = payload.get("cash_forecast") or payload.get("forecast", {})
    dates = pd.to_datetime(forecast.get("dates", []))
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=forecast.get("cash_in", []),
            name="Cash in",
            mode="lines",
            line={"color": TEAL, "width": 1.8, "dash": "dot"},
            hovertemplate="Cash in ₹%{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=forecast.get("cash_out", []),
            name="Cash out",
            mode="lines",
            line={"color": RED, "width": 1.8, "dash": "dot"},
            hovertemplate="Cash out ₹%{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=forecast.get("net_cash", []),
            name="Net cash",
            mode="lines+markers",
            line={"color": NAVY, "width": 2.2},
            marker={"size": 3.5},
            fill="tozeroy",
            fillcolor="rgba(11,49,94,.035)",
            hovertemplate="Net cash ₹%{y:,.0f}<extra></extra>",
        )
    )
    shortage = forecast.get("shortage_date")
    if shortage:
        fig.add_vline(
            x=pd.to_datetime(shortage).timestamp() * 1000,
            line_width=1,
            line_dash="dash",
            line_color=ORANGE,
        )
    layout = plot_layout(height=height)
    layout["yaxis"].update({"tickprefix": "₹", "tickformat": "~s"})
    fig.update_layout(**layout)
    return fig


def _risk_donut(score: float, *, size: int = 68) -> str:
    color = TEAL if score < 40 else ORANGE if score < 75 else RED
    return (
        f'<div class="ms-donut" style="--score:{min(max(score, 0), 100)};--color:{color}">'
        f'<div class="ms-donut__value">{score:.0f}<small>/100</small></div></div>'
    )


def _risk_level_label(score: float) -> str:
    if score >= 60:
        return "High risk"
    if score >= 40:
        return "Medium risk"
    return "Low risk"


def _spark_values(values: Any, fallback: float) -> list[float]:
    if isinstance(values, (list, tuple)):
        cleaned = [_safe_float(value) for value in values][-8:]
    else:
        cleaned = []
    if len(cleaned) >= 2:
        return cleaned
    value = cleaned[0] if cleaned else fallback
    return [value, value]


def render_overview(
    api: MerchantShieldAPI,
    start: date,
    end: date,
    channel: str,
    *,
    live: bool,
) -> None:
    selected_channel = _channel_value(channel)
    payload = api.overview(start, end, selected_channel)
    live = payload.get("_source") in {"live", "mixed"}
    kpis = payload.get("kpis", {})
    changes = payload.get("changes", {})
    risk_score = _safe_float(kpis.get("refund_risk_score"))
    risk_level = _risk_level_label(risk_score)
    profitability_series = payload.get("profitability", {})
    cash_series = payload.get("cash_forecast", {})
    live_sparks = {
        "Return-adjusted Margin": _spark_values(
            profitability_series.get("margin", []),
            _safe_float(kpis.get("net_profit_margin")),
        ),
        "Cash Runway Forecast": _spark_values(
            cash_series.get("net_cash", []),
            _safe_float(kpis.get("cash_runway_days")),
        ),
        "Settlement Delays": _spark_values(
            [],
            _safe_float(kpis.get("delayed_settlements")),
        ),
        "Refund Risk Score": _spark_values([], risk_score),
        "Healthy Orders": _spark_values(
            [],
            _safe_float(kpis.get("healthy_orders_pct")),
        ),
    }
    _source_notice(payload, "overview data")
    if selected_channel:
        st.caption(
            f"Core KPIs, profitability series and period summaries are filtered by {selected_channel}. "
            "Settlement issues use the same scope; cash forecasts, risk alerts and recommendations remain merchant-wide."
        )
    _workflow_strip()

    metric_cols = st.columns(5)
    metric_specs = [
        (
            "Return-adjusted Margin",
            f"{_safe_float(kpis.get('net_profit_margin'), 8.08):.1f}%",
            f"{abs(_safe_float(changes.get('net_profit_margin'), 2.6)):.1f} pp",
            True,
            [11, 12, 11.7, 13, 12.6, 14, 13.8, 15.6],
            TEAL,
        ),
        (
            "Cash Runway Forecast",
            f"{int(_safe_float(kpis.get('cash_runway_days'), 12))} days",
            f"{abs(_safe_float(changes.get('cash_runway_days'), -3)):.0f} days",
            False,
            [24, 23, 22, 20, 19, 18, 17, 17],
            RED,
        ),
        (
            "Settlement Delays",
            money(kpis.get("delayed_settlements", 36713), compact=True),
            f"{abs(_safe_float(changes.get('delayed_settlements'), 18)):.0f}%",
            False,
            [7, 9, 8, 11, 10, 12, 10, 12],
            ORANGE,
        ),
        (
            "Refund Risk Score",
            f"{int(risk_score)} /100",
            risk_level,
            False,
            [58, 61, 59, 65, 63, 74, 70, 68],
            ORANGE,
        ),
        (
            "Healthy Orders",
            f"{_safe_float(kpis.get('healthy_orders_pct'), 91.04):.1f}%",
            f"{abs(_safe_float(changes.get('healthy_orders_pct'), 3.4)):.1f} pp",
            True,
            [78, 80, 79, 84, 82, 89, 88, 87],
            TEAL,
        ),
    ]
    for col, spec in zip(metric_cols, metric_specs, strict=True):
        with col:
            label, value, delta, positive, spark, accent = spec
            live_scope = (
                "Merchant-wide forecast"
                if label == "Cash Runway Forecast"
                else "Merchant-wide risk"
                if label == "Refund Risk Score"
                else "Selected date / channel"
            )
            metric_card(
                label,
                value,
                live_scope if live else delta,
                positive=positive,
                spark=live_sparks.get(label, spark) if live else spark,
                accent=accent,
                delta_tone=(
                    "neutral" if live else "warning" if label == "Refund Risk Score" else None
                ),
                comparison_label="scope" if live else "vs previous period",
                show_arrow=not live,
            )

    chart_cols = st.columns([1.2, 1.2, 0.88])
    with chart_cols[0]:
        with st.container(border=True):
            _chart_header(
                "Profitability Over Time",
                "Daily profit with return-adjusted rolling margin",
                "Daily bars · 7-day margin",
            )
            st.plotly_chart(
                _profitability_chart(payload),
                width="stretch",
                config=CHART_CONFIG,
                key="overview_profit",
            )
    with chart_cols[1]:
        with st.container(border=True):
            _chart_header(
                "Cash Flow Forecast (30 Days)",
                "Expected inflows, obligations and available cash",
                "30 days",
            )
            st.plotly_chart(
                _cash_chart(payload),
                width="stretch",
                config=CHART_CONFIG,
                key="overview_cash",
            )
    with chart_cols[2]:
        with st.container(border=True):
            _chart_header("Settlement Issues", action="Selected scope")
            issues = payload.get("settlement_issues", [])
            icon_map = {
                "warning": ("◷", "orange"),
                "danger": ("⚑", "red"),
                "caution": ("!", "orange"),
            }
            for issue in issues:
                icon, tone = icon_map.get(issue.get("severity"), ("!", "blue"))
                st.markdown(
                    f'<div class="ms-issue-row"><div class="ms-row-icon {tone}">{icon}</div>'
                    f'<div><div class="ms-row-title">{html.escape(str(issue.get("type", "Issue")))}</div>'
                    f'<div class="ms-row-copy">{html.escape(str(issue.get("detail", "")))}</div></div>'
                    f'<div class="ms-row-value">{money(issue.get("amount", 0))}</div></div>',
                    unsafe_allow_html=True,
                )

    lower = st.columns([2.55, 0.75])
    with lower[0]:
        with st.container(border=True):
            _chart_header(
                "Recommendations", "Ranked by urgency and expected business impact", "Merchant-wide"
            )
            icons = [("◇", "teal"), ("◷", "orange"), ("♢", "blue"), ("↗", "red")]
            for index, rec in enumerate(payload.get("recommendations", [])):
                icon, tone = icons[index % len(icons)]
                impact = rec.get("impact_label") or money(rec.get("impact", 0), signed=True)
                st.markdown(
                    f'<div class="ms-rec-row"><div class="ms-row-icon {tone}">{icon}</div>'
                    f'<div><div class="ms-row-title">{html.escape(str(rec.get("title", "Recommendation")))}</div></div>'
                    f'<div class="ms-row-copy">{html.escape(str(rec.get("description", "")))}</div>'
                    f'<div class="ms-impact">{html.escape(str(impact))}</div></div>',
                    unsafe_allow_html=True,
                )
    with lower[1]:
        risk = payload.get("risk", {})
        score = _safe_float(risk.get("score"), 68)
        level = _risk_level_label(score)
        with st.container(border=True):
            _chart_header("Refund Risk", action="Merchant-wide")
            st.markdown(_risk_donut(score), unsafe_allow_html=True)
            level_class = (
                "ms-negative" if score >= 75 else "ms-warning" if score >= 40 else "ms-positive"
            )
            st.markdown(
                f'<div style="text-align:center;margin:-.15rem 0 .35rem" class="{level_class}">{html.escape(level)}</div>',
                unsafe_allow_html=True,
            )
            for driver in risk.get("drivers", [])[:4]:
                st.markdown(
                    f'<div class="ms-statline"><span class="ms-statline__label">{html.escape(str(driver.get("name")))}</span>'
                    f'<span class="ms-statline__value">+{int(driver.get("points", 0))}</span></div>',
                    unsafe_allow_html=True,
                )

    bottom = st.columns([2.2, 1])
    with bottom[0]:
        with st.container(border=True):
            tabs = st.tabs(["Merchants", "Orders", "Payments", "Refunds", "Settlements"])
            overview_summary = {
                str(item.get("label", "")).lower(): item
                for item in payload.get("data_summary", [])
                if isinstance(item, dict)
            }
            order_summary = overview_summary.get("orders", {})
            merchant_orders = order_summary.get("count") if live else 480
            merchant_refund_rate = (
                max(0.0, 100.0 - _safe_float(kpis.get("healthy_orders_pct"), 100.0))
                if live
                else 8.96
            )
            with tabs[0]:
                merchant_df = pd.DataFrame(
                    [
                        {
                            "Merchant": payload.get("merchant", {}).get("name", "Acme Merchants"),
                            "GMV": kpis.get("gmv", 1377542),
                            "Orders": merchant_orders,
                            "Refund rate": f"{merchant_refund_rate:.1f}%",
                            "Contribution profit": kpis.get("net_profit", 97720),
                            "Contribution margin": f"{_safe_float(kpis.get('net_profit_margin'), 8.08):.1f}%",
                            "Risk score": int(kpis.get("refund_risk_score", 68)),
                            "Status": risk_level,
                        }
                    ]
                )
                st.dataframe(
                    merchant_df,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "GMV": st.column_config.NumberColumn(format="₹%d"),
                        "Contribution profit": st.column_config.NumberColumn(format="₹%d"),
                    },
                )
            base_orders = orders_table()
            with tabs[1]:
                if live:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Scope": "Selected period",
                                    "Orders": order_summary.get("count", 0),
                                    "Gross value": order_summary.get("amount", 0),
                                    "Source": "Live API aggregate",
                                }
                            ]
                        ),
                        hide_index=True,
                        width="stretch",
                        column_config={"Gross value": st.column_config.NumberColumn(format="₹%d")},
                    )
                else:
                    st.dataframe(base_orders, hide_index=True, width="stretch")
            with tabs[2]:
                if live:
                    payment_summary = next(
                        (
                            item
                            for item in payload.get("data_summary", [])
                            if str(item.get("label", "")).lower() == "payments"
                        ),
                        {},
                    )
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Scope": "Selected period",
                                    "Payments": payment_summary.get("count", 0),
                                    "Paid value": payment_summary.get("amount", 0),
                                    "Source": "Live API aggregate",
                                }
                            ]
                        ),
                        hide_index=True,
                        width="stretch",
                        column_config={"Paid value": st.column_config.NumberColumn(format="₹%d")},
                    )
                else:
                    st.dataframe(
                        base_orders[["Order ID", "Date", "Customer", "Amount", "Payment"]],
                        hide_index=True,
                        width="stretch",
                    )
            with tabs[3]:
                if live:
                    refund_summary = next(
                        (
                            item
                            for item in payload.get("data_summary", [])
                            if str(item.get("label", "")).lower() == "refunds"
                        ),
                        {},
                    )
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Scope": "Selected period",
                                    "Refunds": refund_summary.get("count", 0),
                                    "Refund value": refund_summary.get("amount", 0),
                                    "Source": "Live API aggregate",
                                }
                            ]
                        ),
                        hide_index=True,
                        width="stretch",
                        column_config={"Refund value": st.column_config.NumberColumn(format="₹%d")},
                    )
                else:
                    st.dataframe(
                        base_orders[base_orders["Payment"] == "Refunded"],
                        hide_index=True,
                        width="stretch",
                    )
            with tabs[4]:
                st.dataframe(
                    pd.DataFrame(
                        payload.get("settlements_preview", [])
                        if live
                        else payload.get("settlement_issues", [])
                    ),
                    hide_index=True,
                    width="stretch",
                )
    with bottom[1]:
        with st.container(border=True):
            _chart_header("Data Summary", action="Selected scope")
            summary = payload.get("data_summary", [])
            for item in summary:
                st.markdown(
                    f'<div class="ms-statline"><span class="ms-statline__label">{html.escape(str(item.get("label")))}</span>'
                    f'<span class="ms-statline__value">{html.escape(str(item.get("value")))}</span>'
                    f'<span class="ms-positive">↑ {item.get("change", 0)}%</span></div>',
                    unsafe_allow_html=True,
                )
            health_score = payload.get("health_score")
            if health_score is not None:
                score_value = min(max(_safe_float(health_score), 0), 100)
                health_tone = (
                    "ms-positive"
                    if score_value >= 80
                    else "ms-warning"
                    if score_value >= 60
                    else "ms-negative"
                )
                health_label = payload.get("health_label", "Merchant health")
                st.markdown(
                    f'<div class="ms-statline"><span class="ms-statline__label">Merchant health · {html.escape(str(health_label))}</span>'
                    f'<span class="ms-statline__value {health_tone}">{score_value:.0f} / 100</span></div>',
                    unsafe_allow_html=True,
                )
            freshness = _upload_freshness(payload.get("last_data_upload_at"), live=live)
            st.markdown(
                f'<div class="ms-statline"><span class="ms-statline__label">Data freshness</span>'
                f'<span class="ms-statline__value">{html.escape(freshness)}</span></div>',
                unsafe_allow_html=True,
            )


def _read_uploaded(file: Any) -> pd.DataFrame:
    file.seek(0)
    suffix = str(getattr(file, "name", "")).lower()
    if suffix.endswith(".xlsx"):
        frame = pd.read_excel(file)
    else:
        frame = pd.read_csv(file)
    file.seek(0)
    return frame


def render_upload(api: MerchantShieldAPI, state: ServiceState) -> None:
    page_title(
        "Upload business data",
        "Bring orders, payments, payouts, returns, expenses and inventory into one trusted financial view.",
        "Secure data workspace",
    )
    _workflow_strip()
    callout(
        "Your source files remain auditable",
        "MerchantShield validates schemas, removes exact duplicates and preserves row-level lineage. No transaction is silently changed.",
        "info",
        "ⓘ",
    )

    datasets = ["Orders", "Payments", "Settlements", "Returns", "Expenses", "Inventory"]
    descriptions = {
        "Orders": "Products, quantity, selling price and customer",
        "Payments": "Paid, failed, pending and refunded transactions",
        "Settlements": "Expected and actual marketplace payouts",
        "Returns": "Returned products, reasons and refund amounts",
        "Expenses": "Ads, inventory, delivery and marketplace costs",
        "Inventory": "Stock on hand, reorder levels and unit costs",
    }
    uploaded: dict[str, Any] = {}
    rows = [datasets[:3], datasets[3:]]
    for group in rows:
        cols = st.columns(3)
        for col, dataset in zip(cols, group, strict=True):
            with col:
                with st.container(border=True):
                    st.markdown(
                        f'<div class="ms-row-icon blue" style="margin-bottom:.55rem">{dataset[0]}</div>'
                        f'<div class="ms-card__title">{dataset}</div><div class="ms-card__subtitle">{descriptions[dataset]}</div>',
                        unsafe_allow_html=True,
                    )
                    file = st.file_uploader(
                        f"Choose {dataset.lower()} file",
                        type=["csv", "xlsx"],
                        key=f"upload_{dataset.lower()}",
                        label_visibility="collapsed",
                    )
                    if file is not None:
                        uploaded[dataset] = file
                        try:
                            preview = _read_uploaded(file)
                            st.caption(
                                f"{len(preview):,} rows · {len(preview.columns)} columns · {file.name}"
                            )
                        except Exception as exc:  # validation feedback belongs in the UI
                            st.error(f"Could not read {file.name}: {exc}")

    action_cols = st.columns([1.4, 1.1, 3.2])
    with action_cols[0]:
        process = st.button(
            "Validate & process files",
            type="primary",
            width="stretch",
            disabled=not uploaded or not state.online,
            key="process_uploads",
        )
    with action_cols[1]:
        run_analysis = st.button(
            "Run analysis",
            width="stretch",
            disabled=not state.online,
            key="run_analysis",
        )
    if not state.online:
        st.caption("Start or reconnect the API to validate, persist and analyse uploaded files.")
    if process:
        frames: dict[str, pd.DataFrame] = {}
        errors: list[str] = []
        for dataset, file in uploaded.items():
            try:
                frames[dataset] = _read_uploaded(file)
            except Exception as exc:
                errors.append(f"{dataset}: {exc}")
        if errors:
            st.error("Some files could not be validated: " + " · ".join(errors))
        elif state.online:
            try:
                result = api.upload_bundle(
                    uploaded, merchant_name=st.session_state.get("business_name", "Acme Merchants")
                )
                if result.get("status") == "rejected":
                    st.session_state.pop("last_upload", None)
                    st.error(
                        f"Batch {result.get('batch_id', 'rejected')} was rejected. Correct the reported errors before running analysis."
                    )
                else:
                    st.session_state.last_upload = result
                    message = f"Batch {result.get('batch_id', 'accepted')} processed successfully."
                    if result.get("status") == "validated_with_warnings":
                        st.warning(message + " Review its warnings in Data Quality.")
                    else:
                        st.success(message)
            except RuntimeError as exc:
                st.error(str(exc))
    if run_analysis:
        if state.online:
            try:
                result = api.run_analysis(
                    as_of_date=_period()[1],
                    opening_balance=st.session_state.get("opening_cash", 286400),
                )
                st.session_state.last_analysis = result
                st.success("Analysis completed. Overview, forecasts and risk alerts are refreshed.")
            except RuntimeError as exc:
                st.error(str(exc))

    if "last_upload" in st.session_state:
        result = st.session_state.last_upload
        st.markdown("#### Latest processing result")
        result_cols = st.columns(4)
        result_cols[0].metric("Rows received", f"{int(result.get('rows_received', 0)):,}")
        result_cols[1].metric("Rows accepted", f"{int(result.get('rows_accepted', 0)):,}")
        result_cols[2].metric("Rejected", f"{int(result.get('rows_rejected', 0)):,}")
        result_cols[3].metric("Duplicates removed", f"{int(result.get('duplicates_removed', 0)):,}")
        datasets_result = result.get("datasets", {})
        if datasets_result:
            if all(isinstance(v, (int, float)) for v in datasets_result.values()):
                result_frame = pd.DataFrame(
                    [
                        {"Dataset": k, "Rows": v, "Status": "Validated"}
                        for k, v in datasets_result.items()
                    ]
                )
            else:
                result_frame = pd.DataFrame(
                    [
                        {"Dataset": k, **(v if isinstance(v, dict) else {"Result": v})}
                        for k, v in datasets_result.items()
                    ]
                )
            st.dataframe(result_frame, hide_index=True, width="stretch")

    st.markdown("#### Download clean templates")
    templates = upload_templates()
    template_cols = st.columns(3)
    for index, dataset in enumerate(datasets):
        frame = templates.get(dataset, pd.DataFrame())
        template_cols[index % 3].download_button(
            f"⇩  {dataset} template",
            frame.to_csv(index=False).encode("utf-8"),
            file_name=f"merchantshield_{dataset.lower()}_template.csv",
            mime="text/csv",
            width="stretch",
            key=f"template_{dataset}",
        )


def render_data_quality(api: MerchantShieldAPI) -> None:
    batch = st.session_state.get("last_upload", {})
    batch_id = batch.get("batch_id") if isinstance(batch, dict) else None
    payload = api.data_quality(batch_id)
    page_title(
        "Data quality",
        "Trace every insight back to complete, matched and validated source records.",
        "Trust & lineage",
    )
    _source_notice(payload, "data-quality evidence")
    live = _payload_is_live(payload)
    if live:
        try:
            quality_csv, quality_mime = api.download_data_quality(batch_id)
            st.download_button(
                "⇩  Download issue evidence CSV",
                quality_csv,
                file_name=f"merchantshield-{api.merchant_id}-data-quality.csv",
                mime=quality_mime,
                key="download_data_quality_csv",
            )
        except RuntimeError as exc:
            st.error(str(exc))
    score = _safe_float(payload.get("score"), 96)
    ring_score = min(max(score, 0), 100)
    sources = payload.get("sources", [])
    quality_label = (
        "Excellent data health"
        if score >= 95
        else "Good data health"
        if score >= 85
        else "Needs attention"
        if score >= 70
        else "Limited confidence"
    )
    quality_note = (
        "Safe to analyse"
        if score >= 85
        else "Review warnings before acting"
        if score >= 70
        else "Correct source issues first"
    )
    top = st.columns([0.7, 1, 1, 1])
    with top[0]:
        with st.container(border=True):
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:.75rem"><div class="ms-score-ring" style="background:conic-gradient({TEAL} {ring_score}%, #EDF1F5 0)"><strong>{score:.1f}</strong></div>'
                f'<div><div class="ms-kicker">Health score</div><div class="ms-row-title" style="margin-top:.2rem">{html.escape(quality_label)}</div><div class="ms-row-copy">{html.escape(quality_note)}</div></div></div>',
                unsafe_allow_html=True,
            )
    top[1].metric(
        "Records processed",
        f"{int(_safe_float(payload.get('records_processed'), 1579)):,}",
        f"{len(sources) if live else len(sources) or 6} sources synced",
    )
    matched_pct = _safe_float(payload.get("matched_pct"), 94.6)
    issue_count = int(_safe_float(payload.get("issues_open"), 55))
    top[2].metric("Records accepted", f"{matched_pct:.1f}%", "Validated source rows")
    top[3].metric(
        "Open issues",
        f"{issue_count}",
        f"{issue_count} need review" if issue_count else "No open exceptions",
        delta_color="inverse" if issue_count else "normal",
    )
    resolved_warnings = int(_safe_float(payload.get("resolved_warnings")))
    if resolved_warnings:
        st.caption(
            f"{resolved_warnings:,} source warnings were automatically resolved with traceable product-master costs and are not counted as open issues."
        )

    left, right = st.columns([1.45, 1])
    with left:
        with st.container(border=True):
            _chart_header(
                "Source health",
                "Row coverage, completeness and reconciliation confidence",
                "Latest batch",
            )
            source_df = pd.DataFrame(sources)
            if source_df.empty:
                st.markdown(
                    '<div class="ms-empty">No source batches found.</div>', unsafe_allow_html=True
                )
            else:
                rename_map = {
                    "row_count": "rows",
                    "quality_score": "completeness",
                    "match_percentage": "match_rate",
                    "issue_count": "issues",
                    "updated": "updated_at",
                }
                if "source" not in source_df.columns and "dataset" in source_df.columns:
                    rename_map["dataset"] = "source"
                source_df = source_df.rename(columns=rename_map)
                preferred = [
                    column
                    for column in [
                        "source",
                        "rows",
                        "completeness",
                        "match_rate",
                        "issues",
                        "status",
                        "updated_at",
                    ]
                    if column in source_df.columns
                ]
                st.dataframe(
                    source_df[preferred] if preferred else source_df,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "source": st.column_config.TextColumn("Source"),
                        "rows": st.column_config.NumberColumn("Rows", format="%d"),
                        "completeness": st.column_config.ProgressColumn(
                            "Complete", min_value=0, max_value=100, format="%.1f%%"
                        ),
                        "match_rate": st.column_config.ProgressColumn(
                            "Matched", min_value=0, max_value=100, format="%.1f%%"
                        ),
                        "issues": st.column_config.NumberColumn("Issues", format="%d"),
                        "status": st.column_config.TextColumn("Status"),
                        "updated_at": st.column_config.TextColumn("Last sync"),
                    },
                )
    with right:
        with st.container(border=True):
            _chart_header("Validation checks", "Automated controls run on every upload")
            for name, value in payload.get("checks", {}).items():
                st.markdown(
                    f'<div style="margin:.52rem 0"><div style="display:flex;justify-content:space-between"><span class="ms-row-title">{html.escape(str(name))}</span>'
                    f'<span class="ms-row-value">{_safe_float(value):.1f}%</span></div><div class="ms-progress"><span style="width:{min(_safe_float(value), 100)}%"></span></div></div>',
                    unsafe_allow_html=True,
                )
            callout(
                "Analysis confidence is high" if matched_pct >= 90 else "Review data exceptions",
                f"{matched_pct:.1f}% of uploaded rows passed the current validation controls.",
                "success" if matched_pct >= 90 else "warning",
                "✓" if matched_pct >= 90 else "!",
            )

    with st.container(border=True):
        _chart_header(
            "Issues requiring attention",
            "Every exception includes its source and proposed resolution",
            f"{issue_count} open",
        )
        issue_df = pd.DataFrame(payload.get("issues", []))
        if issue_df.empty:
            st.markdown(
                '<div class="ms-empty">No unresolved data quality issues.</div>',
                unsafe_allow_html=True,
            )
        else:
            preferred = [
                column
                for column in ["id", "source", "issue", "records", "severity", "resolution"]
                if column in issue_df.columns
            ]
            st.dataframe(
                issue_df[preferred] if preferred else issue_df,
                hide_index=True,
                width="stretch",
            )
    bottom_cols = st.columns([1, 1, 1])
    with bottom_cols[0]:
        callout(
            "Schema validation",
            "Column names and data types match MerchantShield's canonical model.",
            "success",
            "✓",
        )
    with bottom_cols[1]:
        callout(
            "Duplicate control",
            "Exact duplicates are removed and retained in the batch audit trail.",
            "info",
            "✦",
        )
    with bottom_cols[2]:
        callout(
            "Unmatched records",
            "Suggested matches are never applied without an explicit traceable rule.",
            "warning",
            "!",
        )


def render_profitability(api: MerchantShieldAPI, start: date, end: date, channel: str) -> None:
    selected_channel = _channel_value(channel)
    payload = api.profitability(start, end, selected_channel)
    live = _payload_is_live(payload)
    summary = payload.get("summary", {})
    page_title(
        "Profitability",
        f"See what remains after refunds, product cost, advertising, platform fees and delivery · {channel}.",
        "Return-adjusted unit economics",
    )
    _source_notice(payload, "profitability data")
    if selected_channel:
        st.caption(f"API-filtered marketplace slice · {selected_channel}")
    all_products = pd.DataFrame(payload.get("products", []))
    category_options = ["All categories"]
    if not all_products.empty and "category" in all_products.columns:
        category_options.extend(
            sorted(
                value for value in all_products["category"].dropna().astype(str).unique() if value
            )
        )
    filter_cols = st.columns([1.2, 1.2, 3])
    with filter_cols[0]:
        category = st.selectbox(
            "Category",
            category_options,
            key="profit_category",
        )
    with filter_cols[1]:
        view = st.selectbox(
            "View", ["Contribution profit", "Contribution margin", "Revenue"], key="profit_view"
        )

    product_df = all_products.copy()
    if not product_df.empty and category != "All categories" and "category" in product_df.columns:
        product_df = product_df[product_df["category"] == category].copy()
        revenue = product_df.get("gross_revenue", product_df.get("revenue", pd.Series(dtype=float))).sum()
        discounts = product_df.get("discounts", pd.Series(dtype=float)).sum()
        cancellations = product_df.get("cancellations", pd.Series(dtype=float)).sum()
        refunds = product_df.get("refunds", pd.Series(dtype=float)).sum()
        product_cost = product_df.get("product_cost", pd.Series(dtype=float)).sum()
        advertising = product_df.get("advertising_cost", pd.Series(dtype=float)).sum()
        platform_fees = product_df.get("platform_fees", pd.Series(dtype=float)).sum()
        payment_fees = product_df.get("payment_fees", pd.Series(dtype=float)).sum()
        delivery = product_df.get("delivery_cost", pd.Series(dtype=float)).sum()
        return_adjusted_revenue = revenue - discounts - cancellations - refunds
        contribution_profit = product_df.get("net_profit", pd.Series(dtype=float)).sum()
        summary = {
            **summary,
            "revenue": revenue,
            "gross_profit": return_adjusted_revenue - product_cost,
            "net_profit": contribution_profit,
            "margin": contribution_profit / max(return_adjusted_revenue, 1) * 100,
            "refund_loss": refunds,
        }
        payload["breakdown"] = {
            "Sales": revenue,
            "Discounts & cancellations": -abs(discounts + cancellations),
            "Refunds": -abs(refunds),
            "Product cost": -abs(product_cost),
            "Advertising": -abs(advertising),
            "Platform & payment fees": -abs(platform_fees + payment_fees),
            "Delivery": -abs(delivery),
        }
        st.caption(
            f"Category KPIs and waterfall recomputed client-side from {len(product_df)} API product rows."
        )

    metric_deltas = (
        [None, None, None, None, None]
        if live
        else ["+12.3%", "+9.4%", "+8.8%", "+2.6 pp", "+15.6%"]
    )
    metrics = st.columns(5)
    metrics[0].metric(
        "Revenue",
        money(summary.get("revenue", 1377542), compact=True),
        metric_deltas[0],
    )
    metrics[1].metric(
        "Gross profit",
        money(summary.get("gross_profit", 366480), compact=True),
        metric_deltas[1],
    )
    metrics[2].metric(
        "Contribution profit",
        money(summary.get("net_profit", 97720), compact=True),
        metric_deltas[2],
    )
    metrics[3].metric(
        "Contribution margin",
        f"{_safe_float(summary.get('margin'), 8.08):.1f}%",
        metric_deltas[3],
    )
    metrics[4].metric(
        "Refund loss",
        money(summary.get("refund_loss", 98524), compact=True),
        metric_deltas[4],
        delta_color="inverse",
    )

    charts = st.columns([1.2, 1])
    with charts[0]:
        with st.container(border=True):
            _chart_header(
                "From sales to contribution profit",
                "Every deduction contributing to the period result",
                "Waterfall",
            )
            breakdown = payload.get("breakdown", {})
            labels = list(breakdown.keys())
            values = [_safe_float(value) for value in breakdown.values()]
            if not labels:
                labels = [
                    "Sales",
                    "Discounts & cancellations",
                    "Refunds",
                    "Product cost",
                    "Advertising",
                    "Platform fees",
                    "Delivery",
                ]
                values = [1377542, -70107, -98524, -611690, -312859, -128042, -58600]
            labels_with_total = labels + ["Contribution profit"]
            values_with_total = values + [0]
            fig = go.Figure(
                go.Waterfall(
                    orientation="v",
                    measure=["absolute"] + ["relative"] * (len(labels) - 1) + ["total"],
                    x=labels_with_total,
                    y=values_with_total,
                    connector={"line": {"color": "#C9D2DC", "width": 1}},
                    increasing={"marker": {"color": TEAL}},
                    decreasing={"marker": {"color": ORANGE}},
                    totals={"marker": {"color": NAVY}},
                    textposition="outside",
                    text=[
                        money(value, compact=True)
                        if i < len(values)
                        else money(sum(values), compact=True)
                        for i, value in enumerate(values_with_total)
                    ],
                    hovertemplate="%{x}<br>₹%{y:,.0f}<extra></extra>",
                )
            )
            layout = plot_layout(height=305, showlegend=False)
            layout["yaxis"].update({"tickprefix": "₹", "tickformat": "~s"})
            fig.update_layout(**layout)
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="profit_waterfall")
    with charts[1]:
        with st.container(border=True):
            series_key, axis_prefix, axis_suffix = {
                "Contribution profit": ("net_profit", "₹", ""),
                "Contribution margin": ("margin", "", "%"),
                "Revenue": ("revenue", "₹", ""),
            }[view]
            if category != "All categories":
                _chart_header(f"{view} by product", f"Selected category · {category}", view)
                comparison = product_df.sort_values(series_key, ascending=True).tail(8)
                fig = go.Figure(
                    go.Bar(
                        x=comparison.get(series_key, []),
                        y=comparison.get("product", comparison.get("product_name", [])),
                        orientation="h",
                        marker_color=TEAL,
                        hovertemplate=(
                            "%{y}<br>%{x:.1f}%<extra></extra>"
                            if series_key == "margin"
                            else "%{y}<br>₹%{x:,.0f}<extra></extra>"
                        ),
                    )
                )
            else:
                _chart_header(f"{view} trend", "Rolling period view", view)
                trend = payload.get("trend", {})
                trend_dates = pd.to_datetime(trend.get("dates", []))
                trend_values = trend.get(series_key, [])
                if not trend_values and series_key != "net_profit":
                    trend_values = trend.get("net_profit", [])
                    st.caption(
                        f"{view} history is unavailable for this source; showing contribution profit."
                    )
                fig = go.Figure(
                    go.Scatter(
                        x=trend_dates,
                        y=trend_values,
                        mode="lines+markers",
                        line={"color": TEAL, "width": 2.5},
                        marker={"size": 5, "color": TEAL},
                        fill="tozeroy",
                        fillcolor="rgba(17,168,138,.08)",
                        hovertemplate=(
                            "%{x|%d %b}<br>%{y:.1f}%<extra></extra>"
                            if series_key == "margin"
                            else "%{x|%d %b}<br>₹%{y:,.0f}<extra></extra>"
                        ),
                    )
                )
            layout = plot_layout(height=305, showlegend=False)
            layout["yaxis"].update(
                {
                    "tickprefix": axis_prefix,
                    "ticksuffix": axis_suffix,
                    "tickformat": ".1f" if series_key == "margin" else "~s",
                }
            )
            fig.update_layout(**layout)
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="profit_trend")

    sort_column = {
        "Contribution profit": "net_profit",
        "Contribution margin": "margin",
        "Revenue": "revenue",
    }[view]
    if not product_df.empty and sort_column in product_df.columns:
        product_df = product_df.sort_values(sort_column, ascending=False)
    with st.container(border=True):
        _chart_header(
            "Product profitability",
            "Revenue is ranked alongside return-adjusted profit and margin",
            f"{len(product_df)} products",
        )
        if product_df.empty:
            st.markdown(
                '<div class="ms-empty">No products match this filter.</div>', unsafe_allow_html=True
            )
        else:
            preferred = [
                column
                for column in [
                    "product",
                    "category",
                    "revenue",
                    "refunds",
                    "net_profit",
                    "margin",
                    "return_rate",
                ]
                if column in product_df.columns
            ]
            st.dataframe(
                product_df[preferred] if preferred else product_df,
                hide_index=True,
                width="stretch",
                column_config={
                    "product": st.column_config.TextColumn("Product", width="large"),
                    "category": "Category",
                    "revenue": st.column_config.NumberColumn("Revenue", format="₹%d"),
                    "refunds": st.column_config.NumberColumn("Refunds", format="₹%d"),
                    "net_profit": st.column_config.NumberColumn(
                        "Contribution profit", format="₹%d"
                    ),
                    "margin": st.column_config.ProgressColumn(
                        "Margin", min_value=0, max_value=50, format="%.1f%%"
                    ),
                    "return_rate": st.column_config.NumberColumn("Return rate", format="%.1f%%"),
                },
            )
    if not product_df.empty:
        attention = product_df.sort_values(
            "margin" if "margin" in product_df.columns else "net_profit",
            ascending=True,
        ).iloc[0]
        product_name = str(attention.get("product") or "This product")
        product_margin = _safe_float(attention.get("margin"))
        product_revenue = _safe_float(attention.get("revenue"))
        product_returns = _safe_float(attention.get("return_rate"))
        callout(
            (
                f"Protect margin on {product_name}"
                if product_margin < 10
                else f"Monitor the weakest margin: {product_name}"
            ),
            f"{product_name} generated {money(product_revenue)} in the selected scope at a "
            f"{product_margin:.1f}% return-adjusted margin and a {product_returns:.1f}% return rate. "
            "Review pricing, advertising, fulfilment and return reasons before increasing spend.",
            "warning" if product_margin < 10 or product_returns >= 15 else "info",
            "!" if product_margin < 10 or product_returns >= 15 else "ⓘ",
        )
    else:
        callout(
            "No product rows in this scope",
            "Change the category, channel or date filters, or upload current order and cost data.",
            "info",
            "ⓘ",
        )


def render_cashflow(api: MerchantShieldAPI) -> None:
    page_title(
        "Cash flow",
        "Separate completed sales from cash actually available, then look ahead before obligations arrive.",
        "Liquidity forecasting",
    )
    filters = st.columns([1.05, 1.05, 1.1, 2.4])
    with filters[0]:
        horizon = st.selectbox(
            "Forecast horizon",
            [7, 14, 30],
            index=2,
            format_func=lambda value: f"Next {value} days",
            key="cash_horizon",
        )
    with filters[1]:
        opening = st.number_input(
            "Opening cash",
            min_value=0,
            value=int(st.session_state.get("opening_cash", 286400)),
            step=5000,
            key="cash_opening",
        )
    with filters[2]:
        confidence = st.selectbox(
            "Confidence", ["Expected", "Conservative", "Optimistic"], key="cash_confidence"
        )
    baseline_payload = api.cashflow(horizon, float(opening), as_of_date=_period()[1])
    live = _payload_is_live(baseline_payload)
    _source_notice(baseline_payload, "cash-flow forecast")
    payload = cash_confidence_view(
        baseline_payload,
        confidence,
        as_of_date=_period()[1],
    )
    summary = payload.get("summary", {})

    metrics = st.columns(5)
    metrics[0].metric(
        "Available now",
        money(summary.get("available_cash", opening), compact=True),
        "Bank + cleared payouts",
    )
    metrics[1].metric(
        "Expected inflows",
        money(summary.get("expected_7d", 145000), compact=True),
        f"Next {horizon} days",
    )
    metrics[2].metric(
        "Upcoming outflows",
        money(summary.get("upcoming_7d", 215000), compact=True),
        "Bills + refunds",
        delta_color="inverse",
    )
    minimum = _safe_float(summary.get("minimum_cash"), -10887.84)
    metrics[3].metric(
        "Lowest balance",
        money(minimum, compact=True),
        "Shortage risk" if minimum < 0 else "Healthy",
        delta_color="inverse" if minimum < 0 else "normal",
    )
    metrics[4].metric(
        "Cash runway",
        f"{int(_safe_float(summary.get('cash_runway_days'), 17))} days",
        "Baseline forecast" if confidence == "Expected" else f"{confidence} inflow case",
        delta_color="off",
    )
    multiplier = CONFIDENCE_MULTIPLIERS[confidence]
    st.caption(
        f"{confidence} scenario · forecast inflows × {multiplier:.2f}; scheduled refunds, fees and expenses are unchanged. "
        "The chart, inflow KPI, lowest balance, runway and shortage signal all use this adjusted series."
    )

    chart_col, scenario_col = st.columns([1.8, 0.8])
    forecast = payload.get("forecast", {})
    with chart_col:
        with st.container(border=True):
            _chart_header(
                "Projected cash position",
                "Scheduled settlements plus moving-average sales, refunds and expenses",
                confidence,
            )
            st.plotly_chart(
                _cash_chart({"forecast": forecast}, height=325),
                width="stretch",
                config=CHART_CONFIG,
                key="cash_forecast_page",
            )
    with scenario_col:
        with st.container(border=True):
            _chart_header("Scenario lab", "See how near-term decisions affect the buffer")
            scenario = payload.get("scenario", {})
            ad_spend = st.slider(
                "Advertising",
                0,
                100000,
                int(
                    _safe_float(
                        scenario.get("ad_spend"),
                        0 if live else 35000,
                    )
                ),
                5000,
                key="scenario_ads",
            )
            supplier = st.slider(
                "Supplier payment",
                0,
                250000,
                int(
                    _safe_float(
                        scenario.get("supplier_payment"),
                        0 if live else 128000,
                    )
                ),
                1000,
                key="scenario_supplier",
            )
            reserve = st.slider(
                "Refund reserve",
                0,
                100000,
                int(
                    _safe_float(
                        scenario.get("refund_reserve"),
                        0 if live else 45000,
                    )
                ),
                5000,
                key="scenario_refund",
            )
            # Start with the forecast's lowest balance so the scenario card
            # uses the same scheduled inflows and outflows as the chart and
            # shortage warning. The sliders represent additional commitments.
            buffer = minimum - ad_spend - supplier - reserve
            tone = "positive" if buffer >= 0 else "negative"
            st.markdown(
                f'<div class="ms-kicker" style="margin-top:.6rem">Minimum liquidity after selected commitments</div><div class="ms-big-number ms-{tone}">{money(buffer)}</div>'
                f'<div class="ms-small-note">Forecast lowest balance after additional advertising, supplier and refund-reserve commitments selected here.</div>',
                unsafe_allow_html=True,
            )

    shortage = forecast.get("shortage_date")
    if shortage or minimum < 0:
        when = pd.to_datetime(shortage).strftime("%d %B") if shortage else "the forecast window"
        callout(
            f"{confidence} case · cash-shortage risk around {when}",
            "Under this selected inflow case, expected refunds and supplier commitments may temporarily exceed cleared payouts. Review the scenario controls before committing cash.",
            "danger",
            "!",
        )
    else:
        callout(
            f"{confidence} case · no shortage in the next {horizon} days",
            f"The lowest adjusted balance is {money(minimum)} and the projected closing balance is {money(summary.get('projected_closing_balance', 0))}.",
            "success",
            "✓",
        )
    with st.container(border=True):
        _chart_header(
            "Upcoming cash events",
            "Only money expected to enter or leave the bank is shown",
            f"Next {horizon} days",
        )
        obligations = pd.DataFrame(payload.get("obligations", []))
        if obligations.empty:
            st.markdown(
                '<div class="ms-empty">No scheduled obligations in this window.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.dataframe(
                obligations,
                hide_index=True,
                width="stretch",
                column_config={
                    "amount": st.column_config.NumberColumn("Amount", format="₹%d"),
                    "direction": "Cash direction",
                    "status": "Status",
                },
            )


def render_settlements(
    api: MerchantShieldAPI,
    start: date,
    end: date,
    channel: str,
) -> None:
    selected_channel = _channel_value(channel)
    payload = api.settlements(start, end, selected_channel)
    summary = payload.get("summary", {})
    settlement_rows = [item for item in payload.get("settlements", []) if isinstance(item, dict)]
    batch_count = int(_safe_float(summary.get("total_settlements"), len(settlement_rows)))
    received_count = sum(bool(item.get("is_received")) for item in settlement_rows)
    expected_amount = _safe_float(summary.get("expected"))
    received_amount = _safe_float(summary.get("received"))
    cleared_pct = received_amount / expected_amount * 100 if expected_amount else 0
    delayed_count = int(_safe_float(summary.get("delayed_count")))
    page_title(
        "Settlements",
        "Reconcile transaction-level sales, deductions and the payout that actually reached your bank.",
        "Payout reconciliation",
    )
    _source_notice(payload, "settlement data")
    metrics = st.columns(5)
    metrics[0].metric(
        "Expected payouts",
        money(summary.get("expected", 1181424), compact=True),
        f"{batch_count} batches",
        delta_color="off",
    )
    metrics[1].metric(
        "Received",
        money(summary.get("received", 1123012), compact=True),
        f"{cleared_pct:.1f}% cleared · {received_count} batches",
        delta_color="off",
    )
    metrics[2].metric(
        "Delayed",
        money(summary.get("delayed", 36713), compact=True),
        f"{delayed_count} settlements",
        delta_color="inverse",
    )
    metrics[3].metric(
        "Average delay",
        f"{_safe_float(summary.get('avg_delay'), 2.8):.1f} days",
        "Current payment-to-bank mean",
        delta_color="off",
    )
    metrics[4].metric(
        "Reconciled",
        f"{_safe_float(summary.get('reconciled_pct'), 91.4):.1f}%",
        "Net-to-bank match",
        delta_color="off",
    )

    chart_cols = st.columns([1.15, 0.85, 0.9])
    with chart_cols[0]:
        with st.container(border=True):
            _chart_header("Payout status & lead time", "Pending payouts are separated from received payout lead times")
            aging = payload.get("aging", {})
            fig = go.Figure(
                go.Bar(
                    x=list(aging.values()),
                    y=list(aging.keys()),
                    orientation="h",
                    marker={"color": [TEAL, "#69C7B5", ORANGE, RED]},
                    text=[f"{value}%" for value in aging.values()],
                    textposition="outside",
                    hovertemplate="%{y}: %{x}%<extra></extra>",
                )
            )
            layout = plot_layout(
                height=240, showlegend=False, margin={"l": 8, "r": 25, "t": 8, "b": 10}
            )
            layout["xaxis"].update(
                {"range": [0, max(list(aging.values()) or [100]) * 1.2], "ticksuffix": "%"}
            )
            fig.update_layout(**layout)
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="settlement_aging")
    with chart_cols[1]:
        with st.container(border=True):
            _chart_header("Payout deductions", "Fees and adjustments separated")
            fees = payload.get("fees", {})
            fig = go.Figure(
                go.Pie(
                    labels=list(fees.keys()),
                    values=list(fees.values()),
                    hole=0.66,
                    marker={"colors": [NAVY, TEAL, ORANGE, "#8FA3B8"]},
                    textinfo="none",
                    hovertemplate="%{label}<br>₹%{value:,.0f}<extra></extra>",
                )
            )
            fig.update_layout(
                **plot_layout(
                    height=240, showlegend=True, margin={"l": 0, "r": 0, "t": 12, "b": 10}
                )
            )
            fig.update_layout(legend={"orientation": "h", "y": -0.03, "x": 0, "font": {"size": 8}})
            fig.add_annotation(
                text=f"<b>{money(sum(_safe_float(v) for v in fees.values()), compact=True)}</b><br><span style='font-size:9px'>deductions</span>",
                showarrow=False,
                font={"color": INK, "size": 13},
            )
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="settlement_fees")
    with chart_cols[2]:
        with st.container(border=True):
            _chart_header("Reconciliation actions", "Items with the greatest cash impact")
            variance_count = sum(
                abs(_safe_float(item.get("reconciliation_variance"))) > 0.01
                for item in settlement_rows
            )
            total_fees = sum(
                _safe_float(item.get("platform_fee")) + _safe_float(item.get("payment_fee"))
                for item in settlement_rows
            )
            actions = [
                (
                    "Escalate delayed batches",
                    money(summary.get("delayed", 0)),
                    "red" if delayed_count else "teal",
                ),
                (
                    "Map payout references",
                    f"{variance_count} records",
                    "orange" if variance_count else "teal",
                ),
                ("Verify fee adjustments", money(total_fees), "blue"),
            ]
            for title, value, tone in actions:
                row_icon = "!" if tone in {"red", "orange"} else "✓"
                st.markdown(
                    f'<div class="ms-issue-row"><div class="ms-row-icon {tone}">{row_icon}</div>'
                    f'<div class="ms-row-title">{html.escape(title)}</div><div class="ms-row-value">{html.escape(value)}</div></div>',
                    unsafe_allow_html=True,
                )
            evidence_frame = pd.DataFrame(settlement_rows)
            st.download_button(
                "⇩  Download settlement evidence CSV",
                evidence_frame.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"merchantshield-{api.merchant_id}-settlements-{end.isoformat()}.csv",
                mime="text/csv",
                width="stretch",
                key="settlement_evidence_download",
            )

    settlement_df = pd.DataFrame(payload.get("settlements", []))
    source_options = ["All payment methods"]
    if not settlement_df.empty and "platform" in settlement_df.columns:
        source_options.extend(
            sorted(
                value for value in settlement_df["platform"].dropna().astype(str).unique() if value
            )
        )
    filters = st.columns([1.1, 1.1, 3])
    with filters[0]:
        status_filter = st.selectbox(
            "Status",
            ["All statuses"]
            + sorted(
                {
                    str(value).strip().lower()
                    for value in settlement_df.get("status", pd.Series(dtype=str)).dropna()
                    if str(value).strip()
                }
            ),
            format_func=lambda value: value.replace("_", " ").title(),
            key="settlement_status",
        )
    with filters[1]:
        platform_filter = st.selectbox(
            "Payment method",
            source_options,
            key="settlement_platform",
        )
    if not settlement_df.empty:
        if status_filter != "All statuses" and "status" in settlement_df.columns:
            settlement_df = settlement_df[
                settlement_df["status"].astype(str).str.lower() == status_filter.lower()
            ]
        if platform_filter != "All payment methods" and "platform" in settlement_df.columns:
            settlement_df = settlement_df[
                settlement_df["platform"].astype(str).str.lower() == platform_filter.lower()
            ]
    with st.container(border=True):
        _chart_header(
            "Payout batches",
            "Expected gross sales reconciled to net bank payout",
            f"{len(settlement_df)} shown",
        )
        if settlement_df.empty:
            st.markdown(
                '<div class="ms-empty">No settlements match these filters.</div>',
                unsafe_allow_html=True,
            )
        else:
            preferred = [
                column
                for column in [
                    "settlement_id",
                    "platform",
                    "order_date",
                    "expected_date",
                    "gross",
                    "net_payout",
                    "status",
                    "delay_days",
                ]
                if column in settlement_df.columns
            ]
            st.dataframe(
                settlement_df[preferred] if preferred else settlement_df,
                hide_index=True,
                width="stretch",
                column_config={
                    "settlement_id": st.column_config.TextColumn("Settlement", width="medium"),
                    "gross": st.column_config.NumberColumn("Gross", format="₹%d"),
                    "net_payout": st.column_config.NumberColumn("Net payout", format="₹%d"),
                    "delay_days": st.column_config.NumberColumn("Delay", format="%d days"),
                },
            )
    callout(
        "Refunds can reduce the next available payout",
        "MerchantShield reserves expected deductions so sales are never mistaken for cash in the bank.",
        "info",
        "ⓘ",
    )


def render_refund_risk(
    api: MerchantShieldAPI,
    state: ServiceState,
    start: date,
    end: date,
    channel: str,
) -> None:
    selected_channel = _channel_value(channel)
    payload = api.refund_risk(start_date=start, end_date=end, channel=selected_channel)
    summary = payload.get("summary", {})
    risk = payload.get("risk", {})
    score = _safe_float(summary.get("score", risk.get("score")), 68)
    page_title(
        "Refund risk",
        "Surface unusual returns, cancellations and payment failures for evidence-based human review.",
        "Risk signals, not accusations",
    )
    _source_notice(payload, "risk-alert evidence")
    st.caption(
        "Refund and product metrics follow the selected date/channel scope; the persisted alert "
        "queue remains merchant-wide so human review history is not hidden by a dashboard filter."
    )
    callout(
        "Human review stays in control",
        "A flag means a pattern deserves attention. MerchantShield never labels a customer fraudulent or blocks an order automatically.",
        "info",
        "ⓘ",
    )
    metrics = st.columns(5)
    metrics[0].metric(
        "Average alert score", f"{score:.0f} / 100", "Open review queue", delta_color="inverse"
    )
    metrics[1].metric(
        "Refund rate",
        f"{_safe_float(summary.get('refund_rate'), 8.96):.1f}%",
        "Current merchant scope",
        delta_color="off",
    )
    metrics[2].metric(
        "Refund amount",
        money(summary.get("refund_amount", 98524), compact=True),
        "Included negative outcomes",
        delta_color="off",
    )
    metrics[3].metric(
        "Open alerts",
        f"{int(_safe_float(summary.get('flagged_orders'), 18))}",
        "Awaiting human review",
        delta_color="inverse",
    )
    metrics[4].metric(
        "Repeat refunders",
        f"{int(_safe_float(summary.get('repeat_refunders'), 12))}",
        "Explainable rule matches",
        delta_color="off",
    )

    top = st.columns([0.72, 1.35, 0.95])
    with top[0]:
        with st.container(border=True):
            _chart_header("Average open-alert score", "Rule scores across the current review queue")
            st.markdown(_risk_donut(score), unsafe_allow_html=True)
            level = risk.get("level", "High risk")
            st.markdown(
                f'<div class="ms-warning" style="text-align:center">{html.escape(str(level))}</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div class="ms-small-note" style="text-align:center;margin-top:.35rem">Review the evidence below before acting</div>',
                unsafe_allow_html=True,
            )
    with top[1]:
        with st.container(border=True):
            _chart_header(
                "Open-alert creation timeline",
                "Creation-date score for alerts still in the current review queue",
                "Current queue",
            )
            dates = pd.to_datetime(risk.get("trend_dates", []))
            values = risk.get("trend", [])
            fig = go.Figure(
                go.Scatter(
                    x=dates,
                    y=values,
                    mode="lines+markers",
                    line={"color": ORANGE, "width": 2.4},
                    marker={"size": 5, "color": ORANGE},
                    fill="tozeroy",
                    fillcolor="rgba(255,122,50,.10)",
                    hovertemplate="%{x|%d %b}<br>Score %{y:.0f}<extra></extra>",
                )
            )
            layout = plot_layout(height=245, showlegend=False)
            layout["yaxis"].update({"range": [0, 100]})
            fig.update_layout(**layout)
            fig.add_hrect(y0=75, y1=100, fillcolor="rgba(239,75,75,.045)", line_width=0)
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="risk_trend")
    with top[2]:
        with st.container(border=True):
            _chart_header("Top risk drivers", "Alert frequency by explainable rule")
            for driver in risk.get("drivers", []):
                points = _safe_float(driver.get("points"))
                hits = int(_safe_float(driver.get("hits"), max(points / 6, 1)))
                st.markdown(
                    f'<div style="margin:.58rem 0"><div style="display:flex;justify-content:space-between"><span class="ms-row-title">{html.escape(str(driver.get("name", "Signal")))}</span>'
                    f'<span class="ms-warning">{hits} alert{"s" if hits != 1 else ""}</span></div><div class="ms-progress"><span style="width:{min(points / 30 * 100, 100)}%;background:{ORANGE}"></span></div></div>',
                    unsafe_allow_html=True,
                )

    tabs = st.tabs(
        ["High-return products", "Customer patterns", "All risk alerts", "Detection rules"]
    )
    with tabs[0]:
        products = pd.DataFrame(payload.get("products", []))
        product_cols = st.columns([1.45, 0.85])
        with product_cols[0]:
            with st.container(border=True):
                _chart_header(
                    "Product return concentration", "Products ranked by rate and refund loss"
                )
                if products.empty:
                    st.markdown(
                        '<div class="ms-empty">No product-level return risks found.</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    preferred = [
                        column
                        for column in [
                            "product",
                            "sku",
                            "return_rate",
                            "refund_amount",
                            "returns",
                            "risk",
                            "reason",
                        ]
                        if column in products.columns
                    ]
                    st.dataframe(
                        products[preferred] if preferred else products,
                        hide_index=True,
                        width="stretch",
                        column_config={
                            "product": st.column_config.TextColumn("Product", width="large"),
                            "return_rate": st.column_config.ProgressColumn(
                                "Return rate", min_value=0, max_value=25, format="%.1f%%"
                            ),
                            "refund_amount": st.column_config.NumberColumn(
                                "Refund loss", format="₹%d"
                            ),
                        },
                    )
        with product_cols[1]:
            with st.container(border=True):
                _chart_header("Return rate by SKU", "Highest-risk products")
                if not products.empty and {"product", "return_rate"}.issubset(products.columns):
                    ranked = products.sort_values("return_rate", ascending=True).tail(6)
                    fig = go.Figure(
                        go.Bar(
                            x=ranked["return_rate"],
                            y=ranked["product"],
                            orientation="h",
                            marker_color=[
                                RED if value >= 15 else ORANGE for value in ranked["return_rate"]
                            ],
                            text=[f"{value:.1f}%" for value in ranked["return_rate"]],
                            textposition="outside",
                            hovertemplate="%{y}: %{x:.1f}%<extra></extra>",
                        )
                    )
                    layout = plot_layout(
                        height=275, showlegend=False, margin={"l": 8, "r": 25, "t": 8, "b": 10}
                    )
                    layout["xaxis"].update(
                        {"ticksuffix": "%", "range": [0, max(ranked["return_rate"]) * 1.25]}
                    )
                    fig.update_layout(**layout)
                    st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key="return_sku")
    with tabs[1]:
        customers = pd.DataFrame(payload.get("customers", []))
        with st.container(border=True):
            _chart_header(
                "Customer patterns for manual review",
                "Repeated refunds and rapid cancellations are signals—not verdicts",
            )
            if customers.empty:
                st.markdown(
                    '<div class="ms-empty">No customer-level patterns found.</div>',
                    unsafe_allow_html=True,
                )
            else:
                preferred = [
                    column
                    for column in [
                        "customer",
                        "orders",
                        "refunds",
                        "refund_rate",
                        "amount",
                        "pattern",
                        "score",
                    ]
                    if column in customers.columns
                ]
                st.dataframe(
                    customers[preferred] if preferred else customers,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "refund_rate": st.column_config.ProgressColumn(
                            "Refund rate", min_value=0, max_value=100, format="%.1f%%"
                        ),
                        "amount": st.column_config.NumberColumn("Refunded", format="₹%d"),
                        "score": st.column_config.ProgressColumn(
                            "Risk score", min_value=0, max_value=100, format="%d"
                        ),
                    },
                )
    with tabs[2]:
        alerts = [item for item in payload.get("alerts", []) if isinstance(item, dict)]
        with st.container(border=True):
            _chart_header(
                "Risk review queue",
                "Review or dismiss a signal only after checking its evidence",
            )
            flash = st.session_state.pop("risk_status_flash", None)
            if flash:
                st.success(str(flash))
            status_filter = st.selectbox(
                "Alert status",
                ["All", "Open", "Reviewed", "Dismissed"],
                key="risk_alert_filter",
            )
            visible_alerts = [
                alert
                for alert in alerts
                if status_filter == "All"
                or str(alert.get("status", "open")).lower() == status_filter.lower()
            ]
            if not visible_alerts:
                callout(
                    "No alerts in this queue",
                    "Change the status filter or run analysis after uploading current source files.",
                    "info",
                    "✦",
                )
            else:
                workflow_live = state.online and _payload_is_live(payload)
                if not workflow_live:
                    st.caption("Workflow controls are read-only in demo or fallback mode.")
                for alert in visible_alerts:
                    alert_id = str(alert.get("id") or "unknown-alert")
                    current_status = str(alert.get("status") or "open").lower()
                    if current_status not in {"open", "reviewed", "dismissed"}:
                        current_status = "open"
                    row = st.columns([4.5, 1.25, 1.0])
                    with row[0]:
                        reasons = alert.get("reasons", [])
                        reason_text = " · ".join(str(reason) for reason in reasons[:2])
                        st.markdown(
                            f'<div class="ms-action-title">{html.escape(str(alert.get("title", "Risk signal")))}</div>'
                            f'<div class="ms-action-copy">{html.escape(reason_text or str(alert.get("recommended_action", "Review supporting evidence")))}</div>'
                            f'<div class="ms-action-meta"><span>{html.escape(str(alert.get("risk_level", ""))).title()} · {int(_safe_float(alert.get("risk_score")))} / 100</span>'
                            f"<span>{html.escape(str(alert.get('entity_type', 'record')))} · {html.escape(str(alert.get('entity_id') or 'merchant-wide'))}</span></div>",
                            unsafe_allow_html=True,
                        )
                    with row[1]:
                        selected_status = st.selectbox(
                            "Review state",
                            ["open", "reviewed", "dismissed"],
                            index=["open", "reviewed", "dismissed"].index(current_status),
                            format_func=lambda value: value.replace("_", " ").title(),
                            key=f"risk_status_{api.merchant_id}_{alert_id}",
                            label_visibility="collapsed",
                            disabled=not workflow_live,
                        )
                    with row[2]:
                        if st.button(
                            "Update",
                            key=f"risk_update_{api.merchant_id}_{alert_id}",
                            width="stretch",
                            disabled=not workflow_live or selected_status == current_status,
                        ):
                            try:
                                api.set_risk_alert_status(alert_id, selected_status)
                                st.session_state.risk_status_flash = (
                                    f"{alert_id} moved to {selected_status.replace('_', ' ')}."
                                )
                                st.rerun()
                            except (RuntimeError, ValueError) as exc:
                                st.error(str(exc))
                    st.divider()
    with tabs[3]:
        rules = pd.DataFrame(payload.get("rules", []))
        with st.container(border=True):
            _chart_header(
                "Transparent rule library",
                "Simple, auditable rules used in the first MerchantShield version",
            )
            st.dataframe(rules, hide_index=True, width="stretch")


def _normalise_recommendation_status(value: Any) -> str:
    status = str(value or "open").strip().lower().replace(" ", "_")
    aliases = {"new": "open", "in_review": "in_progress", "resolved": "completed"}
    status = aliases.get(status, status)
    return status if status in {"open", "in_progress", "completed", "dismissed"} else "open"


def _recommendation_fields(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rec.get("id")
        or rec.get("recommendation_id")
        or f"REC-{abs(hash(str(rec))) % 10000:04d}",
        "priority": rec.get("priority") or rec.get("severity") or "Medium",
        "category": rec.get("category")
        or rec.get("area")
        or rec.get("recommendation_type")
        or "Business health",
        "title": rec.get("title") or rec.get("action") or "Review recommended action",
        "description": rec.get("description")
        or rec.get("rationale")
        or rec.get("reason")
        or "Review the supporting evidence and take the suggested action if appropriate.",
        "impact": rec.get("impact")
        or rec.get("estimated_impact")
        or rec.get("potential_impact")
        or 0,
        "impact_label": rec.get("impact_label")
        or (
            money(
                rec.get("estimated_impact") or rec.get("potential_impact") or 0,
                signed=True,
            )
            if rec.get("estimated_impact") or rec.get("potential_impact")
            else "Improve merchant health"
        ),
        "effort": rec.get("effort") or "Low",
        "status": _normalise_recommendation_status(rec.get("status")),
    }


def render_recommendations(api: MerchantShieldAPI, state: ServiceState) -> None:
    payload = api.recommendations()
    recommendations = [_recommendation_fields(rec) for rec in payload.get("recommendations", [])]
    page_title(
        "Recommendations",
        "Turn financial signals into clear, prioritized actions with evidence and expected impact.",
        "Action centre",
    )
    _source_notice(payload, "recommendations")
    st.caption(
        "The action queue is merchant-wide and preserves workflow history; period and channel "
        "filters apply to dashboard analytics and scoped exports, not to already-generated actions."
    )
    if not (state.online and _payload_is_live(payload)):
        st.caption("Recommendation workflow is read-only until live API data is available.")
    flash = st.session_state.pop("recommendation_status_flash", None)
    if flash:
        st.success(str(flash))
    active_statuses = {"open", "in_progress"}
    total_impact = sum(
        _safe_float(rec.get("impact"))
        for rec in recommendations
        if rec["status"] in active_statuses
    )
    stats = st.columns(4)
    stats[0].metric(
        "Open actions",
        str(sum(rec["status"] == "open" for rec in recommendations)),
        f"{sum(rec['status'] == 'open' and str(rec['priority']).lower() in {'critical', 'high'} for rec in recommendations)} high priority",
    )
    stats[1].metric("Potential impact", money(total_impact, compact=True), "Across open actions")
    stats[2].metric(
        "In progress",
        str(sum(rec["status"] == "in_progress" for rec in recommendations)),
        "Owner assigned",
    )
    stats[3].metric(
        "Completed",
        str(sum(rec["status"] == "completed" for rec in recommendations)),
        f"{sum(rec['status'] == 'dismissed' for rec in recommendations)} dismissed",
    )

    filters = st.columns([1.05, 1.15, 1.1, 2.2])
    with filters[0]:
        priority_filter = st.selectbox(
            "Priority", ["All priorities", "Critical", "High", "Medium", "Low"], key="rec_priority"
        )
    with filters[1]:
        category_options = ["All categories"] + sorted(
            {str(rec["category"]) for rec in recommendations}
        )
        category_filter = st.selectbox("Category", category_options, key="rec_category")
    with filters[2]:
        status_filter = st.selectbox(
            "Status",
            ["All", "Open", "In progress", "Completed", "Dismissed"],
            key="rec_status_filter",
        )
    filtered: list[dict[str, Any]] = []
    for rec in recommendations:
        if (
            priority_filter != "All priorities"
            and str(rec["priority"]).lower() != priority_filter.lower()
        ):
            continue
        if category_filter != "All categories" and rec["category"] != category_filter:
            continue
        selected_filter = status_filter.lower().replace(" ", "_")
        if status_filter != "All" and rec["status"] != selected_filter:
            continue
        filtered.append(rec)

    if not filtered:
        st.markdown(
            '<div class="ms-empty">No recommendations match these filters.</div>',
            unsafe_allow_html=True,
        )
    for rec in filtered:
        priority = str(rec["priority"]).lower()
        tone = (
            "high"
            if priority in {"high", "critical"}
            else "medium"
            if priority == "medium"
            else "low"
        )
        with st.container(border=True):
            columns = st.columns([4.45, 1.25, 1.0])
            with columns[0]:
                st.markdown(
                    f'<div class="ms-action-card {tone}" style="border-top:0;border-right:0;border-bottom:0;box-shadow:none;padding:.2rem .7rem">'
                    f'<div class="ms-action-top"><div>{badge(str(rec["priority"]), "red" if tone == "high" else "orange" if tone == "medium" else "blue")} '
                    f'{badge(str(rec["category"]), "gray")}</div><span class="ms-small-note">{html.escape(str(rec["id"]))}</span></div>'
                    f'<div class="ms-action-title">{html.escape(str(rec["title"]))}</div>'
                    f'<div class="ms-action-copy">{html.escape(str(rec["description"]))}</div>'
                    f'<div class="ms-action-meta"><span>Potential impact · <strong>{html.escape(str(rec["impact_label"]))}</strong></span>'
                    f"<span>Effort · <b>{html.escape(str(rec['effort']))}</b></span><span>Status · <b>{html.escape(str(rec['status']).replace('_', ' ').title())}</b></span></div></div>",
                    unsafe_allow_html=True,
                )
            with columns[1]:
                workflow_live = state.online and _payload_is_live(payload)
                next_status = st.selectbox(
                    "Action status",
                    ["open", "in_progress", "completed", "dismissed"],
                    index=["open", "in_progress", "completed", "dismissed"].index(rec["status"]),
                    format_func=lambda value: value.replace("_", " ").title(),
                    key=f"rec_status_{api.merchant_id}_{rec['id']}",
                    label_visibility="collapsed",
                    disabled=not workflow_live,
                )
            with columns[2]:
                if st.button(
                    "Save",
                    key=f"rec_save_{api.merchant_id}_{rec['id']}",
                    type="primary",
                    width="stretch",
                    disabled=not workflow_live or next_status == rec["status"],
                ):
                    try:
                        api.set_recommendation_status(str(rec["id"]), next_status)
                        st.session_state.recommendation_status_flash = (
                            f"{rec['id']} moved to {next_status.replace('_', ' ')}."
                        )
                        st.rerun()
                    except (RuntimeError, ValueError) as exc:
                        st.error(str(exc))
                with st.popover("Why this?", width="stretch"):
                    st.markdown(
                        f"**Evidence**\n\n{rec['description']}\n\n**Expected outcome**\n\n{rec['impact_label']}\n\nMerchantShield ranks this action **{str(rec['priority']).lower()} priority** based on urgency, cash impact and reversibility."
                    )

    callout(
        "Recommendations are explainable",
        "Each action is generated from SQL metrics and transparent risk rules; the wording summarizes evidence rather than inventing a diagnosis.",
        "success",
        "✦",
    )


def _report_csv(
    name: str,
    api: MerchantShieldAPI,
    start: date | None = None,
    end: date | None = None,
    channel: str | None = None,
) -> bytes:
    if "Profitability" in name:
        frame = pd.DataFrame(api.profitability(start, end, channel).get("products", []))
    elif "Settlement" in name:
        frame = pd.DataFrame(api.settlements(start, end, channel).get("settlements", []))
    elif "Refund" in name:
        risk = api.refund_risk(start_date=start, end_date=end, channel=channel)
        frame = pd.DataFrame(risk.get("alerts") or risk.get("products", []))
    elif "Cash" in name:
        forecast = api.cashflow(as_of_date=end).get("forecast", {})
        frame = pd.DataFrame(
            {
                "date": forecast.get("dates", []),
                "cash_in": forecast.get("cash_in", []),
                "cash_out": forecast.get("cash_out", []),
                "net_cash": forecast.get("net_cash", []),
            }
        )
    else:
        overview = api.overview(start, end, channel)
        frame = pd.DataFrame([overview.get("kpis", {})])
    scope_note = (
        "Merchant-wide 30-day forecast; channel does not apply"
        if "Cash" in name
        else "Merchant-wide risk review queue; workflow history is not filtered"
        if "Refund" in name
        else f"{start.isoformat() if start else 'All available'} to {end.isoformat() if end else 'Latest available'} | {channel or 'All channels'}"
    )
    metadata = "\n".join(
        [
            f"Report,{name}",
            f"Merchant,{api.merchant_id}",
            f"Coverage start,{start.isoformat() if start else 'All available'}",
            f"Coverage end,{end.isoformat() if end else 'Latest available'}",
            f"Channel,{channel or 'All channels'}",
            f"Section scope,{scope_note}",
            "",
        ]
    )
    return (metadata + frame.to_csv(index=False)).encode("utf-8-sig")


def _report_dates(period: str, start: date, end: date) -> tuple[date, date]:
    """Resolve report presets relative to the selected dashboard end date."""
    if period == "Last 7 days":
        return end - timedelta(days=6), end
    if period == "Last 30 days":
        return end - timedelta(days=29), end
    if period == "Quarter to date":
        quarter_month = ((end.month - 1) // 3) * 3 + 1
        return date(end.year, quarter_month, 1), end
    return start, end


def render_reports(
    api: MerchantShieldAPI,
    state: ServiceState,
    start: date,
    end: date,
    channel: str,
) -> None:
    narrative = api.narrative(start, end, _channel_value(channel))
    page_title(
        "Reports",
        "Generate executive, profitability, payout, cash-flow and risk evidence packs.",
        "Export centre",
    )
    _source_notice(narrative, "executive narrative")
    with st.container(border=True):
        narrative_cols = st.columns([1.5, 1])
        with narrative_cols[0]:
            mode = str(narrative.get("mode") or "deterministic")
            ai_status = str(narrative.get("ai_status") or "disabled")
            mode_label = "AI-assisted wording" if mode == "ai_assisted" else "Deterministic wording"
            ai_label = f"AI · {ai_status.replace('_', ' ').title()}"
            st.markdown(
                f'<div class="ms-action-top"><div>{badge(mode_label, "teal" if mode == "ai_assisted" else "blue")} '
                f"{badge(ai_label, 'gray')}</div></div>"
                '<div class="ms-action-title" style="margin-top:.55rem">Executive narrative</div>'
                f'<div class="ms-action-copy" style="font-size:.92rem;line-height:1.65">{html.escape(str(narrative.get("narrative") or "No narrative available."))}</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                "Deterministic MerchantShield calculations and the grounded facts remain authoritative; "
                "optional AI can only rewrite aggregate themes into plain language."
            )
        with narrative_cols[1]:
            _chart_header("Grounded facts", "Exact values used by the narrative")
            for fact in narrative.get("grounded_facts", [])[:8]:
                if not isinstance(fact, dict):
                    continue
                st.markdown(
                    f'<div class="ms-statline"><span class="ms-statline__label">{html.escape(str(fact.get("label", "Fact")))}</span>'
                    f'<span class="ms-statline__value">{html.escape(str(fact.get("value", "—")))}</span></div>',
                    unsafe_allow_html=True,
                )
        themes = " · ".join(str(item) for item in narrative.get("action_themes", []))
        if themes:
            st.caption(f"Priority themes · {themes}")
        privacy = narrative.get("privacy", {})
        if isinstance(privacy, dict) and privacy:
            st.caption(
                "Privacy boundary · no customer or transaction identifiers are sent for narrative wording; "
                "the wording layer cannot calculate metrics and human review remains required."
            )
    report_list = [
        {
            "name": "Merchant Health Summary",
            "description": "Scoped KPIs plus explicitly merchant-wide cash, risk and action evidence.",
            "format": "CSV · HTML · Executive PDF",
        },
        {
            "name": "Profitability by Product",
            "description": "Return-adjusted revenue, costs, refunds and contribution margin by SKU.",
            "format": "CSV",
        },
        {
            "name": "Settlement Reconciliation",
            "description": "Expected, received, pending and true received-payout variance evidence.",
            "format": "CSV",
        },
        {
            "name": "30-Day Cash Forecast",
            "description": "Merchant-wide daily inflows, outflows and closing cash from the selected anchor date.",
            "format": "CSV",
        },
        {
            "name": "Refund Risk Review Queue",
            "description": "Merchant-wide explainable alerts and human-review workflow status.",
            "format": "CSV",
        },
    ]
    cards = st.columns(3)
    for index, report in enumerate(report_list):
        with cards[index % 3]:
            with st.container(border=True):
                st.markdown(
                    f'<div class="ms-row-icon {"teal" if index == 0 else "blue"}">▧</div>'
                    f'<div class="ms-action-title">{html.escape(str(report.get("name")))}</div>'
                    f'<div class="ms-action-copy">{html.escape(str(report.get("description")))}</div>'
                    f'<div class="ms-action-meta"><span>Generated from current API evidence</span><span>{html.escape(str(report.get("format")))}</span></div>',
                    unsafe_allow_html=True,
                )

    st.markdown("#### Generate a report")
    form_cols = st.columns([1.7, 1.1, 1.1, 1.2])
    with form_cols[0]:
        report_name = st.selectbox(
            "Report", [str(item["name"]) for item in report_list], key="report_name"
        )
    with form_cols[1]:
        report_period = st.selectbox(
            "Period",
            ["Selected dashboard period", "Last 7 days", "Last 30 days", "Quarter to date"],
            key="report_period",
        )
    with form_cols[2]:
        format_options = ["CSV"]
        if report_name == "Merchant Health Summary":
            format_options.append("HTML executive brief")
            if state.online:
                format_options.append("Executive PDF")
        report_format = st.selectbox(
            "Format",
            format_options,
            key=f"report_format_{report_name.lower().replace(' ', '_')}",
        )
    artifact: bytes | None = None
    mime = "application/octet-stream"
    extension = "bin"
    report_start, report_end = _report_dates(report_period, start, end)
    report_channel = _channel_value(channel)
    if report_format == "CSV":
        if report_name == "Merchant Health Summary" and state.online:
            try:
                artifact, mime = api.download_report(
                    "csv", report_start, report_end, report_channel
                )
            except RuntimeError as exc:
                st.error(str(exc))
        else:
            artifact = _report_csv(report_name, api, report_start, report_end, report_channel)
        mime, extension = "text/csv", "csv"
    elif report_format == "Executive PDF":
        pdf_cache_key = (
            f"executive_pdf_report_{api.merchant_id}_{report_start.isoformat()}_"
            f"{report_end.isoformat()}_{report_channel or 'all'}"
        )
        cached = st.session_state.get(pdf_cache_key)
        if cached:
            artifact, mime, extension = cached, "application/pdf", "pdf"
    else:
        selected_merchant = st.session_state.get("selected_merchant", {})
        merchant_name = (
            str(selected_merchant.get("name"))
            if isinstance(selected_merchant, dict) and selected_merchant.get("name")
            else api.merchant_id
        )
        overview = api.overview(report_start, report_end, report_channel)
        artifact = _html_report(
            report_name,
            report_start,
            report_end,
            merchant_name,
            overview.get("kpis", {}),
            channel=report_channel,
            source_label=(
                "live MerchantShield API"
                if overview.get("_source") == "live"
                else "clearly labelled built-in demo"
            ),
        )
        mime, extension = "text/html", "html"
    downloaded = False
    with form_cols[3]:
        if artifact is not None:
            downloaded = st.download_button(
                "⇩  Download report",
                artifact,
                file_name=f"merchantshield-{report_name.lower().replace(' ', '-')}.{extension}",
                mime=mime,
                type="primary",
                width="stretch",
                key="report_download",
            )
        else:
            st.caption("Prepare the executive PDF below, then its download will appear here.")
    if report_format == "Executive PDF" and artifact is None and st.button(
        "Prepare executive PDF", key="prepare_pdf"
    ):
        try:
            content, _ = api.download_report(
                "pdf", report_start, report_end, _channel_value(channel)
            )
            st.session_state[pdf_cache_key] = content
            history = st.session_state.setdefault("report_history", [])
            history.insert(
                0,
                {
                    "Report": report_name,
                    "Format": "PDF",
                    "Scope": f"{report_start} to {report_end} · {report_channel or 'All channels'}",
                    "Generated": datetime.now().strftime("%d %b %Y, %H:%M"),
                },
            )
            st.rerun()
        except RuntimeError as exc:
            st.error(str(exc))

    if downloaded:
        history = st.session_state.setdefault("report_history", [])
        history.insert(
            0,
            {
                "Report": report_name,
                "Format": extension.upper(),
                "Scope": f"{report_start} to {report_end} · {report_channel or 'All channels'}",
                "Generated": datetime.now().strftime("%d %b %Y, %H:%M"),
            },
        )

    with st.container(border=True):
        _chart_header(
            "Report history", "Previously generated artifacts remain reproducible", "Audit trail"
        )
        history = pd.DataFrame(st.session_state.get("report_history", []))
        if history.empty:
            st.markdown(
                '<div class="ms-empty">No reports have been generated in this session.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.dataframe(history, hide_index=True, width="stretch")
    callout(
        "Portfolio-ready exports",
        "CSV preserves analysis-ready evidence and scope metadata; HTML provides a live executive brief; the API renders an ordinary executive PDF evidence pack.",
        "info",
        "⇩",
    )


def _render_settings_legacy(api: MerchantShieldAPI, state: ServiceState) -> None:
    page_title(
        "Settings",
        "Configure the merchant profile, data connection, risk thresholds and alert preferences.",
        "Workspace controls",
    )
    profile_tab, risk_tab, alerts_tab, connection_tab = st.tabs(
        ["Business profile", "Risk & forecast", "Alerts", "API connection"]
    )
    with profile_tab:
        with st.form("profile_settings"):
            cols = st.columns(2)
            with cols[0]:
                business_name = st.text_input(
                    "Business name", st.session_state.get("business_name", "Acme Merchants")
                )
                merchant_id = st.text_input(
                    "Merchant ID", st.session_state.get("merchant_id", "M001")
                )
                currency = st.selectbox(
                    "Currency",
                    ["INR — Indian Rupee", "USD — US Dollar", "GBP — Pound Sterling"],
                    index=0,
                )
            with cols[1]:
                fiscal_month = st.selectbox(
                    "Financial year starts", ["April", "January", "July"], index=0
                )
                timezone = st.selectbox("Timezone", ["Asia/Kolkata", "UTC", "Asia/Dubai"], index=0)
                opening_cash = st.number_input(
                    "Default opening cash",
                    min_value=0,
                    value=int(st.session_state.get("opening_cash", 286400)),
                    step=5000,
                )
            save_profile = st.form_submit_button("Save business profile", type="primary")
        if save_profile:
            st.session_state.business_name = business_name
            st.session_state.merchant_id = merchant_id
            st.session_state.currency = currency
            st.session_state.fiscal_month = fiscal_month
            st.session_state.timezone = timezone
            st.session_state.opening_cash = opening_cash
            st.success("Business profile saved for this workspace.")
    with risk_tab:
        with st.form("risk_settings"):
            cols = st.columns(2)
            with cols[0]:
                refund_threshold = st.slider(
                    "High refund-rate threshold",
                    2.0,
                    30.0,
                    float(st.session_state.get("refund_threshold", 12.0)),
                    0.5,
                    format="%.1f%%",
                )
                repeat_refunds = st.number_input(
                    "Repeated-refund count",
                    min_value=2,
                    max_value=20,
                    value=int(st.session_state.get("repeat_refunds", 3)),
                )
                large_refund = st.number_input(
                    "Large-refund threshold",
                    min_value=1000,
                    max_value=100000,
                    value=int(st.session_state.get("large_refund", 10000)),
                    step=1000,
                )
            with cols[1]:
                reserve_floor = st.number_input(
                    "Minimum cash buffer",
                    min_value=0,
                    max_value=1000000,
                    value=int(st.session_state.get("reserve_floor", 45000)),
                    step=5000,
                )
                forecast_method = st.selectbox(
                    "Forecast method",
                    [
                        "Moving average + scheduled events",
                        "Conservative weighted average",
                        "Scheduled events only",
                    ],
                )
                review_mode = st.checkbox(
                    "Require human review for all risk flags", value=True, disabled=True
                )
            save_risk = st.form_submit_button("Save thresholds", type="primary")
        if save_risk:
            st.session_state.refund_threshold = refund_threshold
            st.session_state.repeat_refunds = repeat_refunds
            st.session_state.large_refund = large_refund
            st.session_state.reserve_floor = reserve_floor
            st.session_state.forecast_method = forecast_method
            st.session_state.review_mode = review_mode
            st.success("Risk and forecast thresholds saved.")
    with alerts_tab:
        with st.form("alert_settings"):
            email = st.text_input("Alert email", "finance@acmemerchants.in")
            alert_cols = st.columns(2)
            with alert_cols[0]:
                cash_alert = st.checkbox("Cash shortage forecast", value=True)
                settlement_alert = st.checkbox("Settlement delayed > 2 days", value=True)
                refund_alert = st.checkbox("Refund risk spike", value=True)
            with alert_cols[1]:
                profit_alert = st.checkbox("Product turns loss-making", value=True)
                quality_alert = st.checkbox("Data quality below 90%", value=True)
                weekly_digest = st.checkbox("Weekly merchant health digest", value=True)
            saved = st.form_submit_button("Save alert preferences", type="primary")
        if saved:
            st.session_state.alert_preferences = {
                "email": email,
                "cash_shortage": cash_alert,
                "settlement_delay": settlement_alert,
                "refund_risk": refund_alert,
                "loss_making_product": profit_alert,
                "data_quality": quality_alert,
                "weekly_digest": weekly_digest,
            }
            st.success(
                "Alert preferences saved. This prototype does not send external messages automatically."
            )
    with connection_tab:
        with st.form("connection_settings"):
            api_url = st.text_input(
                "FastAPI base URL",
                st.session_state.get(
                    "api_url", os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
                ),
            )
            st.caption(
                "Example: http://localhost:8000 or your deployed HTTPS API. No trailing /api/v1 path is needed."
            )
            save_connection = st.form_submit_button("Save connection", type="primary")
        if save_connection:
            st.session_state.api_url = api_url.rstrip("/")
            st.success("Connection saved. Refreshing service state…")
            st.rerun()
        status_tone = "success" if state.online else "warning"
        callout(state.label, state.detail, status_tone, "✓" if state.online else "!")
        if st.button("Test connection", key="test_api_connection"):
            checked = MerchantShieldAPI(
                base_url=api_url,
                merchant_id=st.session_state.get("merchant_id", "M001"),
            ).service_state()
            if checked.online:
                st.success("API is healthy and ready.")
            else:
                st.warning(
                    "The API did not respond. MerchantShield will continue with its deterministic demo dataset."
                )
        st.code(
            "MERCHANTSHIELD_API_URL="
            + st.session_state.get(
                "api_url", os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
            ),
            language="bash",
        )


def render_settings(api: MerchantShieldAPI, state: ServiceState) -> None:
    settings_payload = api.settings()
    page_title(
        "Settings",
        "Manage the persisted merchant profile, explainable-risk thresholds and API connection.",
        "Workspace controls",
    )
    _source_notice(settings_payload, "merchant settings")
    if flash := st.session_state.pop("settings_flash", None):
        st.success(str(flash))

    profile_tab, risk_tab, coverage_tab, connection_tab = st.tabs(
        ["Business profile", "Risk thresholds", "Alert coverage", "API connection"]
    )
    with profile_tab:
        with st.form("persisted_profile_settings"):
            cols = st.columns(2)
            with cols[0]:
                business_name = st.text_input(
                    "Business name",
                    value=str(settings_payload.get("business_name") or api.merchant_id),
                )
                st.text_input(
                    "Merchant ID",
                    value=str(settings_payload.get("merchant_id") or api.merchant_id),
                    disabled=True,
                )
            with cols[1]:
                st.text_input(
                    "Currency",
                    value=str(settings_payload.get("currency") or "INR"),
                    disabled=True,
                )
                opening_cash = st.number_input(
                    "Default opening cash",
                    min_value=0.0,
                    value=float(settings_payload.get("opening_cash") or 0),
                    step=5000.0,
                )
            st.caption(
                "Merchant ID and currency are read-only because changing either requires a data "
                "migration and, for currency, historical amount conversion."
            )
            save_profile = st.form_submit_button(
                "Save business profile", type="primary", disabled=not state.online
            )
        if save_profile:
            try:
                updated = api.update_settings(
                    {"business_name": business_name.strip(), "opening_cash": opening_cash}
                )
                st.session_state.business_name = updated.get("business_name", business_name)
                st.session_state.opening_cash = int(updated.get("opening_cash", opening_cash))
                st.session_state.settings_flash = (
                    "Business profile saved to the MerchantShield database."
                )
                st.rerun()
            except (RuntimeError, ValueError) as exc:
                st.error(str(exc))

    with risk_tab:
        with st.form("persisted_risk_settings"):
            cols = st.columns(3)
            with cols[0]:
                refund_threshold = st.slider(
                    "High refund-rate threshold",
                    0.0,
                    100.0,
                    float(settings_payload.get("refund_rate_threshold") or 0),
                    0.5,
                    format="%.1f%%",
                )
            with cols[1]:
                repeat_refunds = st.number_input(
                    "Repeated-refund count",
                    min_value=1,
                    max_value=50,
                    value=int(settings_payload.get("repeated_refund_count") or 1),
                )
            with cols[2]:
                large_refund = st.number_input(
                    "Large-refund threshold",
                    min_value=0.0,
                    value=float(settings_payload.get("large_refund_threshold") or 0),
                    step=1000.0,
                )
            st.caption(
                "These values are consumed by the rule engine immediately. Saving regenerates the "
                "merchant's risk queue; every flag still requires human review."
            )
            save_risk = st.form_submit_button(
                "Save and recalculate risk", type="primary", disabled=not state.online
            )
        if save_risk:
            try:
                api.update_settings(
                    {
                        "refund_rate_threshold": refund_threshold,
                        "repeated_refund_count": int(repeat_refunds),
                        "large_refund_threshold": large_refund,
                    }
                )
                st.session_state.settings_flash = (
                    "Risk thresholds saved and the merchant review queue recalculated."
                )
                st.rerun()
            except (RuntimeError, ValueError) as exc:
                st.error(str(exc))

    with coverage_tab:
        callout(
            "In-app risk coverage is active",
            "Cash-shortage, delayed-settlement, refund, profitability and data-quality evidence is "
            "shown inside the dashboard and reports. External email, SMS and scheduled digest "
            "delivery are intentionally outside this decision-support prototype, so there are no "
            "pretend delivery controls here.",
            "info",
            "!",
        )
        alert_coverage = pd.DataFrame(
            [
                ("Cash shortage", "Cash Flow + Recommendations", "Active"),
                ("Delayed settlement", "Settlements + Overview", "Active"),
                ("Refund and return risk", "Refund Risk", "Active"),
                ("Loss-making product", "Profitability + Recommendations", "Active"),
                ("Data-quality issue", "Data Quality", "Active"),
            ],
            columns=["Signal", "Delivered in", "Status"],
        )
        st.dataframe(alert_coverage, hide_index=True, width="stretch")

    with connection_tab:
        with st.form("active_connection_settings"):
            api_url = st.text_input(
                "FastAPI base URL",
                st.session_state.get(
                    "api_url", os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
                ),
            )
            st.caption(
                "Example: http://localhost:8000 or a deployed HTTPS API. Do not include /api/v1."
            )
            apply_connection = st.form_submit_button(
                "Apply connection for this session", type="primary"
            )
        if apply_connection:
            st.session_state.api_url = api_url.rstrip("/")
            st.session_state.settings_flash = "API connection applied for this browser session."
            st.rerun()
        status_tone = "success" if state.online else "warning"
        callout(state.label, state.detail, status_tone, "OK" if state.online else "!")
        if st.button("Test connection", key="test_active_api_connection"):
            checked = MerchantShieldAPI(base_url=api_url, merchant_id=api.merchant_id).service_state()
            if checked.online:
                st.session_state.settings_flash = "API is healthy and ready."
            else:
                st.session_state.settings_flash = (
                    "The API did not respond; the clearly labelled demo fallback remains active."
                )
            st.rerun()
        st.code(
            "MERCHANTSHIELD_API_URL="
            + st.session_state.get(
                "api_url", os.getenv("MERCHANTSHIELD_API_URL", "http://localhost:8000")
            ),
            language="bash",
        )


def main() -> None:
    api = _api()
    state = api.service_state()
    merchants = api.merchants()
    page_name, merchant = _sidebar(state, api, merchants)
    start, end, channel = _top_controls(page_name, api, state, merchant)

    renderers: dict[str, Callable[[], None]] = {
        "Overview": lambda: render_overview(api, start, end, channel, live=state.online),
        "Upload Data": lambda: render_upload(api, state),
        "Data Quality": lambda: render_data_quality(api),
        "Profitability": lambda: render_profitability(api, start, end, channel),
        "Cash Flow": lambda: render_cashflow(api),
        "Settlements": lambda: render_settlements(api, start, end, channel),
        "Refund Risk": lambda: render_refund_risk(api, state, start, end, channel),
        "Recommendations": lambda: render_recommendations(api, state),
        "Reports": lambda: render_reports(api, state, start, end, channel),
        "Settings": lambda: render_settings(api, state),
    }
    try:
        renderers[page_name]()
    except Exception as exc:
        st.error("This view could not be rendered safely.")
        with st.expander("Technical detail"):
            st.exception(exc)
    footer()


if __name__ == "__main__":
    main()
