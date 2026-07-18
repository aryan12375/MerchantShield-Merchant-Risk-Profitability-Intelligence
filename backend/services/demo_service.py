"""Seed the included synthetic demo into SQLite or PostgreSQL."""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..models import Customer, Merchant, Order, Product
from .analysis_service import run_analysis
from .upload_service import DATASET_ORDER, process_upload
from .validation_service import parse_date, parse_number

DEMO_MERCHANT_ID = "M001"
DEMO_FALLBACK_AS_OF_DATE = date(2026, 7, 17)


def seed_demo_data(db: Session, force_analysis: bool = True) -> dict[str, Any]:
    """Load project-root sample CSVs once, with a small built-in fallback."""

    existing_orders = db.query(Order).filter(Order.merchant_id == DEMO_MERCHANT_ID).count()
    if existing_orders:
        return {"merchant_id": DEMO_MERCHANT_ID, "seeded": False, "reason": "already_present"}

    demo_dir = Path(__file__).resolve().parents[2] / "sample_data" / "demo"
    demo_as_of_date = _demo_as_of_date(demo_dir)
    merchant_rows = _read_csv(demo_dir / "merchants.csv")
    merchant_row = merchant_rows[0] if merchant_rows else {}
    merchant = db.get(Merchant, DEMO_MERCHANT_ID)
    if merchant is None:
        merchant = Merchant(
            id=DEMO_MERCHANT_ID,
            name=str(merchant_row.get("business_name") or "Acme Merchants"),
            currency=str(merchant_row.get("currency") or "INR"),
            opening_cash=parse_number(merchant_row.get("opening_cash_balance") or 286_400),
        )
        db.add(merchant)
        db.flush()

    # Load masters first so order lines can inherit realistic cost/category data.
    for row in _read_csv(demo_dir / "products.csv"):
        if str(row.get("merchant_id") or DEMO_MERCHANT_ID) != DEMO_MERCHANT_ID:
            continue
        product_id = str(row["product_id"])
        product = db.get(Product, product_id)
        if product is None:
            product = Product(
                id=product_id,
                merchant_id=DEMO_MERCHANT_ID,
                name=str(row.get("product_name") or product_id),
            )
            db.add(product)
        product.name = str(row.get("product_name") or product_id)
        product.category = str(row.get("category") or "Uncategorised")
        product.unit_cost = parse_number(row.get("unit_cost") or 0)
        product.delivery_cost = parse_number(row.get("delivery_cost") or 0)
    for row in _read_csv(demo_dir / "customers.csv"):
        if str(row.get("merchant_id") or DEMO_MERCHANT_ID) != DEMO_MERCHANT_ID:
            continue
        customer_id = str(row["customer_id"])
        customer = db.get(Customer, customer_id)
        if customer is None:
            customer = Customer(id=customer_id, merchant_id=DEMO_MERCHANT_ID)
            db.add(customer)
        customer.city = row.get("city") or customer.city
    db.flush()

    files: dict[str, tuple[str, bytes]] = {}
    for dataset in DATASET_ORDER:
        path = demo_dir / f"{dataset}.csv"
        if path.exists():
            files[dataset] = (path.name, path.read_bytes())
    if files:
        upload = process_upload(
            db,
            DEMO_MERCHANT_ID,
            str(merchant_row.get("business_name") or merchant.name),
            files,
            max_upload_bytes=50 * 1024 * 1024,
        )
    else:  # pragma: no cover - final project ships sample_data; protects package reuse
        upload = _seed_builtin_fallback(db, demo_as_of_date)

    merchant = db.get(Merchant, DEMO_MERCHANT_ID)
    merchant.opening_cash = parse_number(merchant_row.get("opening_cash_balance") or 286_400)
    db.commit()
    analysis = (
        run_analysis(db, DEMO_MERCHANT_ID, as_of_date=demo_as_of_date) if force_analysis else None
    )
    return {
        "merchant_id": DEMO_MERCHANT_ID,
        "seeded": True,
        "batch_id": upload.get("batch_id"),
        "rows_accepted": upload.get("rows_accepted", 0),
        "demo_as_of_date": demo_as_of_date.isoformat(),
        "analysis": analysis,
    }


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _demo_as_of_date(demo_dir: Path) -> date:
    """Read the checked-in synthetic reporting date without using wall-clock time."""

    for row in _read_csv(demo_dir / "merchant_metrics.csv"):
        if str(row.get("merchant_id") or DEMO_MERCHANT_ID) != DEMO_MERCHANT_ID:
            continue
        try:
            return parse_date(row.get("last_updated"))
        except (TypeError, ValueError):
            break
    return DEMO_FALLBACK_AS_OF_DATE


def _seed_builtin_fallback(db: Session, as_of_date: date) -> dict[str, Any]:
    today = as_of_date
    order_lines = [
        "order_id,merchant_id,order_date,product_id,quantity,sale_price,discount,customer_id,status,delivery_date,marketplace,city,device_id",
        f"DEMO-001,M001,{today - timedelta(days=12)},P-DEMO-1,2,2499,200,C-DEMO-1,delivered,{today - timedelta(days=8)},Direct,Pune,D-DEMO-1",
        f"DEMO-002,M001,{today - timedelta(days=6)},P-DEMO-2,1,1299,0,C-DEMO-2,delivered,{today - timedelta(days=3)},Direct,Delhi,D-DEMO-2",
    ]
    payment_lines = [
        "payment_id,order_id,payment_date,method,amount,payment_status,failure_reason",
        f"DPAY-001,DEMO-001,{today - timedelta(days=12)},UPI,4798,paid,",
        f"DPAY-002,DEMO-002,{today - timedelta(days=6)},Card,1299,paid,",
    ]
    settlement_lines = [
        "settlement_id,payment_id,settlement_date,gross_amount,platform_fee,payment_fee,reserve_held,settled_amount,status",
        f"DSTL-001,DPAY-001,{today - timedelta(days=9)},4798,480,96,0,4222,settled",
        f"DSTL-002,DPAY-002,{today + timedelta(days=2)},1299,130,26,0,1143,pending",
    ]
    files = {
        "orders": ("orders.csv", "\n".join(order_lines).encode()),
        "payments": ("payments.csv", "\n".join(payment_lines).encode()),
        "settlements": ("settlements.csv", "\n".join(settlement_lines).encode()),
    }
    return process_upload(db, DEMO_MERCHANT_ID, "Acme Merchants", files, 5 * 1024 * 1024)


__all__ = ["DEMO_FALLBACK_AS_OF_DATE", "DEMO_MERCHANT_ID", "seed_demo_data"]
