"""Persisted merchant workspace and explainable-risk controls."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Merchant, MerchantSetting

DEFAULT_REFUND_RATE_THRESHOLD = 15.0
DEFAULT_REPEATED_REFUND_COUNT = 3
DEFAULT_LARGE_REFUND_THRESHOLD = 25_000.0


def merchant_settings(db: Session, merchant_id: str) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")
    controls = db.get(MerchantSetting, merchant_id)
    return {
        "merchant_id": merchant.id,
        "business_name": merchant.name,
        "currency": merchant.currency,
        "opening_cash": float(merchant.opening_cash or 0),
        "refund_rate_threshold": float(
            controls.refund_rate_threshold
            if controls is not None
            else DEFAULT_REFUND_RATE_THRESHOLD
        ),
        "repeated_refund_count": int(
            controls.repeated_refund_count
            if controls is not None
            else DEFAULT_REPEATED_REFUND_COUNT
        ),
        "large_refund_threshold": float(
            controls.large_refund_threshold
            if controls is not None
            else DEFAULT_LARGE_REFUND_THRESHOLD
        ),
    }


def update_merchant_settings(
    db: Session, merchant_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise LookupError(f"Merchant {merchant_id} was not found.")
    if updates.get("business_name") is not None:
        merchant.name = str(updates["business_name"]).strip()
    if updates.get("opening_cash") is not None:
        merchant.opening_cash = float(updates["opening_cash"])

    risk_fields = {
        "refund_rate_threshold",
        "repeated_refund_count",
        "large_refund_threshold",
    }
    if risk_fields.intersection(updates):
        controls = db.get(MerchantSetting, merchant_id)
        if controls is None:
            controls = MerchantSetting(
                merchant_id=merchant_id,
                refund_rate_threshold=DEFAULT_REFUND_RATE_THRESHOLD,
                repeated_refund_count=DEFAULT_REPEATED_REFUND_COUNT,
                large_refund_threshold=DEFAULT_LARGE_REFUND_THRESHOLD,
            )
            db.add(controls)
        for field in risk_fields:
            if updates.get(field) is not None:
                setattr(controls, field, updates[field])
    db.commit()
    return merchant_settings(db, merchant_id)


__all__ = [
    "DEFAULT_LARGE_REFUND_THRESHOLD",
    "DEFAULT_REFUND_RATE_THRESHOLD",
    "DEFAULT_REPEATED_REFUND_COUNT",
    "merchant_settings",
    "update_merchant_settings",
]
