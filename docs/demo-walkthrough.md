# MerchantShield demo walkthrough

## Demo goal

In eight to ten minutes, show that MerchantShield distinguishes profitability from liquidity, traces the gap between sales and payouts, identifies return-adjusted product problems, and makes review-oriented recommendations.

The central story is:

> Acme Merchants is profitable overall, but delayed settlements, scheduled supplier payments, and expected refunds create a temporary cash shortage. A few products and customer patterns deserve review, but the system does not make accusations or automatic decisions.

Use the synthetic demo data only. The Streamlit fallback is deterministic so a portfolio presentation remains stable if the API is unavailable; for the strongest technical demonstration, run the full API and PostgreSQL stack.

## Before presenting

1. From the project root, copy `.env.example` to `.env`.
2. Start `docker compose up --build`.
3. Confirm `http://localhost:8000/health` returns a healthy response.
4. Open `http://localhost:8501` and allow the first page to finish loading.
5. Check that the displayed data source is the API rather than fallback data when demonstrating integration.
6. Use a 1440 x 900 or larger browser window at 100% zoom.
7. Close unrelated tabs, notifications, terminals containing secrets, and personal browser profiles.
8. If presenting Power BI, refresh it before the meeting and confirm the date and merchant filters match the app.

The deterministic frontend story uses an as-of date of **17 July 2026**. The shipped sample covers January–July, while the default dashboard scope is **17 June–17 July 2026**. When presenting the live API, use the values shown in the active scope and preserve the same narrative rather than memorising an unfiltered total.

## 1. Open with the business problem — 45 seconds

Suggested narration:

> A seller can see strong marketplace sales and still be short of usable cash. Refunds, advertising, fees, reserves, supplier bills, and payout delays all arrive on different schedules. MerchantShield brings those records together so the seller can see real contribution profit, reconcile payouts, anticipate a liquidity gap, and review unusual activity.

Point out the date range, merchant, data freshness, and the statement that this is decision support.

## 2. Merchant overview — 90 seconds

Start with the headline metrics for **Acme Merchants**:

- GMV: approximately **₹1.95 lakh**;
- return-adjusted contribution profit: approximately **₹8,175**;
- contribution margin: **5.0%**;
- available cash: approximately **₹2.86 lakh**;
- delayed settlements: approximately **₹2,550**;
- refund risk score: **68**, shown as a review priority rather than proof.

Explain the key distinction:

> The merchant is profitable on the analysed orders, but not all revenue is in the bank. Profitability and short-term liquidity are different questions.

Use the profit trend and cash forecast to connect the KPIs. Point to the as-of date and shortage marker instead of relying on colour alone.

## 3. Data upload and quality — 75 seconds

Open the upload/data-quality workflow and show the six source contracts:

- orders;
- payments;
- settlements;
- returns;
- expenses;
- inventory.

Explain that MerchantShield preserves a raw batch, normalises a separate canonical layer, and reports problems. Highlight examples such as unmatched payout references, duplicate payment IDs, or unknown product allocations.

Suggested narration:

> A premium chart is not useful if its inputs are wrong. The product tells the analyst which records were excluded, normalised, or still need review instead of silently repairing them.

If available, download the issue report and show that it includes source, row, severity, reason, and disposition without exposing real personal information.

## 4. Profitability — 90 seconds

Open product profitability and walk through the contribution bridge:

```text
Sales
- refunds
- product cost
- advertising
- marketplace/payment fees
- delivery
= contribution profit
```

Use **Wireless Earbuds Mini** or **Linen Co-ord Set** as the pressure point. The demo shows that high revenue does not necessarily mean healthy return-adjusted margin. Explain the allocation basis for advertising and shared expenses, and point out that contribution profit is not an audited statutory net-profit figure.

Show a healthier comparison product to demonstrate that the recommendation engine prioritises trade-offs rather than labelling every return as bad.

## 5. Settlement reconciliation — 75 seconds

Open settlements and identify:

- gross payment value;
- platform/payment deductions;
- reserve or adjustment;
- net payout;
- expected/actual settlement timing;
- reconciled, processing, delayed, held, or exception status.

Highlight the delayed amount and oldest exceptions.

Suggested narration:

> Completed sales do not become available cash immediately. This view explains why the marketplace payout differs from booked sales and which records need operational follow-up.

Do not imply that every delay is platform misconduct; schedules, reserves, disputes, and data mismatches can all be legitimate causes.

## 6. Cash-flow forecast — 90 seconds

Switch between 7-, 14-, and 30-day horizons. In the deterministic demo, the forecast reaches a minimum of **−₹10,887.84** and flags **29 July 2026** as the first shortage date—12 days after the 17 July as-of date.

Point out:

- opening available cash;
- known marketplace payouts;
- supplier and advertising obligations;
- refund reserve;
- estimated inflows/outflows;
- minimum balance and first negative date.

Suggested narration:

> The business is profitable overall, but scheduled outflows arrive before some payouts. The baseline is transparent: each day's closing balance becomes the next day's opening balance. This is a scenario based on current data, not a guarantee.

If scenario controls are present, reduce or defer a planned inventory purchase and show the effect without presenting it as financial advice.

## 7. Refund and risk review — 75 seconds

Show one product alert and one customer-pattern alert. Expand the evidence:

- rule name and version;
- observed count/rate/amount;
- merchant or category comparison;
- points and severity;
- recommended manual action;
- status (`open`, `reviewed`, or `dismissed`).

Say explicitly:

> This alert prioritises a review. It is not an accusation of fraud and should not automatically deny a refund or suspend a customer.

Mention legitimate explanations such as sizing, product quality, fulfilment, or gateway duplication.

## 8. Recommendations — 60 seconds

Close with actions tied to evidence:

- follow up on delayed settlements;
- preserve a refund reserve before the next supplier cycle;
- pause or reduce advertising on a weak return-adjusted product;
- delay restocking a high-return product with sufficient days of inventory;
- review a repeated-refund cohort manually;
- resolve unmatched source records to increase confidence.

Point out priority, affected entity, supporting metric, expected impact, effort, and workflow status. Explain that the first version uses deterministic rules. The optional wording adapter is already implemented but disabled by default; it can rewrite aggregate themes only, while exact values remain structured and deterministic.

## 9. Technical close — 45 seconds

Summarise the implementation:

- Streamlit for the operator experience;
- FastAPI for typed endpoints and business logic;
- pandas/NumPy for validation and transparent analytics;
- SQLAlchemy and PostgreSQL for relational integrity;
- explicit SQL and curated views for analysis;
- pytest for financial, forecast, and risk-rule checks;
- Power BI for the executive semantic model and recruiter-facing report.

End with the honest boundary:

> This is a working portfolio prototype built with synthetic data. Production use would require real integrations, authentication and tenant isolation, security and privacy controls, formal validation, and compliance review.

## Likely questions

### Why Streamlit instead of React?

The project prioritises data modelling, SQL, financial logic, analytics, and decision quality. Streamlit provides a usable web workflow while the separate FastAPI boundary preserves production-style backend structure.

### Why not machine learning for the first forecast?

With limited synthetic history, a transparent baseline is more defensible. It can be backtested and compared with advanced methods later without pretending complexity equals accuracy.

### Is the risk score a fraud score?

No. It is a capped sum of explainable review rules. It prioritises evidence for a person and supports dismissal/review status.

### How do Power BI and Streamlit stay consistent?

Both use the same canonical metric definitions. The shipped portable PBIP reads generated synthetic CSV facts and is tied out by the release verifier; the production-style path repoints those queries to curated PostgreSQL facts/views. The validation checklist compares the report and API for the same merchant, date range, and analysis version.

### What did you add beyond basic charts?

The product includes data-quality governance, raw-versus-validated separation, settlement reconciliation, explainable alert evidence, cash timing rather than revenue-only analysis, recommendation lifecycle, inventory-days context, an offline deterministic demo, and a source-controlled Power BI semantic-model specification.
