# MerchantShield Power BI Project

Open `MerchantShield.pbip` in Power BI Desktop with the PBIP/PBIR preview features enabled. The project contains a source-controlled semantic model and three report pages with 26 authored visuals.

Each page starts with two real classic dropdown slicers. The merchant slicers all bind to `Merchants[business_name]` and share the `MerchantShieldMerchant` sync group. The date slicers are deliberately page-scoped because the compact CSV demo model has distinct date roles and no unsafe catch-all calendar relationship:

- Executive Overview: `Orders[order_date]`;
- Cash Flow & Settlements: `Daily Cashflow[forecast_date]`;
- Risk & Recommendations: `Risk Alerts[generated_at]`.

A page-scoped date filters only visuals reachable from that field's relationship context. It must not be described as filtering unrelated event-date roles. The production-target model in `model.md` documents the governed role-playing-date design for broader date analysis.

The semantic model imports the generated CSV assets from:

`C:\Users\aryan\Downloads\portfolio\MerchantShield\sample_data\demo`

If the project is moved, update the `File.Contents` paths in `MerchantShield.SemanticModel/model.bim` or use Power BI's data source settings. Import `merchantshield-theme.json` for the navy, teal and risk-orange visual language.

The model includes explainable DAX measures for true contribution profit, settlements, refund risk, cash runway and forecast cash. All data is synthetic.

The JSON project, relationships, slicer field bindings, visual bounds, and Microsoft schemas are validated in CI. Power BI Desktop is still required for the final refresh-and-render check.
