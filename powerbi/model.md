# MerchantShield Power BI semantic model

## Model intent

Power BI is a reporting consumer of MerchantShield's curated data, not a second analytics engine. Backend services and SQL views own validation, allocation, forecast construction, risk rules, and recommendation generation. DAX handles filter-context aggregation and report-specific comparisons.

All facts must be filtered by merchant and analysis version/as-of context. Do not combine daily profitability from one run with a cash forecast from another.

## Recommended model tables

Rename database views/tables to the report names below during Power Query load.

### Dimensions

| Report table | Key | Important attributes |
| --- | --- | --- |
| `DimDate` | `date_key` / `date` | Year, quarter, month number/name, week, day, fiscal attributes if needed |
| `DimMerchant` | `merchant_id` | Merchant name, currency, timezone, segment, active state |
| `DimProduct` | `product_key` | Merchant ID, product ID/SKU, product name, category, brand |
| `DimCustomer` | `customer_key` | Merchant ID and pseudonymous customer ID only |
| `DimChannel` | `channel_key` | Marketplace, payment channel/provider, channel group |
| `DimRiskRule` | `risk_rule_key` | Rule ID, version, category, threshold description, maximum points |
| `DimAnalysisRun` | `analysis_run_id` | Merchant ID, as-of date/time, batch ID, rule version, forecast version, status |

`DimProduct` and `DimCustomer` use surrogate model keys or a merchant-qualified key so IDs from two merchants cannot collide.

### Facts

| Report table | Grain | Core fields |
| --- | --- | --- |
| `FactProductProfitability` | product x date/period x analysis run | gross/net/return-adjusted revenue; product, delivery, advertising, marketplace, and payment costs; contribution; delivered/refunded order counts; units; inventory days |
| `FactOrderLine` | one order-product line | merchant/product/customer/channel; order date/status; quantity; unit sale, discount, product and delivery cost |
| `FactPayment` | one payment attempt/capture | order, payment date, method, amount, status, failure reason |
| `FactSettlement` | one payout line | payment/channel; settlement date/status; gross, platform/payment fees, reserve held, net amount, delay, reconciliation gap |
| `FactReturn` | one return/refund event | order/product/customer; return date; amount, reason, status |
| `FactExpense` | one expense/obligation | expense type; product allocation; recognition/due/paid dates; amount; status |
| `FactInventorySnapshot` | product x snapshot date | opening, purchases, sold, returned, closing stock, reorder point |
| `FactDailyCashflow` | merchant x forecast date x scenario x analysis run | opening cash, known/estimated inflows/outflows, closing cash, shortage flag |
| `FactMerchantMetrics` | merchant x period/as-of x analysis run | health score, available cash, data-quality score, key reconciled totals |
| `FactRiskAlert` | one alert/rule hit | merchant/product/customer/order/rule; score, severity, affected amount, evidence, status, created/reviewed times |
| `FactRecommendation` | one recommendation | category/target; severity, impact amount, effort, evidence metric, workflow status |
| `FactValidationIssue` | one issue per batch/source row/field | source, issue code, severity, disposition, affected amount |

Use `FactProductProfitability` for profitability totals because it contains backend-approved allocations. Use raw business facts for operational drill-through and independent reconciliation—not to silently rebuild allocated product contribution differently.

## Relationships

All primary relationships are one-to-many with filtering from dimension to fact.

```text
DimMerchant      1 ---> * every merchant-scoped fact
DimDate          1 ---> * active business date on each fact
DimProduct       1 ---> * FactProductProfitability, FactOrderLine,
                         FactReturn, FactInventorySnapshot, allocated FactExpense
DimCustomer      1 ---> * FactOrderLine, FactReturn, FactRiskAlert
DimChannel       1 ---> * FactOrderLine, FactPayment, FactSettlement
DimRiskRule      1 ---> * FactRiskAlert
DimAnalysisRun   1 ---> * derived facts
```

Settings:

- Cross-filter direction: **Single** by default.
- Referential integrity: enable only after validation proves it.
- Many-to-many: avoid; create a bridge with explicit grain when unavoidable.
- Auto date/time: turn off for the report.
- Fact-to-fact relationships: do not create.

## Date roles

Use active relationships for the page's default analytical date:

| Fact | Active date | Inactive roles |
| --- | --- | --- |
| Product profitability | period/date | analysis as-of date |
| Orders | order date | delivery date |
| Payments | payment date | — |
| Settlements | settlement date | expected/scheduled date when available |
| Returns | return date | original order date via dimensions/bridge only if required |
| Expenses | expense date | due date, paid date |
| Inventory | snapshot date | — |
| Daily cash flow | forecast date | analysis as-of date |
| Risk alerts | created date | reviewed date |
| Recommendations | generated date | action/review date |

Measures using due, paid, expected, or reviewed dates must activate the intended inactive relationship with `USERELATIONSHIP`. Never switch relationships by page without making the measure name clear.

### Bundled CSV demo filter rail

The checked-in PBIR intentionally uses page-specific date slicers rather than pretending that the compact 13-table CSV model has a universal date context:

| Report page | Date slicer | Honest scope |
| --- | --- | --- |
| Executive Overview | `Orders[order_date]` | Order-date context and facts reachable through the order relationship path |
| Cash Flow & Settlements | `Daily Cashflow[forecast_date]` | Forecast-date context for Daily Cashflow visuals; settlement event dates remain separate |
| Risk & Recommendations | `Risk Alerts[generated_at]` | Alert-generation context; recommendation generation dates remain separate |

Every page also contains a classic merchant slicer bound to `Merchants[business_name]`; those three slicers share the `MerchantShieldMerchant` sync group. The date slicers are deliberately not synced. A future production model should replace the page-specific compromise with `DimDate` and governed active/inactive role relationships, then update measures with `USERELATIONSHIP` where required. A naive calendar joined actively to every fact would introduce multiple paths through Orders → Payments → Settlements and can produce ambiguous or over-constrained results.

## DimDate

Create a contiguous date table covering at least the minimum source date through the maximum forecast date. A model calculation can begin with:

```DAX
DimDate =
VAR MinDate = DATE(2024, 1, 1)
VAR MaxDate = DATE(2027, 12, 31)
RETURN
ADDCOLUMNS(
    CALENDAR(MinDate, MaxDate),
    "Date Key", VALUE(FORMAT([Date], "yyyymmdd")),
    "Year", YEAR([Date]),
    "Quarter", "Q" & FORMAT([Date], "Q"),
    "Month Number", MONTH([Date]),
    "Month", FORMAT([Date], "mmm"),
    "Year Month", FORMAT([Date], "yyyy-MM"),
    "Weekday Number", WEEKDAY([Date], 2),
    "Weekday", FORMAT([Date], "ddd")
)
```

Sort `Month` by `Month Number`, `Weekday` by `Weekday Number`, and mark `DimDate[Date]` as the date table. Adjust the range to loaded data in a governed production model.

## Measures table

Create a blank table:

```DAX
Measures = { BLANK() }
```

Hide its generated value column and store all report measures there. Add display folders:

- `01 Sales and profit`
- `02 Payments and settlements`
- `03 Cash flow`
- `04 Returns and risk`
- `05 Data quality`
- `06 Recommendations`

Definitions live in `measures.dax`.

## Analysis-version control

For a single-run portfolio report, filter `DimAnalysisRun[status]` to `completed` and the latest as-of timestamp. For historical comparison, users must select a run explicitly or the model must provide a governed “latest completed run per merchant” view.

Do not use a global maximum analysis time across all merchants; one merchant may have a newer run than another.

## Hidden and visible fields

Hide:

- surrogate keys and foreign keys;
- raw payload/JSON columns;
- row-level personal or device identifiers from report authors unless required for a restricted review page;
- intermediate allocated-cost columns when an approved measure exists;
- technical timestamps not meaningful to users.

Expose:

- business IDs required for drill-through;
- source/batch and analysis freshness;
- allocation method and forecast scenario;
- risk evidence and rule version;
- data-quality disposition.

## Currency and units

Store base amounts as numeric values in the merchant's currency. The demo model is INR. Avoid pre-dividing values into thousands/lakhs in Power Query because it makes reconciliation harder. Use visual display units or explicitly named measures.

Recommended formats:

```text
₹#,##0;[Red]-₹#,##0;₹0
0.0%;[Red]-0.0%;0.0%
0.0 "days"
0 "/100"
```

Percent measures in `measures.dax` return fractions suitable for a percentage format.

## Tie-out rules

Before publishing:

1. Filter one merchant, period, and analysis run.
2. Reconcile gross sales, refunds, contribution profit, settled/pending cash, and minimum forecast cash to the API.
3. Verify that every fact row either matches a dimension or maps to an explicit “Unknown / needs review” member.
4. Confirm that a product/category selection affects all intended visuals and no unrelated date role changes totals.
5. Check that fee/expense sources are deduplicated; a marketplace fee represented in settlements and expenses must be counted once in contribution logic.
6. Confirm refunds and cancellations are not subtracted twice.
7. Keep an as-of timestamp and active-filter summary visible on every executive page.
