# MerchantShield architecture

## 1. Scope and design principles

MerchantShield is a merchant decision-support prototype with three jobs:

1. Reconcile what was sold, collected, refunded, deducted, and settled.
2. Estimate whether upcoming inflows can cover upcoming obligations.
3. Surface explainable product, settlement, refund, and payment patterns for human review.

The architecture deliberately separates presentation, business logic, storage, and reporting. A chart is never the system of record, the browser never owns a financial formula, and a risk score never becomes an automatic adverse decision.

Key principles:

- **Traceable:** every headline number can be connected to source records and a documented formula.
- **Layered:** raw uploads, validated records, and derived summaries remain logically separate.
- **Explainable:** forecasts identify assumptions; alerts retain rule hits and supporting values.
- **Merchant-scoped:** queries and derived records carry a merchant identifier even in a one-merchant demo.
- **Fail visible:** data-quality failures produce issues instead of silently producing confident metrics.
- **Human in control:** recommendations can be reviewed, dismissed, or actioned; alerts are not accusations.

## 2. System context

```mermaid
flowchart LR
    Merchant["Merchant or analyst"] -->|"Browser"| UI["Streamlit product"]
    UI -->|"HTTP/JSON and multipart files"| API["FastAPI service"]
    API --> Validate["Validation and cleaning"]
    Validate --> Analytics["Profit, settlement, forecast, and risk services"]
    Validate --> DB[("PostgreSQL")]
    Analytics --> DB
    DB --> API
    DB --> BI["Power BI semantic model"]
    Analytics --> Narrative["Optional aggregate-only narrative layer"]
    Narrative --> API
```

The optional narrative layer is implemented as a disabled-by-default wording adapter. It receives only aggregate bands and action themes, never direct customer/transaction identifiers or authority to calculate metrics. Generated wording containing digits is rejected, and every failure returns the deterministic narrative and exact structured facts.

## 3. Runtime components

| Component | Local address | Responsibility | Must not do |
| --- | --- | --- | --- |
| Streamlit frontend | `http://localhost:8501` | Navigation, upload controls, filters, charts, alerts, and recommendations | Reimplement financial formulas or risk scoring |
| FastAPI backend | `http://localhost:8000` | Input validation, orchestration, calculations, forecasts, rules, API schemas, and errors | Trust an upload without checks or return unexplained scores |
| PostgreSQL | `localhost:5432` | Relational integrity, source and derived records, indexes, auditability | Act as an unstructured file dump |
| Power BI | Desktop/service | Executive reporting over curated database views | Recalculate business definitions differently from the backend |

For a lightweight local demo, the backend may use SQLite. PostgreSQL remains the target relational architecture; the checked-in Power BI project intentionally reads the shipped CSV snapshot so the walkthrough is portable, while `sql/views.sql` and the model guide define the production PostgreSQL connection path.

## 4. Code boundaries

```text
backend/
|-- main.py             application creation, middleware, router registration
|-- models/             persistence models
|-- schemas/            validated request and response contracts
|-- routes/             thin HTTP handlers
`-- services/           validation, analytics, forecast, risk, recommendations

frontend/
|-- app.py              Streamlit entrypoint and navigation
|-- api_client.py       backend transport and error adaptation
|-- demo_data.py        deterministic, synthetic offline fallback
`-- pages/helpers       presentation-only page and chart functions
```

Routes should validate and delegate. Services should remain callable from tests without an HTTP server. Presentation code should display API results without altering their financial meaning.

## 5. Upload and analysis sequence

```mermaid
sequenceDiagram
    actor User
    participant UI as Streamlit
    participant API as FastAPI
    participant V as Validation service
    participant DB as PostgreSQL
    participant A as Analytics services

    User->>UI: Select merchant and six source files
    UI->>API: POST /api/v1/uploads (multipart)
    API->>DB: Create upload batch metadata
    API->>V: Parse and validate each source
    V->>DB: Preserve raw facts and validation issues
    V->>DB: Insert accepted canonical records
    API-->>UI: Batch status, row counts, warnings
    UI->>API: POST /api/v1/analysis/run
    API->>A: Calculate metrics, forecast, alerts, actions
    A->>DB: Upsert versioned derived summaries
    API-->>UI: Analysis run status and freshness
    UI->>API: GET merchant dashboard resources
    API-->>UI: Scoped, typed JSON responses
```

### Raw and validated layers

The prototype should maintain the following logical layers even if the physical implementation is simplified:

1. **Batch metadata:** who/what merchant, file names, checksums where available, received time, row counts, and status.
2. **Raw layer:** the received values before cleaning. Raw data is append-only for the batch.
3. **Validation issues:** source, row reference, field, issue code, severity, original value, and disposition.
4. **Canonical layer:** typed, normalised, relational records accepted for analysis.
5. **Derived layer:** merchant metrics, daily cash flow, product profitability, risk alerts, and recommendations tied to an analysis timestamp/version.

Exact duplicates may be excluded from canonical calculations, but their occurrence and original batch membership remain visible.

## 6. Relational model

The core entity chain is:

```mermaid
erDiagram
    MERCHANT ||--o{ PRODUCT : owns
    MERCHANT ||--o{ CUSTOMER : serves
    MERCHANT ||--o{ ORDER : receives
    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : sold_as
    ORDER ||--o{ PAYMENT : paid_by
    PAYMENT ||--o{ SETTLEMENT : settled_by
    ORDER ||--o{ RETURN : may_create
    MERCHANT ||--o{ EXPENSE : incurs
    PRODUCT ||--o{ INVENTORY : stocked_as
    MERCHANT ||--o{ UPLOAD_BATCH : submits
    UPLOAD_BATCH ||--o{ VALIDATION_ERROR : produces
    MERCHANT ||--o{ DAILY_CASHFLOW : forecasts
    PRODUCT ||--o{ PRODUCT_PROFITABILITY : summarizes
    MERCHANT ||--o{ RISK_ALERT : receives
    MERCHANT ||--o{ RECOMMENDATION : receives
```

Every fact table is merchant-scoped. Foreign keys enforce the order-to-payment-to-settlement chain. Checks prevent negative quantities and negative monetary values where those values would represent invalid source data; signed amounts are reserved for intentionally modelled ledgers or adjustments.

## 7. Analytics design

### Profitability

Calculations occur at merchant, period, category, and product level. Shared costs require an explicit allocation basis. The recommended hierarchy is:

1. Use a supplied `product_id` allocation when present.
2. Allocate campaign costs using attributed sales or clicks when supplied.
3. Allocate remaining shared costs by return-adjusted revenue.
4. Label the result as allocated, record the method, and expose unallocated cost separately.

Never hide an unallocated amount merely to make product totals balance.

### Settlement reconciliation

The reconciliation chain compares payment gross value with platform/payment deductions and net settled value. It distinguishes:

- paid and reconciled;
- processing within the expected schedule;
- pending beyond the expected date;
- partially settled;
- unmatched or exception records.

`settlement_delay_days` is calculated from the payment or expected settlement date according to the metric label; the chosen basis must be consistent in API and BI views.

### Cash-flow forecast

The baseline forecast is intentionally transparent:

```text
closing_cash[d] = opening_cash[d]
                + known_inflows[d]
                + estimated_inflows[d]
                - known_outflows[d]
                - estimated_outflows[d]

opening_cash[d + 1] = closing_cash[d]
```

`Merchant.opening_cash` is the prototype's current bank-available snapshot. Historical payouts and outflows are retained for analysis but are not replayed into that snapshot, which avoids double counting. `cash_runway_days` is derived from this same forecast: calendar days from the as-of date to the first negative closing balance, capped at the selected horizon when no shortage occurs.

Known inflows include scheduled settlements and approved pending payments. Known outflows include dated supplier bills, advertising bills, purchases, and scheduled refunds. Estimates use recent daily or day-of-week sales, success rate, refund rate, delivery cost, and fee patterns. Responses must expose the horizon, as-of date, input assumptions, first negative-balance date, and minimum balance.

### Risk and recommendations

Rule outputs contain:

- score and severity;
- rule identifier and version;
- plain-language reason;
- supporting values and comparison baseline;
- recommended manual action;
- lifecycle status (`open`, `reviewed`, or `dismissed`).

Recommendations are deterministic conditions over calculated metrics. An optional language model may rewrite approved text but cannot modify evidence or numbers.

## 8. Power BI path

The shipped, portable Power BI Project uses the generated synthetic CSV layer in `sample_data/demo` so a reviewer can open it without a live database. Its measures and relationships are generated from the same canonical calculation contract and are reconciled by `scripts/verify_project.py`.

The documented production-style path replaces those CSV Power Query sources with curated PostgreSQL tables or views. It must retain conformed merchant, product, customer, channel, and date dimensions with profitability, settlement, refund, cash-flow, and risk facts rather than connecting directly to raw uploads.

Power BI totals must reconcile to the API for the same merchant, date range, and analysis version. See [power-bi-guide.md](power-bi-guide.md) and the source-controlled assets in `powerbi/`.

## 9. Visual architecture

Both dashboard surfaces share these semantic tokens:

| Role | Value | Use |
| --- | --- | --- |
| Deep navy | `#071E3D` | Navigation and highest-emphasis structure |
| Brand navy | `#0B315E` | Primary actions, titles, selected states |
| Healthy teal | `#11A88A` | Positive movement and healthy status |
| Attention orange | `#FF7A32` | Warnings and near-term action |
| Risk red | `#EF4B4B` | Negative balance and high-severity risk only |
| Ink | `#14213D` | Body text |
| Muted | `#64748B` | Secondary text and labels |
| Canvas | `#F5F7FA` | Page background |
| Border | `#E5EAF0` | Dividers and card boundaries |
| White | `#FFFFFF` | Card surfaces |

The interface favours a clear grid, short labels, direct annotations, and visible provenance over decorative effects. Colour is never the only carrier of meaning.

## 10. Deployment and production gaps

`docker-compose.yml` runs PostgreSQL, FastAPI, and Streamlit for local evaluation. It is not a production topology. A production version additionally requires:

For a fresh local database volume, the PostgreSQL image executes the mounted schema scripts in
lexical order: `10-create_tables.sql`, then `20-create_views.sql`. Only after those scripts finish can
the health check release the API. The API's ORM bootstrap is deliberately idempotent, so it can use
the reviewable SQL-created tables without dropping or redefining them. Existing volumes retain their
schema and data; later production changes require versioned migrations rather than init-script reuse.

- authenticated identities, roles, and tenant isolation;
- encrypted transport, secret management, and encryption at rest;
- malware scanning and safe object storage for uploads;
- database migrations, backups, and disaster-recovery testing;
- request limits, background jobs, retries, and idempotency controls;
- structured logging, metrics, tracing, alerting, and runbooks;
- security, privacy, legal, and financial-control review;
- rule and forecast version governance with monitoring;
- retention and deletion policies for customer-level data.

Those gaps are explicit product boundaries, not hidden future polish.
