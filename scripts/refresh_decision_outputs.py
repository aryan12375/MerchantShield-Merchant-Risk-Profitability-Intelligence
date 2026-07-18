"""Refresh checked-in risk and recommendation evidence from the current rule engine.

The workbook update is deliberately limited to its two decision-output worksheets.
All other OOXML parts are copied byte-for-byte, so cached formula results remain
available to Power BI and to workbook readers that do not calculate formulas.
"""

from __future__ import annotations

import csv
import re
import sys
import zipfile
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import SessionLocal, init_db  # noqa: E402
from backend.services.demo_service import DEMO_MERCHANT_ID, seed_demo_data  # noqa: E402
from backend.services.recommendation_service import recommendations_report  # noqa: E402
from backend.services.risk_service import risk_alerts_report  # noqa: E402

DEMO = ROOT / "sample_data" / "demo"
WORKBOOK = DEMO / "MerchantShield_demo_data.xlsx"

RISK_HEADERS = [
    "alert_id",
    "merchant_id",
    "entity_type",
    "entity_id",
    "risk_score",
    "risk_level",
    "title",
    "reason",
    "recommended_action",
    "status",
    "generated_at",
]
RECOMMENDATION_HEADERS = [
    "recommendation_id",
    "merchant_id",
    "severity",
    "subject",
    "recommendation",
    "potential_impact",
    "status",
    "generated_at",
]


def _anchor_date() -> date:
    with (DEMO / "merchant_metrics.csv").open(encoding="utf-8-sig", newline="") as handle:
        row = next(csv.DictReader(handle))
    return date.fromisoformat(row["last_updated"])


def _sentence(title: Any, action: Any) -> str:
    title_text = str(title or "").strip().rstrip(".")
    action_text = str(action or "").strip()
    if not title_text:
        return action_text
    if not action_text:
        return f"{title_text}."
    return f"{title_text}. {action_text}"


def _current_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    init_db("sqlite://")
    with SessionLocal() as db:
        seed_demo_data(db)
        risk_items = risk_alerts_report(db, DEMO_MERCHANT_ID)["items"]
        recommendation_items = recommendations_report(db, DEMO_MERCHANT_ID)["items"]

    anchor = _anchor_date().isoformat()
    risks = [
        {
            "alert_id": f"RA-{index:03d}",
            "merchant_id": DEMO_MERCHANT_ID,
            "entity_type": item["entity_type"],
            "entity_id": item.get("entity_id") or "",
            "risk_score": item["risk_score"],
            "risk_level": item["risk_level"],
            "title": item["title"],
            "reason": "; ".join(str(reason) for reason in item.get("reasons", [])),
            "recommended_action": item["recommended_action"],
            "status": item["status"],
            "generated_at": anchor,
        }
        for index, item in enumerate(risk_items, start=1)
    ]
    recommendations = [
        {
            "recommendation_id": f"REC-{index:03d}",
            "merchant_id": DEMO_MERCHANT_ID,
            "severity": item["severity"],
            "subject": item.get("entity_id") or str(item["entity_type"]).replace("_", " ").title(),
            "recommendation": _sentence(item.get("title"), item.get("action")),
            "potential_impact": item["potential_impact"],
            "status": item["status"],
            "generated_at": anchor,
        }
        for index, item in enumerate(recommendation_items, start=1)
    ]
    return risks, recommendations


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _cell(reference: str, value: Any, style: int, *, numeric: bool = False) -> str:
    cell_type = "n" if numeric else "str"
    return (
        f'<x:c r="{reference}" s="{style}" t="{cell_type}">'
        f"<x:v>{escape(str(value))}</x:v></x:c>"
    )


def _sheet_data(headers: list[str], rows: list[dict[str, Any]]) -> str:
    xml_rows: list[str] = []
    header_cells = "".join(
        _cell(f"{_column(index)}1", header, 4) for index, header in enumerate(headers, start=1)
    )
    xml_rows.append(
        '<x:row r="1" ht="15" hidden="0" customHeight="1">'
        f"{header_cells}</x:row>"
    )
    for row_index, row in enumerate(rows, start=2):
        cells: list[str] = []
        for column_index, header in enumerate(headers, start=1):
            numeric = header == "risk_score"
            style = 6 if header == "generated_at" else 1
            cells.append(
                _cell(
                    f"{_column(column_index)}{row_index}",
                    row.get(header, ""),
                    style,
                    numeric=numeric,
                )
            )
        xml_rows.append(
            f'<x:row r="{row_index}" ht="15" hidden="0" customHeight="1">'
            f"{''.join(cells)}</x:row>"
        )
    return f"<x:sheetData>{''.join(xml_rows)}</x:sheetData>"


def _column(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _replace_sheet(xml: bytes, headers: list[str], rows: list[dict[str, Any]]) -> bytes:
    text = xml.decode("utf-8")
    updated, replacements = re.subn(
        r"<x:sheetData>.*?</x:sheetData>",
        _sheet_data(headers, rows),
        text,
        count=1,
        flags=re.DOTALL,
    )
    if replacements != 1:
        raise RuntimeError("Could not locate workbook sheetData")
    return updated.encode("utf-8")


def _replace_table_ref(xml: bytes, last_column: str, row_count: int) -> bytes:
    text = xml.decode("utf-8")
    updated, replacements = re.subn(
        r'ref="A1:[A-Z]+\d+"',
        f'ref="A1:{last_column}{row_count + 1}"',
        text,
        count=1,
    )
    if replacements != 1:
        raise RuntimeError("Could not locate workbook table reference")
    return updated.encode("utf-8")


def _refresh_workbook(
    risk_rows: list[dict[str, Any]], recommendation_rows: list[dict[str, Any]]
) -> None:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(WORKBOOK, "r") as source:
        replacements["xl/worksheets/sheet15.xml"] = _replace_sheet(
            source.read("xl/worksheets/sheet15.xml"), RISK_HEADERS, risk_rows
        )
        replacements["xl/tables/table13.xml"] = _replace_table_ref(
            source.read("xl/tables/table13.xml"), "K", len(risk_rows)
        )
        replacements["xl/worksheets/sheet16.xml"] = _replace_sheet(
            source.read("xl/worksheets/sheet16.xml"),
            RECOMMENDATION_HEADERS,
            recommendation_rows,
        )
        replacements["xl/tables/table14.xml"] = _replace_table_ref(
            source.read("xl/tables/table14.xml"), "H", len(recommendation_rows)
        )
        entries = [
            (info, replacements.get(info.filename, source.read(info.filename)))
            for info in source.infolist()
        ]
    with NamedTemporaryFile(
        dir=WORKBOOK.parent, prefix="merchantshield-refresh-", suffix=".xlsx", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with zipfile.ZipFile(temporary_path, "w") as target:
            for info, payload in entries:
                target.writestr(info, payload)
        temporary_path.replace(WORKBOOK)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    risk_rows, recommendation_rows = _current_rows()
    _write_csv(DEMO / "risk_alerts.csv", RISK_HEADERS, risk_rows)
    _write_csv(
        DEMO / "recommendations.csv", RECOMMENDATION_HEADERS, recommendation_rows
    )
    _refresh_workbook(risk_rows, recommendation_rows)
    print(
        f"Refreshed {len(risk_rows)} risk alerts and "
        f"{len(recommendation_rows)} recommendations from the current rule engine."
    )


if __name__ == "__main__":
    main()
