"""Validate source-controlled MerchantShield code-adjacent project assets.

The default check is dependency-free and offline. Pass ``--official-schemas``
to additionally validate every PBIP/PBIR document against the official
Microsoft JSON schemas (requires ``jsonschema`` and internet access).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import tomllib
import urllib.request
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from pathlib import Path, PureWindowsPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
POWERBI_ROOT = ROOT / "powerbi"
IGNORED_PARTS = {".git", ".venv", "venv", "node_modules", "dist", "build"}

REQUIRED_PATHS = (
    "README.md",
    ".env.example",
    ".streamlit/config.toml",
    "docker-compose.yml",
    "requirements.txt",
    "backend/Dockerfile",
    "backend/services/narrative_service.py",
    "frontend/Dockerfile",
    "frontend/app.py",
    "docs/architecture.md",
    "docs/api-guide.md",
    "docs/data-dictionary.md",
    "docs/responsible-use-and-limitations.md",
    "docs/demo-walkthrough.md",
    "docs/power-bi-guide.md",
    "docs/requirements-traceability.md",
    "docs/screenshots/merchantshield-overview.png",
    "docs/walkthrough/frames/01-overview.jpg",
    "docs/walkthrough/frames/02-upload-data.jpg",
    "docs/walkthrough/frames/03-data-quality.jpg",
    "docs/walkthrough/frames/04-profitability.jpg",
    "docs/walkthrough/frames/05-cash-flow.jpg",
    "docs/walkthrough/frames/06-settlements.jpg",
    "docs/walkthrough/frames/07-refund-risk.jpg",
    "docs/walkthrough/frames/08-recommendations.jpg",
    "docs/walkthrough/frames/09-reports.jpg",
    "docs/walkthrough/frames/10-settings.jpg",
    "docs/walkthrough/merchantshield-product-walkthrough.webm",
    "sql/create_tables.sql",
    "sql/views.sql",
    "sql/analysis_queries.sql",
    "powerbi/merchantshield-theme.json",
    "powerbi/model.md",
    "powerbi/measures.dax",
    "powerbi/MerchantShield.pbip",
    "powerbi/MerchantShield.Report/definition.pbir",
    "powerbi/MerchantShield.Report/definition/report.json",
    "powerbi/MerchantShield.Report/definition/pages/pages.json",
    "powerbi/MerchantShield.SemanticModel/definition.pbism",
    "powerbi/MerchantShield.SemanticModel/model.bim",
    "sample_data/demo/MerchantShield_demo_data.xlsx",
    "tests/test_frontend_live_truthfulness.py",
    "tests/test_narrative_api.py",
    "tests/test_narrative_service.py",
)

INPUT_HEADERS = {
    "orders": {"order_id", "merchant_id", "order_date", "product_id", "quantity", "sale_price"},
    "payments": {"payment_id", "order_id", "payment_date", "amount", "payment_status"},
    "settlements": {"settlement_id", "payment_id", "settled_amount", "status"},
    "returns": {"return_id", "order_id", "return_date", "refund_amount", "status"},
    "expenses": {"expense_id", "merchant_id", "expense_date", "expense_type", "amount"},
    "inventory": {"inventory_id", "product_id", "snapshot_date", "closing_stock"},
}


def check_required_paths(errors: list[str]) -> None:
    for relative in REQUIRED_PATHS:
        if not (ROOT / relative).is_file():
            errors.append(f"missing required file: {relative}")


def check_json(errors: list[str]) -> None:
    for path in sorted(ROOT.rglob("*.json")):
        if any(part in IGNORED_PARTS for part in path.parts):
            continue
        try:
            with path.open("r", encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors.append(f"invalid JSON {path.relative_to(ROOT)}: {exc}")


def check_toml(errors: list[str]) -> None:
    for path in sorted(ROOT.rglob("*.toml")):
        if any(part in IGNORED_PARTS for part in path.parts):
            continue
        try:
            with path.open("rb") as handle:
                tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            errors.append(f"invalid TOML {path.relative_to(ROOT)}: {exc}")


def check_document_contract(errors: list[str]) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    required_phrases = (
        "decision-support",
        "Streamlit",
        "FastAPI",
        "PostgreSQL",
        "Power BI",
        "synthetic",
    )
    for phrase in required_phrases:
        if phrase.lower() not in readme.lower():
            errors.append(f"README is missing required concept: {phrase}")

    env_text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for variable in ("DATABASE_URL", "MERCHANTSHIELD_API_URL", "CORS_ORIGINS"):
        if f"{variable}=" not in env_text:
            errors.append(f".env.example is missing {variable}")

    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for service in ("db", "api", "frontend"):
        if f"  {service}:" not in compose_text:
            errors.append(f"docker-compose.yml is missing the {service} service")
    if "condition: service_healthy" not in compose_text:
        errors.append("docker-compose.yml does not wait for healthy dependencies")

    theme = json.loads((ROOT / "powerbi/merchantshield-theme.json").read_text(encoding="utf-8"))
    if theme.get("name") != "MerchantShield Premium":
        errors.append("Power BI theme has an unexpected name")
    if len(theme.get("dataColors", [])) < 6:
        errors.append("Power BI theme needs at least six data colours")


def check_sql_contract(errors: list[str]) -> None:
    contracts = {
        "sql/create_tables.sql": (
            "create table if not exists merchants",
            "create table if not exists raw_upload_records",
            "create table if not exists merchant_metrics",
            "create index if not exists",
            "references merchants",
        ),
        "sql/views.sql": (
            "create or replace view v_order_financials",
            "create or replace view v_settlement_reconciliation",
            "create or replace view v_product_profitability_current",
            "cancellation_value",
            "pending_net_cash",
            "pending_gross_cash",
            "refund_order.status not in",
            "settlement_date is not null and s.settled_amount > 0",
            "s.gross_amount - s.platform_fee",
        ),
        "sql/analysis_queries.sql": (
            ":merchant_id",
            "contribution_before_advertising",
            "return_adjusted_revenue",
            "advertising_cost",
            "inventory_purchases",
            "operating_overhead",
            "contribution_profit",
            "first_shortage_date",
            "union all",
        ),
    }
    for relative, tokens in contracts.items():
        path = ROOT / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8").lower()
        for token in tokens:
            if token not in text:
                errors.append(f"{relative} is missing required SQL contract: {token}")

    views_text = (ROOT / "sql/views.sql").read_text(encoding="utf-8").lower()
    if "status <> 'settled' then s.settled_amount" in views_text:
        errors.append("sql/views.sql incorrectly treats non-settled settled_amount as pending cash")
    if re.search(r"sum\s*\(\s*(?:oi\.)?quantity\s*\*\s*(?:oi\.)?product_cost", views_text):
        errors.append("sql/views.sql double-multiplies persisted order-line product cost")


def check_sample_assets(errors: list[str]) -> None:
    demo = ROOT / "sample_data" / "demo"
    templates = ROOT / "sample_data" / "templates"
    for dataset, required in INPUT_HEADERS.items():
        demo_path = demo / f"{dataset}.csv"
        template_path = templates / f"{dataset}_template.csv"
        for path in (demo_path, template_path):
            if not path.is_file():
                errors.append(f"missing sample asset: {path.relative_to(ROOT)}")
                continue
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                header = set(next(csv.reader(handle), []))
            missing = sorted(required - header)
            if missing:
                errors.append(
                    f"{path.relative_to(ROOT)} is missing required columns: {', '.join(missing)}"
                )

    workbook = demo / "MerchantShield_demo_data.xlsx"
    if workbook.is_file() and workbook.stat().st_size < 25_000:
        errors.append("sample workbook is unexpectedly small and may be incomplete")
    for name in ("orders_with_errors.csv", "payments_with_errors.csv", "returns_with_errors.csv"):
        if not (ROOT / "sample_data" / "quality_test" / name).is_file():
            errors.append(
                f"missing intentional data-quality sample: sample_data/quality_test/{name}"
            )


def check_media_assets(errors: list[str]) -> None:
    screenshot = ROOT / "docs" / "screenshots" / "merchantshield-overview.png"
    if screenshot.is_file():
        content = screenshot.read_bytes()
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            errors.append("merchantshield-overview.png is not a genuine PNG file")
        if len(content) < 50_000:
            errors.append("merchantshield-overview.png is unexpectedly small")

    frames = ROOT / "docs" / "walkthrough" / "frames"
    expected_names = [
        "01-overview.jpg",
        "02-upload-data.jpg",
        "03-data-quality.jpg",
        "04-profitability.jpg",
        "05-cash-flow.jpg",
        "06-settlements.jpg",
        "07-refund-risk.jpg",
        "08-recommendations.jpg",
        "09-reports.jpg",
        "10-settings.jpg",
    ]
    for name in expected_names:
        path = frames / name
        if not path.is_file():
            continue
        content = path.read_bytes()
        if not content.startswith(b"\xff\xd8\xff"):
            errors.append(f"walkthrough frame is not a genuine JPEG: {name}")
        if len(content) < 40_000:
            errors.append(f"walkthrough frame is unexpectedly small: {name}")

    walkthrough = ROOT / "docs" / "walkthrough" / "merchantshield-product-walkthrough.webm"
    if walkthrough.is_file():
        content = walkthrough.read_bytes()
        if not content.startswith(b"\x1a\x45\xdf\xa3"):
            errors.append("merchantshield-product-walkthrough.webm has no EBML/WebM header")
        if len(content) < 250_000:
            errors.append("merchantshield-product-walkthrough.webm is unexpectedly small")


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _decimal(value: str | int | float | None) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except InvalidOperation:
        return Decimal("NaN")


def check_demo_reconciliation(errors: list[str]) -> None:
    """Tie headline demo metrics back to raw and curated CSV definitions."""

    demo = ROOT / "sample_data" / "demo"
    required = (
        "orders.csv",
        "settlements.csv",
        "product_profitability.csv",
        "merchant_metrics.csv",
        "daily_cashflow.csv",
    )
    if not all((demo / name).is_file() for name in required):
        return
    metrics_rows = _csv_rows(demo / "merchant_metrics.csv")
    if len(metrics_rows) != 1:
        errors.append("merchant_metrics.csv must contain exactly one canonical demo summary row")
        return
    metrics = metrics_rows[0]
    orders = _csv_rows(demo / "orders.csv")
    settlements = _csv_rows(demo / "settlements.csv")
    products = _csv_rows(demo / "product_profitability.csv")
    cashflow = _csv_rows(demo / "daily_cashflow.csv")

    gross_sales = sum(
        (_decimal(row["quantity"]) * _decimal(row["sale_price"]) for row in orders),
        Decimal(0),
    )
    discounts = sum((_decimal(row["discount"]) for row in orders), Decimal(0))
    cancellation_value = sum(
        (
            _decimal(row["quantity"]) * _decimal(row["sale_price"]) - _decimal(row["discount"])
            for row in orders
            if row["status"].strip().lower() in {"cancelled", "canceled"}
        ),
        Decimal(0),
    )
    settled_cash = sum(
        (
            _decimal(row["settled_amount"])
            for row in settlements
            if row["status"].strip().lower() in {"settled", "delayed"}
        ),
        Decimal(0),
    )
    pending_cash = sum(
        (
            _decimal(row["gross_amount"])
            - _decimal(row["platform_fee"])
            - _decimal(row["payment_fee"])
            - _decimal(row["reserve_held"])
            for row in settlements
            if row["status"].strip().lower() in {"pending", "on_hold"}
        ),
        Decimal(0),
    )
    pending_gross = sum(
        (
            _decimal(row["gross_amount"])
            for row in settlements
            if row["status"].strip().lower() in {"pending", "on_hold"}
        ),
        Decimal(0),
    )
    refunds = sum((_decimal(row["refunded_revenue"]) for row in products), Decimal(0))
    contribution = sum(
        (_decimal(row["actual_contribution_profit"]) for row in products), Decimal(0)
    )
    expected = {
        "gross_sales": gross_sales,
        "discounts": discounts,
        "cancellation_value": cancellation_value,
        "net_sales": gross_sales - discounts - cancellation_value,
        "settled_cash": settled_cash,
        "pending_settlements": pending_cash,
        "pending_settlements_gross": pending_gross,
        "total_refunds": refunds,
        "contribution_profit": contribution,
        "operating_profit": contribution - _decimal(metrics.get("operating_overhead")),
    }
    tolerance = Decimal("0.02")
    for field, expected_value in expected.items():
        actual = _decimal(metrics.get(field))
        if actual.is_nan() or abs(actual - expected_value) > tolerance:
            errors.append(
                f"demo metric {field} does not reconcile: "
                f"merchant_metrics={actual}, calculated={expected_value}"
            )

    if metrics.get("period_end") != "2026-07-17" or metrics.get("last_updated") != "2026-07-17":
        errors.append("canonical demo analysis must be anchored to 2026-07-17")
    if _decimal(metrics.get("cash_runway_days")) != Decimal(12):
        errors.append("canonical demo cash runway must be 12 days")
    if len(cashflow) != 30:
        errors.append(f"daily_cashflow.csv must contain a 30-day horizon, found {len(cashflow)}")
        return
    if cashflow[0].get("forecast_date") != "2026-07-18":
        errors.append("cash-flow forecast must begin the day after the 2026-07-17 analysis date")
    if _decimal(cashflow[0].get("opening_balance")) != Decimal(286400):
        errors.append("canonical demo available/opening cash must be INR 286,400")
    negative_rows = [row for row in cashflow if _decimal(row.get("closing_balance")) < 0]
    first_shortage = negative_rows[0].get("forecast_date") if negative_rows else None
    if first_shortage != "2026-07-29":
        errors.append(f"first cash shortage must be 2026-07-29, found {first_shortage}")
    minimum_cash = min(_decimal(row.get("closing_balance")) for row in cashflow)
    if minimum_cash != Decimal("-10887.84"):
        errors.append(f"minimum forecast cash must be -10887.84, found {minimum_cash}")
    total_inflows = sum((_decimal(row.get("expected_inflows")) for row in cashflow), Decimal(0))
    total_outflows = sum((_decimal(row.get("expected_outflows")) for row in cashflow), Decimal(0))
    if total_inflows != Decimal("246197.34"):
        errors.append(f"total forecast inflows must be 246197.34, found {total_inflows}")
    if total_outflows != Decimal("431810.54"):
        errors.append(f"total forecast outflows must be 431810.54, found {total_outflows}")
    final_cash = _decimal(cashflow[-1].get("closing_balance"))
    if final_cash != Decimal("100786.84"):
        errors.append(f"30-day closing cash must be 100786.84, found {final_cash}")
    shortage_index = next(
        (index for index, row in enumerate(cashflow) if _decimal(row.get("closing_balance")) < 0),
        None,
    )
    if shortage_index is None or not any(
        _decimal(row.get("closing_balance")) > 0 for row in cashflow[shortage_index + 1 :]
    ):
        errors.append("cash-flow forecast must recover above zero after the temporary shortage")


def _load_json(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"invalid JSON {path.relative_to(ROOT)}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"JSON root must be an object: {path.relative_to(ROOT)}")
        return None
    return value


def _within_powerbi(path: Path) -> bool:
    try:
        path.resolve().relative_to(POWERBI_ROOT.resolve())
    except ValueError:
        return False
    return True


def _field_references(value: Any) -> Iterator[tuple[str, str, str]]:
    if isinstance(value, dict):
        for kind in ("Column", "Measure"):
            field = value.get(kind)
            if not isinstance(field, dict):
                continue
            source = field.get("Expression", {}).get("SourceRef", {}).get("Entity")
            prop = field.get("Property")
            if isinstance(source, str) and isinstance(prop, str):
                yield kind, source, prop
        for child in value.values():
            yield from _field_references(child)
    elif isinstance(value, list):
        for child in value:
            yield from _field_references(child)


def check_powerbi_project(errors: list[str]) -> None:
    pbip_path = POWERBI_ROOT / "MerchantShield.pbip"
    pbip = _load_json(pbip_path, errors)
    if pbip is None:
        return
    artifacts = pbip.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) != 1:
        errors.append("MerchantShield.pbip must declare exactly one report artifact")
        return
    report_relative = artifacts[0].get("report", {}).get("path")
    if not isinstance(report_relative, str):
        errors.append("MerchantShield.pbip report artifact is missing its path")
        return
    report_root = POWERBI_ROOT / report_relative
    if not _within_powerbi(report_root) or not report_root.is_dir():
        errors.append(f"PBIP report path is missing or escapes powerbi/: {report_relative}")
        return

    pbir = _load_json(report_root / "definition.pbir", errors)
    if pbir is None:
        return
    model_relative = pbir.get("datasetReference", {}).get("byPath", {}).get("path")
    if not isinstance(model_relative, str):
        errors.append("definition.pbir must reference a semantic model by path")
        return
    model_root = report_root / model_relative
    if not _within_powerbi(model_root) or not model_root.is_dir():
        errors.append(f"PBIR semantic-model path is missing or escapes powerbi/: {model_relative}")
        return

    _load_json(model_root / "definition.pbism", errors)
    model_document = _load_json(model_root / "model.bim", errors)
    pages_document = _load_json(report_root / "definition" / "pages" / "pages.json", errors)
    if model_document is None or pages_document is None:
        return

    tables = model_document.get("model", {}).get("tables", [])
    if not isinstance(tables, list) or not tables:
        errors.append("semantic model contains no tables")
        return
    expected_tables = {
        "Merchants",
        "Orders",
        "Payments",
        "Settlements",
        "Returns",
        "Expenses",
        "Products",
        "Inventory",
        "Daily Cashflow",
        "Product Profitability",
        "Risk Alerts",
        "Recommendations",
        "Measures",
    }
    actual_table_names = {table.get("name") for table in tables}
    if actual_table_names != expected_tables:
        errors.append(
            "semantic model table contract changed: "
            f"missing={sorted(expected_tables - actual_table_names)}, "
            f"unexpected={sorted(actual_table_names - expected_tables)}"
        )
    fields: dict[str, set[str]] = {}
    columns: dict[str, set[str]] = {}
    for table in tables:
        name = table.get("name")
        if not isinstance(name, str):
            errors.append("semantic model table is missing a name")
            continue
        if name in fields:
            errors.append(f"duplicate semantic model table: {name}")
            continue
        column_names = {item.get("name") for item in table.get("columns", []) if item.get("name")}
        measure_names = {item.get("name") for item in table.get("measures", []) if item.get("name")}
        columns[name] = column_names
        fields[name] = column_names | measure_names

        expression = "\n".join(
            line
            for partition in table.get("partitions", [])
            for line in (
                partition.get("source", {}).get("expression", [])
                if isinstance(partition.get("source", {}).get("expression", []), list)
                else [partition.get("source", {}).get("expression", "")]
            )
        )
        for source_path in re.findall(r'File\.Contents\("([^"]+\.csv)"\)', expression):
            if "\\\\" in source_path:
                errors.append(f"Power Query source path has a duplicate separator: {source_path}")
            filename = PureWindowsPath(source_path).name
            sample_path = ROOT / "sample_data" / "demo" / filename
            if not sample_path.is_file():
                errors.append(f"semantic model source is missing from sample_data/demo: {filename}")
                continue
            with sample_path.open("r", encoding="utf-8-sig", newline="") as handle:
                csv_columns = set(next(csv.reader(handle), []))
            missing = sorted(column_names - csv_columns)
            if missing:
                errors.append(
                    f"semantic table {name} contains fields absent from {filename}: {', '.join(missing)}"
                )

    relationships = model_document.get("model", {}).get("relationships", [])
    if len(relationships) != 11:
        errors.append(
            f"semantic model must contain 11 governed relationships, found {len(relationships)}"
        )
    relationship_names: set[str] = set()
    for relationship in relationships:
        name = relationship.get("name")
        if not isinstance(name, str) or name in relationship_names:
            errors.append(f"semantic model relationship name is missing or duplicated: {name}")
        else:
            relationship_names.add(name)
        for side in ("from", "to"):
            table_name = relationship.get(f"{side}Table")
            column_name = relationship.get(f"{side}Column")
            if table_name not in columns or column_name not in columns.get(table_name, set()):
                errors.append(
                    f"relationship {name} references missing {side} field: {table_name}.{column_name}"
                )

    page_order = pages_document.get("pageOrder")
    active_page = pages_document.get("activePageName")
    if not isinstance(page_order, list) or not page_order:
        errors.append("PBIR page metadata contains no page order")
        return
    expected_pages = ["pgOverview", "pgCashflow", "pgRiskActions"]
    if page_order != expected_pages:
        errors.append(f"PBIR page contract changed: expected {expected_pages}, found {page_order}")
    if active_page not in page_order:
        errors.append("PBIR active page is not present in page order")
    pages_root = report_root / "definition" / "pages"
    actual_pages = {path.name for path in pages_root.iterdir() if path.is_dir()}
    if set(page_order) != actual_pages:
        errors.append(
            "PBIR page order and page directories disagree: "
            f"order={sorted(page_order)}, directories={sorted(actual_pages)}"
        )

    visual_names: set[str] = set()
    tab_orders: set[int] = set()
    expected_slicers = {
        "pgOverview": {
            "slicerMerchantOverview": ("Merchants", "business_name", True),
            "slicerOrderDateOverview": ("Orders", "order_date", False),
        },
        "pgCashflow": {
            "slicerMerchantCashflow": ("Merchants", "business_name", True),
            "slicerForecastDateCashflow": ("Daily Cashflow", "forecast_date", False),
        },
        "pgRiskActions": {
            "slicerMerchantRisk": ("Merchants", "business_name", True),
            "slicerAlertDateRisk": ("Risk Alerts", "generated_at", False),
        },
    }
    actual_slicers: dict[str, dict[str, tuple[str, str]]] = {}
    for page_name in page_order:
        page_root = pages_root / page_name
        page = _load_json(page_root / "page.json", errors)
        if page is None:
            continue
        if page.get("name") != page_name:
            errors.append(f"page directory/name mismatch: {page_name} != {page.get('name')}")
        width = page.get("width")
        height = page.get("height")
        if not isinstance(width, (int, float)) or not isinstance(height, (int, float)):
            errors.append(f"page {page_name} must declare numeric width and height")
            continue
        visuals_root = page_root / "visuals"
        if not visuals_root.is_dir():
            errors.append(f"page {page_name} has no visuals directory")
            continue
        page_slicers: dict[str, tuple[str, str]] = {}
        for visual_root in sorted(path for path in visuals_root.iterdir() if path.is_dir()):
            visual = _load_json(visual_root / "visual.json", errors)
            if visual is None:
                continue
            visual_name = visual.get("name")
            if visual_name != visual_root.name:
                errors.append(
                    f"visual directory/name mismatch: {visual_root.name} != {visual_name}"
                )
            if visual_name in visual_names:
                errors.append(f"duplicate report visual name: {visual_name}")
            visual_names.add(visual_name)
            position = visual.get("position", {})
            required_position = ("x", "y", "width", "height", "tabOrder")
            if not all(isinstance(position.get(key), (int, float)) for key in required_position):
                errors.append(f"visual {visual_name} has an incomplete position")
            else:
                if position["width"] <= 0 or position["height"] <= 0:
                    errors.append(f"visual {visual_name} has a non-positive size")
                if position["x"] < 0 or position["y"] < 0:
                    errors.append(f"visual {visual_name} starts outside page {page_name}")
                if (
                    position["x"] + position["width"] > width
                    or position["y"] + position["height"] > height
                ):
                    errors.append(f"visual {visual_name} exceeds page {page_name} bounds")
                tab_order = int(position["tabOrder"])
                if tab_order in tab_orders:
                    errors.append(f"duplicate report tab order: {tab_order}")
                tab_orders.add(tab_order)
            for kind, table_name, field_name in _field_references(visual):
                if table_name not in fields or field_name not in fields.get(table_name, set()):
                    errors.append(
                        f"visual {visual_name} references missing {kind.lower()}: "
                        f"{table_name}.{field_name}"
                    )
            visual_config = visual.get("visual", {})
            if visual_config.get("visualType") == "slicer":
                query_state = visual_config.get("query", {}).get("queryState", {})
                if set(query_state) != {"Values"}:
                    errors.append(
                        f"classic slicer {visual_name} must use only the Values query role"
                    )
                projections = query_state.get("Values", {}).get("projections", [])
                refs = [
                    (table_name, field_name)
                    for kind, table_name, field_name in _field_references(projections)
                    if kind == "Column"
                ]
                if len(refs) != 1:
                    errors.append(
                        f"classic slicer {visual_name} must bind exactly one column, found {refs}"
                    )
                elif isinstance(visual_name, str):
                    page_slicers[visual_name] = refs[0]
                mode = (
                    visual_config.get("objects", {})
                    .get("data", [{}])[0]
                    .get("properties", {})
                    .get("mode", {})
                    .get("expr", {})
                    .get("Literal", {})
                    .get("Value")
                )
                if mode != "'Dropdown'":
                    errors.append(
                        f"classic slicer {visual_name} must use compact Dropdown mode, found {mode}"
                    )
                annotations = {
                    item.get("name"): item.get("value")
                    for item in visual.get("annotations", [])
                    if isinstance(item, dict)
                }
                if not annotations.get("MerchantShieldFilterScope"):
                    errors.append(f"classic slicer {visual_name} is missing its scope annotation")
                expected = expected_slicers.get(page_name, {}).get(visual_name)
                should_sync = bool(expected and expected[2])
                sync_group = visual_config.get("syncGroup")
                if should_sync:
                    if sync_group != {
                        "groupName": "MerchantShieldMerchant",
                        "fieldChanges": True,
                        "filterChanges": True,
                    }:
                        errors.append(
                            f"merchant slicer {visual_name} has an unexpected sync-group contract"
                        )
                elif sync_group is not None:
                    errors.append(
                        f"page-scoped date slicer {visual_name} must not join a sync group"
                    )
        actual_slicers[page_name] = page_slicers
    if len(visual_names) != 26:
        errors.append(f"PBIR report must contain 26 authored visuals, found {len(visual_names)}")
    for page_name, slicer_contract in expected_slicers.items():
        expected_bindings = {
            name: (entity, property_name)
            for name, (entity, property_name, _sync) in slicer_contract.items()
        }
        if actual_slicers.get(page_name) != expected_bindings:
            errors.append(
                f"PBIR slicer contract changed on {page_name}: "
                f"expected={expected_bindings}, found={actual_slicers.get(page_name, {})}"
            )

    required_measures = {
        "Gross Sales",
        "Cancellation Value",
        "Net Sales",
        "Refunds",
        "Contribution Profit",
        "Operating Profit",
        "Settled Cash",
        "Pending Settlement Gross",
        "Pending Settlements",
        "Refund Risk Score",
        "Cash Runway Days",
        "Forecast Closing Cash",
        "Minimum Forecast Cash",
        "Open Risk Alerts",
    }
    missing_measures = required_measures - fields.get("Measures", set())
    if missing_measures:
        errors.append(
            "semantic model is missing decision measures: " + ", ".join(sorted(missing_measures))
        )
    measure_items = next(
        (table.get("measures", []) for table in tables if table.get("name") == "Measures"), []
    )
    measure_count = len(measure_items)
    if measure_count != 26:
        errors.append(f"semantic model must contain 26 authored measures, found {measure_count}")
    measures_by_name = {measure.get("name"): measure for measure in measure_items}
    runway_expression = str(measures_by_name.get("Cash Runway Days", {}).get("expression", ""))
    for token in ("closing_balance", "DATEDIFF", "ShortageDate"):
        if token not in runway_expression:
            errors.append(f"Cash Runway Days measure is missing shortage-date logic: {token}")


def check_official_powerbi_schemas(errors: list[str]) -> None:
    try:
        import jsonschema
    except ImportError:
        errors.append("--official-schemas requires the optional jsonschema package")
        return

    candidates = [
        *POWERBI_ROOT.rglob("*.json"),
        POWERBI_ROOT / "MerchantShield.pbip",
        POWERBI_ROOT / "MerchantShield.Report" / "definition.pbir",
        POWERBI_ROOT / "MerchantShield.SemanticModel" / "definition.pbism",
    ]
    for path in sorted(set(candidates)):
        instance = _load_json(path, errors)
        if instance is None:
            continue
        schema_url = instance.get("$schema")
        if not isinstance(schema_url, str):
            continue
        try:
            request = urllib.request.Request(
                schema_url, headers={"User-Agent": "MerchantShield-Verifier/1.0"}
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                schema = json.load(response)
            jsonschema.validate(instance=instance, schema=schema)
        except Exception as exc:  # network and schema failures need the file context
            errors.append(
                f"official Power BI schema validation failed for {path.relative_to(ROOT)}: {exc}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--official-schemas",
        action="store_true",
        help="also fetch and validate against official Microsoft PBIP/PBIR schemas",
    )
    args = parser.parse_args()
    errors: list[str] = []
    check_required_paths(errors)
    check_json(errors)
    check_toml(errors)
    check_document_contract(errors)
    check_sql_contract(errors)
    check_sample_assets(errors)
    check_media_assets(errors)
    check_demo_reconciliation(errors)
    check_powerbi_project(errors)
    if args.official_schemas:
        check_official_powerbi_schemas(errors)

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    suffix = " Official Microsoft Power BI schemas also passed." if args.official_schemas else ""
    print(f"MerchantShield project assets are structurally valid.{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
