"""Versioned MerchantShield HTTP API."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import database_name, get_db
from ..models import Merchant, Order, Recommendation, RiskAlert, UploadBatch
from ..schemas import (
    AnalysisRequest,
    AnalysisResponse,
    CashflowResponse,
    DataQualityResponse,
    HealthResponse,
    MerchantListResponse,
    MerchantSettingsResponse,
    MerchantSettingsUpdate,
    NarrativeResponse,
    RecommendationsResponse,
    RiskAlertsResponse,
    StatusUpdate,
    UploadResponse,
)
from ..services.analysis_service import run_analysis
from ..services.analytics_service import overview_report, profitability_report, settlement_report
from ..services.cashflow_service import apply_cashflow_context, forecast_cashflow
from ..services.data_quality_service import data_quality_csv, data_quality_report
from ..services.demo_service import seed_demo_data
from ..services.narrative_service import build_executive_narrative
from ..services.recommendation_service import (
    generate_recommendations,
    recommendations_report,
    update_recommendation_status,
)
from ..services.report_service import executive_csv, executive_pdf
from ..services.risk_service import generate_risk_alerts, risk_alerts_report, update_alert_status
from ..services.settings_service import merchant_settings, update_merchant_settings
from ..services.upload_service import process_upload

router = APIRouter(prefix="/api/v1")
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("/health", response_model=HealthResponse, tags=["system"])
def api_health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "database": database_name(),
    }


@router.get("/merchants", response_model=MerchantListResponse, tags=["merchants"])
def list_merchants(db: DatabaseSession) -> dict[str, Any]:
    merchants = db.query(Merchant).order_by(Merchant.name.asc()).all()
    return {
        "items": [
            {
                "id": merchant.id,
                "name": merchant.name,
                "currency": merchant.currency,
                "opening_cash": float(merchant.opening_cash or 0),
            }
            for merchant in merchants
        ],
        "total": len(merchants),
    }


@router.get("/merchants/{merchant_id}/channels", tags=["merchants"])
def merchant_channels(merchant_id: str, db: DatabaseSession) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    rows = (
        db.query(func.trim(Order.marketplace))
        .filter(Order.merchant_id == merchant_id, func.trim(Order.marketplace) != "")
        .distinct()
        .all()
    )
    items = sorted({str(value).strip() for (value,) in rows if value}, key=str.casefold)
    return {"items": items, "total": len(items)}


@router.get(
    "/merchants/{merchant_id}/settings",
    response_model=MerchantSettingsResponse,
    tags=["merchants"],
)
def get_merchant_settings(merchant_id: str, db: DatabaseSession) -> dict[str, Any]:
    try:
        return merchant_settings(db, merchant_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch(
    "/merchants/{merchant_id}/settings",
    response_model=MerchantSettingsResponse,
    tags=["merchants"],
)
def patch_merchant_settings(
    merchant_id: str, payload: MerchantSettingsUpdate, db: DatabaseSession
) -> dict[str, Any]:
    try:
        updated = update_merchant_settings(
            db, merchant_id, payload.model_dump(exclude_none=True)
        )
        generate_risk_alerts(db, merchant_id)
        db.commit()
        return updated
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/uploads", response_model=UploadResponse, tags=["uploads"])
async def upload_business_data(
    db: DatabaseSession,
    merchant_id: Annotated[str, Form(min_length=1, max_length=64)],
    merchant_name: Annotated[str | None, Form(max_length=160)] = None,
    orders: Annotated[UploadFile | None, File()] = None,
    payments: Annotated[UploadFile | None, File()] = None,
    settlements: Annotated[UploadFile | None, File()] = None,
    returns_file: Annotated[UploadFile | None, File(alias="returns")] = None,
    expenses: Annotated[UploadFile | None, File()] = None,
    inventory: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    upload_fields = {
        "orders": orders,
        "payments": payments,
        "settlements": settlements,
        "returns": returns_file,
        "expenses": expenses,
        "inventory": inventory,
    }
    files: dict[str, tuple[str, bytes]] = {}
    try:
        for dataset, upload in upload_fields.items():
            if upload is not None:
                files[dataset] = (upload.filename or f"{dataset}.csv", await upload.read())
        result = process_upload(db, merchant_id, merchant_name, files, settings.max_upload_bytes)
        if result["status"] != "rejected":
            run_analysis(db, merchant_id)
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise
    finally:
        for upload in upload_fields.values():
            if upload is not None:
                await upload.close()


@router.get("/uploads/{batch_id}", tags=["uploads"])
def upload_batch(batch_id: str, db: DatabaseSession) -> dict[str, Any]:
    batch = db.get(UploadBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Upload batch not found.")
    report = data_quality_report(db, batch.merchant_id, batch_id)
    return {
        "batch": report["batches"][0] if report["batches"] else None,
        "issues": report["issues"],
    }


@router.post("/analysis/run", response_model=AnalysisResponse, tags=["analysis"])
def analyse_merchant(payload: AnalysisRequest, db: DatabaseSession) -> dict[str, Any]:
    try:
        return run_analysis(db, payload.merchant_id, payload.as_of_date, payload.opening_balance)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/merchants/{merchant_id}/overview", tags=["analytics"])
def merchant_overview(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    overview = overview_report(db, merchant_id, start_date, end_date, channel=channel)
    forecast = forecast_cashflow(db, merchant_id, 30, as_of_date=end_date)
    return apply_cashflow_context(overview, forecast)


@router.get(
    "/merchants/{merchant_id}/cashflow", response_model=CashflowResponse, tags=["analytics"]
)
def merchant_cashflow(
    merchant_id: str,
    db: DatabaseSession,
    days: Annotated[int, Query(description="Forecast horizon: 7, 14, or 30 days")] = 30,
    opening_balance: Annotated[float | None, Query()] = None,
    as_of_date: Annotated[date | None, Query()] = None,
) -> dict[str, Any]:
    try:
        return forecast_cashflow(db, merchant_id, days, opening_balance, as_of_date)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/merchants/{merchant_id}/profitability", tags=["analytics"])
def merchant_profitability(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    return profitability_report(db, merchant_id, start_date, end_date, channel=channel)


@router.get("/merchants/{merchant_id}/settlements", tags=["analytics"])
def merchant_settlements(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    return settlement_report(db, merchant_id, channel, start_date, end_date)


@router.get(
    "/merchants/{merchant_id}/risk-alerts", response_model=RiskAlertsResponse, tags=["risk"]
)
def merchant_risk_alerts(
    merchant_id: str,
    db: DatabaseSession,
    status: str | None = Query(default=None),
    level: str | None = Query(default=None),
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if db.query(RiskAlert).filter(RiskAlert.merchant_id == merchant_id).count() == 0:
        generate_risk_alerts(db, merchant_id)
        db.commit()
    return risk_alerts_report(db, merchant_id, status, level)


@router.patch("/risk-alerts/{alert_id}/status", tags=["risk"])
def set_risk_alert_status(
    alert_id: str, payload: StatusUpdate, db: DatabaseSession
) -> dict[str, Any]:
    try:
        return update_alert_status(db, alert_id, payload.status)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/merchants/{merchant_id}/recommendations",
    response_model=RecommendationsResponse,
    tags=["recommendations"],
)
def merchant_recommendations(
    merchant_id: str,
    db: DatabaseSession,
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if db.query(Recommendation).filter(Recommendation.merchant_id == merchant_id).count() == 0:
        generate_recommendations(db, merchant_id)
        db.commit()
    return recommendations_report(db, merchant_id, status, severity)


@router.get(
    "/merchants/{merchant_id}/narrative",
    response_model=NarrativeResponse,
    tags=["reports"],
)
def merchant_narrative(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    if db.query(RiskAlert).filter(RiskAlert.merchant_id == merchant_id).count() == 0:
        generate_risk_alerts(db, merchant_id)
    if db.query(Recommendation).filter(Recommendation.merchant_id == merchant_id).count() == 0:
        generate_recommendations(db, merchant_id)
    db.commit()
    overview = overview_report(db, merchant_id, start_date, end_date, channel=channel)
    forecast = forecast_cashflow(db, merchant_id, 30, as_of_date=end_date)
    risks = risk_alerts_report(db, merchant_id, status="open")
    recommendations = recommendations_report(db, merchant_id, status="open")
    return build_executive_narrative(
        merchant_id,
        overview,
        forecast,
        risks,
        recommendations,
    )


@router.patch("/recommendations/{recommendation_id}/status", tags=["recommendations"])
def set_recommendation_status(
    recommendation_id: str,
    payload: StatusUpdate,
    db: DatabaseSession,
) -> dict[str, Any]:
    try:
        return update_recommendation_status(db, recommendation_id, payload.status)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/merchants/{merchant_id}/data-quality",
    response_model=DataQualityResponse,
    tags=["data quality"],
)
def merchant_data_quality(
    merchant_id: str,
    db: DatabaseSession,
    batch_id: str | None = Query(default=None),
) -> dict[str, Any]:
    _require_merchant(db, merchant_id)
    return data_quality_report(db, merchant_id, batch_id)


@router.get("/merchants/{merchant_id}/data-quality.csv", tags=["data quality"])
def merchant_data_quality_csv(
    merchant_id: str,
    db: DatabaseSession,
    batch_id: str | None = Query(default=None),
) -> Response:
    _require_merchant(db, merchant_id)
    content = data_quality_csv(db, merchant_id, batch_id)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="merchantshield-{merchant_id}-data-quality.csv"'
        },
    )


@router.get("/merchants/{merchant_id}/reports/executive.csv", tags=["reports"])
def download_executive_csv(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> Response:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    return Response(
        content=executive_csv(db, merchant_id, start_date, end_date, channel),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="merchantshield-{merchant_id}-executive.csv"'
        },
    )


@router.get("/merchants/{merchant_id}/reports/executive.pdf", tags=["reports"])
def download_executive_pdf(
    merchant_id: str,
    db: DatabaseSession,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    channel: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> Response:
    _require_merchant(db, merchant_id)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    try:
        content = executive_pdf(db, merchant_id, start_date, end_date, channel)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="merchantshield-{merchant_id}-executive.pdf"'
        },
    )


@router.post("/demo/seed", tags=["system"])
def seed_demo(db: DatabaseSession) -> dict[str, Any]:
    return seed_demo_data(db)


def _require_merchant(db: Session, merchant_id: str) -> Merchant:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail=f"Merchant {merchant_id} was not found.")
    return merchant


__all__ = ["router"]
