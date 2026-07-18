# MerchantShield

**Financial health, cash-flow foresight, and explainable risk monitoring for small e-commerce sellers.**

MerchantShield answers the question behind a merchant's sales number:

> How much am I actually making, when will the cash arrive, where am I losing money, and could I run short soon?

It combines orders, payments, marketplace settlements, refunds, operating expenses, advertising, and inventory records into one decision-support product. The prototype is designed for small marketplace and direct-to-consumer sellers, while also demonstrating how a bank, payment company, marketplace, or lending fintech could support merchants more effectively.

MerchantShield is a working analytics prototype. It does **not** move money, approve credit, accuse customers of fraud, or replace accounting, compliance, or human risk review.

![MerchantShield premium overview](docs/screenshots/merchantshield-overview.png)

## Product experience

The Streamlit application provides ten focused workflows:

1. **Merchant overview** — a concise financial-health score, urgent warnings, core KPIs, and the latest data status.
2. **Data upload** — guided ingestion for orders, payments, settlements, returns, expenses, and inventory.
3. **Data quality** — missing IDs, duplicates, invalid values, broken relationships, and downloadable issue details.
4. **Product profitability** — return-adjusted revenue, allocated costs, contribution margin, return rate, and restock context.
5. **Cash-flow forecast** — transparent 7-, 14-, and 30-day inflow/outflow projections with the first expected shortage date.
6. **Settlement reconciliation** — settled, pending, delayed, held, and exception amounts separated from completed sales.
7. **Refund and risk monitoring** — explainable review flags with evidence, severity, status, and recommended next action.
8. **Recommendations** — deterministic actions tied to measured values, never invented numbers.
9. **Reports** — downloadable executive PDF/CSV, data-quality output, and Power BI handoff assets.
10. **Settings** — API connection, merchant context, notification preferences, and responsible-use controls.

The visual system follows a restrained premium-fintech direction: deep navy structure, generous white space, teal for healthy movement, orange for attention, and red reserved for genuine risk. See [the Power BI guide](docs/power-bi-guide.md) for the exact design tokens shared by both dashboard surfaces.

## Enhancements added beyond the core brief

The finished prototype also includes multi-merchant workspaces, a data-health centre with row-level auditability, a cash-flow scenario lab, alert and recommendation workflow statuses, executive PDF/CSV exports, an openable source-controlled Power BI project, a formula-backed demonstration workbook with reconciliation checks, intentional bad-data fixtures, a zero-setup SQLite development fallback, and an optional aggregate-only narrative wording layer that is disabled by default. Live responses use empty, visibly missing values rather than inheriting the bundled Acme demo. These additions support realistic review and demonstration workflows without changing the core product into a payment, lending, or automated fraud-decision system.

For a line-by-line mapping from the original requirements to code and verification evidence, see [requirements-traceability.md](docs/requirements-traceability.md).

## Core calculations

```text
Gross sales = quantity x sale price

Net sales = gross sales - discounts - cancellations

Return-adjusted revenue = net sales - refunds

Contribution profit = return-adjusted revenue
                      - product cost
                      - marketplace and payment fees
                      - delivery cost
                      - allocated advertising

Contribution margin % = contribution profit / return-adjusted revenue x 100

Daily closing cash = opening cash + expected inflows - expected outflows
```

For this prototype, merchant `opening_cash` is a **current bank-available cash snapshot**, not a historical period-opening balance. The overview therefore shows it directly and does not replay previously settled payouts, paid expenses, or completed refunds into the same balance. Cash runway is calculated from the 30-day forecast as calendar days from its as-of date to the first negative closing balance, or the selected horizon when no shortage is forecast.

Forecasts begin with known settlements, refund schedules, and dated expenses, then use recent transparent averages for unknown future activity. Risk flags are rule-based and preserve their supporting evidence.

The overview and profitability APIs accept an optional `channel` filter. Orders, refunds, payouts,
products, customers, daily/monthly series, and payment methods are scoped to that marketplace.
Because expense uploads do not carry a source channel, shared expenses are allocated by the selected
channel's active gross-sales share; product-tagged expenses use that product's channel share. Every
filtered response discloses the allocation factors. Bank-available cash and its forecast remain
merchant-wide and are labelled as such.

## Architecture

```text
Merchant browser
      |
      v
Streamlit frontend (8501)
      |  HTTP/JSON + multipart uploads
      v
FastAPI backend (8000)
      |  validation, analytics, forecast, risk rules
      v
PostgreSQL (5432)
      |
      +---- Power BI semantic model
      +---- optional aggregate-only narrative layer
```

The browser does not calculate financial or risk metrics. Business logic belongs to the backend, and PostgreSQL preserves source, validated, and derived records separately. Read [architecture.md](docs/architecture.md) for boundaries, data flow, and design decisions.

## Repository map

```text
MerchantShield/
|-- backend/                 FastAPI routes, schemas, models, and services
|-- frontend/                Streamlit application and presentation helpers
|-- sql/                     Relational schema, indexes, views, and analysis SQL
|-- tests/                   Unit, analytics, and API integration checks
|-- sample_data/             Synthetic demo inputs and workbook (generated)
|-- powerbi/                 Openable PBIP/PBIR report and semantic-model sources
|-- docs/                    Product, API, data, demo, and governance guides
|-- scripts/                 Developer bootstrap, run, and verification helpers
|-- docker-compose.yml       PostgreSQL + API + Streamlit local stack
|-- requirements.txt         Backend and developer Python dependencies
`-- .env.example             Safe configuration template
```

Generated uploads, databases, logs, secrets, and local environment folders are intentionally excluded from version control.

## Quick start with Docker

Prerequisites: Docker Desktop with Docker Compose.

```powershell
Copy-Item .env.example .env
docker compose up --build
```

On a fresh PostgreSQL volume, Compose runs `sql/create_tables.sql` and then `sql/views.sql` through
PostgreSQL's ordered init directory before the API becomes healthy. SQLAlchemy's `create_all` is
idempotent against those existing tables. Init scripts intentionally do not rerun on an existing
volume; use `docker compose down --volumes` only when you explicitly want a clean database.

Then open:

- Streamlit product: `http://localhost:8501`
- FastAPI documentation: `http://localhost:8000/docs`
- API health: `http://localhost:8000/health`

Stop the stack with `docker compose down`. Add `--volumes` only when you intentionally want to discard the local PostgreSQL data volume.

## Local Python setup

Python 3.11 or 3.12 is recommended.

```powershell
./scripts/bootstrap.ps1
./scripts/dev.ps1
```

The bootstrap script creates `.venv`, installs the backend and frontend dependencies, and runs the lightweight project verifier. The development launcher safely parses `.env` into process environment variables without evaluating it, then opens the API and Streamlit as separate processes. To use the zero-setup SQLite fallback supported by the backend, leave `DATABASE_URL` unset; to exercise the full target architecture, use the PostgreSQL URL from `.env.example` or run the `db` service with Docker.

For the recommended zero-setup SQLite demo, do not create `.env`; the safe development defaults seed the synthetic merchant automatically. Create it with `Copy-Item .env.example .env` only when PostgreSQL is available and you intentionally want the full database configuration.

## API and input contracts

- [API guide](docs/api-guide.md) — endpoint intent, examples, errors, and integration notes.
- [Data dictionary](docs/data-dictionary.md) — required and optional columns, types, relationships, and validation behavior.
- Interactive OpenAPI documentation — `/docs` while the backend is running.

The upload flow retains an immutable raw layer and creates a separate validated layer. Exact duplicates can be excluded from analysis, but the original batch remains auditable. Records that would materially distort financial results are quarantined or surfaced for review instead of being silently repaired.

## Power BI

The `powerbi/` directory contains a source-controlled Power BI Project (PBIP), rather than an unverifiable fabricated `.pbix` binary:

- `MerchantShield.pbip` — the project entry point for Power BI Desktop.
- `MerchantShield.Report/` — a PBIR report with three authored pages and 26 visuals, including a merchant and an explicitly scoped date slicer on every page.
- `MerchantShield.SemanticModel/` — a CSV-backed 13-table semantic model with 11 relationships and 26 measures.
- `merchantshield-theme.json` — importable dashboard theme.
- `model.md` and `measures.dax` — the production-target star-schema and measure reference for a future PostgreSQL-connected report.

Open `MerchantShield.pbip` in a current Power BI Desktop build. The bundled model points to the final project's `sample_data/demo` CSV directory; follow [docs/power-bi-guide.md](docs/power-bi-guide.md) to refresh it, relocate the data source, connect a production-style PostgreSQL model, and tie out totals against the API.

## Quality checks

```powershell
./scripts/check.ps1
```

The check runs project-structure validation, Python compilation, Ruff checks when available, and pytest. It does not need production data and must not send information to an external service.

For a release audit with internet access and the optional `jsonschema` package, run `python scripts/verify_project.py --official-schemas`. This also validates every PBIP/PBIR document against its declared official Microsoft schema.

## Responsible use

Risk scores are prioritisation signals, not proof of misconduct. Cash-flow forecasts are scenarios, not guarantees. The application is designed around evidence, transparent rules, human review, dismissible alerts, and clear limitations. Read [responsible-use-and-limitations.md](docs/responsible-use-and-limitations.md) before presenting the prototype to a bank, marketplace, payment company, or merchant.

## Demo

Use only the synthetic merchant dataset provided with this repository. The recommended walkthrough shows a business that is profitable overall but experiences a temporary liquidity gap because supplier obligations and expected refunds arrive before marketplace payouts. See [demo-walkthrough.md](docs/demo-walkthrough.md).

The repository also ships a short, deterministic product walkthrough in `docs/walkthrough/merchantshield-product-walkthrough.webm`, assembled from verified frames of the real Streamlit interface rather than generated mockups. Serve the repository locally and open `scripts/walkthrough-recorder.html` to rebuild the WebM from the checked-in frames; `scripts/build_walkthrough.py` can additionally produce an animated WebP fallback.

## Project status

MerchantShield is a portfolio-grade decision-support prototype intended to demonstrate:

- sound financial calculations and SQL modelling;
- realistic payout and refund reconciliation;
- transparent cash-flow forecasting;
- explainable risk and recommendation rules;
- a usable web product plus a recruiter-ready BI reporting path;
- privacy, auditability, limitations, and human-review thinking.

Production adoption would additionally require real source integrations, identity and access management, encryption and key management, tenant isolation, observability, disaster recovery, security testing, model/rule governance, privacy review, and legal/compliance approval.
