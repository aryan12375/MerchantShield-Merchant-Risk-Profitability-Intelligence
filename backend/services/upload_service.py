"""Auditable upload orchestration and clean relational persistence."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    Customer,
    Expense,
    Inventory,
    Merchant,
    Order,
    OrderItem,
    Payment,
    Product,
    RawUploadRecord,
    ReturnRecord,
    Settlement,
    UploadBatch,
    ValidationIssue,
    new_id,
    utcnow,
)
from .validation_service import (
    CleanResult,
    Issue,
    UploadFormatError,
    clean_dataset,
    parse_tabular_file,
    raw_json_safe,
)

DATASET_ORDER = ("orders", "payments", "settlements", "returns", "expenses", "inventory")


def process_upload(
    db: Session,
    merchant_id: str,
    merchant_name: str | None,
    files: dict[str, tuple[str, bytes]],
    max_upload_bytes: int,
) -> dict[str, Any]:
    """Validate files, preserve raw rows, and upsert only valid clean records."""

    merchant_id = merchant_id.strip()
    if not merchant_id:
        raise ValueError("merchant_id is required")
    if not files:
        raise ValueError("Upload at least one supported dataset.")

    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        merchant = Merchant(
            id=merchant_id,
            name=(merchant_name or merchant_id).strip(),
            currency="INR",
            opening_cash=0,
        )
        db.add(merchant)
    elif merchant_name and merchant_name.strip():
        merchant.name = merchant_name.strip()
    db.flush()

    batch = UploadBatch(
        id=new_id("BATCH"), merchant_id=merchant_id, status="processing", file_manifest={}
    )
    db.add(batch)
    db.flush()

    results: dict[str, CleanResult] = {}
    manifest: dict[str, Any] = {}
    for dataset in DATASET_ORDER:
        file_info = files.get(dataset)
        if not file_info:
            continue
        filename, content = file_info
        try:
            raw_rows = parse_tabular_file(filename, content, max_upload_bytes)
            result = clean_dataset(dataset, filename, raw_rows)
        except UploadFormatError as exc:
            result = CleanResult(dataset=dataset, filename=filename)
            result.issues.append(
                Issue(
                    dataset=dataset,
                    code="unreadable_file",
                    severity="error",
                    message=str(exc),
                )
            )
        results[dataset] = result
        manifest[dataset] = {"filename": filename, "bytes": len(content)}

    _cross_validate(db, merchant_id, results)
    _persist_clean_rows(db, merchant_id, results)
    _resolve_product_master_cost_warnings(db, merchant_id, results)
    _persist_audit(db, batch.id, results)

    rows_received = sum(len(result.raw_rows) for result in results.values())
    rows_accepted = sum(len(result.rows) for result in results.values())
    duplicates = sum(result.duplicates_removed for result in results.values())
    rows_rejected = max(rows_received - rows_accepted, 0)
    warnings = sum(result.warnings for result in results.values())
    errors = sum(result.errors for result in results.values())
    for name, result in results.items():
        manifest[name].update(
            {
                "rows_received": len(result.raw_rows),
                "rows_accepted": len(result.rows),
                "rows_rejected": max(len(result.raw_rows) - len(result.rows), 0),
                "duplicates_removed": result.duplicates_removed,
                "warnings": result.warnings,
                "errors": result.errors,
            }
        )

    if rows_accepted == 0 and errors:
        status = "rejected"
    elif warnings or errors or rows_rejected:
        status = "validated_with_warnings"
    else:
        status = "validated"

    batch.status = status
    batch.rows_received = rows_received
    batch.rows_accepted = rows_accepted
    batch.rows_rejected = rows_rejected
    batch.duplicates_removed = duplicates
    batch.file_manifest = manifest
    batch.completed_at = utcnow()
    db.commit()

    return {
        "batch_id": batch.id,
        "merchant_id": merchant_id,
        "status": status,
        "rows_received": rows_received,
        "rows_accepted": rows_accepted,
        "rows_rejected": rows_rejected,
        "duplicates_removed": duplicates,
        "warnings": warnings,
        "errors": errors,
        "datasets": {
            name: {
                "filename": result.filename,
                "rows_received": len(result.raw_rows),
                "rows_accepted": len(result.rows),
                "rows_rejected": max(len(result.raw_rows) - len(result.rows), 0),
                "duplicates_removed": result.duplicates_removed,
                "warnings": result.warnings,
                "errors": result.errors,
            }
            for name, result in results.items()
        },
    }


def _resolve_product_master_cost_warnings(
    db: Session, merchant_id: str, results: dict[str, CleanResult]
) -> None:
    """Drop warnings whose missing line cost is safely supplied by the product master."""

    orders = results.get("orders")
    if orders is None:
        return
    raw_by_row = {
        index: row for index, row in enumerate(orders.raw_rows, start=2)
    }
    kept: list[Issue] = []
    for issue in orders.issues:
        if issue.code != "missing_product_cost" or issue.row_number is None:
            kept.append(issue)
            continue
        product_id = str(raw_by_row.get(issue.row_number, {}).get("product_id") or "").strip()
        product = db.get(Product, product_id) if product_id else None
        if product is None or product.merchant_id != merchant_id or float(product.unit_cost or 0) <= 0:
            kept.append(issue)
    orders.issues = kept


def _cross_validate(db: Session, merchant_id: str, results: dict[str, CleanResult]) -> None:
    _reject_cross_merchant_id_collisions(db, merchant_id, results)

    uploaded_order_ids = {
        str(row["order_id"]) for row in results.get("orders", CleanResult("orders", "")).rows
    }
    existing_order_ids = {
        value for (value,) in db.query(Order.id).filter(Order.merchant_id == merchant_id).all()
    }
    valid_order_ids = uploaded_order_ids | existing_order_ids

    payments = results.get("payments")
    if payments:
        _drop_orphans(
            payments,
            "order_id",
            valid_order_ids,
            "payment_without_order",
            "Payment references no known order.",
        )

    uploaded_payment_ids = {str(row["payment_id"]) for row in payments.rows} if payments else set()
    existing_payment_ids = {
        payment_id
        for (payment_id,) in (
            db.query(Payment.id)
            .join(Order, Payment.order_id == Order.id)
            .filter(Order.merchant_id == merchant_id)
            .all()
        )
    }
    valid_payment_ids = uploaded_payment_ids | existing_payment_ids

    settlements = results.get("settlements")
    if settlements:
        _drop_orphans(
            settlements,
            "payment_id",
            valid_payment_ids,
            "settlement_without_payment",
            "Settlement references no known payment.",
        )
        for row in settlements.rows:
            if row.get("status") == "settled" and row.get("settlement_date") is None:
                _add_row_issue(
                    settlements,
                    row,
                    "settlement_date",
                    "settled_date_missing",
                    "warning",
                    "A settled record has no settlement date; delay metrics will exclude it.",
                )

    returns = results.get("returns")
    if returns:
        _drop_orphans(
            returns,
            "order_id",
            valid_order_ids,
            "return_without_order",
            "Return references no known order.",
        )

        uploaded_order_amounts: dict[str, float] = defaultdict(float)
        for row in results.get("orders", CleanResult("orders", "")).rows:
            uploaded_order_amounts[str(row["order_id"])] += float(row.get("quantity", 0)) * float(
                row.get("sale_price", 0)
            ) - float(row.get("discount", 0))
        for row in returns.rows:
            order_id = str(row["order_id"])
            order_amount = uploaded_order_amounts.get(order_id)
            if order_amount is None:
                existing_order = db.get(Order, order_id)
                order_amount = (
                    float(existing_order.gross_amount) - float(existing_order.discount_amount)
                    if existing_order
                    else None
                )
            if (
                order_amount is not None
                and float(row.get("refund_amount", 0)) > order_amount + 0.01
            ):
                _add_row_issue(
                    returns,
                    row,
                    "refund_amount",
                    "refund_exceeds_order",
                    "warning",
                    f"Refund {float(row['refund_amount']):.2f} exceeds order value {order_amount:.2f}; manual review required.",
                )

    uploaded_products = {
        str(row["product_id"]) for row in results.get("orders", CleanResult("orders", "")).rows
    }
    existing_products = {
        value for (value,) in db.query(Product.id).filter(Product.merchant_id == merchant_id).all()
    }
    valid_products = uploaded_products | existing_products
    inventory = results.get("inventory")
    if inventory:
        _drop_orphans(
            inventory,
            "product_id",
            valid_products,
            "inventory_without_product",
            "Inventory references no known product. Include that product in orders first.",
        )

    expenses = results.get("expenses")
    if expenses:
        for row in expenses.rows:
            product_id = str(row.get("product_id") or "").strip()
            if product_id and product_id not in valid_products:
                _add_row_issue(
                    expenses,
                    row,
                    "product_id",
                    "expense_product_not_found",
                    "warning",
                    "The product could not be matched; the expense will remain merchant-level.",
                )
                row["product_id"] = None


def _reject_cross_merchant_id_collisions(
    db: Session,
    merchant_id: str,
    results: dict[str, CleanResult],
) -> None:
    """Reject global source-ID collisions before any upsert can cross tenant boundaries.

    The MVP keeps source identifiers as relational primary keys. They may be
    reused within the same merchant for idempotent uploads, but an identifier
    already owned by another merchant is never updated or re-attached.
    """

    orders = results.get("orders")
    if orders:
        kept: list[dict[str, Any]] = []
        for row in orders.rows:
            collisions: list[tuple[str, str]] = []
            existing_order = db.get(Order, str(row["order_id"]))
            if existing_order is not None and existing_order.merchant_id != merchant_id:
                collisions.append(("order_id", str(row["order_id"])))
            existing_product = db.get(Product, str(row["product_id"]))
            if existing_product is not None and existing_product.merchant_id != merchant_id:
                collisions.append(("product_id", str(row["product_id"])))
            existing_customer = db.get(Customer, str(row["customer_id"]))
            if existing_customer is not None and existing_customer.merchant_id != merchant_id:
                collisions.append(("customer_id", str(row["customer_id"])))
            declared_merchant = str(row.get("merchant_id") or "").strip()
            if declared_merchant and declared_merchant != merchant_id:
                collisions.append(("merchant_id", declared_merchant))
            if collisions:
                for field_name, value in collisions:
                    _add_row_issue(
                        orders,
                        row,
                        field_name,
                        "cross_merchant_id_collision",
                        "error",
                        (
                            f"{field_name} '{value}' belongs to or declares another merchant; "
                            "source IDs must be unique to the selected merchant."
                        ),
                    )
                orders.accepted_row_numbers.discard(int(row["__row_number__"]))
            else:
                kept.append(row)
        orders.rows = kept

    entity_specs = (
        ("payments", "payment_id", Payment),
        ("settlements", "settlement_id", Settlement),
        ("returns", "return_id", ReturnRecord),
        ("expenses", "expense_id", Expense),
        ("inventory", "inventory_id", Inventory),
    )
    for dataset, id_field, model in entity_specs:
        result = results.get(dataset)
        if not result:
            continue
        kept = []
        for row in result.rows:
            existing = db.get(model, str(row[id_field]))
            owner_id: str | None = None
            if isinstance(existing, (Settlement, Expense, Inventory)):
                owner_id = existing.merchant_id
            elif isinstance(existing, (Payment, ReturnRecord)):
                owner_order = db.get(Order, existing.order_id)
                owner_id = owner_order.merchant_id if owner_order else None
            declared_merchant = str(row.get("merchant_id") or "").strip()
            collision = (owner_id is not None and owner_id != merchant_id) or (
                declared_merchant and declared_merchant != merchant_id
            )
            if collision:
                value = (
                    declared_merchant
                    if declared_merchant and declared_merchant != merchant_id
                    else str(row[id_field])
                )
                _add_row_issue(
                    result,
                    row,
                    "merchant_id"
                    if declared_merchant and declared_merchant != merchant_id
                    else id_field,
                    "cross_merchant_id_collision",
                    "error",
                    (
                        f"Identifier '{value}' belongs to or declares another merchant; "
                        "source IDs must be unique to the selected merchant."
                    ),
                )
                result.accepted_row_numbers.discard(int(row["__row_number__"]))
            else:
                kept.append(row)
        result.rows = kept


def _drop_orphans(
    result: CleanResult,
    field_name: str,
    valid_ids: set[str],
    code: str,
    message: str,
) -> None:
    kept: list[dict[str, Any]] = []
    for row in result.rows:
        if str(row.get(field_name)) in valid_ids:
            kept.append(row)
            continue
        _add_row_issue(result, row, field_name, code, "error", message)
        result.accepted_row_numbers.discard(int(row["__row_number__"]))
    result.rows = kept


def _add_row_issue(
    result: CleanResult,
    row: dict[str, Any],
    field_name: str,
    code: str,
    severity: str,
    message: str,
) -> None:
    result.issues.append(
        Issue(
            dataset=result.dataset,
            row_number=int(row["__row_number__"]),
            field=field_name,
            code=code,
            severity=severity,
            message=message,
            raw_value=str(row.get(field_name)) if row.get(field_name) is not None else None,
        )
    )


def _persist_clean_rows(db: Session, merchant_id: str, results: dict[str, CleanResult]) -> None:
    _persist_orders(db, merchant_id, results.get("orders"))
    db.flush()
    _persist_payments(db, results.get("payments"))
    db.flush()
    _persist_settlements(db, merchant_id, results.get("settlements"))
    _persist_returns(db, results.get("returns"))
    _persist_expenses(db, merchant_id, results.get("expenses"))
    _persist_inventory(db, merchant_id, results.get("inventory"))
    db.flush()


def _persist_orders(db: Session, merchant_id: str, result: CleanResult | None) -> None:
    if not result:
        return
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in result.rows:
        grouped[str(row["order_id"])].append(row)

    for order_id, lines in grouped.items():
        primary = lines[0]
        customer_id = str(primary["customer_id"])
        customer = db.get(Customer, customer_id)
        if customer is None:
            customer = Customer(
                id=customer_id,
                merchant_id=merchant_id,
                name=primary.get("customer_name"),
                city=primary.get("city"),
            )
            db.add(customer)
        elif primary.get("city") and not customer.city:
            customer.city = str(primary["city"])

        gross = sum(float(line["quantity"]) * float(line["sale_price"]) for line in lines)
        discount = sum(float(line.get("discount", 0)) for line in lines)
        order = db.get(Order, order_id)
        if order is None:
            order = Order(id=order_id, merchant_id=merchant_id, customer_id=customer_id)
            db.add(order)
        order.customer_id = customer_id
        order.order_date = primary["order_date"]
        order.delivery_date = primary.get("delivery_date")
        order.status = str(primary.get("status", "pending"))
        order.marketplace = str(primary.get("marketplace") or "Direct")
        order.city = primary.get("city")
        order.device_id = primary.get("device_id")
        order.gross_amount = gross
        order.discount_amount = discount
        db.flush()

        for line in lines:
            product_id = str(line["product_id"])
            quantity = int(line["quantity"])
            unit_cost = float(line.get("product_cost", 0))
            delivery_cost = float(line.get("delivery_cost", 0))
            unit_delivery_cost = delivery_cost / quantity if delivery_cost and quantity else 0
            product = db.get(Product, product_id)
            if product is None:
                product = Product(
                    id=product_id,
                    merchant_id=merchant_id,
                    name=str(line.get("product_name") or product_id),
                    category=str(line.get("category") or "Uncategorised"),
                    unit_cost=unit_cost,
                    delivery_cost=unit_delivery_cost,
                )
                db.add(product)
            else:
                if line.get("product_name"):
                    product.name = str(line["product_name"])
                if line.get("category"):
                    product.category = str(line["category"])
                if unit_cost:
                    product.unit_cost = unit_cost
                if unit_delivery_cost:
                    product.delivery_cost = unit_delivery_cost
            db.flush()

            item = (
                db.query(OrderItem)
                .filter(OrderItem.order_id == order_id, OrderItem.product_id == product_id)
                .one_or_none()
            )
            if item is None:
                item = OrderItem(order_id=order_id, product_id=product_id)
                db.add(item)
            item.quantity = quantity
            item.unit_price = float(line["sale_price"])
            item.discount_amount = float(line.get("discount", 0))
            effective_unit_cost = unit_cost or float(product.unit_cost or 0)
            effective_delivery_cost = delivery_cost or float(product.delivery_cost or 0) * quantity
            item.product_cost = effective_unit_cost * quantity
            item.delivery_cost = effective_delivery_cost


def _persist_payments(db: Session, result: CleanResult | None) -> None:
    if not result:
        return
    for row in result.rows:
        payment = db.get(Payment, str(row["payment_id"]))
        if payment is None:
            payment = Payment(id=str(row["payment_id"]), order_id=str(row["order_id"]))
            db.add(payment)
        payment.order_id = str(row["order_id"])
        payment.payment_date = row["payment_date"]
        payment.method = str(row["method"])
        payment.amount = float(row["amount"])
        payment.status = str(row["payment_status"])
        payment.failure_reason = row.get("failure_reason")


def _persist_settlements(db: Session, merchant_id: str, result: CleanResult | None) -> None:
    if not result:
        return
    for row in result.rows:
        settlement = db.get(Settlement, str(row["settlement_id"]))
        if settlement is None:
            settlement = Settlement(
                id=str(row["settlement_id"]),
                payment_id=str(row["payment_id"]),
                merchant_id=merchant_id,
            )
            db.add(settlement)
        settlement.payment_id = str(row["payment_id"])
        settlement.merchant_id = merchant_id
        settlement.settlement_date = row.get("settlement_date")
        settlement.scheduled_date = row.get("scheduled_date") or row.get("settlement_date")
        settlement.gross_amount = float(row["gross_amount"])
        settlement.platform_fee = float(row.get("platform_fee", 0))
        settlement.payment_fee = float(row.get("payment_fee", 0))
        settlement.reserve_held = float(row.get("reserve_held", 0))
        settlement.settled_amount = float(row["settled_amount"])
        settlement.status = str(row.get("status") or "settled")


def _persist_returns(db: Session, result: CleanResult | None) -> None:
    if not result:
        return
    for row in result.rows:
        order = db.get(Order, str(row["order_id"]))
        product_id = row.get("product_id")
        if not product_id and order and order.items:
            product_id = order.items[0].product_id
        customer_id = row.get("customer_id") or (order.customer_id if order else None)
        return_record = db.get(ReturnRecord, str(row["return_id"]))
        if return_record is None:
            return_record = ReturnRecord(id=str(row["return_id"]), order_id=str(row["order_id"]))
            db.add(return_record)
        return_record.order_id = str(row["order_id"])
        return_record.product_id = str(product_id) if product_id else None
        return_record.customer_id = str(customer_id) if customer_id else None
        return_record.return_date = row["return_date"]
        return_record.refund_amount = float(row["refund_amount"])
        return_record.reason = row.get("reason")
        return_record.status = str(row.get("status") or "approved")


def _persist_expenses(db: Session, merchant_id: str, result: CleanResult | None) -> None:
    if not result:
        return
    for row in result.rows:
        expense = db.get(Expense, str(row["expense_id"]))
        if expense is None:
            expense = Expense(id=str(row["expense_id"]), merchant_id=merchant_id)
            db.add(expense)
        expense.merchant_id = merchant_id
        expense.expense_date = row["expense_date"]
        expense.expense_type = str(row["expense_type"]).strip().lower().replace(" ", "_")
        expense.amount = float(row["amount"])
        expense.due_date = row.get("due_date")
        expense.status = str(row.get("status") or "paid")
        expense.product_id = str(row["product_id"]) if row.get("product_id") else None


def _persist_inventory(db: Session, merchant_id: str, result: CleanResult | None) -> None:
    if not result:
        return
    for row in result.rows:
        inventory = db.get(Inventory, str(row["inventory_id"]))
        if inventory is None:
            inventory = Inventory(
                id=str(row["inventory_id"]),
                product_id=str(row["product_id"]),
                merchant_id=merchant_id,
            )
            db.add(inventory)
        inventory.product_id = str(row["product_id"])
        inventory.merchant_id = merchant_id
        inventory.snapshot_date = row["snapshot_date"]
        inventory.opening_stock = int(row.get("opening_stock", 0))
        inventory.purchases = int(row.get("purchases", 0))
        inventory.sold_units = int(row.get("sold_units", 0))
        inventory.returned_units = int(row.get("returned_units", 0))
        inventory.closing_stock = int(row.get("closing_stock", 0))
        inventory.reorder_point = int(row.get("reorder_point", 0))


def _persist_audit(db: Session, batch_id: str, results: dict[str, CleanResult]) -> None:
    for result in results.values():
        for row_number, raw in enumerate(result.raw_rows, start=2):
            db.add(
                RawUploadRecord(
                    batch_id=batch_id,
                    dataset=result.dataset,
                    row_number=row_number,
                    payload=raw_json_safe(raw),
                    accepted=row_number in result.accepted_row_numbers,
                )
            )
        for issue in result.issues:
            db.add(
                ValidationIssue(
                    batch_id=batch_id,
                    dataset=issue.dataset,
                    row_number=issue.row_number,
                    field=issue.field,
                    code=issue.code,
                    severity=issue.severity,
                    message=issue.message,
                    raw_value=issue.raw_value,
                )
            )


__all__ = ["DATASET_ORDER", "process_upload"]
