# Power BI implementation guide

## Goal

The Power BI report is the executive reporting surface for MerchantShield. The repository includes an openable, source-controlled Power BI Project (PBIP/PBIR) for the synthetic demo and a production-target model specification for a later PostgreSQL connection. Both reuse the product's navy, teal, orange, and risk-red visual language.

## Included assets

- `powerbi/MerchantShield.pbip` — Power BI Desktop project entry point.
- `powerbi/MerchantShield.Report/` — PBIR report definition with three pages and 26 visuals, including two classic dropdown slicers per page.
- `powerbi/MerchantShield.SemanticModel/` — 13-table CSV-backed demo model with 11 relationships and 26 measures.
- `powerbi/merchantshield-theme.json` — brand colours and report defaults.
- `powerbi/model.md` — production-target dimensions, facts, grains, relationships, date roles, and formatting.
- `powerbi/measures.dax` — production-target source-controlled measure formulas.

## Prerequisites

- A current Power BI Desktop build on Windows with PBIP/PBIR support.
- The project located at `C:\Users\aryan\Downloads\portfolio\MerchantShield`, or permission to repoint the demo CSV source paths.
- PostgreSQL and a read-only BI user only when exercising the optional production-style connection.

Never publish the local database password or embed production credentials in the `.pbix`.

## 1. Open and refresh the bundled project

1. Open `powerbi/MerchantShield.pbip` in Power BI Desktop.
2. If prompted, enable the current PBIP/PBIR preview features and reopen Desktop.
3. Refresh the model. Its Power Query sources point to `C:\Users\aryan\Downloads\portfolio\MerchantShield\sample_data\demo`.
4. If the repository was moved, update each `File.Contents` source through **Transform data > Data source settings**, then apply changes.
5. Confirm the page tabs **Executive Overview**, **Cash Flow & Settlements**, and **Risk & Recommendations** appear.
6. Tie out the headline values to `sample_data/demo/merchant_metrics.csv`, `daily_cashflow.csv`, and `product_profitability.csv` before presenting screenshots.

Power BI Desktop is not installed in every development environment. The checked-in verifier validates PBIP/PBIR JSON, page/visual/model cross-references, CSV columns, and the declared official Microsoft schemas, but a final Desktop refresh remains a manual release check.

## 2. Optional: connect the production-style PostgreSQL model

Start and verify the local data services first:

```powershell
docker compose up -d db api
docker compose ps
```

Confirm the API health endpoint and run the demo seed/analysis path. The database defaults are documented in `.env.example`; use a unique password outside local development.

1. Open Power BI Desktop.
2. Select **Get data > PostgreSQL database**.
3. Server: `localhost:5432`.
4. Database: `merchantshield` unless changed in `.env`.
5. Choose **Import** for the portfolio report. It is simpler, faster for a small synthetic dataset, and avoids making the demo depend on a live database during every interaction.
6. Authenticate with the local PostgreSQL user.
7. Select curated views when provided; otherwise select the fact and dimension tables listed in `powerbi/model.md`.
8. Choose **Transform data** before loading.

For a real organisation, use an approved gateway, a least-privilege read-only account, parameterised environments, encrypted connections, and an agreed refresh/retention policy.

## 3. Transform and type data

In Power Query:

- set all keys to Text;
- set dates to Date and timestamps to Date/Time/Timezone where supported;
- use fixed decimal/currency types for amounts;
- use whole numbers for quantities, days, and alert counts;
- do not replace null amount/cost values with zero unless the source contract guarantees that meaning;
- retain `merchant_id`, `analysis_run_id`, and as-of fields;
- hide raw payload columns and direct identifiers from the report model;
- disable load for staging queries;
- name final model tables consistently with `Dim*` and `Fact*` conventions.

Create data-quality queries that count rejected/unmatched records rather than filtering them without disclosure.

## 4. Build the semantic model

Follow `powerbi/model.md`:

- one-to-many relationships from dimensions to facts;
- single-direction filtering by default;
- a marked `DimDate` table;
- inactive role-playing date relationships activated only by explicit measures;
- no direct fact-to-fact relationships;
- a dedicated `Measures` table;
- hidden technical keys and intermediate numeric columns in report view.

Avoid bidirectional relationships as a shortcut. They can create ambiguous filters and totals that disagree with the API.

## 5. Add measures

Create a blank `Measures` table and add the formulas from `powerbi/measures.dax`. Apply formats after each group:

| Measure group | Recommended format |
| --- | --- |
| Currency | `₹#,##0;[Red]-₹#,##0;₹0` |
| Currency (lakh-aware display) | Keep base value numeric; use visual display units or a clearly labelled lakh measure |
| Percent | `0.0%;[Red]-0.0%;0.0%` when formula returns a fraction |
| Days/counts | `0` or `0.0` as appropriate |
| Score | `0` with `/100` in the visual subtitle, not concatenated into the numeric measure |

Do not use `FORMAT()` for core measures because it converts numbers to text and harms sorting, conditional formatting, and aggregation.

## 6. Import the visual theme

1. Open **View > Themes > Browse for themes**.
2. Select `powerbi/merchantshield-theme.json`.
3. Confirm the imported theme is named **MerchantShield Premium**.
4. Use the semantic tokens consistently:

| Token | Hex | Meaning |
| --- | --- | --- |
| Deep navy | `#071E3D` | Navigation/header structure |
| Brand navy | `#0B315E` | Primary emphasis and selected state |
| Teal | `#11A88A` | Healthy/positive |
| Orange | `#FF7A32` | Attention/warning |
| Red | `#EF4B4B` | High risk/negative cash only |
| Ink | `#14213D` | Primary text |
| Muted | `#64748B` | Secondary text |
| Canvas | `#F5F7FA` | Report background |
| Border | `#E5EAF0` | Dividers and card outlines |

Colour must be paired with text, icons, or status labels. Use red sparingly so a genuine shortage or critical review state remains meaningful.

## 7. Authored report pages

The bundled PBIR uses a 1280 × 980 fit-to-page canvas so an 80 px filter rail can sit above the analytical content without covering cards or tables. Preserve the restrained 12-column grid, 20–24 px outer margins, 12–16 px card gaps, and no more than one dominant analytical question per page.

### Page 1 — Executive Overview

- Filter rail: synced `Merchants[business_name]` selector plus an order-date selector bound to `Orders[order_date]`.
- KPI cards: net sales, contribution profit, pending settlements, refund risk, and healthy orders.
- Net-sales and contribution-profit trend.
- Contribution profit by category.
- Product economics table with sales, contribution, and refund rate.

### Page 2 — Cash Flow & Settlements

- Filter rail: synced `Merchants[business_name]` selector plus a forecast-date selector bound to `Daily Cashflow[forecast_date]`.
- KPI cards for settled cash, pending cash, cash runway, and minimum forecast balance.
- Daily forecast closing cash with expected inflows and outflows.
- Settlement exception table with status and value.

### Page 3 — Risk & Recommendations

- Filter rail: synced `Merchants[business_name]` selector plus an alert-generation-date selector bound to `Risk Alerts[generated_at]`.
- KPI cards for refund value, refund risk score, healthy orders, and open alerts.
- Explainable risk queue with score, level, evidence, and review action.
- Prioritised recommendation queue with potential impact and lifecycle status.

The Streamlit product contains dedicated profitability, data-quality, settlement, reports, and settings workflows. If the BI artifact is expanded later, use those as the source questions for additional report pages instead of duplicating visuals without a decision purpose.

## 8. Interaction design

- Keep the three merchant slicers in the `MerchantShieldMerchant` sync group so a merchant selection follows the reader across pages.
- Keep date selectors page-scoped in the compact CSV demo: Overview uses order date, Cash Flow uses forecast date, and Risk uses alert-generation date. Do not sync those distinct fields or imply that one selection filters unrelated event-date roles.
- A page-scoped date affects only visuals reachable through that field's model relationships. For a production-wide date experience, use the governed `DimDate` and explicit role-playing relationships described in `powerbi/model.md`; do not add ambiguous active paths as a shortcut.
- Let a category selection filter products, returns, costs, and recommendations.
- Use drill-through from product or alert to a detail page with supporting values.
- Add report-page tooltips for formula definitions and allocation basis.
- Keep table headers visible and avoid horizontal scrolling for the main decision fields.
- Use bookmarks only when they simplify a scenario or metric explanation; avoid hidden states that make screenshots unreproducible.
- Display data freshness and active filters in a stable location.

## 9. Accessibility and human presentation

- Maintain strong text/background contrast.
- Keep body text at least 11 pt and important KPI labels at least 12 pt.
- Add alt text describing the insight, not merely the chart type.
- Do not rely on red/green alone; include symbols or labels.
- Use descriptive titles such as “Cash falls below zero on 1 Jun” rather than “Cash chart.”
- Sort statuses and periods logically rather than alphabetically.
- Show zero/negative reference lines and unit labels.
- Avoid decorative gauges when a card plus trend/target is clearer.

## 10. Validation checklist

For the same merchant, date range, currency, and analysis version, tie out:

| API/product value | Power BI measure |
| --- | --- |
| Gross sales | `[Gross Sales]` |
| Net sales | `[Net Sales]` |
| Refund amount | `[Refund Amount]` |
| Contribution profit | `[Contribution Profit]` |
| Contribution margin | `[Contribution Margin %]` |
| Settled cash | `[Settled Cash]` |
| Pending settlements | `[Pending Settlement Amount]` |
| Minimum forecast balance | `[Minimum Forecast Cash]` |
| High-risk alerts | `[High Risk Alerts]` |

Also verify:

- no fact rows disappear because of unmatched dimension keys;
- blank costs remain visible as data-quality issues;
- totals are stable when a non-related dimension is selected;
- returned/cancelled orders are handled once, not double-subtracted;
- inactive date relationships are activated only in the intended measure;
- report refresh time and analysis as-of time are both visible;
- Indian currency formatting does not change the underlying numeric scale.

Record any deliberate tolerance, such as rounding to two decimal places, in the report's methodology tooltip.

## 11. Publish responsibly

For a public portfolio:

- use synthetic data only;
- remove credentials and local server names;
- prefer screenshots or an offline demo file over a publicly reachable database;
- include the responsible-use statement;
- identify the report as a prototype, not an audited financial product;
- do not enable “Publish to web” for any non-synthetic or confidential dataset.

When a `.pbix` is eventually authored, commit it intentionally with screenshots and record the Power BI Desktop version. Keep the JSON theme, model notes, and DAX file as the reviewable source of truth for design and calculations.
