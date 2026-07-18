# MerchantShield synthetic demo data

Generated deterministically for portfolio demonstrations. All merchants, customers, orders, devices and financial values are synthetic.

- Transaction date range: 17 January 2026 to 15 July 2026
- Analysis as of: 17 July 2026
- Currency: INR
- Clean CSVs are ready for the Upload Data workflow.
- The Excel workbook contains the same datasets plus an auditable dashboard and checks sheet.
- `daily_cashflow.csv` includes a disclosed `rounding_adjustment` (net INR 0.04 over 30 days) so its two-decimal daily presentation reconciles exactly to the API's full-precision balance carry.
- Use `../quality_test` to exercise validation errors.
