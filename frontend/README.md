# MerchantShield frontend

Premium Streamlit dashboard for MerchantShield's merchant profitability,
liquidity, settlement and refund-risk workflows.

## Run locally

From the project root:

```powershell
python -m pip install -r frontend/requirements.txt
$env:MERCHANTSHIELD_API_URL = "http://localhost:8000"
streamlit run frontend/app.py --server.port 8501
```

The app starts with `MERCHANTSHIELD_MERCHANT_ID=M001` unless another ID is
provided, then exposes every merchant returned by the live API in the global
workspace selector. Merchant-specific filters and scenario state are reset on
switch. If the FastAPI health check is unavailable, the complete UI remains
interactive with a deterministic INR demo dataset. The sidebar clearly labels
that mode; uploads are validated locally but are not represented as persisted.

## Views

- Overview: workflow, KPIs, profit/cash charts, payout issues, risk and actions.
- Upload Data: six named source uploads, previews, templates, validation and an
  analysis trigger.
- Data Quality: source completeness, matching, lineage and issue resolution.
- Profitability: contribution-profit waterfall, trend and product unit economics.
- Cash Flow: 7/14/30-day forecast, shortage warning and adjustable scenarios.
- Settlements: payout ageing, deductions, reconciliation and batch-level detail.
- Refund Risk: transparent risk drivers, products, customer patterns and rules.
- Recommendations: prioritized explainable actions with local/API resolution.
- Reports: CSV/HTML exports and backend-generated executive PDF support.
- Settings: merchant profile, thresholds, alerts and API connection controls.

The top **Export report** control downloads the backend executive PDF whenever
the API is healthy. It gracefully falls back to a standalone HTML executive
brief in demo mode or if PDF generation is unavailable.
