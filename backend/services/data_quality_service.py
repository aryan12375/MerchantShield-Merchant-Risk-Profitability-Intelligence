"""Truthful latest-batch data-quality evidence and CSV export."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from typing import Any

from sqlalchemy.orm import Session

from ..models import Product, RawUploadRecord, UploadBatch, ValidationIssue

MATCH_CODES = {
    "payment_without_order",
    "settlement_without_payment",
    "return_without_order",
    "inventory_without_product",
    "expense_product_not_found",
    "cross_merchant_id_collision",
}
REQUIRED_CODES = {"missing_required_field", "blank_required_field"}


def _selected_batches(
    db: Session, merchant_id: str, batch_id: str | None
) -> list[UploadBatch]:
    query = db.query(UploadBatch).filter(UploadBatch.merchant_id == merchant_id)
    if batch_id:
        query = query.filter(UploadBatch.id == batch_id)
        return query.order_by(UploadBatch.created_at.desc()).all()
    latest = query.order_by(UploadBatch.created_at.desc()).first()
    return [latest] if latest is not None else []


def _is_resolved_product_cost(
    db: Session,
    issue: ValidationIssue,
    raw_by_key: dict[tuple[str, str, int], RawUploadRecord],
) -> bool:
    if issue.code != "missing_product_cost" or issue.row_number is None:
        return False
    raw = raw_by_key.get((issue.batch_id, issue.dataset, issue.row_number))
    product_id = str((raw.payload if raw else {}).get("product_id") or "").strip()
    product = db.get(Product, product_id) if product_id else None
    return bool(product is not None and float(product.unit_cost or 0) > 0)


def _percentage(numerator: float, denominator: float) -> float:
    return round(numerator / denominator * 100, 1) if denominator else 100.0


def data_quality_report(
    db: Session, merchant_id: str, batch_id: str | None = None
) -> dict[str, Any]:
    batches = _selected_batches(db, merchant_id, batch_id)
    batch_ids = [batch.id for batch in batches]
    raw_rows = (
        db.query(RawUploadRecord)
        .filter(RawUploadRecord.batch_id.in_(batch_ids))
        .order_by(RawUploadRecord.dataset.asc(), RawUploadRecord.row_number.asc())
        .all()
        if batch_ids
        else []
    )
    all_issues = (
        db.query(ValidationIssue)
        .filter(ValidationIssue.batch_id.in_(batch_ids))
        .order_by(ValidationIssue.created_at.desc(), ValidationIssue.id.asc())
        .all()
        if batch_ids
        else []
    )
    raw_by_key = {(row.batch_id, row.dataset, row.row_number): row for row in raw_rows}
    resolved_ids = {
        issue.id
        for issue in all_issues
        if _is_resolved_product_cost(db, issue, raw_by_key)
    }
    issues = [issue for issue in all_issues if issue.id not in resolved_ids]

    rows_received = sum(batch.rows_received for batch in batches)
    rows_accepted = sum(batch.rows_accepted for batch in batches)
    rows_rejected = sum(batch.rows_rejected for batch in batches)
    duplicates = sum(batch.duplicates_removed for batch in batches)
    errors = sum(issue.severity == "error" for issue in issues)
    warnings = sum(issue.severity == "warning" for issue in issues)
    accepted_pct = _percentage(rows_accepted, rows_received)
    warning_rate = warnings / rows_received * 100 if rows_received else 0
    health_score = max(0.0, round(accepted_pct - min(warning_rate, 20.0) * 0.5, 1))

    by_dataset: dict[str, list[RawUploadRecord]] = defaultdict(list)
    for row in raw_rows:
        by_dataset[row.dataset].append(row)
    issues_by_dataset: dict[str, list[ValidationIssue]] = defaultdict(list)
    for issue in issues:
        issues_by_dataset[issue.dataset].append(issue)
    manifest_datasets = {
        dataset for batch in batches for dataset in (batch.file_manifest or {}).keys()
    }
    datasets = sorted(manifest_datasets | set(by_dataset))
    sources: list[dict[str, Any]] = []
    for dataset in datasets:
        records = by_dataset[dataset]
        dataset_issues = issues_by_dataset[dataset]
        received = len(records)
        accepted = sum(bool(row.accepted) for row in records)
        issue_count = len(dataset_issues)
        error_count = sum(issue.severity == "error" for issue in dataset_issues)
        warning_count = issue_count - error_count
        sources.append(
            {
                "source": dataset.title(),
                "dataset": dataset,
                "rows": received,
                "accepted": accepted,
                "complete": _percentage(accepted, received),
                "matched": _percentage(
                    received
                    - len(
                        {
                            issue.row_number
                            for issue in dataset_issues
                            if issue.code in MATCH_CODES and issue.row_number is not None
                        }
                    ),
                    received,
                ),
                "issues": issue_count,
                "errors": error_count,
                "warnings": warning_count,
                "status": (
                    "needs_correction"
                    if error_count
                    else "validated_with_warnings"
                    if warning_count
                    else "validated"
                ),
            }
        )

    affected_required = {
        (issue.batch_id, issue.dataset, issue.row_number)
        for issue in issues
        if issue.code in REQUIRED_CODES and issue.row_number is not None
    }
    affected_matches = {
        (issue.batch_id, issue.dataset, issue.row_number)
        for issue in issues
        if issue.code in MATCH_CODES and issue.row_number is not None
    }
    date_candidates = 0
    dates_present = 0
    for raw in raw_rows:
        date_values = [
            value
            for key, value in (raw.payload or {}).items()
            if str(key).lower().endswith("_date")
        ]
        if date_values:
            date_candidates += 1
            dates_present += any(value not in (None, "") for value in date_values)
    checks = [
        {"name": "Schema validation", "score": accepted_pct},
        {
            "name": "Required fields",
            "score": _percentage(rows_received - len(affected_required), rows_received),
        },
        {
            "name": "Duplicate control",
            "score": _percentage(rows_received - duplicates, rows_received),
        },
        {
            "name": "Cross-file matching",
            "score": _percentage(rows_received - len(affected_matches), rows_received),
        },
        {"name": "Date coverage", "score": _percentage(dates_present, date_candidates)},
    ]

    return {
        "summary": {
            "batches": len(batches),
            "rows_received": rows_received,
            "rows_accepted": rows_accepted,
            "rows_rejected": rows_rejected,
            "duplicates_removed": duplicates,
            "errors": errors,
            "warnings": warnings,
            "open_issues": len(issues),
            "resolved_warnings": len(resolved_ids),
            "accepted_percent": accepted_pct,
            "health_score": health_score,
            "health_label": (
                "Excellent data health"
                if health_score >= 95
                else "Good data health"
                if health_score >= 85
                else "Needs review"
            ),
        },
        "batches": [
            {
                "batch_id": batch.id,
                "status": batch.status,
                "rows_received": batch.rows_received,
                "rows_accepted": batch.rows_accepted,
                "rows_rejected": batch.rows_rejected,
                "duplicates_removed": batch.duplicates_removed,
                "file_manifest": batch.file_manifest or {},
                "created_at": batch.created_at,
                "completed_at": batch.completed_at,
            }
            for batch in batches
        ],
        "sources": sources,
        "checks": checks,
        "issues": [
            {
                "id": issue.id,
                "batch_id": issue.batch_id,
                "dataset": issue.dataset,
                "row_number": issue.row_number,
                "field": issue.field,
                "code": issue.code,
                "severity": issue.severity,
                "message": issue.message,
                "raw_value": issue.raw_value,
                "created_at": issue.created_at,
            }
            for issue in issues
        ],
    }


def data_quality_csv(db: Session, merchant_id: str, batch_id: str | None = None) -> bytes:
    report = data_quality_report(db, merchant_id, batch_id)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["MerchantShield Data Quality Issue Report"])
    writer.writerow(["Merchant", merchant_id])
    writer.writerow(["Scope", "Latest upload batch" if not batch_id else batch_id])
    writer.writerow(["Open issues", report["summary"]["open_issues"]])
    writer.writerow([])
    writer.writerow(
        ["batch_id", "dataset", "row_number", "field", "code", "severity", "message", "raw_value"]
    )
    for issue in report["issues"]:
        writer.writerow(
            [
                issue["batch_id"],
                issue["dataset"],
                issue["row_number"],
                issue["field"],
                issue["code"],
                issue["severity"],
                issue["message"],
                issue["raw_value"],
            ]
        )
    return output.getvalue().encode("utf-8-sig")


__all__ = ["data_quality_csv", "data_quality_report"]
