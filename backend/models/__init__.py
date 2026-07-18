"""Relational data model for operational, audit, and analysis data."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from ..database import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


class Merchant(Base):
    __tablename__ = "merchants"

    id = Column(String(64), primary_key=True)
    name = Column(String(160), nullable=False)
    currency = Column(String(3), nullable=False, default="INR")
    opening_cash = Column(Numeric(16, 2), nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    products = relationship("Product", back_populates="merchant", cascade="all, delete-orphan")
    customers = relationship("Customer", back_populates="merchant", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="merchant", cascade="all, delete-orphan")


class MerchantSetting(Base):
    """Persisted controls that are consumed by the explainable risk engine."""

    __tablename__ = "merchant_settings"

    merchant_id = Column(
        String(64), ForeignKey("merchants.id", ondelete="CASCADE"), primary_key=True
    )
    refund_rate_threshold = Column(Float, nullable=False, default=15.0)
    repeated_refund_count = Column(Integer, nullable=False, default=3)
    large_refund_threshold = Column(Numeric(16, 2), nullable=False, default=25000)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(
            "refund_rate_threshold >= 0 AND refund_rate_threshold <= 100",
            name="ck_settings_refund_rate",
        ),
        CheckConstraint(
            "repeated_refund_count >= 1", name="ck_settings_repeated_refund_count"
        ),
        CheckConstraint(
            "large_refund_threshold >= 0", name="ck_settings_large_refund_threshold"
        ),
    )


class Product(Base):
    __tablename__ = "products"

    id = Column(String(96), primary_key=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(200), nullable=False)
    category = Column(String(120), nullable=False, default="Uncategorised")
    unit_cost = Column(Numeric(14, 2), nullable=False, default=0)
    delivery_cost = Column(Numeric(14, 2), nullable=False, default=0)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    merchant = relationship("Merchant", back_populates="products")
    order_items = relationship("OrderItem", back_populates="product")

    __table_args__ = (
        Index("ix_products_merchant_category", "merchant_id", "category"),
        CheckConstraint("unit_cost >= 0", name="ck_products_unit_cost_nonnegative"),
    )


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String(96), primary_key=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(180), nullable=True)
    city = Column(String(120), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    merchant = relationship("Merchant", back_populates="customers")
    orders = relationship("Order", back_populates="customer")

    __table_args__ = (Index("ix_customers_merchant", "merchant_id"),)


class Order(Base):
    __tablename__ = "orders"

    id = Column(String(96), primary_key=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    customer_id = Column(
        String(96), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    order_date = Column(Date, nullable=False)
    delivery_date = Column(Date, nullable=True)
    status = Column(String(32), nullable=False)
    marketplace = Column(String(80), nullable=False, default="Direct")
    city = Column(String(120), nullable=True)
    device_id = Column(String(120), nullable=True)
    gross_amount = Column(Numeric(16, 2), nullable=False, default=0)
    discount_amount = Column(Numeric(16, 2), nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    merchant = relationship("Merchant", back_populates="orders")
    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="order", cascade="all, delete-orphan")
    returns = relationship("ReturnRecord", back_populates="order", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_orders_merchant_date", "merchant_id", "order_date"),
        Index("ix_orders_customer", "customer_id"),
        Index("ix_orders_status", "status"),
        CheckConstraint("gross_amount >= 0", name="ck_orders_gross_nonnegative"),
        CheckConstraint("discount_amount >= 0", name="ck_orders_discount_nonnegative"),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(96), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(String(96), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(14, 2), nullable=False)
    discount_amount = Column(Numeric(14, 2), nullable=False, default=0)
    product_cost = Column(Numeric(14, 2), nullable=False, default=0)
    delivery_cost = Column(Numeric(14, 2), nullable=False, default=0)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")

    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="uq_order_product"),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_order_items_price_nonnegative"),
    )


class Payment(Base):
    __tablename__ = "payments"

    id = Column(String(96), primary_key=True)
    order_id = Column(String(96), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    payment_date = Column(Date, nullable=False)
    method = Column(String(80), nullable=False)
    amount = Column(Numeric(16, 2), nullable=False)
    status = Column(String(32), nullable=False)
    failure_reason = Column(String(240), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    order = relationship("Order", back_populates="payments")
    settlements = relationship("Settlement", back_populates="payment", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_payments_order_status", "order_id", "status"),
        Index("ix_payments_method", "method"),
        CheckConstraint("amount >= 0", name="ck_payments_amount_nonnegative"),
    )


class Settlement(Base):
    __tablename__ = "settlements"

    id = Column(String(96), primary_key=True)
    payment_id = Column(String(96), ForeignKey("payments.id", ondelete="CASCADE"), nullable=False)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    settlement_date = Column(Date, nullable=True)
    scheduled_date = Column(Date, nullable=True)
    gross_amount = Column(Numeric(16, 2), nullable=False)
    platform_fee = Column(Numeric(16, 2), nullable=False, default=0)
    payment_fee = Column(Numeric(16, 2), nullable=False, default=0)
    reserve_held = Column(Numeric(16, 2), nullable=False, default=0)
    settled_amount = Column(Numeric(16, 2), nullable=False, default=0)
    status = Column(String(32), nullable=False, default="settled")
    created_at = Column(DateTime, nullable=False, default=utcnow)

    payment = relationship("Payment", back_populates="settlements")

    __table_args__ = (
        Index("ix_settlements_merchant_date", "merchant_id", "settlement_date"),
        Index("ix_settlements_status", "status"),
        CheckConstraint("gross_amount >= 0", name="ck_settlements_gross_nonnegative"),
        CheckConstraint("platform_fee >= 0", name="ck_settlements_platform_fee_nonnegative"),
        CheckConstraint("payment_fee >= 0", name="ck_settlements_payment_fee_nonnegative"),
        CheckConstraint("reserve_held >= 0", name="ck_settlements_reserve_nonnegative"),
        CheckConstraint("settled_amount >= 0", name="ck_settlements_amount_nonnegative"),
    )


class ReturnRecord(Base):
    __tablename__ = "returns"

    id = Column(String(96), primary_key=True)
    order_id = Column(String(96), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(String(96), ForeignKey("products.id", ondelete="RESTRICT"), nullable=True)
    customer_id = Column(String(96), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=True)
    return_date = Column(Date, nullable=False)
    refund_amount = Column(Numeric(16, 2), nullable=False)
    reason = Column(String(240), nullable=True)
    status = Column(String(32), nullable=False, default="approved")
    created_at = Column(DateTime, nullable=False, default=utcnow)

    order = relationship("Order", back_populates="returns")

    __table_args__ = (
        Index("ix_returns_order_date", "order_id", "return_date"),
        Index("ix_returns_product", "product_id"),
        Index("ix_returns_customer", "customer_id"),
        CheckConstraint("refund_amount >= 0", name="ck_returns_refund_nonnegative"),
    )


class Expense(Base):
    __tablename__ = "expenses"

    id = Column(String(96), primary_key=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    expense_date = Column(Date, nullable=False)
    expense_type = Column(String(80), nullable=False)
    amount = Column(Numeric(16, 2), nullable=False)
    due_date = Column(Date, nullable=True)
    status = Column(String(32), nullable=False, default="paid")
    product_id = Column(String(96), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        Index("ix_expenses_merchant_due", "merchant_id", "due_date"),
        Index("ix_expenses_type", "expense_type"),
        CheckConstraint("amount >= 0", name="ck_expenses_amount_nonnegative"),
    )


class Inventory(Base):
    __tablename__ = "inventory"

    id = Column(String(96), primary_key=True)
    product_id = Column(String(96), ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    snapshot_date = Column(Date, nullable=False)
    opening_stock = Column(Integer, nullable=False, default=0)
    purchases = Column(Integer, nullable=False, default=0)
    sold_units = Column(Integer, nullable=False, default=0)
    returned_units = Column(Integer, nullable=False, default=0)
    closing_stock = Column(Integer, nullable=False, default=0)
    reorder_point = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ix_inventory_product_date", "product_id", "snapshot_date"),
        UniqueConstraint("product_id", "snapshot_date", name="uq_inventory_product_snapshot"),
        CheckConstraint("opening_stock >= 0", name="ck_inventory_opening_nonnegative"),
        CheckConstraint("closing_stock >= 0", name="ck_inventory_closing_nonnegative"),
    )


class UploadBatch(Base):
    __tablename__ = "upload_batches"

    id = Column(String(64), primary_key=True, default=lambda: new_id("BATCH"))
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(32), nullable=False, default="processing")
    rows_received = Column(Integer, nullable=False, default=0)
    rows_accepted = Column(Integer, nullable=False, default=0)
    rows_rejected = Column(Integer, nullable=False, default=0)
    duplicates_removed = Column(Integer, nullable=False, default=0)
    file_manifest = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (Index("ix_upload_batches_merchant_created", "merchant_id", "created_at"),)


class RawUploadRecord(Base):
    __tablename__ = "raw_upload_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(
        String(64), ForeignKey("upload_batches.id", ondelete="CASCADE"), nullable=False
    )
    dataset = Column(String(40), nullable=False)
    row_number = Column(Integer, nullable=False)
    payload = Column(JSON, nullable=False)
    accepted = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (Index("ix_raw_upload_batch_dataset", "batch_id", "dataset"),)


class ValidationIssue(Base):
    __tablename__ = "validation_errors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(
        String(64), ForeignKey("upload_batches.id", ondelete="CASCADE"), nullable=False
    )
    dataset = Column(String(40), nullable=False)
    row_number = Column(Integer, nullable=True)
    field = Column(String(100), nullable=True)
    code = Column(String(80), nullable=False)
    severity = Column(String(16), nullable=False)
    message = Column(Text, nullable=False)
    raw_value = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (Index("ix_validation_batch_severity", "batch_id", "severity"),)


class MerchantMetric(Base):
    __tablename__ = "merchant_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    as_of_date = Column(Date, nullable=False)
    gross_sales = Column(Numeric(16, 2), nullable=False, default=0)
    net_sales = Column(Numeric(16, 2), nullable=False, default=0)
    refunds = Column(Numeric(16, 2), nullable=False, default=0)
    contribution_profit = Column(Numeric(16, 2), nullable=False, default=0)
    contribution_margin = Column(Float, nullable=False, default=0)
    settled_cash = Column(Numeric(16, 2), nullable=False, default=0)
    pending_settlements = Column(Numeric(16, 2), nullable=False, default=0)
    health_score = Column(Float, nullable=False, default=0)
    calculated_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("merchant_id", "as_of_date", name="uq_metric_merchant_date"),
    )


class ProductProfitability(Base):
    __tablename__ = "product_profitability"

    id = Column(Integer, primary_key=True, autoincrement=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(String(96), ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    as_of_date = Column(Date, nullable=False)
    units_sold = Column(Integer, nullable=False, default=0)
    gross_revenue = Column(Numeric(16, 2), nullable=False, default=0)
    discounts = Column(Numeric(16, 2), nullable=False, default=0)
    refunds = Column(Numeric(16, 2), nullable=False, default=0)
    product_cost = Column(Numeric(16, 2), nullable=False, default=0)
    platform_fees = Column(Numeric(16, 2), nullable=False, default=0)
    payment_fees = Column(Numeric(16, 2), nullable=False, default=0)
    delivery_cost = Column(Numeric(16, 2), nullable=False, default=0)
    advertising_cost = Column(Numeric(16, 2), nullable=False, default=0)
    contribution_profit = Column(Numeric(16, 2), nullable=False, default=0)
    contribution_margin = Column(Float, nullable=False, default=0)
    return_rate = Column(Float, nullable=False, default=0)
    calculated_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("merchant_id", "product_id", "as_of_date", name="uq_product_profit_date"),
        Index("ix_product_profit_merchant", "merchant_id", "contribution_profit"),
    )


class DailyCashflow(Base):
    __tablename__ = "daily_cashflow"

    id = Column(Integer, primary_key=True, autoincrement=True)
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    forecast_date = Column(Date, nullable=False)
    horizon_days = Column(Integer, nullable=False)
    opening_balance = Column(Numeric(16, 2), nullable=False)
    scheduled_settlements = Column(Numeric(16, 2), nullable=False, default=0)
    estimated_sales = Column(Numeric(16, 2), nullable=False, default=0)
    expected_refunds = Column(Numeric(16, 2), nullable=False, default=0)
    scheduled_expenses = Column(Numeric(16, 2), nullable=False, default=0)
    estimated_fees = Column(Numeric(16, 2), nullable=False, default=0)
    closing_balance = Column(Numeric(16, 2), nullable=False)
    calculated_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "merchant_id", "forecast_date", "horizon_days", name="uq_cashflow_forecast"
        ),
        Index("ix_cashflow_merchant_date", "merchant_id", "forecast_date"),
    )


class RiskAlert(Base):
    __tablename__ = "risk_alerts"

    id = Column(String(64), primary_key=True, default=lambda: new_id("RISK"))
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(96), nullable=True)
    rule_code = Column(String(80), nullable=False)
    risk_score = Column(Integer, nullable=False)
    risk_level = Column(String(16), nullable=False)
    title = Column(String(200), nullable=False)
    reasons = Column(JSON, nullable=False, default=list)
    supporting_values = Column(JSON, nullable=False, default=dict)
    recommended_action = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, default="open")
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        Index("ix_risk_alerts_merchant_status", "merchant_id", "status"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_risk_score_range"),
    )


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(String(64), primary_key=True, default=lambda: new_id("REC"))
    merchant_id = Column(String(64), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(96), nullable=True)
    rule_code = Column(String(80), nullable=False)
    severity = Column(String(16), nullable=False)
    title = Column(String(200), nullable=False)
    rationale = Column(Text, nullable=False)
    action = Column(Text, nullable=False)
    supporting_metric = Column(JSON, nullable=False, default=dict)
    potential_impact = Column(String(160), nullable=True)
    status = Column(String(20), nullable=False, default="open")
    generated_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (Index("ix_recommendations_merchant_status", "merchant_id", "status"),)


__all__ = [
    "Customer",
    "DailyCashflow",
    "Expense",
    "Inventory",
    "Merchant",
    "MerchantMetric",
    "Order",
    "OrderItem",
    "Payment",
    "Product",
    "ProductProfitability",
    "RawUploadRecord",
    "Recommendation",
    "ReturnRecord",
    "RiskAlert",
    "Settlement",
    "UploadBatch",
    "ValidationIssue",
    "new_id",
    "utcnow",
]
