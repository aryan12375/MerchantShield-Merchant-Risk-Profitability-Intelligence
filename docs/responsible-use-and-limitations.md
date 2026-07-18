# Responsible use and limitations

## Purpose

MerchantShield is a decision-support prototype. It helps a merchant or authorised analyst reconcile commerce data, understand contribution profit, plan liquidity, and prioritise records for review.

It is not:

- a bank account, payment processor, or accounting ledger;
- financial, tax, legal, or investment advice;
- an automatic credit or loan approval system;
- proof that a customer or merchant committed fraud;
- a production-grade fraud, AML, sanctions, or identity system;
- a guaranteed prediction of future cash.

## Appropriate uses

- Explain the difference between booked sales, collected payments, and settled cash.
- Identify missing, inconsistent, or unmatched source records.
- Estimate short-horizon cash scenarios from declared assumptions.
- Find products whose return-adjusted contribution is weak or negative.
- Prioritise unusual refunds, cancellations, failures, and settlement delays for review.
- Generate evidence-linked operational recommendations.
- Demonstrate a realistic merchant analytics architecture using synthetic data.

## Prohibited or unsupported uses

- Automatically deny a refund, suspend a seller, close an account, or accuse a customer.
- Approve, price, reduce, or deny credit without an independently governed process and human review.
- Treat the health score as a regulated credit score or audited financial statement.
- Use protected or sensitive attributes, or proxies for them, to target adverse action.
- Upload real personal, bank-account, card, authentication, or confidential marketplace data into the portfolio deployment.
- Present a forecast as a promise, or hide uncertainty and data-quality limitations from a decision-maker.

## Risk alerts are review signals

An alert should answer four questions:

1. **What happened?** Example: five refunds occurred within nine days.
2. **Compared with what?** Example: the rate is 4.1 times the merchant average.
3. **Why was it scored this way?** Show the rule, points, threshold, and version.
4. **What should happen next?** Example: manually review order and return evidence.

A high score indicates that a rule found an unusual pattern. It does not establish intent. Legitimate reasons can include sizing problems, defective inventory, fulfilment errors, seasonal campaigns, duplicate gateway callbacks, a marketplace outage, or a changed return policy.

Reviewers must be able to mark an alert `reviewed` or `dismissed` and record a reason. Alert outcomes should later be used to evaluate rule precision, not to retroactively claim that every original flag was correct.

## Forecast limitations

The baseline forecast combines scheduled events with recent averages. It can be wrong when:

- sales, return, or payment-success patterns change suddenly;
- settlement dates move because of platform policy, holidays, reserves, or disputes;
- supplier or advertising obligations are missing or have incorrect due dates;
- opening cash excludes another account or includes restricted funds;
- refunds, chargebacks, or inventory purchases occur after the as-of timestamp;
- the historical window is sparse or not representative;
- a synthetic scenario is mistaken for a real forecast.

Every forecast view should display:

- the as-of date and horizon;
- opening cash and whether it was supplied or inferred;
- known versus estimated inflows and outflows;
- major assumptions and allocation methods;
- the minimum expected balance and first shortage date;
- a statement that the result is a scenario, not a guarantee.

Users should compare base, conservative, and optimistic assumptions before making a material commitment.

## Profitability limitations

Contribution profit is not the same as statutory net profit. It may exclude tax, depreciation, financing costs, owner compensation, overhead, and costs absent from the upload. Product-level results also depend on cost allocation. Shared advertising or operating expenses must be labelled with their allocation method; unallocated expenses must remain visible.

Refunded revenue and product cost treatment can differ by whether returned stock is resellable. The prototype uses documented simplifications and is not a replacement for the merchant's accountant or general ledger.

## Data-quality safeguards

MerchantShield should not silently coerce a materially invalid record. The expected controls are:

- required-column and type checks;
- stable IDs and duplicate detection;
- order-to-payment-to-settlement relationship checks;
- refund-to-order amount checks;
- non-negative quantity and amount checks where appropriate;
- valid date order and status normalisation;
- missing cost and allocation warnings;
- raw record retention and a downloadable issue report.

Critical issues should exclude affected records from derived metrics or mark the analysis incomplete. Warnings may permit analysis, but their row count and financial value must be disclosed.

## Privacy and security

The repository's demo data must be synthetic. Do not place real names, addresses, email addresses, phone numbers, bank details, card data, credentials, or marketplace exports in Git.

If the concept were productionised:

- collect only fields needed for the stated purpose;
- pseudonymise customer and payment identifiers in analytics;
- encrypt data in transit and at rest;
- isolate every merchant tenant at the API and database layers;
- use least-privilege roles and auditable administrative access;
- define retention, deletion, correction, and export processes;
- scan uploaded files and store them outside the application container;
- treat logs, exports, and BI extracts as sensitive data;
- complete privacy, security, legal, and compliance review.

## Optional AI summaries

AI is not required for calculations or rules. MerchantShield implements an optional wording adapter behind `GET /api/v1/merchants/{merchant_id}/narrative`; it is disabled by default. If an approved provider is explicitly configured, it may translate already-calculated themes into clearer language under these enforced constraints:

- send aggregates or synthetic examples only;
- remove customer names and direct identifiers;
- provide the allowed facts and require the model to stay within them;
- render all values from structured data, not from generated prose;
- label AI-generated wording and preserve the deterministic source recommendation;
- do not permit the model to approve credit, allege fraud, or invent causality;
- retain a non-AI fallback.

The provider payload contains aggregate bands and action themes rather than exact values or direct identifiers. Exact amounts and dates are rendered from the structured `grounded_facts` returned by the deterministic service. Provider text containing a digit is rejected, and timeouts, malformed responses, or missing configuration all fall back to deterministic wording. Enabling this path still requires an organisation-specific privacy, security, procurement, and model-governance review.

## Evaluation before real use

Before any real merchant pilot, evaluate at least:

- reconciliation accuracy against known payouts;
- calculation unit tests and sample-to-report tie-outs;
- forecast absolute error and shortage-warning precision by horizon;
- alert precision, recall where labels exist, false-positive burden, and subgroup effects;
- recommendation acceptance, dismissal, and measured outcome;
- data-quality issue detection rate;
- tenant-isolation, upload security, and permission tests;
- incident response and rollback procedures.

## Honest portfolio language

Use language such as:

> MerchantShield is a working decision-support prototype built with synthetic data. It demonstrates explainable merchant profitability, payout reconciliation, cash-flow scenarios, and review-oriented risk rules. Production use would require internal data integration, security and privacy controls, formal validation, and regulatory approval.

Avoid claims that a bank, marketplace, or payment company can deploy the repository unchanged, that it prevents fraud, or that its forecasts and health scores are institutionally validated.
