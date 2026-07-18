"""Typed API contracts shared by the routes and frontend client."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MerchantSummary(APIModel):
    id: str
    name: str
    currency: str = "INR"
    opening_cash: float = 0


class MerchantListResponse(APIModel):
    items: list[MerchantSummary]
    total: int


class MerchantSettingsResponse(APIModel):
    merchant_id: str
    business_name: str
    currency: str
    opening_cash: float
    refund_rate_threshold: float
    repeated_refund_count: int
    large_refund_threshold: float


class MerchantSettingsUpdate(APIModel):
    business_name: str | None = Field(default=None, min_length=1, max_length=160)
    opening_cash: float | None = Field(default=None, ge=0)
    refund_rate_threshold: float | None = Field(default=None, ge=0, le=100)
    repeated_refund_count: int | None = Field(default=None, ge=1, le=50)
    large_refund_threshold: float | None = Field(default=None, ge=0)


class DatasetUploadResult(APIModel):
    filename: str
    rows_received: int = 0
    rows_accepted: int = 0
    rows_rejected: int = 0
    duplicates_removed: int = 0
    warnings: int = 0
    errors: int = 0


class UploadResponse(APIModel):
    batch_id: str
    merchant_id: str
    status: Literal["validated", "validated_with_warnings", "rejected"]
    rows_received: int
    rows_accepted: int
    rows_rejected: int
    duplicates_removed: int
    warnings: int
    errors: int
    datasets: dict[str, DatasetUploadResult]


class AnalysisRequest(APIModel):
    merchant_id: str = Field(min_length=1, max_length=64)
    as_of_date: date | None = None
    opening_balance: float | None = None


class AnalysisResponse(APIModel):
    merchant_id: str
    calculated_at: datetime
    overview: dict[str, Any]
    risk_alerts_generated: int
    recommendations_generated: int
    forecast_days: list[int]


class HealthResponse(APIModel):
    status: str
    service: str
    version: str
    database: str


class CashflowDay(APIModel):
    date: date
    opening_balance: float
    scheduled_settlements: float
    estimated_sales: float
    expected_refunds: float
    scheduled_expenses: float
    estimated_fees: float
    total_inflows: float
    total_outflows: float
    closing_balance: float


class CashflowResponse(APIModel):
    merchant_id: str
    horizon_days: Literal[7, 14, 30]
    opening_balance: float
    expected_inflows: float
    expected_outflows: float
    projected_closing_balance: float
    minimum_balance: float
    shortage_date: date | None
    cash_runway_days: int
    confidence: str
    assumptions: dict[str, Any]
    daily: list[CashflowDay]


class RiskAlertItem(APIModel):
    id: str
    entity_type: str
    entity_id: str | None
    rule_code: str
    risk_score: int
    risk_level: str
    title: str
    reasons: list[str]
    supporting_values: dict[str, Any]
    recommended_action: str
    status: str
    created_at: datetime


class RiskAlertsResponse(APIModel):
    summary: dict[str, int]
    items: list[RiskAlertItem]


class RecommendationItem(APIModel):
    id: str
    entity_type: str
    entity_id: str | None
    rule_code: str
    severity: str
    title: str
    rationale: str
    action: str
    supporting_metric: dict[str, Any]
    potential_impact: str | None
    status: str
    generated_at: datetime


class RecommendationsResponse(APIModel):
    summary: dict[str, int]
    items: list[RecommendationItem]


class NarrativeResponse(APIModel):
    merchant_id: str
    mode: str
    ai_status: str
    narrative: str
    grounded_facts: list[dict[str, Any]]
    action_themes: list[str]
    privacy: dict[str, Any]


class StatusUpdate(APIModel):
    status: str = Field(min_length=2, max_length=20)


class ValidationIssueItem(APIModel):
    id: int
    batch_id: str
    dataset: str
    row_number: int | None
    field: str | None
    code: str
    severity: str
    message: str
    raw_value: str | None
    created_at: datetime


class DataQualityResponse(APIModel):
    summary: dict[str, Any]
    batches: list[dict[str, Any]]
    sources: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    issues: list[ValidationIssueItem]


__all__ = [
    "AnalysisRequest",
    "AnalysisResponse",
    "CashflowResponse",
    "DataQualityResponse",
    "DatasetUploadResult",
    "HealthResponse",
    "MerchantListResponse",
    "MerchantSettingsResponse",
    "MerchantSettingsUpdate",
    "MerchantSummary",
    "NarrativeResponse",
    "RecommendationItem",
    "RecommendationsResponse",
    "RiskAlertItem",
    "RiskAlertsResponse",
    "StatusUpdate",
    "UploadResponse",
]
