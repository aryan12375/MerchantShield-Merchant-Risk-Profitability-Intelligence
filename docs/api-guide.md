# MerchantShield API guide

## Overview

The FastAPI service is the authoritative boundary for uploads, validation, merchant analytics, cash-flow forecasts, review alerts, and recommendations. The Streamlit frontend is a client of this API and must not duplicate financial calculations.

Local base URL:

```text
http://localhost:8000
```

Interactive documentation:

- Swagger UI: `GET /docs`
- ReDoc: `GET /redoc`
- OpenAPI JSON: `GET /openapi.json`

The generated OpenAPI document is the runtime source of truth. This guide explains the intended workflow and business meaning.

## Health and merchants

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Container/load-balancer health and database status |
| `GET` | `/api/v1/health` | Versioned health alias |
| `GET` | `/api/v1/merchants` | List merchant identities available to the client |

Example health response:

```json
{
  "status": "ok",
  "service": "MerchantShield API",
  "version": "1.0.0",
  "database": "connected"
}
```

Health proves that the process and configured database can respond. It does not prove that a merchant has a fresh, complete analysis.

## End-to-end workflow

```text
1. POST /api/v1/uploads
2. Inspect validation counts and GET .../data-quality
3. Correct critical source issues when possible
4. POST /api/v1/analysis/run
5. Read merchant resources for one merchant/date context
6. Review or dismiss alerts/recommendations through supported lifecycle endpoints
```

## Upload files

### `POST /api/v1/uploads`

Content type: `multipart/form-data`.

Form fields:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `merchant_id` | string | Yes | Stable merchant identity, maximum 64 characters |
| `merchant_name` | string | No | Human-readable name used when creating/updating the demo merchant |
| `orders` | file | At least one dataset required | Orders/order-line CSV or supported tabular file |
| `payments` | file | No | Payments file |
| `settlements` | file | No | Settlements file |
| `returns` | file | No | Returns/refunds file |
| `expenses` | file | No | Expenses/obligations file |
| `inventory` | file | No | Inventory snapshots file |

For a complete first analysis, provide all six datasets. Partial later uploads are useful for correction/incremental demonstration, but missing datasets reduce metric confidence.

PowerShell example:

```powershell
curl.exe -X POST "http://localhost:8000/api/v1/uploads" `
  -F "merchant_id=M001" `
  -F "merchant_name=Acme Merchants" `
  -F "orders=@sample_data/demo/orders.csv;type=text/csv" `
  -F "payments=@sample_data/demo/payments.csv;type=text/csv" `
  -F "settlements=@sample_data/demo/settlements.csv;type=text/csv" `
  -F "returns=@sample_data/demo/returns.csv;type=text/csv" `
  -F "expenses=@sample_data/demo/expenses.csv;type=text/csv" `
  -F "inventory=@sample_data/demo/inventory.csv;type=text/csv"
```

Response shape:

```json
{
  "batch_id": "BATCH-1042",
  "merchant_id": "M001",
  "status": "validated_with_warnings",
  "rows_received": 18240,
  "rows_accepted": 18221,
  "rows_rejected": 19,
  "duplicates_removed": 42,
  "warnings": 13,
  "errors": 0,
  "datasets": {
    "orders": {
      "filename": "orders.csv",
      "rows_received": 12000,
      "rows_accepted": 11958,
      "rows_rejected": 42,
      "duplicates_removed": 42,
      "warnings": 0,
      "errors": 0
    }
  }
}
```

Batch statuses:

- `validated` — accepted without material warnings.
- `validated_with_warnings` — analysis may proceed, but the quality report must be reviewed.
- `rejected` — no usable rows or a critical file-level failure.

The API preserves raw upload records separately from cleaned canonical records. A rejected/duplicate row is not silently erased from the batch audit. Status aliases are mapped to dataset-specific canonical values; an unrecognised value produces an `unknown_status` error and that row is quarantined from clean analytics.

## Run analysis

### `POST /api/v1/analysis/run`

Request:

```json
{
  "merchant_id": "M001",
  "as_of_date": "2026-07-17",
  "opening_balance": 286400
}
```

`as_of_date` and `opening_balance` are optional. When omitted, the service uses documented merchant/source defaults. A supplied opening balance should represent available, unrestricted cash—not gross sales or pending payouts.

Example response:

```json
{
  "merchant_id": "M001",
  "calculated_at": "2026-07-17T08:30:00Z",
  "overview": {
    "status": "ready"
  },
  "risk_alerts_generated": 18,
  "recommendations_generated": 6,
  "forecast_days": [7, 14, 30]
}
```

Re-running analysis is expected to replace/upsert derived summaries for the selected as-of context rather than duplicate business facts. Production evolution should add explicit idempotency keys and analysis-run version selection.

## Merchant analytics endpoints

All endpoints below are merchant-scoped.

| Method | Path | Important parameters |
| --- | --- | --- |
| `GET` | `/api/v1/merchants/{merchant_id}/overview` | `start_date`, `end_date` (ISO dates), optional `channel` |
| `GET` | `/api/v1/merchants/{merchant_id}/cashflow` | `days=7|14|30`, optional `opening_balance`, `as_of_date` |
| `GET` | `/api/v1/merchants/{merchant_id}/profitability` | optional `start_date`, `end_date`, `channel` |
| `GET` | `/api/v1/merchants/{merchant_id}/settlements` | optional `start_date`, `end_date`, `channel` |
| `GET` | `/api/v1/merchants/{merchant_id}/risk-alerts` | optional `status`, `level` |
| `GET` | `/api/v1/merchants/{merchant_id}/recommendations` | optional `status`, `severity` |
| `GET` | `/api/v1/merchants/{merchant_id}/narrative` | optional `start_date`, `end_date`, `channel`; deterministic executive wording with an optional approved aggregate-only rewrite |
| `GET` | `/api/v1/merchants/{merchant_id}/data-quality` | optional `batch_id` |

Dates are inclusive unless the OpenAPI description states otherwise. Clients should send both `start_date` and `end_date` for reproducible comparisons and display the analysis/data freshness returned by the API.

`channel` matches `orders.marketplace` case-insensitively. A channel response filters its order,
refund, settlement, product, category, customer, payment-method, monthly, and daily results as one
cohort. Since the current expense contract has no channel column, the response's `scope` object
discloses revenue-share allocation for shared and product-tagged expenses. Available bank cash and
cash forecasts remain merchant-wide and are explicitly labelled rather than falsely allocated.

### Cash-flow response

```json
{
  "merchant_id": "M001",
  "horizon_days": 14,
  "opening_balance": 124000,
  "expected_inflows": 186000,
  "expected_outflows": 231000,
  "projected_closing_balance": 79000,
  "minimum_balance": -12000,
  "shortage_date": "2026-07-29",
  "confidence": "baseline",
  "assumptions": {
    "method": "known schedules plus recent transparent averages"
  },
  "daily": [
    {
      "date": "2026-07-18",
      "opening_balance": 124000,
      "scheduled_settlements": 25000,
      "estimated_sales": 12000,
      "expected_refunds": 8000,
      "scheduled_expenses": 15000,
      "estimated_fees": 2000,
      "total_inflows": 37000,
      "total_outflows": 25000,
      "closing_balance": 136000
    }
  ]
}
```

The client must show the horizon, as-of context, assumptions, minimum balance, and shortage date. It must not present `confidence` as a calibrated probability unless the forecast has been formally calibrated and the field contract changes.

### Risk-alert item

```json
{
  "id": "ALERT-20491",
  "entity_type": "customer",
  "entity_id": "CUS-20491",
  "rule_code": "REPEATED_REFUNDS_V1",
  "risk_score": 81,
  "risk_level": "high",
  "title": "Repeated refunds above merchant baseline",
  "reasons": [
    "Five refunds in nine days",
    "Refund rate is 4.1 times the merchant average"
  ],
  "supporting_values": {
    "refund_count": 5,
    "window_days": 9,
    "rate_ratio": 4.1
  },
  "recommended_action": "Review order and return evidence manually",
  "status": "open",
  "created_at": "2026-07-17T08:30:00Z"
}
```

The score is a review priority. A client must not relabel it as “fraud probability.”

### Recommendation item

Recommendations include entity context, rule code, severity, rationale, action, supporting metric, potential impact text, lifecycle status, and generation time. Underlying values originate in deterministic analytics/rules.

## Human-review lifecycles

### `PATCH /api/v1/recommendations/{recommendation_id}/status`

Request:

```json
{
  "status": "in_progress"
}
```

Recommendation statuses are exactly `open`, `in_progress`, `completed`, or `dismissed`. The API rejects every other value.

### `PATCH /api/v1/risk-alerts/{alert_id}/status`

Risk-alert statuses are exactly `open`, `reviewed`, or `dismissed`. The status records a human workflow decision; it does not modify evidence or recalculate the rule score. A production version should additionally record actor, timestamp, previous status, reason, and tenant-authorisation evidence.

## Executive narrative

### `GET /api/v1/merchants/{merchant_id}/narrative`

This endpoint accepts the same optional `start_date`, `end_date`, and `channel` scope as the overview. It returns deterministic wording, exact `grounded_facts`, action themes, privacy metadata, and an `ai_status`. The 30-day liquidity facts are anchored to `end_date` when supplied. With `AI_SUMMARIES_ENABLED=false` (the default), no provider request is made. If an approved provider is configured, only aggregate bands and action themes are sent; direct customer and transaction identifiers are excluded. Any provider response containing digits is rejected so generated prose cannot introduce a new numeric claim. The deterministic response remains available on every provider failure.

## Reports

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/api/v1/merchants/{merchant_id}/reports/executive.csv` | Scoped executive data export; optional `start_date`, `end_date`, `channel` |
| `GET` | `/api/v1/merchants/{merchant_id}/reports/executive.pdf` | Scoped one-page executive evidence report; optional `start_date`, `end_date`, `channel` |

Clients must use the response `Content-Type` and filename headers. The selected scope is written into each artifact, and the forecast is anchored to the requested `end_date`. Exports are sensitive even in a real internal deployment and require the same merchant authorisation as interactive endpoints.

## Errors

FastAPI returns typed validation errors for malformed requests. The service should use these status families consistently:

| Status | Meaning | Client behavior |
| --- | --- | --- |
| `400` | Readable request but invalid business/file condition | Show the supplied explanation near the workflow |
| `404` | Merchant, batch, alert, or recommendation not found | Refresh selection; do not silently fall back to another merchant |
| `409` | Conflicting state/idempotency condition | Preserve user input and explain next action |
| `413` | Upload exceeds configured size | Show limit and request a smaller/partitioned source |
| `422` | Schema/query/body validation failed | Identify fields and retain form state |
| `500` | Unexpected server failure | Show a neutral error with trace/request ID when available; never expose stack details |
| `503` | Database/dependency unavailable | Mark live data unavailable; avoid presenting stale data as current |

Typical FastAPI validation response:

```json
{
  "detail": [
    {
      "loc": ["query", "days"],
      "msg": "Input should be 7, 14 or 30",
      "type": "literal_error"
    }
  ]
}
```

The portfolio frontend may deliberately show a clearly labelled deterministic demo when the API is offline. That is a presentation fallback, not an API error-recovery strategy and never masquerades as live merchant data.

## Security and production notes

The local prototype does not define a production authentication scheme. Therefore:

- do not expose it directly to the public internet;
- do not send real merchant/customer/payment data;
- treat `merchant_id` as a filter, not authorisation;
- use CORS only for trusted frontend origins;
- keep upload limits and file validation enabled;
- never include stack traces, credentials, or raw personal data in API errors.

A production API needs authenticated merchant/analyst identities, role/tenant checks on every resource, rate limiting, safe object storage and malware scanning for files, idempotency, audit logs, encryption, observability, and retention/deletion controls.
