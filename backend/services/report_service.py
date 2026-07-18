"""Downloadable executive CSV and polished, font-safe PDF reports."""

from __future__ import annotations

import csv
import io
import unicodedata
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from .analytics_service import overview_report, profitability_report
from .cashflow_service import apply_cashflow_context, forecast_cashflow
from .recommendation_service import generate_recommendations, recommendations_report
from .risk_service import generate_risk_alerts, risk_alerts_report


def executive_csv(
    db: Session,
    merchant_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    channel: str | None = None,
) -> bytes:
    overview = overview_report(db, merchant_id, start_date, end_date, channel=channel)
    profitability = profitability_report(db, merchant_id, start_date, end_date, channel=channel)
    forecast = forecast_cashflow(db, merchant_id, 30, as_of_date=end_date)
    apply_cashflow_context(overview, forecast)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["MerchantShield Executive Report"])
    writer.writerow(["Merchant", overview["merchant"]["name"]])
    writer.writerow(["Generated", date.today().isoformat()])
    writer.writerow(["Coverage start", start_date.isoformat() if start_date else "All available"])
    writer.writerow(["Coverage end", end_date.isoformat() if end_date else "Latest available"])
    writer.writerow(["Channel", channel or "All channels"])
    writer.writerow([])
    writer.writerow(["Section scope", "Coverage"])
    writer.writerow(
        [
            "Profitability, settlements and order health",
            _report_scope(start_date, end_date, channel).removeprefix("Scope: "),
        ]
    )
    writer.writerow(
        [
            "Cash forecast",
            "Merchant-wide; 30 days; anchored to "
            + (end_date.isoformat() if end_date else "the latest available date")
            + "; channel filter does not apply",
        ]
    )
    writer.writerow([])
    writer.writerow(["Overview metric", "Value", "Currency/Unit"])
    for key, value in overview["kpis"].items():
        unit = _executive_unit(key)
        writer.writerow([key, value, unit])
    writer.writerow(["merchant_health_score", overview["health_score"], "out of 100"])
    currency = overview["merchant"].get("currency", "INR")
    writer.writerow(
        ["forecast_30_day_closing_balance", forecast["projected_closing_balance"], currency]
    )
    writer.writerow(["forecast_minimum_balance", forecast["minimum_balance"], currency])
    writer.writerow(["forecast_shortage_date", forecast["shortage_date"], "date"])
    writer.writerow([])
    writer.writerow(
        [
            "Product ID",
            "Product",
            "Category",
            "Gross booked revenue",
            "Discounts",
            "Cancellations",
            "Refunds",
            "Product cost",
            "Advertising",
            "Fees",
            "Delivery",
            "Contribution profit",
            "Contribution margin percent",
            "Return rate percent",
        ]
    )
    for row in profitability["products"]:
        writer.writerow(
            [
                row["product_id"],
                row["product_name"],
                row["category"],
                row["gross_revenue"],
                row["discounts"],
                row["cancellations"],
                row["refunds"],
                row["product_cost"],
                row["advertising_cost"],
                row["platform_fees"] + row["payment_fees"],
                row["delivery_cost"],
                row["contribution_profit"],
                row["contribution_margin"],
                row["return_rate"],
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def _executive_unit(key: str) -> str:
    if key == "refund_risk_score":
        return "out of 100"
    if "percent" in key or "margin" in key:
        return "percent"
    if "days" in key:
        return "days"
    return "INR"


def _report_scope(
    start_date: date | None,
    end_date: date | None,
    channel: str | None,
) -> str:
    if start_date and end_date:
        period = f"{start_date.isoformat()} to {end_date.isoformat()}"
    elif start_date:
        period = f"From {start_date.isoformat()}"
    elif end_date:
        period = f"Through {end_date.isoformat()}"
    else:
        period = "All available dates"
    return f"Scope: {period} | {channel or 'All channels'}"


def executive_pdf(
    db: Session,
    merchant_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    channel: str | None = None,
) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            KeepTogether,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise RuntimeError(
            "PDF export requires reportlab. Install the project requirements."
        ) from exc

    overview = overview_report(db, merchant_id, start_date, end_date, channel=channel)
    forecast = forecast_cashflow(db, merchant_id, 30, as_of_date=end_date)
    apply_cashflow_context(overview, forecast)
    # Ensure exports remain useful immediately after an upload, even if the user
    # has not explicitly pressed Run analysis yet.
    generate_risk_alerts(db, merchant_id)
    generate_recommendations(db, merchant_id)
    db.commit()
    risks = risk_alerts_report(db, merchant_id, status="open")
    recommendations = recommendations_report(db, merchant_id, status="open")

    navy = colors.HexColor("#062B5C")
    navy_2 = colors.HexColor("#0A3E77")
    teal = colors.HexColor("#0FA58D")
    teal_soft = colors.HexColor("#E7F7F3")
    orange = colors.HexColor("#F47A3C")
    orange_soft = colors.HexColor("#FFF0E8")
    red = colors.HexColor("#D94C4C")
    red_soft = colors.HexColor("#FDECEC")
    ink = colors.HexColor("#152238")
    muted = colors.HexColor("#617087")
    line = colors.HexColor("#DDE4EC")
    cloud = colors.HexColor("#F6F8FB")

    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="MSBrand",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=colors.white,
            spaceAfter=0,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#D7E5F5"),
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=navy,
            spaceBefore=10,
            spaceAfter=7,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSBody",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=ink,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSMuted",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=muted,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSCardLabel",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.2,
            leading=9,
            textColor=muted,
            uppercase=True,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSCardValue",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=18,
            textColor=navy,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSAlert",
            parent=styles["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=12,
            textColor=ink,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSTable",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=7.2,
            leading=9,
            textColor=ink,
        )
    )
    styles.add(
        ParagraphStyle(
            name="MSTableHead",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7,
            leading=8,
            textColor=colors.white,
        )
    )

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=12 * mm,
        bottomMargin=14 * mm,
        title=f"MerchantShield Executive Report - {overview['merchant']['name']}",
        author="MerchantShield",
        subject="Executive merchant financial-health, cash-flow, and risk review",
        creator="MerchantShield reporting service",
        keywords="merchant analytics, profitability, cash flow, settlements, refund risk",
    )
    story: list[Any] = []
    header = Table(
        [
            [
                Paragraph("MerchantShield", styles["MSBrand"]),
                Paragraph(
                    "EXECUTIVE FINANCIAL-HEALTH REPORT<br/>"
                    f"{_pdf_safe(overview['merchant']['name'])} | {date.today().strftime('%d %b %Y')}<br/>"
                    f"{_pdf_safe(_report_scope(start_date, end_date, channel))}",
                    styles["MSSubtitle"],
                ),
            ]
        ],
        colWidths=[70 * mm, 110 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 10),
                ("RIGHTPADDING", (-1, 0), (-1, 0), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 11),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
            ]
        )
    )
    story.extend([header, Spacer(1, 6 * mm)])

    selected_scope = _report_scope(start_date, end_date, channel).removeprefix("Scope: ")
    scope_note = Table(
        [
            [
                Paragraph("SELECTED-SCOPE METRICS", styles["MSCardLabel"]),
                Paragraph(_pdf_safe(selected_scope), styles["MSMuted"]),
            ],
            [
                Paragraph("MERCHANT-WIDE EVIDENCE", styles["MSCardLabel"]),
                Paragraph(
                    "Cash forecast (30 days), risk alerts and recommendations. "
                    "The forecast is anchored to "
                    + _pdf_safe(
                        end_date.isoformat() if end_date else "the latest available date"
                    )
                    + "; the channel filter does not apply to these sections.",
                    styles["MSMuted"],
                ),
            ],
        ],
        colWidths=[42 * mm, 138 * mm],
    )
    scope_note.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), cloud),
                ("BOX", (0, 0), (-1, -1), 0.5, line),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, line),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend([scope_note, Spacer(1, 4 * mm)])

    health = overview["health_score"]
    kpis = overview["kpis"]
    cards = [
        _pdf_card(Paragraph, styles, "MERCHANT HEALTH", f"{health}/100", overview["health_label"]),
        _pdf_card(
            Paragraph,
            styles,
            "CONTRIBUTION PROFIT",
            format_inr(kpis["contribution_profit"]),
            f"{kpis['net_profit_margin']:.1f}% margin",
        ),
        _pdf_card(
            Paragraph,
            styles,
            "SETTLED CASH",
            format_inr(kpis["settled_cash"]),
            "Bank-available payouts",
        ),
        _pdf_card(
            Paragraph,
            styles,
            "PENDING SETTLEMENTS",
            format_inr(kpis["pending_settlements"]),
            "Not yet available cash",
        ),
        _pdf_card(
            Paragraph,
            styles,
            "TOTAL REFUNDS",
            format_inr(kpis["total_refunds"]),
            f"Risk score {kpis['refund_risk_score']}/100",
        ),
        _pdf_card(
            Paragraph,
            styles,
            "MERCHANT-WIDE 30-DAY CASH",
            format_inr(forecast["projected_closing_balance"]),
            f"Minimum {format_inr(forecast['minimum_balance'])}",
        ),
    ]
    card_table = Table(
        [cards[:3], cards[3:]], colWidths=[60 * mm] * 3, rowHeights=[27 * mm, 27 * mm]
    )
    card_table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.5, line),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, line),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([card_table, Spacer(1, 4 * mm)])

    if forecast["shortage_date"]:
        alert_title = "Cash-shortage warning"
        alert_text = (
            f"Cash is projected to fall below zero on <b>{forecast['shortage_date'].strftime('%d %b %Y')}</b>. "
            f"The minimum forecast balance is <b>{format_inr(forecast['minimum_balance'])}</b>. "
            "Review supplier timing, discretionary advertising, and delayed payouts now."
        )
        alert_background = red_soft
        alert_accent = red
    else:
        alert_title = "30-day liquidity outlook"
        alert_text = (
            f"No shortage is projected. Closing cash is estimated at <b>{format_inr(forecast['projected_closing_balance'])}</b>, "
            f"with a minimum daily balance of <b>{format_inr(forecast['minimum_balance'])}</b>."
        )
        alert_background = teal_soft
        alert_accent = teal
    warning = Table(
        [[Paragraph(alert_title, styles["MSAlert"]), Paragraph(alert_text, styles["MSBody"])]],
        colWidths=[42 * mm, 138 * mm],
    )
    warning.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), alert_background),
                ("LINEBEFORE", (0, 0), (0, 0), 4, alert_accent),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.extend([warning, Paragraph("Merchant-wide top risk alerts", styles["MSHeading"])])

    risk_data = [
        [
            Paragraph("Score", styles["MSTableHead"]),
            Paragraph("Alert", styles["MSTableHead"]),
            Paragraph("Evidence", styles["MSTableHead"]),
            Paragraph("Review action", styles["MSTableHead"]),
        ]
    ]
    for risk in risks["items"][:5]:
        evidence = " ".join(risk["reasons"][:2])
        risk_data.append(
            [
                Paragraph(
                    f"<b>{risk['risk_score']}</b><br/>{risk['risk_level'].upper()}",
                    styles["MSTable"],
                ),
                Paragraph(_pdf_safe(risk["title"]), styles["MSTable"]),
                Paragraph(_pdf_safe(evidence), styles["MSTable"]),
                Paragraph(_pdf_safe(risk["recommended_action"]), styles["MSTable"]),
            ]
        )
    if len(risk_data) == 1:
        risk_data.append(
            [
                Paragraph("-", styles["MSTable"]),
                Paragraph("No open risk alerts", styles["MSTable"]),
                Paragraph("No current rule breach", styles["MSTable"]),
                Paragraph("Continue monitoring", styles["MSTable"]),
            ]
        )
    risk_table = Table(risk_data, colWidths=[17 * mm, 42 * mm, 62 * mm, 59 * mm], repeatRows=1)
    risk_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy_2),
                ("GRID", (0, 0), (-1, -1), 0.35, line),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cloud]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend(
        [risk_table, Paragraph("Merchant-wide recommended actions", styles["MSHeading"])]
    )

    # Three priority actions keep the executive brief to one polished A4 page;
    # the full review queue remains available in the product and CSV exports.
    for index, item in enumerate(recommendations["items"][:3], start=1):
        accent = (
            red
            if item["severity"] in {"critical", "high"}
            else orange
            if item["severity"] == "medium"
            else teal
        )
        rec = Table(
            [
                [
                    Paragraph(
                        f"{index}",
                        ParagraphStyle(
                            name=f"RecNo{index}",
                            parent=styles["MSCardValue"],
                            textColor=accent,
                            alignment=TA_LEFT,
                        ),
                    ),
                    Paragraph(
                        f"<b>{_pdf_safe(item['title'])}</b><br/>"
                        f"<font color='#617087'>{_pdf_safe(item['rationale'])}</font><br/>"
                        f"{_pdf_safe(item['action'])}",
                        styles["MSBody"],
                    ),
                    Paragraph(_pdf_safe(item["potential_impact"] or ""), styles["MSMuted"]),
                ]
            ],
            colWidths=[10 * mm, 125 * mm, 45 * mm],
        )
        rec.setStyle(
            TableStyle(
                [
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(KeepTogether(rec))

    story.extend(
        [
            Spacer(1, 5 * mm),
            Table(
                [
                    [
                        Paragraph(
                            "Responsible use: MerchantShield flags patterns for human review. It does not accuse customers of fraud, approve credit, or replace accounting, legal, or financial advice.",
                            styles["MSMuted"],
                        )
                    ]
                ],
                colWidths=[180 * mm],
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), orange_soft),
                        ("BOX", (0, 0), (-1, -1), 0.5, orange),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                ),
            ),
        ]
    )

    def _footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setStrokeColor(line)
        canvas.line(15 * mm, 10 * mm, 195 * mm, 10 * mm)
        canvas.setFillColor(muted)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(
            15 * mm, 6.5 * mm, "MerchantShield | Merchant Risk & Profitability Intelligence"
        )
        canvas.drawRightString(195 * mm, 6.5 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def _pdf_card(Paragraph: Any, styles: Any, label: str, value: str, note: str) -> Any:
    return [
        Paragraph(label, styles["MSCardLabel"]),
        Paragraph(value, styles["MSCardValue"]),
        Paragraph(note, styles["MSMuted"]),
    ]


def _pdf_safe(value: Any) -> str:
    """Escape dynamic copy and keep it safe for ReportLab's built-in fonts."""

    replacements = str.maketrans(
        {
            "₹": "INR ",
            "×": "x",
            "·": " | ",
            "–": "-",
            "—": "-",
            "‑": "-",
            "−": "-",
            "“": '"',
            "”": '"',
            "‘": "'",
            "’": "'",
            "…": "...",
            "\u00a0": " ",
        }
    )
    normalised = unicodedata.normalize("NFKD", str(value).translate(replacements))
    return escape(normalised.encode("ascii", "ignore").decode("ascii"))


def format_inr(value: float) -> str:
    """Indian grouping using ASCII `INR`, safe in every built-in PDF font."""

    numeric = float(value or 0)
    sign = "-" if numeric < 0 else ""
    integer = str(int(round(abs(numeric))))
    if len(integer) > 3:
        head, tail = integer[:-3], integer[-3:]
        groups: list[str] = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        integer = ",".join(groups + [tail])
    return f"{sign}INR {integer}"


__all__ = ["executive_csv", "executive_pdf", "format_inr"]
