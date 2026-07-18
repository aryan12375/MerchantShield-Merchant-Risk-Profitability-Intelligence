"""Validation, normalisation, and parsing regression tests."""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.validation_service import (
    UploadFormatError,
    clean_dataset,
    parse_date,
    parse_number,
    parse_tabular_file,
)


def test_orders_are_normalised_deduplicated_and_status_mapped() -> None:
    rows = [
        {
            "Order ID": "O-1",
            "Date": "17/07/2026",
            "SKU": "SKU-1",
            "Units": "2",
            "Selling Price": "1,250.50",
            "Buyer ID": "C-1",
            "Order Status": "Completed",
        },
        {
            "Order ID": "O-1",
            "Date": "17/07/2026",
            "SKU": "SKU-1",
            "Units": "2",
            "Selling Price": "1,250.50",
            "Buyer ID": "C-1",
            "Order Status": "Completed",
        },
    ]

    result = clean_dataset("orders", "orders.csv", rows)

    assert result.errors == 0
    assert result.warnings == 2
    assert result.duplicates_removed == 1
    assert len(result.rows) == 1
    assert result.rows[0]["order_date"] == date(2026, 7, 17)
    assert result.rows[0]["quantity"] == 2
    assert result.rows[0]["sale_price"] == 1250.5
    assert result.rows[0]["status"] == "delivered"
    assert result.accepted_row_numbers == {2}
    assert {issue.code for issue in result.issues} == {
        "duplicate_record",
        "missing_product_cost",
    }


def test_invalid_rows_are_rejected_with_explainable_codes() -> None:
    rows = [
        {
            "order_id": "O-2",
            "order_date": "not-a-date",
            "product_id": "SKU-2",
            "quantity": "0",
            "sale_price": "-10",
            "customer_id": "C-2",
            "status": "pending",
        }
    ]

    result = clean_dataset("orders", "orders.csv", rows)
    codes = {issue.code for issue in result.issues}

    assert result.rows == []
    assert result.accepted_row_numbers == set()
    assert {"invalid_date", "invalid_nonnegative_number", "invalid_quantity"} <= codes
    assert all(issue.message for issue in result.issues)


@pytest.mark.parametrize(
    ("dataset", "status_field", "row", "alias", "canonical"),
    [
        (
            "orders",
            "status",
            {
                "order_id": "O-S",
                "order_date": "2026-07-17",
                "product_id": "SKU-S",
                "quantity": 1,
                "sale_price": 100,
                "customer_id": "C-S",
            },
            "in progress",
            "processing",
        ),
        (
            "payments",
            "payment_status",
            {
                "payment_id": "PAY-S",
                "order_id": "O-S",
                "payment_date": "2026-07-17",
                "method": "UPI",
                "amount": 100,
            },
            "captured",
            "paid",
        ),
        (
            "settlements",
            "status",
            {
                "settlement_id": "STL-S",
                "payment_id": "PAY-S",
                "gross_amount": 100,
                "settled_amount": 90,
            },
            "hold",
            "on_hold",
        ),
        (
            "returns",
            "status",
            {
                "return_id": "RET-S",
                "order_id": "O-S",
                "return_date": "2026-07-17",
                "refund_amount": 50,
            },
            "charge back",
            "chargeback",
        ),
        (
            "expenses",
            "status",
            {
                "expense_id": "EXP-S",
                "expense_date": "2026-07-17",
                "expense_type": "advertising",
                "amount": 20,
            },
            "scheduled",
            "pending",
        ),
    ],
)
def test_dataset_status_aliases_map_only_to_canonical_values(
    dataset: str,
    status_field: str,
    row: dict[str, object],
    alias: str,
    canonical: str,
) -> None:
    row[status_field] = alias

    result = clean_dataset(dataset, f"{dataset}.csv", [row])

    assert result.errors == 0
    assert result.rows[0][status_field] == canonical


@pytest.mark.parametrize(
    ("dataset", "status_field", "row"),
    [
        (
            "orders",
            "status",
            {
                "order_id": "O-U",
                "order_date": "2026-07-17",
                "product_id": "SKU-U",
                "quantity": 1,
                "sale_price": 100,
                "customer_id": "C-U",
            },
        ),
        (
            "payments",
            "payment_status",
            {
                "payment_id": "PAY-U",
                "order_id": "O-U",
                "payment_date": "2026-07-17",
                "method": "UPI",
                "amount": 100,
            },
        ),
        (
            "settlements",
            "status",
            {
                "settlement_id": "STL-U",
                "payment_id": "PAY-U",
                "gross_amount": 100,
                "settled_amount": 90,
            },
        ),
        (
            "returns",
            "status",
            {
                "return_id": "RET-U",
                "order_id": "O-U",
                "return_date": "2026-07-17",
                "refund_amount": 50,
            },
        ),
        (
            "expenses",
            "status",
            {
                "expense_id": "EXP-U",
                "expense_date": "2026-07-17",
                "expense_type": "advertising",
                "amount": 20,
            },
        ),
    ],
)
def test_unknown_status_is_an_error_and_row_is_quarantined(
    dataset: str,
    status_field: str,
    row: dict[str, object],
) -> None:
    row[status_field] = "mystery-status"

    result = clean_dataset(dataset, f"{dataset}.csv", [row])

    assert result.rows == []
    issue = next(issue for issue in result.issues if issue.code == "unknown_status")
    assert issue.severity == "error"
    assert issue.field == status_field
    assert issue.raw_value == "mystery-status"


def test_parsers_support_common_finance_exports() -> None:
    csv_bytes = (
        b"payment_id;order_id;payment_date;method;amount;payment_status\n"
        b"P-1;O-1;2026-07-17;UPI;1250.50;success\n"
    )

    parsed = parse_tabular_file("payments.csv", csv_bytes, max_bytes=1024)

    assert parsed[0]["payment_id"] == "P-1"
    assert parse_date("17 Jul 2026") == date(2026, 7, 17)
    assert parse_number("(INR 1,250.50)") == -1250.5
    assert parse_number("₹2,499") == 2499.0


def test_parser_rejects_unsafe_or_oversized_uploads() -> None:
    with pytest.raises(UploadFormatError, match="Unsupported file type"):
        parse_tabular_file("orders.exe", b"not tabular", max_bytes=1024)
    with pytest.raises(UploadFormatError, match="upload limit"):
        parse_tabular_file("orders.csv", b"x" * 10, max_bytes=5)
