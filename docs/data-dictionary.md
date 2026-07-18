# MerchantShield data dictionary

## 1. Contract conventions

MerchantShield accepts six business datasets: orders, payments, settlements, returns, expenses, and inventory. CSV is the API's primary interchange format; the demo workbook mirrors the same sheets and columns.

Unless a table states otherwise:

- Column names use lowercase `snake_case`.
- IDs are strings and must be stable within a merchant.
- Dates use ISO `YYYY-MM-DD`; timestamps use ISO 8601 with a timezone when available.
- Amounts use major currency units (for example, `2499.00` rupees), not paise/cents.
- Amounts do not include currency symbols or thousands separators in CSV.
- The merchant's reporting currency is INR in the demo; one upload batch must not mix currencies.
- Blank strings are treated as missing, not as zero.
- Status values are trimmed and case-normalised before mapping to a canonical status. A value that
  does not resolve to the documented set produces an `unknown_status` error; its source row remains
  in the raw audit but is excluded from clean relational tables and analytics.
- Raw source values remain available for audit even when a canonical value is produced.

### File-level rules

| Rule | Expected behavior |
| --- | --- |
| Encoding | UTF-8, with UTF-8 BOM tolerated |
| Header | Exactly one header row; aliases below may be normalised |
| Delimiter | Comma for CSV |
| Maximum size | Controlled by `MAX_UPLOAD_SIZE_MB`; local default is 25 MB per request/file policy |
| Empty file | Reject as unusable |
| Unknown columns | Preserve where practical, ignore for core calculations, and report as informational |
| Duplicate rows | Preserve in raw layer; exclude exact duplicates from canonical analysis and report count |
| Critical invalid row | Quarantine/exclude from affected calculations and report evidence |

## 2. Orders

**File:** `orders.csv`
**Grain:** one product line in an order. For the MVP demo, each `order_id` normally maps to one product; a production model stores multi-line orders in `order_items`.
**Primary reference:** `order_id` (or `order_id` + product/line identity for multi-line source data).

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `order_id` | string | Yes | Non-blank source order identifier; may repeat across distinct products in one order |
| `merchant_id` | string | No | When supplied, must match the multipart form merchant; the form value is authoritative in the MVP |
| `order_date` | date | Yes | Cannot be implausibly after the upload timestamp |
| `marketplace` | string | Recommended | Marketplace/store, such as Amazon, Flipkart, Shopify, or Meesho; alias `channel` accepted |
| `product_id` | string | Yes | Must match inventory/product reference when that file is supplied |
| `customer_id` | string | Yes | Pseudonymous customer identifier; do not upload names or contact details |
| `quantity` | integer | Yes | Greater than zero |
| `sale_price` | decimal | Yes | Non-negative unit selling price; alias `selling_price` accepted |
| `discount` | decimal | No | Non-negative line discount; defaults to `0` only when genuinely absent by source definition |
| `product_cost` | decimal | Recommended | Non-negative unit cost; alias `unit_cost` accepted |
| `delivery_cost` | decimal | No | Delivery cost attributable to this order/product line |
| `product_name` | string | No | Display name used to derive the product dimension |
| `category` | string | No | Product category used for comparison baselines |
| `status` | enum | Yes | Canonical values: `pending`, `processing`, `confirmed`, `shipped`, `delivered`, `cancelled`, `returned` |
| `delivery_date` | date | No | Actual/expected delivery date; cannot precede order date |
| `city` | string | No | Coarse location for operational patterns; avoid full addresses |
| `device_id` | string | No | Pseudonymous device reference for synthetic risk rules only |

**Checks:** duplicate order identity, missing product/customer, invalid quantity, negative value, discount exceeding gross line value, unknown status, and dates outside the batch range.

## 3. Payments

**File:** `payments.csv`
**Grain:** one payment attempt or captured payment.
**Primary key:** `payment_id`.
**Foreign key:** `order_id` to orders.

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `payment_id` | string | Yes | Unique payment/attempt identifier |
| `order_id` | string | Yes | Must resolve to an uploaded or existing order |
| `payment_date` | date/timestamp | Yes | Normally on or after `order_date` |
| `amount` | decimal | Yes | Non-negative attempted/captured amount |
| `payment_status` | enum | Yes | `paid`, `failed`, `pending`, `refunded`, `partially_refunded`, `cancelled`; alias `status` accepted |
| `method` | string | Recommended | Card, UPI, wallet, COD, net banking, or provider method; alias `payment_method` accepted |
| `failure_reason` | string | No | Normalised/safe failure explanation when status is `failed` |

**Checks:** duplicate payment ID, unmatched order, impossible date order, negative amount/fee, inconsistent status, amount materially above the order value, and repeated failure pattern.

## 4. Settlements

**File:** `settlements.csv`
**Grain:** one settlement or payout line associated with a payment. A payment can have multiple lines for partial settlement or adjustments.
**Primary key:** `settlement_id`.
**Foreign key:** `payment_id` to payments.

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `settlement_id` | string | Yes | Unique settlement/payout line identifier |
| `payment_id` | string | Yes | Must resolve to a payment |
| `settlement_date` | date | No | Actual or stated payout date; blank while pending. Alias `settled_date` accepted |
| `gross_amount` | decimal | Yes | Gross payment amount represented by the line |
| `platform_fee` | decimal | No | Marketplace/platform deduction; alias `fee` accepted; defaults to zero when omitted |
| `payment_fee` | decimal | No | Payment-processing deduction |
| `reserve_held` | decimal | No | Amount temporarily held rather than paid; not treated as an expense |
| `settled_amount` | decimal | Yes | Amount transferred or expected after deductions; alias `net_amount` accepted |
| `status` | enum | Yes | `settled`, `pending`, `delayed`, `on_hold`, `partial`, or `exception`; common aliases are normalised |

**Checks:** unmatched payment, duplicate ID, settled date before payment/expected chronology, negative values, net amount greater than gross without an explained positive adjustment, and gross minus deductions failing to reconcile to net.

**Derived:**

```text
settlement_delay_days = max(0, settlement_date - payment_date)
reconciliation_gap = gross_amount - platform_fee - payment_fee - reserve_held - settled_amount
```

The MVP measures end-to-end time from payment to settlement. If a source-specific scheduled payout date is later added, scheduled-versus-actual variance must be labelled separately.

## 5. Returns and refunds

**File:** `returns.csv`
**Grain:** one return/refund event.
**Primary key:** `return_id`.
**Foreign key:** `order_id` to orders.

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `return_id` | string | Yes | Unique return/refund identifier |
| `order_id` | string | Yes | Must resolve to an order |
| `product_id` | string | No | Identifies the returned line within a multi-product order; derived from the order when unambiguous |
| `customer_id` | string | No | When supplied, must agree with the customer on the associated order |
| `return_date` | date/timestamp | Yes | Cannot precede the associated order date |
| `quantity` | integer | No | Returned units; must be positive and no greater than sold units |
| `reason` | string | Recommended | Normalised reason category while preserving original text separately |
| `refund_amount` | decimal | Yes | Non-negative amount; cumulative amount must not exceed eligible order value without review |
| `status` | enum | Yes | `requested`, `pending`, `approved`, `processed`, `refunded`, `rejected`, `chargeback`. A chargeback is included as a refund/negative merchant outcome and separately flagged for human evidence review |

**Checks:** unmatched order, duplicate return, date order, excessive amount/quantity, missing reason, and repeated customer/product patterns. An excessive refund is not silently capped; it becomes a high-severity validation/risk issue.

## 6. Expenses

**File:** `expenses.csv`
**Grain:** one expense, bill, or obligation.
**Primary key:** `expense_id`.

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `expense_id` | string | Yes | Unique expense identifier |
| `merchant_id` | string | No | When supplied, must match the upload merchant; the multipart form is authoritative in the MVP |
| `expense_date` | date | Yes | Recognition or invoice date |
| `expense_type` | enum/string | Yes | Expense category; alias `category` accepted; recommended values below |
| `product_id` | string | No | Direct product allocation when known |
| `amount` | decimal | Yes | Non-negative expense amount |
| `due_date` | date | No | Cash obligation date used by forecast |
| `paid_date` | date | No | Actual cash-out date |
| `status` | enum | No | `planned`, `pending`, `paid`, `cancelled`; aliases `due` and `scheduled` normalise to `pending`; inferred cautiously when absent |
| `description` | string | No | Short operational description without confidential data |

Recommended categories: `advertising`, `inventory_purchase`, `supplier`, `delivery`, `marketplace_fee`, `payment_fee`, `payroll`, `software`, `rent`, `tax`, and `other_operating`.

**Checks:** duplicate ID, negative amount, due date before recognition without explanation, paid date with inconsistent status, unknown product allocation, and unknown category.

## 7. Inventory

**File:** `inventory.csv`
**Grain:** one product stock movement/snapshot summary for a snapshot date.
**Primary key:** `inventory_id`.
**Foreign key:** `product_id` to a product derived from order lines.

| Column | Type | Required | Validation and meaning |
| --- | --- | --- | --- |
| `inventory_id` | string | Yes | Unique snapshot/movement summary identifier |
| `product_id` | string | Yes | Stable SKU/product identifier already present in orders |
| `snapshot_date` | date | Yes | Date to which the stock fields apply |
| `opening_stock` | integer | No | Units available at the start of the period, zero or greater; defaults to zero |
| `purchases` | integer | No | Units received during the period, zero or greater; defaults to zero |
| `sold_units` | integer | No | Units sold during the period, zero or greater; defaults to zero |
| `returned_units` | integer | No | Units returned to stock during the period, zero or greater; defaults to zero |
| `closing_stock` | integer | Yes | Units at snapshot close, zero or greater |
| `reorder_point` | integer | No | Inventory threshold, zero or greater |

**Derived:**

```text
expected_closing_stock = opening_stock + purchases + returned_units - sold_units
inventory_variance = closing_stock - expected_closing_stock
average_daily_units = sold units in lookback / lookback days
inventory_days_cover = closing_stock / average_daily_units
```

If average demand is zero, days cover is shown as unavailable/infinite rather than dividing by zero or forcing a restock recommendation.

## 8. Canonical relational tables

The target PostgreSQL model separates descriptive entities, business facts, upload governance, and derived outputs.

| Table | Grain / key | Purpose |
| --- | --- | --- |
| `merchants` | one row per `merchant_id` | Business identity, reporting currency, timezone, active state |
| `products` | one product per merchant | Name, category, SKU, current cost metadata |
| `customers` | one pseudonymous customer per merchant | Stable analysis identity without direct contact data |
| `orders` | one order header | Merchant, customer, channel, order date, order status |
| `order_items` | one product line in an order | Quantity, unit price, discount, cost, attributable delivery |
| `payments` | one payment attempt/capture | Amount, method, status, time, fee |
| `settlements` | one payout/settlement line | Expected/actual dates, deductions, net cash, status |
| `returns` | one return/refund event | Order/product, amount, quantity, reason, lifecycle status |
| `expenses` | one expense/obligation | Category, amount, allocation, due/paid dates, status |
| `inventory` | one product/location snapshot | Units, cost, reorder point, lead time, snapshot date |
| `upload_batches` | one submitted file set | Merchant, received time, status, counts, source metadata |
| `validation_errors` | one issue per source row/field | Severity, issue code, original value, resolution state |
| `merchant_metrics` | one merchant/period/analysis version | Executive KPIs and data freshness |
| `product_profitability` | one product/period/analysis version | Revenue, costs, returns, profit, margin, return rate |
| `daily_cashflow` | one merchant/date/scenario/version | Opening, known/estimated flows, closing balance |
| `risk_alerts` | one rule hit or grouped alert | Score, severity, evidence, rule version, review status |
| `recommendations` | one action recommendation | Target, metric evidence, expected impact, status |

Every table containing merchant data includes `merchant_id`. Derived tables also include an `as_of_date` or `analysis_run_id` so a report does not combine outputs from different analysis versions.

The demonstration `daily_cashflow.csv` also exposes `rounding_adjustment`. The live forecast calculates with full-precision rates but presents currency fields to two decimals; this field records the occasional one-paisa carry needed to reconcile displayed daily movements to the displayed closing balance. It is an audit field, not a cash-flow category.

## 9. Status normalisation

Examples of accepted source aliases and canonical values:

| Source values | Canonical value |
| --- | --- |
| `Paid`, `SUCCESS`, `captured` | `paid` |
| `fail`, `FAILED`, `declined` | `failed` |
| `awaiting payout`, `processing` | `processing` or `pending` according to entity |
| `refund`, `REFUNDED` | `refunded` |
| `delivered`, `complete` | `delivered` |
| `cancel`, `cancelled`, `canceled` | `cancelled` |

Mappings are entity-specific and versioned. Unknown statuses are not guessed; they produce a validation issue.

## 10. Validation issue schema

| Field | Meaning |
| --- | --- |
| `issue_id` | Stable generated issue identifier |
| `batch_id` | Upload batch that produced the issue |
| `source_name` | Orders, payments, settlements, returns, expenses, or inventory |
| `row_number` | Source row reference excluding the header |
| `record_id` | Business identifier when readable |
| `field_name` | Affected column, or blank for row/file issue |
| `issue_code` | Stable machine-readable code such as `UNMATCHED_PAYMENT_ORDER` |
| `severity` | `info`, `warning`, or `critical` |
| `message` | Human-readable explanation |
| `original_value` | Safe representation of the received value |
| `disposition` | `accepted`, `normalised`, `excluded`, or `needs_review` |

Critical examples include missing required IDs, unusable dates, negative core amounts, or broken relationships. Warnings include missing optional reasons or unknown product allocation where merchant-level totals can remain valid.

## 11. Metric dictionary

| Metric | Definition | Notes |
| --- | --- | --- |
| Gross sales | Sum of quantity x unit selling price | Before discounts/cancellations |
| Net sales | Gross sales - discounts - cancelled value | Excludes non-completed commerce |
| Return-adjusted revenue | Net sales - processed/approved refunds | State choice must be disclosed |
| Settled cash | Sum of paid settlement net amounts | Cash received, not sales booked |
| Pending settlements | Expected net amount not yet paid | Separate on-time processing from delayed |
| Contribution profit | Return-adjusted revenue - product cost - marketplace/payment fees - delivery - allocated advertising | Not statutory net profit |
| Contribution margin | Contribution profit / return-adjusted revenue | Blank when denominator is zero |
| Refund rate | Refunded delivered orders / delivered orders | Also disclose amount-weighted rate separately if used |
| Settlement delay | Actual settlement date - expected settlement date | Use zero for early/on-time in delay KPI; retain signed variance separately if desired |
| Reconciliation gap | Gross - deductions - net settlement | Tolerance and adjustment handling documented |
| Cash runway | Days until projected cash becomes negative | Horizon-capped; show `> horizon` when no shortage |
| Minimum forecast cash | Lowest daily closing balance in horizon | Scenario- and as-of-specific |
| Healthy orders % | Orders without critical quality/risk flags / eligible orders | Not a guarantee that remaining orders are fraudulent |
| Risk score | Capped sum of explainable rule points | Prioritisation signal only |

## 12. Recommended indexes

At minimum:

- all foreign keys;
- `(merchant_id, order_date)` on orders;
- `(merchant_id, customer_id)` and `(merchant_id, product_id)` on relevant facts;
- payment status and payment date;
- expected/actual settlement date and settlement status;
- return date and reason/category;
- expense due date and status;
- derived table `(merchant_id, as_of_date)` or analysis version;
- alert `(merchant_id, status, severity, created_at)`.

Indexes should follow observed query plans rather than being added indiscriminately.
