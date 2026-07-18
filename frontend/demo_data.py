"""Deterministic demo data used when the MerchantShield API is unavailable.

The fallback mirrors the API payload shape so every view stays useful during a
portfolio demo without a running backend. Nothing in this module is random at
runtime; screenshots and tests therefore remain stable.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

AS_OF = date(2026, 7, 17)


def _dates(days: int, *, start: date | None = None) -> list[str]:
    begin = start or (AS_OF - timedelta(days=days - 1))
    return [(begin + timedelta(days=i)).isoformat() for i in range(days)]


def overview_payload() -> dict[str, Any]:
    profit_dates = _dates(31)
    revenue = [
        36500,
        38200,
        40100,
        44700,
        42800,
        46200,
        49300,
        47700,
        51900,
        54100,
        50300,
        53600,
        58200,
        57100,
        61500,
        64300,
        60600,
        65400,
        68300,
        72100,
        69800,
        74700,
        80100,
        76800,
        82300,
        85900,
        81100,
        84500,
        87600,
        90200,
        93100,
    ]
    profit = [
        5100,
        5400,
        5900,
        6500,
        6200,
        6800,
        7300,
        7100,
        7700,
        8200,
        7500,
        7900,
        8900,
        8500,
        9300,
        9800,
        9100,
        10100,
        10800,
        11600,
        10900,
        11900,
        13200,
        12400,
        13600,
        14300,
        13200,
        14100,
        14900,
        15500,
        16300,
    ]
    margin = [round(p / r * 100, 1) for p, r in zip(profit, revenue, strict=True)]

    forecast_dates = _dates(30, start=AS_OF)
    cash_in = [
        72000,
        81000,
        94000,
        108000,
        97000,
        115000,
        128000,
        141000,
        146000,
        151000,
        166000,
        172000,
        168000,
        161000,
        158000,
        164000,
        169000,
        166000,
        171000,
        169000,
        172000,
        178000,
        188000,
        181000,
        174000,
        170000,
        167000,
        164000,
        160000,
        158000,
    ]
    cash_out = [
        48000,
        53000,
        59000,
        62000,
        68000,
        71000,
        78000,
        82000,
        88000,
        96000,
        105000,
        117000,
        129000,
        141000,
        151000,
        162000,
        175000,
        187000,
        198000,
        211000,
        224000,
        236000,
        247000,
        258000,
        269000,
        278000,
        286000,
        293000,
        299000,
        304000,
    ]
    # Projected closing balance. A marketplace payout immediately after the
    # shortfall creates the temporary dip-and-recovery story used in the demo.
    net_cash = [
        286400,
        301000,
        327000,
        356000,
        342000,
        319000,
        287000,
        251000,
        216000,
        178000,
        129000,
        52000,
        -10887.84,
        8000,
        26000,
        41000,
        55000,
        67000,
        79000,
        91000,
        102000,
        113000,
        124000,
        136000,
        149000,
        161000,
        173000,
        186000,
        198000,
        211000,
    ]

    return {
        "as_of": AS_OF.isoformat(),
        "merchant": {
            "name": "Acme Merchants",
            "plan": "Pro plan",
            "currency": "INR",
            "last_updated": "2026-07-17T08:30:00",
        },
        "health_score": 74,
        "health_label": "Needs attention",
        "last_data_upload_at": None,
        "kpis": {
            "gmv": 1377542,
            "net_profit": 97720,
            "net_profit_margin": 8.08,
            "cash_runway_days": 12,
            "delayed_settlements": 36713,
            "refund_risk_score": 68,
            "healthy_orders_pct": 91.04,
            "available_cash": 286400,
            "pending_cash": 58412,
        },
        "changes": {
            "gmv": 12.3,
            "net_profit": 8.8,
            "net_profit_margin": 2.6,
            "cash_runway_days": -3,
            "delayed_settlements": 18.0,
            "refund_risk_score": 7.0,
            "healthy_orders_pct": 3.4,
        },
        "profitability": {
            "dates": profit_dates,
            "revenue": revenue,
            "net_profit": profit,
            "margin": margin,
        },
        "cash_forecast": {
            "dates": forecast_dates,
            "cash_in": cash_in,
            "cash_out": cash_out,
            "net_cash": net_cash,
            "shortage_date": "2026-07-29",
        },
        "settlement_issues": [
            {
                "type": "Delayed settlements",
                "detail": "17 settlements delayed more than 2 days",
                "amount": 36713,
                "severity": "warning",
            },
            {
                "type": "Chargeback flags",
                "detail": "18 orders need supporting evidence",
                "amount": 45230,
                "severity": "danger",
            },
            {
                "type": "Payout exceptions",
                "detail": "7 payouts placed on hold",
                "amount": 12980,
                "severity": "caution",
            },
        ],
        "risk": {
            "score": 68,
            "level": "High risk",
            "drivers": [
                {"name": "Excessive refund rate", "points": 28},
                {"name": "Negative customer feedback", "points": 18},
                {"name": "High-risk payment methods", "points": 12},
                {"name": "SKU return concentration", "points": 10},
            ],
            "trend_dates": _dates(15),
            "trend": [64, 61, 59, 66, 63, 58, 55, 67, 62, 60, 69, 70, 65, 63, 68],
        },
        "recommendations": recommendations_payload()["recommendations"][:4],
        "data_summary": [
            {"label": "Orders", "value": "480", "change": 12.3, "icon": "orders"},
            {"label": "Payments", "value": "₹12,89,184", "change": 9.8, "icon": "payments"},
            {"label": "Refunds", "value": "₹98,524", "change": 15.6, "icon": "refunds"},
            {"label": "Settlements", "value": "₹11,23,012", "change": 10.1, "icon": "settlements"},
        ],
    }


def profitability_payload() -> dict[str, Any]:
    products = [
        ("Classic Cotton Shirt", "Apparel", 246800, 118420, 39600, 21540, 67240, 27.2, 8.4),
        ("Everyday Sneakers", "Footwear", 205600, 112700, 28350, 18100, 46450, 22.6, 6.1),
        ("Minimal Desk Lamp", "Home", 174200, 78600, 14700, 12840, 68060, 39.1, 3.7),
        ("Canvas Weekender", "Accessories", 153400, 70200, 25900, 11320, 45980, 30.0, 10.8),
        ("Wireless Earbuds Mini", "Electronics", 142600, 86600, 31800, 15620, 8580, 6.0, 14.9),
        ("Linen Co-ord Set", "Apparel", 119900, 59400, 28600, 11800, 20100, 16.8, 18.2),
        ("Steel Water Bottle", "Home", 101300, 44800, 6200, 8010, 42290, 41.7, 2.8),
        ("Travel Tech Pouch", "Accessories", 102090, 48200, 7100, 7900, 38890, 38.1, 4.1),
    ]
    columns = [
        "product",
        "category",
        "revenue",
        "product_cost",
        "refunds",
        "fees_delivery",
        "net_profit",
        "margin",
        "return_rate",
    ]
    return {
        "summary": {
            "revenue": 1377542,
            "gross_profit": 597221,
            "net_profit": 97720,
            "margin": 8.08,
            "refund_loss": 98524,
        },
        "breakdown": {
            "Sales": 1377542,
            "Discounts & cancellations": -70107,
            "Refunds": -98524,
            "Product cost": -611690,
            "Advertising": -312859,
            "Platform fees": -128042,
            "Delivery": -58600,
        },
        "products": [dict(zip(columns, row, strict=True)) for row in products],
        "trend": overview_payload_shallow_profit(),
    }


def overview_payload_shallow_profit() -> dict[str, Any]:
    dates = _dates(12, start=AS_OF - timedelta(days=77))
    values = [
        71200,
        74800,
        80100,
        78400,
        83200,
        86500,
        84100,
        89900,
        93200,
        95400,
        96500,
        97720,
    ]
    revenue = [value * 10.4 for value in values]
    margin = [profit / max(sales, 1) * 100 for profit, sales in zip(values, revenue, strict=True)]
    return {"dates": dates, "net_profit": values, "revenue": revenue, "margin": margin}


def cashflow_payload() -> dict[str, Any]:
    base = overview_payload()["cash_forecast"]
    obligations = [
        {
            "date": "2026-07-20",
            "type": "Marketplace payout",
            "amount": 145000,
            "direction": "in",
            "status": "Expected",
        },
        {
            "date": "2026-07-21",
            "type": "Meta advertising",
            "amount": 42000,
            "direction": "out",
            "status": "Scheduled",
        },
        {
            "date": "2026-07-23",
            "type": "Supplier invoice — Kaveri Textiles",
            "amount": 128000,
            "direction": "out",
            "status": "Due",
        },
        {
            "date": "2026-07-25",
            "type": "Refund reserve",
            "amount": 45000,
            "direction": "out",
            "status": "Forecast",
        },
        {
            "date": "2026-07-28",
            "type": "Marketplace payout",
            "amount": 186000,
            "direction": "in",
            "status": "Expected",
        },
        {
            "date": "2026-07-31",
            "type": "Inventory replenishment",
            "amount": 174000,
            "direction": "out",
            "status": "Planned",
        },
    ]
    return {
        "summary": {
            "available_cash": 286400,
            "expected_7d": 246197,
            "upcoming_7d": 431811,
            "minimum_cash": -10887.84,
            "cash_runway_days": 12,
        },
        "forecast": base,
        "obligations": obligations,
        "scenario": {"ad_spend": 35000, "supplier_payment": 128000, "refund_reserve": 45000},
    }


def settlements_payload() -> dict[str, Any]:
    rows = [
        ("STL-260717-1042", "Amazon", "2026-07-17", "2026-07-19", 84520, 76290, "Processing", 0),
        ("STL-260716-0931", "Flipkart", "2026-07-16", "2026-07-18", 67240, 61420, "Delayed", 3),
        ("STL-260714-0827", "Shopify", "2026-07-14", "2026-07-16", 45310, 43780, "Paid", 0),
        ("STL-260713-0744", "Meesho", "2026-07-13", "2026-07-15", 39850, 34120, "Delayed", 4),
        ("STL-260712-0658", "Amazon", "2026-07-12", "2026-07-14", 118600, 103430, "Exception", 5),
        ("STL-260711-0541", "Flipkart", "2026-07-11", "2026-07-13", 72890, 66120, "Paid", 0),
        ("STL-260709-0439", "Shopify", "2026-07-09", "2026-07-11", 51900, 49760, "Paid", 0),
        ("STL-260707-0320", "Amazon", "2026-07-07", "2026-07-09", 93420, 82810, "Delayed", 8),
    ]
    cols = [
        "settlement_id",
        "platform",
        "order_date",
        "expected_date",
        "gross",
        "net_payout",
        "status",
        "delay_days",
    ]
    return {
        "summary": {
            "expected": 1181424,
            "received": 1123012,
            "delayed": 36713,
            "avg_delay": 5.2,
            "reconciled_pct": 95.1,
        },
        "settlements": [dict(zip(cols, row, strict=True)) for row in rows],
        "aging": {"On time": 61, "1–2 days": 22, "3–5 days": 11, "6+ days": 6},
        "fees": {
            "Marketplace fee": 102400,
            "Payment fee": 38420,
            "TDS/TCS": 21800,
            "Adjustments": 10900,
        },
    }


def refund_risk_payload() -> dict[str, Any]:
    products = [
        ("Linen Co-ord Set", "SKU-AP-104", 18.2, 28600, 94, "Critical", "Sizing mismatch"),
        ("Wireless Earbuds Mini", "SKU-EL-221", 14.9, 31800, 71, "High", "Quality / pairing"),
        ("Canvas Weekender", "SKU-AC-075", 10.8, 25900, 54, "High", "Product differs"),
        ("Classic Cotton Shirt", "SKU-AP-091", 8.4, 39600, 43, "Medium", "Fit / colour"),
        ("Everyday Sneakers", "SKU-FW-026", 6.1, 28350, 36, "Medium", "Size exchange"),
    ]
    customers = [
        ("CUS-20491", 8, 6, 72.4, 18740, "Repeated refunds", 91),
        ("CUS-18320", 6, 4, 66.7, 14200, "Rapid cancellations", 84),
        ("CUS-22018", 12, 5, 41.7, 22650, "High-value returns", 78),
        ("CUS-17742", 7, 3, 42.9, 9800, "Payment failures", 73),
        ("CUS-21554", 9, 3, 33.3, 12100, "Address mismatch", 69),
    ]
    return {
        "summary": {
            "score": 68,
            "refund_rate": 8.96,
            "refund_amount": 98524,
            "flagged_orders": 18,
            "repeat_refunders": 12,
        },
        "risk": overview_payload()["risk"],
        "products": [
            dict(
                zip(
                    [
                        "product",
                        "sku",
                        "return_rate",
                        "refund_amount",
                        "returns",
                        "risk",
                        "reason",
                    ],
                    row,
                    strict=True,
                )
            )
            for row in products
        ],
        "customers": [
            dict(
                zip(
                    [
                        "customer",
                        "orders",
                        "refunds",
                        "refund_rate",
                        "amount",
                        "pattern",
                        "score",
                    ],
                    row,
                    strict=True,
                )
            )
            for row in customers
        ],
        "rules": [
            {
                "rule": "Repeated refunds",
                "condition": "≥ 3 refunds in 45 days",
                "hits": 12,
                "enabled": True,
            },
            {
                "rule": "Large refund",
                "condition": "Refund above ₹10,000",
                "hits": 5,
                "enabled": True,
            },
            {
                "rule": "Rapid cancellation",
                "condition": "Cancel within 20 minutes",
                "hits": 18,
                "enabled": True,
            },
            {
                "rule": "Payment failure spike",
                "condition": "≥ 4 failures in 24 hours",
                "hits": 7,
                "enabled": True,
            },
        ],
    }


def recommendations_payload() -> dict[str, Any]:
    return {
        "potential_impact": 106031,
        "recommendations": [
            {
                "id": "REC-001",
                "priority": "High",
                "category": "Profitability",
                "title": "Pause ads for Wireless Earbuds Mini",
                "description": "Return-adjusted margin fell to 6.0% while ad spend rose 19%. Shift budget to products above 25% margin.",
                "impact": 12430,
                "impact_label": "+₹12,430 / month",
                "effort": "Low",
                "status": "open",
            },
            {
                "id": "REC-002",
                "priority": "High",
                "category": "Settlements",
                "title": "Follow up on delayed settlements",
                "description": "17 settlements are delayed by more than two days. Escalate the oldest marketplace batches.",
                "impact": 36713,
                "impact_label": "Unlock ₹36,713",
                "effort": "Low",
                "status": "in_progress",
            },
            {
                "id": "REC-003",
                "priority": "Medium",
                "category": "Refund risk",
                "title": "Review high-refund customer cohort",
                "description": "Twelve customers have refund rates above 3× the store norm. Add manual review before dispatch.",
                "impact": 18000,
                "impact_label": "Reduce risk ₹18,000",
                "effort": "Medium",
                "status": "open",
            },
            {
                "id": "REC-004",
                "priority": "High",
                "category": "Cash flow",
                "title": "Reserve cash before the late-July supplier cycle",
                "description": "Net cash may turn negative on 29 July. Hold ₹45,000 for refunds and defer ₹60,000 of replenishment.",
                "impact": 10888,
                "impact_label": "Avoid ₹10,888 shortfall",
                "effort": "Medium",
                "status": "open",
            },
            {
                "id": "REC-005",
                "priority": "Medium",
                "category": "Inventory",
                "title": "Delay Linen Co-ord Set restock",
                "description": "Inventory covers 36 days and return rate is 18.2%. Resolve sizing issues before replenishing.",
                "impact": 28000,
                "impact_label": "Preserve ₹28,000 cash",
                "effort": "Low",
                "status": "open",
            },
            {
                "id": "REC-006",
                "priority": "Low",
                "category": "Data quality",
                "title": "Map 14 unmatched payment references",
                "description": "Unmatched references prevent full order-to-payout reconciliation. Review the suggested matches.",
                "impact": 0,
                "impact_label": "Improve confidence",
                "effort": "Low",
                "status": "open",
            },
        ],
    }


def data_quality_payload() -> dict[str, Any]:
    sources = [
        ("Orders", 480, 99.2, 98.8, 14, "Healthy", "2026-07-17 08:28"),
        ("Payments", 480, 98.4, 97.9, 22, "Healthy", "2026-07-17 08:29"),
        ("Settlements", 475, 96.7, 91.4, 23, "Review", "2026-07-17 08:29"),
        ("Returns", 48, 97.8, 95.1, 9, "Healthy", "2026-07-17 08:27"),
        ("Expenses", 88, 94.3, 89.8, 18, "Review", "2026-07-17 08:26"),
        ("Inventory", 8, 100.0, 100.0, 0, "Healthy", "2026-07-17 08:25"),
    ]
    cols = ["source", "rows", "completeness", "match_rate", "issues", "status", "updated_at"]
    issues = [
        ("DQ-102", "Settlements", "Missing payout reference", 14, "High", "Needs mapping"),
        (
            "DQ-098",
            "Expenses",
            "Unknown product allocation",
            11,
            "Medium",
            "Suggested allocation ready",
        ),
        ("DQ-091", "Payments", "Duplicate transaction ID", 6, "Medium", "Auto-merged"),
        ("DQ-087", "Returns", "Refund without return reason", 9, "Low", "Optional field"),
        ("DQ-074", "Orders", "Invalid delivery postcode", 3, "Low", "Needs review"),
    ]
    issue_cols = ["id", "source", "issue", "records", "severity", "resolution"]
    return {
        "score": 96,
        "records_processed": 1579,
        "matched_pct": 94.6,
        "issues_open": 55,
        "sources": [dict(zip(cols, row, strict=True)) for row in sources],
        "issues": [dict(zip(issue_cols, row, strict=True)) for row in issues],
        "checks": {
            "Schema validation": 100,
            "Required fields": 98.1,
            "Duplicate control": 99.4,
            "Cross-file matching": 94.6,
            "Date coverage": 100,
        },
    }


def reports_payload() -> dict[str, Any]:
    return {
        "reports": [
            {
                "name": "Merchant Health Summary",
                "description": "Executive profitability, liquidity and risk snapshot",
                "updated": "Today, 08:30",
                "format": "PDF / CSV",
            },
            {
                "name": "Profitability by Product",
                "description": "Return-adjusted unit economics for every SKU",
                "updated": "Today, 08:30",
                "format": "CSV / XLSX",
            },
            {
                "name": "Settlement Reconciliation",
                "description": "Payout batches, deductions, delays and exceptions",
                "updated": "Today, 08:29",
                "format": "CSV / XLSX",
            },
            {
                "name": "Refund Risk Review",
                "description": "Flagged orders, customers, SKUs and rule evidence",
                "updated": "Today, 08:27",
                "format": "PDF / CSV",
            },
            {
                "name": "30-Day Cash Forecast",
                "description": "Cash-in, cash-out, obligations and shortage scenarios",
                "updated": "Today, 08:30",
                "format": "PDF / CSV",
            },
        ],
        "history": [
            {
                "report": "Merchant Health Summary",
                "generated": "2026-07-17 08:35",
                "period": "Last 30 days",
                "status": "Ready",
            },
            {
                "report": "Settlement Reconciliation",
                "generated": "2026-07-15 17:20",
                "period": "July 2026",
                "status": "Ready",
            },
            {
                "report": "Profitability by Product",
                "generated": "2026-07-11 10:05",
                "period": "Q3 2026",
                "status": "Ready",
            },
        ],
    }


def orders_table() -> pd.DataFrame:
    rows = [
        (
            "ORD-105892",
            "2026-07-17",
            "Amazon",
            "Classic Cotton Shirt",
            "CUS-24810",
            2499,
            "Paid",
            "Delivered",
        ),
        (
            "ORD-105891",
            "2026-07-17",
            "Shopify",
            "Minimal Desk Lamp",
            "CUS-24809",
            3299,
            "Paid",
            "Processing",
        ),
        (
            "ORD-105890",
            "2026-07-17",
            "Flipkart",
            "Wireless Earbuds Mini",
            "CUS-20491",
            4599,
            "Refunded",
            "Returned",
        ),
        (
            "ORD-105889",
            "2026-07-17",
            "Meesho",
            "Linen Co-ord Set",
            "CUS-24807",
            2999,
            "Pending",
            "In transit",
        ),
        (
            "ORD-105888",
            "2026-07-16",
            "Amazon",
            "Steel Water Bottle",
            "CUS-24806",
            1299,
            "Paid",
            "Delivered",
        ),
        (
            "ORD-105887",
            "2026-07-16",
            "Shopify",
            "Canvas Weekender",
            "CUS-18320",
            3899,
            "Failed",
            "Cancelled",
        ),
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "Order ID",
            "Date",
            "Channel",
            "Product",
            "Customer",
            "Amount",
            "Payment",
            "Fulfilment",
        ],
    )


def upload_templates() -> dict[str, pd.DataFrame]:
    return {
        "Orders": pd.DataFrame(
            columns=[
                "order_id",
                "order_date",
                "channel",
                "product_id",
                "customer_id",
                "quantity",
                "selling_price",
                "product_cost",
            ]
        ),
        "Payments": pd.DataFrame(
            columns=[
                "payment_id",
                "order_id",
                "payment_date",
                "amount",
                "status",
                "payment_method",
                "fee",
            ]
        ),
        "Settlements": pd.DataFrame(
            columns=[
                "settlement_id",
                "payment_id",
                "expected_date",
                "settled_date",
                "gross_amount",
                "fee",
                "net_amount",
                "status",
            ]
        ),
        "Returns": pd.DataFrame(
            columns=["return_id", "order_id", "return_date", "reason", "refund_amount", "status"]
        ),
        "Expenses": pd.DataFrame(
            columns=[
                "expense_id",
                "expense_date",
                "category",
                "product_id",
                "amount",
                "description",
            ]
        ),
        "Inventory": pd.DataFrame(
            columns=[
                "product_id",
                "sku",
                "product_name",
                "units_on_hand",
                "reorder_level",
                "unit_cost",
                "last_restocked_at",
            ]
        ),
    }
