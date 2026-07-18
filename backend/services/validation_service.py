"""Tabular parsing, normalisation, and explainable validation."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


class UploadFormatError(ValueError):
    """Raised when an uploaded file cannot be parsed safely."""


@dataclass
class Issue:
    dataset: str
    code: str
    severity: str
    message: str
    row_number: int | None = None
    field: str | None = None
    raw_value: str | None = None


@dataclass
class CleanResult:
    dataset: str
    filename: str
    raw_rows: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    accepted_row_numbers: set[int] = field(default_factory=set)
    issues: list[Issue] = field(default_factory=list)
    duplicates_removed: int = 0

    @property
    def errors(self) -> int:
        return sum(issue.severity == "error" for issue in self.issues)

    @property
    def warnings(self) -> int:
        return sum(issue.severity == "warning" for issue in self.issues)


DATASET_CONFIG: dict[str, dict[str, Any]] = {
    "orders": {
        "required": {
            "order_id",
            "order_date",
            "product_id",
            "quantity",
            "sale_price",
            "customer_id",
            "status",
        },
        "key": ("order_id", "product_id"),
        "dates": {"order_date", "delivery_date"},
        "numbers": {"sale_price", "discount", "product_cost", "delivery_cost"},
        "integers": {"quantity"},
    },
    "payments": {
        "required": {
            "payment_id",
            "order_id",
            "payment_date",
            "method",
            "amount",
            "payment_status",
        },
        "key": ("payment_id",),
        "dates": {"payment_date"},
        "numbers": {"amount"},
        "integers": set(),
    },
    "settlements": {
        "required": {"settlement_id", "payment_id", "gross_amount", "settled_amount", "status"},
        "key": ("settlement_id",),
        "dates": {"settlement_date", "scheduled_date"},
        "numbers": {
            "gross_amount",
            "platform_fee",
            "payment_fee",
            "reserve_held",
            "settled_amount",
        },
        "integers": set(),
    },
    "returns": {
        "required": {"return_id", "order_id", "return_date", "refund_amount", "status"},
        "key": ("return_id",),
        "dates": {"return_date"},
        "numbers": {"refund_amount"},
        "integers": set(),
    },
    "expenses": {
        "required": {"expense_id", "expense_date", "expense_type", "amount"},
        "key": ("expense_id",),
        "dates": {"expense_date", "due_date"},
        "numbers": {"amount"},
        "integers": set(),
    },
    "inventory": {
        "required": {"inventory_id", "product_id", "snapshot_date", "closing_stock"},
        "key": ("inventory_id",),
        "dates": {"snapshot_date"},
        "numbers": set(),
        "integers": {
            "opening_stock",
            "purchases",
            "sold_units",
            "returned_units",
            "closing_stock",
            "reorder_point",
        },
    },
}


ALIASES: dict[str, dict[str, str]] = {
    "orders": {
        "id": "order_id",
        "date": "order_date",
        "sku": "product_id",
        "units": "quantity",
        "selling_price": "sale_price",
        "unit_price": "sale_price",
        "price": "sale_price",
        "discount_amount": "discount",
        "buyer_id": "customer_id",
        "order_status": "status",
        "channel": "marketplace",
        "product_name": "product_name",
        "unit_cost": "product_cost",
        "cost_price": "product_cost",
        "shipping_cost": "delivery_cost",
    },
    "payments": {
        "id": "payment_id",
        "date": "payment_date",
        "status": "payment_status",
        "transaction_id": "payment_id",
        "payment_method": "method",
        "paid_amount": "amount",
    },
    "settlements": {
        "id": "settlement_id",
        "expected_date": "scheduled_date",
        "settled_date": "settlement_date",
        "fee": "platform_fee",
        "fees": "platform_fee",
        "net_amount": "settled_amount",
        "reserve": "reserve_held",
        "reserve_amount": "reserve_held",
        "payment_gateway_fee": "payment_fee",
    },
    "returns": {
        "id": "return_id",
        "date": "return_date",
        "amount": "refund_amount",
        "refund_id": "return_id",
        "return_reason": "reason",
        "refund_status": "status",
    },
    "expenses": {
        "id": "expense_id",
        "date": "expense_date",
        "type": "expense_type",
        "category": "expense_type",
        "expense_amount": "amount",
        "payment_status": "status",
    },
    "inventory": {
        "id": "inventory_id",
        "date": "snapshot_date",
        "stock_on_hand": "closing_stock",
        "current_stock": "closing_stock",
        "units_sold": "sold_units",
        "units_returned": "returned_units",
    },
}


STATUS_MAPS: dict[str, dict[str, str]] = {
    "orders": {
        "new": "pending",
        "placed": "pending",
        "open": "pending",
        "in_progress": "processing",
        "complete": "delivered",
        "completed": "delivered",
        "success": "delivered",
        "fulfilled": "delivered",
        "canceled": "cancelled",
        "cancel": "cancelled",
        "return": "returned",
    },
    "payments": {
        "captured": "paid",
        "success": "paid",
        "successful": "paid",
        "complete": "paid",
        "completed": "paid",
        "declined": "failed",
        "failure": "failed",
        "processing": "pending",
        "authorised": "pending",
        "authorized": "pending",
        "refund": "refunded",
        "partial_refund": "partially_refunded",
    },
    "settlements": {
        "paid": "settled",
        "complete": "settled",
        "completed": "settled",
        "success": "settled",
        "processing": "pending",
        "hold": "on_hold",
        "held": "on_hold",
        "late": "delayed",
        "partially_settled": "partial",
    },
    "returns": {
        "complete": "refunded",
        "completed": "refunded",
        "paid": "refunded",
        "success": "approved",
        "processing": "pending",
        "declined": "rejected",
        "charge_back": "chargeback",
        "dispute": "chargeback",
        "lost_dispute": "chargeback",
    },
    "expenses": {"complete": "paid", "completed": "paid", "due": "pending", "scheduled": "pending"},
}


# Only these canonical values can enter the relational model through an upload.
# Aliases above are mapped first; an unrecognised value is an error and its row
# remains in the immutable raw audit while being excluded from clean tables.
ALLOWED_STATUSES: dict[str, frozenset[str]] = {
    "orders": frozenset(
        {"pending", "processing", "confirmed", "shipped", "delivered", "cancelled", "returned"}
    ),
    "payments": frozenset(
        {"pending", "paid", "failed", "refunded", "partially_refunded", "cancelled"}
    ),
    "settlements": frozenset({"pending", "settled", "delayed", "on_hold", "partial", "exception"}),
    "returns": frozenset(
        {"requested", "pending", "approved", "processed", "rejected", "refunded", "chargeback"}
    ),
    "expenses": frozenset({"planned", "pending", "paid", "cancelled"}),
}


def normalise_header(value: str) -> str:
    value = value.strip().lower().replace("%", " percent ")
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def parse_tabular_file(filename: str, content: bytes, max_bytes: int) -> list[dict[str, Any]]:
    if not filename:
        raise UploadFormatError("Every upload must include a filename.")
    if len(content) > max_bytes:
        raise UploadFormatError(
            f"{filename} exceeds the {max_bytes // (1024 * 1024)} MB upload limit."
        )
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix == "csv":
        return _parse_csv(content)
    if suffix in {"xlsx", "xlsm"}:
        return _parse_xlsx(content)
    raise UploadFormatError(f"Unsupported file type for {filename}. Upload CSV or XLSX.")


def _parse_csv(content: bytes) -> list[dict[str, Any]]:
    text: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise UploadFormatError("CSV encoding could not be read. Use UTF-8.")
    if not text.strip():
        return []
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise UploadFormatError("The file has no header row.")
    return [dict(row) for row in reader]


def _parse_xlsx(content: bytes) -> list[dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise UploadFormatError(
            "XLSX support requires openpyxl; use CSV or install the project requirements."
        ) from exc
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        worksheet = workbook.active
        values = worksheet.iter_rows(values_only=True)
        headers = next(values, None)
        if not headers:
            return []
        return [
            {str(headers[index]): value for index, value in enumerate(row) if index < len(headers)}
            for row in values
        ]
    except Exception as exc:
        raise UploadFormatError("The XLSX workbook could not be read.") from exc


def clean_dataset(dataset: str, filename: str, raw_rows: Iterable[dict[str, Any]]) -> CleanResult:
    if dataset not in DATASET_CONFIG:
        raise ValueError(f"Unknown dataset: {dataset}")
    result = CleanResult(dataset=dataset, filename=filename, raw_rows=list(raw_rows))
    config = DATASET_CONFIG[dataset]
    aliases = ALIASES.get(dataset, {})

    normalised: list[tuple[int, dict[str, Any]]] = []
    header_set: set[str] = set()
    for row_number, raw in enumerate(result.raw_rows, start=2):
        row: dict[str, Any] = {}
        for key, value in raw.items():
            if key is None:
                continue
            normalised_key = normalise_header(str(key))
            canonical_key = aliases.get(normalised_key, normalised_key)
            row[canonical_key] = value.strip() if isinstance(value, str) else value
            header_set.add(canonical_key)
        if any(value not in (None, "") for value in row.values()):
            normalised.append((row_number, row))

    missing_columns = sorted(config["required"] - header_set)
    if missing_columns:
        result.issues.append(
            Issue(
                dataset=dataset,
                code="missing_required_columns",
                severity="error",
                message=f"Missing required columns: {', '.join(missing_columns)}.",
            )
        )
        return result

    seen: set[tuple[str, ...]] = set()
    for row_number, row in normalised:
        missing_values = sorted(field for field in config["required"] if _blank(row.get(field)))
        if missing_values:
            result.issues.append(
                Issue(
                    dataset=dataset,
                    row_number=row_number,
                    field=missing_values[0],
                    code="missing_required_value",
                    severity="error",
                    message=f"Required values are missing: {', '.join(missing_values)}.",
                )
            )
            continue

        key = tuple(str(row.get(field, "")).strip() for field in config["key"])
        if key in seen:
            result.duplicates_removed += 1
            result.issues.append(
                Issue(
                    dataset=dataset,
                    row_number=row_number,
                    code="duplicate_record",
                    severity="warning",
                    message=f"Duplicate {dataset} record removed for key {' / '.join(key)}.",
                )
            )
            continue
        seen.add(key)

        clean = dict(row)
        missing_product_cost = dataset == "orders" and _blank(clean.get("product_cost"))
        row_errors = False
        for field_name in config["dates"]:
            if _blank(clean.get(field_name)):
                clean[field_name] = None
                continue
            try:
                clean[field_name] = parse_date(clean[field_name])
            except ValueError:
                result.issues.append(
                    Issue(
                        dataset=dataset,
                        row_number=row_number,
                        field=field_name,
                        code="invalid_date",
                        severity="error",
                        message=f"{field_name} is not a recognised date.",
                        raw_value=str(clean.get(field_name)),
                    )
                )
                row_errors = True

        for field_name in config["numbers"]:
            if _blank(clean.get(field_name)):
                clean[field_name] = 0.0
                continue
            try:
                clean[field_name] = parse_number(clean[field_name])
                if clean[field_name] < 0:
                    raise ValueError
            except (TypeError, ValueError):
                result.issues.append(
                    Issue(
                        dataset=dataset,
                        row_number=row_number,
                        field=field_name,
                        code="invalid_nonnegative_number",
                        severity="error",
                        message=f"{field_name} must be a non-negative number.",
                        raw_value=str(clean.get(field_name)),
                    )
                )
                row_errors = True

        for field_name in config["integers"]:
            if _blank(clean.get(field_name)):
                clean[field_name] = 0
                continue
            try:
                number = parse_number(clean[field_name])
                if number < 0 or not float(number).is_integer():
                    raise ValueError
                clean[field_name] = int(number)
            except (TypeError, ValueError):
                result.issues.append(
                    Issue(
                        dataset=dataset,
                        row_number=row_number,
                        field=field_name,
                        code="invalid_nonnegative_integer",
                        severity="error",
                        message=f"{field_name} must be a non-negative whole number.",
                        raw_value=str(clean.get(field_name)),
                    )
                )
                row_errors = True

        if dataset == "orders" and clean.get("quantity", 0) <= 0:
            result.issues.append(
                Issue(
                    dataset=dataset,
                    row_number=row_number,
                    field="quantity",
                    code="invalid_quantity",
                    severity="error",
                    message="quantity must be greater than zero.",
                    raw_value=str(clean.get("quantity")),
                )
            )
            row_errors = True

        if missing_product_cost:
            result.issues.append(
                Issue(
                    dataset=dataset,
                    row_number=row_number,
                    field="product_cost",
                    code="missing_product_cost",
                    severity="warning",
                    message=(
                        "product_cost is missing; MerchantShield will use an existing product-master cost "
                        "when available, otherwise the line remains costed at zero until corrected."
                    ),
                )
            )

        status_field = "payment_status" if dataset == "payments" else "status"
        if status_field in clean and not _blank(clean.get(status_field)):
            raw_status = str(clean[status_field]).strip()
            status = raw_status.lower().replace(" ", "_").replace("-", "_")
            canonical_status = STATUS_MAPS.get(dataset, {}).get(status, status)
            clean[status_field] = canonical_status
            allowed = ALLOWED_STATUSES.get(dataset)
            if allowed is not None and canonical_status not in allowed:
                result.issues.append(
                    Issue(
                        dataset=dataset,
                        row_number=row_number,
                        field=status_field,
                        code="unknown_status",
                        severity="error",
                        message=(
                            f"{status_field} must resolve to one of: {', '.join(sorted(allowed))}."
                        ),
                        raw_value=raw_status,
                    )
                )
                row_errors = True

        if not row_errors:
            clean["__row_number__"] = row_number
            result.rows.append(clean)
            result.accepted_row_numbers.add(row_number)

    if not normalised and not result.issues:
        result.issues.append(
            Issue(
                dataset=dataset,
                code="empty_dataset",
                severity="error",
                message="The uploaded file contains no data rows.",
            )
        )
    return result


def parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        raise ValueError("empty date")
    # ISO timestamps and common spreadsheet exports.
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"invalid date: {text}")


def parse_number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("boolean is not numeric")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(",", "")
    text = re.sub(r"(?:INR|Rs\.?|₹|\$|€|£)\s*", "", text, flags=re.IGNORECASE)
    value_as_float = float(text)
    return -value_as_float if negative else value_as_float


def raw_json_safe(row: dict[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, (date, datetime)):
            safe[str(key)] = value.isoformat()
        elif value is None or isinstance(value, (str, int, float, bool)):
            safe[str(key)] = value
        else:
            safe[str(key)] = str(value)
    return safe


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


__all__ = [
    "CleanResult",
    "ALLOWED_STATUSES",
    "DATASET_CONFIG",
    "Issue",
    "UploadFormatError",
    "clean_dataset",
    "parse_date",
    "parse_number",
    "parse_tabular_file",
    "raw_json_safe",
]
