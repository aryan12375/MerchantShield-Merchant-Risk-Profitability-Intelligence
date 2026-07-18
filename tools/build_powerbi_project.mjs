import fs from "node:fs/promises";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "..");
const POWERBI = path.join(ROOT, "powerbi");
const MODEL_DIR = path.join(POWERBI, "MerchantShield.SemanticModel");
const REPORT_DIR = path.join(POWERBI, "MerchantShield.Report");
const DEFINITION_DIR = path.join(REPORT_DIR, "definition");
const PAGES_DIR = path.join(DEFINITION_DIR, "pages");
const FINAL_DATA_ROOT = "C:\\Users\\aryan\\Downloads\\portfolio\\MerchantShield\\sample_data\\demo";

const schema = {
  pbip: "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
  pbism: "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
  pbir: "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
  report: "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.2.0/schema.json",
  version: "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
  pages: "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
  page: "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
  visual: "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.7.0/schema.json",
};

const tableDefinitions = [
  {
    name: "Merchants",
    file: "merchants.csv",
    columns: [
      ["merchant_id", "string"], ["business_name", "string"], ["marketplace", "string"],
      ["opening_cash_balance", "double", "₹#,##0"], ["reserve_balance", "double", "₹#,##0"],
      ["plan", "string"], ["currency", "string"],
    ],
  },
  {
    name: "Orders",
    file: "orders.csv",
    columns: [
      ["order_id", "string"], ["merchant_id", "string"], ["order_date", "dateTime", "yyyy-mm-dd"],
      ["product_id", "string"], ["quantity", "int64", "0"], ["sale_price", "double", "₹#,##0"],
      ["discount", "double", "₹#,##0"], ["customer_id", "string"], ["status", "string"],
      ["delivery_date", "dateTime", "yyyy-mm-dd"], ["marketplace", "string"], ["city", "string"], ["device_id", "string"],
    ],
  },
  {
    name: "Payments",
    file: "payments.csv",
    columns: [
      ["payment_id", "string"], ["order_id", "string"], ["payment_date", "dateTime", "yyyy-mm-dd"],
      ["method", "string"], ["amount", "double", "₹#,##0"], ["payment_status", "string"], ["failure_reason", "string"],
    ],
  },
  {
    name: "Settlements",
    file: "settlements.csv",
    columns: [
      ["settlement_id", "string"], ["payment_id", "string"], ["settlement_date", "dateTime", "yyyy-mm-dd"],
      ["gross_amount", "double", "₹#,##0"], ["platform_fee", "double", "₹#,##0"], ["payment_fee", "double", "₹#,##0"],
      ["reserve_held", "double", "₹#,##0"], ["settled_amount", "double", "₹#,##0"], ["status", "string"],
    ],
  },
  {
    name: "Returns",
    file: "returns.csv",
    columns: [
      ["return_id", "string"], ["order_id", "string"], ["product_id", "string"], ["customer_id", "string"],
      ["return_date", "dateTime", "yyyy-mm-dd"], ["refund_amount", "double", "₹#,##0"], ["reason", "string"], ["status", "string"],
    ],
  },
  {
    name: "Expenses",
    file: "expenses.csv",
    columns: [
      ["expense_id", "string"], ["merchant_id", "string"], ["expense_date", "dateTime", "yyyy-mm-dd"], ["expense_type", "string"],
      ["amount", "double", "₹#,##0"], ["due_date", "dateTime", "yyyy-mm-dd"], ["status", "string"], ["product_id", "string"],
    ],
  },
  {
    name: "Products",
    file: "products.csv",
    columns: [
      ["product_id", "string"], ["merchant_id", "string"], ["sku", "string"], ["product_name", "string"], ["category", "string"],
      ["unit_cost", "double", "₹#,##0"], ["selling_price", "double", "₹#,##0"], ["delivery_cost", "double", "₹#,##0"],
      ["inventory_on_hand", "int64", "0"], ["reorder_point", "int64", "0"], ["supplier_lead_days", "int64", "0"], ["return_rate", "double", "0.0%"],
    ],
  },
  {
    name: "Inventory",
    file: "inventory.csv",
    columns: [
      ["inventory_id", "string"], ["product_id", "string"], ["snapshot_date", "dateTime", "yyyy-mm-dd"],
      ["opening_stock", "int64", "0"], ["purchases", "int64", "0"], ["sold_units", "int64", "0"],
      ["returned_units", "int64", "0"], ["closing_stock", "int64", "0"], ["reorder_point", "int64", "0"],
    ],
  },
  {
    name: "Daily Cashflow",
    file: "daily_cashflow.csv",
    columns: [
      ["merchant_id", "string"], ["forecast_date", "dateTime", "yyyy-mm-dd"], ["opening_balance", "double", "₹#,##0"],
      ["scheduled_settlements", "double", "₹#,##0"], ["estimated_sales", "double", "₹#,##0"], ["expected_refunds", "double", "₹#,##0"],
      ["advertising_payments", "double", "₹#,##0"], ["supplier_payments", "double", "₹#,##0"], ["operating_expenses", "double", "₹#,##0"],
      ["estimated_fees", "double", "₹#,##0"],
      ["expected_inflows", "double", "₹#,##0"], ["expected_outflows", "double", "₹#,##0"], ["closing_balance", "double", "₹#,##0"], ["is_shortage", "boolean"],
      ["rounding_adjustment", "double", "₹0.00"],
    ],
  },
  {
    name: "Product Profitability",
    file: "product_profitability.csv",
    columns: [
      ["merchant_id", "string"], ["product_id", "string"], ["sku", "string"], ["product_name", "string"], ["category", "string"],
      ["gross_revenue", "double", "₹#,##0"], ["discount_amount", "double", "₹#,##0"], ["refunded_revenue", "double", "₹#,##0"],
      ["cancellation_value", "double", "₹#,##0"],
      ["product_cost", "double", "₹#,##0"], ["platform_fees", "double", "₹#,##0"], ["delivery_cost", "double", "₹#,##0"],
      ["advertising", "double", "₹#,##0"], ["actual_contribution_profit", "double", "₹#,##0"], ["contribution_margin", "double", "0.0%"],
      ["return_rate", "double", "0.0%"], ["inventory_on_hand", "int64", "0"], ["inventory_days", "int64", "0"],
    ],
  },
  {
    name: "Risk Alerts",
    file: "risk_alerts.csv",
    columns: [
      ["alert_id", "string"], ["merchant_id", "string"], ["entity_type", "string"], ["entity_id", "string"], ["risk_score", "int64", "0"],
      ["risk_level", "string"], ["title", "string"], ["reason", "string"], ["recommended_action", "string"], ["status", "string"], ["generated_at", "dateTime", "yyyy-mm-dd"],
    ],
  },
  {
    name: "Recommendations",
    file: "recommendations.csv",
    columns: [
      ["recommendation_id", "string"], ["merchant_id", "string"], ["severity", "string"], ["subject", "string"],
      ["recommendation", "string"], ["potential_impact", "string"], ["status", "string"], ["generated_at", "dateTime", "yyyy-mm-dd"],
    ],
  },
];

const daxMeasures = [
  ["Gross Sales", "SUMX(Orders, Orders[quantity] * Orders[sale_price])", "₹#,##0"],
  ["Discounts", "SUM(Orders[discount])", "₹#,##0"],
  ["Cancellation Value", "CALCULATE(SUMX(Orders, Orders[quantity] * Orders[sale_price] - Orders[discount]), Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})", "₹#,##0"],
  ["Net Sales", "[Gross Sales] - [Discounts] - [Cancellation Value]", "₹#,##0"],
  ["Refunds", "CALCULATE(SUM(Returns[refund_amount]), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})))", "₹#,##0"],
  ["Product Cost", "CALCULATE(SUMX(Orders, Orders[quantity] * RELATED(Products[unit_cost])), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})))", "₹#,##0"],
  ["Delivery Cost", "CALCULATE(SUMX(Orders, Orders[quantity] * RELATED(Products[delivery_cost])), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})))", "₹#,##0"],
  ["Platform Fees", "CALCULATE(SUM(Settlements[platform_fee]), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})))", "₹#,##0"],
  ["Payment Fees", "CALCULATE(SUM(Settlements[payment_fee]), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"})))", "₹#,##0"],
  ["Advertising", "CALCULATE(SUM(Expenses[amount]), Expenses[expense_type] = \"Advertising\", TREATAS(VALUES(Products[product_id]), Expenses[product_id]))", "₹#,##0"],
  ["Contribution Profit", "[Net Sales] - [Refunds] - [Product Cost] - [Delivery Cost] - [Platform Fees] - [Payment Fees] - [Advertising]", "₹#,##0;[Red]-₹#,##0"],
  ["Contribution Margin", "DIVIDE([Contribution Profit], [Net Sales] - [Refunds], 0)", "0.0%"],
  ["Operating Overhead", "CALCULATE(SUM(Expenses[amount]), NOT (Expenses[expense_type] IN {\"Advertising\", \"Inventory purchase\"}))", "₹#,##0"],
  ["Operating Profit", "[Contribution Profit] - [Operating Overhead]", "₹#,##0;[Red]-₹#,##0"],
  ["Settled Cash", "SUMX(FILTER(Settlements, Settlements[status] IN {\"settled\", \"paid\", \"completed\"} || (NOT(ISBLANK(Settlements[settlement_date])) && Settlements[settled_amount] > 0)), Settlements[settled_amount])", "₹#,##0"],
  ["Pending Settlement Gross", "SUMX(FILTER(Settlements, NOT(Settlements[status] IN {\"settled\", \"paid\", \"completed\"} || (NOT(ISBLANK(Settlements[settlement_date])) && Settlements[settled_amount] > 0))), Settlements[gross_amount])", "₹#,##0"],
  ["Pending Settlements", "SUMX(FILTER(Settlements, NOT(Settlements[status] IN {\"settled\", \"paid\", \"completed\"} || (NOT(ISBLANK(Settlements[settlement_date])) && Settlements[settled_amount] > 0))), MAX(0, Settlements[gross_amount] - Settlements[platform_fee] - Settlements[payment_fee] - Settlements[reserve_held]))", "₹#,##0"],
  ["Refund Rate", "DIVIDE(CALCULATE(DISTINCTCOUNT(Returns[order_id]), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"}))), CALCULATE(DISTINCTCOUNT(Orders[order_id]), FILTER(Orders, NOT (Orders[status] IN {\"cancelled\", \"failed\", \"rejected\"}))), 0)", "0.0%"],
  ["Healthy Orders", "1 - [Refund Rate]", "0.0%"],
  ["Refund Risk Score", "MIN(100, 23 + CALCULATE(COUNTROWS(Returns), Returns[reason] = \"Repeated refund pattern\") * 4 + CALCULATE(COUNTROWS(Settlements), Settlements[status] = \"delayed\"))", "0 \"/100\""],
  ["Cash Runway Days", "VAR AsOfDate = MIN('Daily Cashflow'[forecast_date]) - 1 VAR ShortageDate = MINX(FILTER(ALLSELECTED('Daily Cashflow'), 'Daily Cashflow'[closing_balance] < 0), 'Daily Cashflow'[forecast_date]) RETURN IF(ISBLANK(ShortageDate), BLANK(), MAX(0, DATEDIFF(AsOfDate, ShortageDate, DAY)))", "0 \"days\""],
  ["Forecast Closing Cash", "MAXX(TOPN(1, 'Daily Cashflow', 'Daily Cashflow'[forecast_date], DESC), 'Daily Cashflow'[closing_balance])", "₹#,##0;[Red]-₹#,##0"],
  ["Minimum Forecast Cash", "MIN('Daily Cashflow'[closing_balance])", "₹#,##0;[Red]-₹#,##0"],
  ["Expected Inflows", "SUM('Daily Cashflow'[expected_inflows])", "₹#,##0"],
  ["Expected Outflows", "SUM('Daily Cashflow'[expected_outflows])", "₹#,##0"],
  ["Open Risk Alerts", "CALCULATE(COUNTROWS('Risk Alerts'), 'Risk Alerts'[status] = \"open\")", "0"],
];

function powerQueryType(type) {
  return { string: "type text", int64: "Int64.Type", double: "type number", dateTime: "type date", boolean: "type logical" }[type];
}

function buildTable(definition) {
  const transforms = definition.columns.map(([name, type]) => `{\"${name}\", ${powerQueryType(type)}}`).join(", ");
  return {
    name: definition.name,
    columns: definition.columns.map(([name, dataType, formatString]) => ({
      name,
      dataType,
      sourceColumn: name,
      summarizeBy: ["int64", "double"].includes(dataType) ? "sum" : "none",
      ...(formatString ? { formatString } : {}),
    })),
    partitions: [{
      name: definition.name,
      mode: "import",
      source: {
        type: "m",
        expression: [
          "let",
          `    Source = Csv.Document(File.Contents(\"${FINAL_DATA_ROOT}\\${definition.file}\"), [Delimiter=\",\", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),`,
          "    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
          `    Typed = Table.TransformColumnTypes(PromotedHeaders, {${transforms}})`,
          "in",
          "    Typed",
        ],
      },
    }],
  };
}

const measureTable = {
  name: "Measures",
  columns: [{ name: "Value", dataType: "int64", sourceColumn: "Value", summarizeBy: "none", isHidden: true }],
  measures: daxMeasures.map(([name, expression, formatString]) => ({ name, expression, formatString, displayFolder: "Merchant health" })),
  partitions: [{
    name: "Measures",
    mode: "import",
    source: { type: "m", expression: ["let", "    Source = #table(type table [Value = Int64.Type], {{1}})", "in", "    Source"] },
  }],
};

const relationships = [
  ["rel_products_merchants", "Products", "merchant_id", "Merchants", "merchant_id"],
  ["rel_expenses_merchants", "Expenses", "merchant_id", "Merchants", "merchant_id"],
  ["rel_cashflow_merchants", "Daily Cashflow", "merchant_id", "Merchants", "merchant_id"],
  ["rel_risk_merchants", "Risk Alerts", "merchant_id", "Merchants", "merchant_id"],
  ["rel_recommendations_merchants", "Recommendations", "merchant_id", "Merchants", "merchant_id"],
  ["rel_orders_products", "Orders", "product_id", "Products", "product_id"],
  ["rel_payments_orders", "Payments", "order_id", "Orders", "order_id"],
  ["rel_settlements_payments", "Settlements", "payment_id", "Payments", "payment_id"],
  ["rel_returns_orders", "Returns", "order_id", "Orders", "order_id"],
  ["rel_inventory_products", "Inventory", "product_id", "Products", "product_id"],
  ["rel_profit_products", "Product Profitability", "product_id", "Products", "product_id"],
].map(([name, fromTable, fromColumn, toTable, toColumn]) => ({
  name, fromTable, fromColumn, toTable, toColumn, fromCardinality: "many", toCardinality: "one", crossFilteringBehavior: "oneDirection",
}));

const modelBim = {
  name: "MerchantShield",
  compatibilityLevel: 1601,
  model: {
    culture: "en-US",
    sourceQueryCulture: "en-US",
    defaultPowerBIDataSourceVersion: "powerBI_V3",
    discourageImplicitMeasures: true,
    tables: [...tableDefinitions.map(buildTable), measureTable],
    relationships,
    annotations: [{ name: "MerchantShieldDataPath", value: FINAL_DATA_ROOT }],
  },
};

const columnField = (entity, property) => ({ Column: { Expression: { SourceRef: { Entity: entity } }, Property: property } });
const measureField = (property) => ({ Measure: { Expression: { SourceRef: { Entity: "Measures" } }, Property: property } });
const projection = (field, entity, property) => ({ field, queryRef: `${entity}.${property}`, nativeQueryRef: property });

let visualSequence = 1;
function position(x, y, width, height) {
  return { x, y, z: 1000 + visualSequence, width, height, tabOrder: visualSequence++ };
}

function card(name, measure, x, y, width = 220, height = 135) {
  return {
    $schema: schema.visual,
    name,
    position: position(x, y, width, height),
    visual: {
      visualType: "cardVisual",
      query: { queryState: { Data: { projections: [projection(measureField(measure), "Measures", measure)] } } },
      drillFilterOtherVisuals: true,
    },
  };
}

function chart(name, visualType, category, values, x, y, width, height) {
  const [categoryEntity, categoryProperty] = category;
  return {
    $schema: schema.visual,
    name,
    position: position(x, y, width, height),
    visual: {
      visualType,
      query: {
        queryState: {
          Category: { projections: [projection(columnField(categoryEntity, categoryProperty), categoryEntity, categoryProperty)] },
          Y: { projections: values.map((measure) => projection(measureField(measure), "Measures", measure)) },
        },
      },
      drillFilterOtherVisuals: true,
    },
  };
}

function tableVisual(name, fields, x, y, width, height) {
  return {
    $schema: schema.visual,
    name,
    position: position(x, y, width, height),
    visual: {
      visualType: "tableEx",
      query: {
        queryState: {
          Values: {
            projections: fields.map(([kind, entity, property]) => projection(
              kind === "measure" ? measureField(property) : columnField(entity, property),
              kind === "measure" ? "Measures" : entity,
              property,
            )),
          },
        },
      },
      drillFilterOtherVisuals: true,
    },
  };
}

function slicer(name, entity, property, label, scope, x, y, width = 360, height = 80, syncGroupName = null) {
  const valueProjection = projection(columnField(entity, property), entity, property);
  valueProjection.nativeQueryRef = label;
  return {
    $schema: schema.visual,
    name,
    position: position(x, y, width, height),
    annotations: [{ name: "MerchantShieldFilterScope", value: scope }],
    visual: {
      visualType: "slicer",
      query: { queryState: { Values: { projections: [valueProjection] } } },
      objects: {
        data: [{ properties: { mode: { expr: { Literal: { Value: "'Dropdown'" } } } } }],
      },
      ...(syncGroupName ? {
        syncGroup: { groupName: syncGroupName, fieldChanges: true, filterChanges: true },
      } : {}),
      drillFilterOtherVisuals: true,
    },
  };
}

const pages = [
  {
    name: "pgOverview",
    displayName: "Executive Overview",
    visuals: [
      slicer("slicerMerchantOverview", "Merchants", "business_name", "Merchant", "All overview visuals through the merchant relationship graph.", 25, 25, 360, 80, "MerchantShieldMerchant"),
      slicer("slicerOrderDateOverview", "Orders", "order_date", "Overview order date", "Page-scoped order-date context; it does not claim to filter unrelated fact-date roles.", 405, 25, 420, 80),
      card("kpiNetSales", "Net Sales", 25, 125), card("kpiProfit", "Contribution Profit", 265, 125),
      card("kpiPending", "Pending Settlements", 505, 125), card("kpiRisk", "Refund Risk Score", 745, 125),
      card("kpiHealthy", "Healthy Orders", 985, 125),
      chart("trendSalesProfit", "lineChart", ["Orders", "order_date"], ["Net Sales", "Contribution Profit"], 25, 285, 760, 330),
      chart("profitByCategory", "clusteredColumnChart", ["Products", "category"], ["Net Sales", "Contribution Profit"], 805, 285, 450, 330),
      tableVisual("productTable", [["column", "Products", "product_name"], ["measure", "Measures", "Net Sales"], ["measure", "Measures", "Contribution Profit"], ["measure", "Measures", "Refund Rate"]], 25, 640, 1230, 310),
    ],
  },
  {
    name: "pgCashflow",
    displayName: "Cash Flow & Settlements",
    visuals: [
      slicer("slicerMerchantCashflow", "Merchants", "business_name", "Merchant", "All cash-flow page visuals through the merchant relationship graph.", 25, 25, 360, 80, "MerchantShieldMerchant"),
      slicer("slicerForecastDateCashflow", "Daily Cashflow", "forecast_date", "Cash forecast date", "Page-scoped forecast-date context for Daily Cashflow visuals; settlement event dates remain separate.", 405, 25, 420, 80),
      card("kpiSettled", "Settled Cash", 25, 125, 270), card("kpiPendingCash", "Pending Settlements", 315, 125, 270),
      card("kpiRunway", "Cash Runway Days", 605, 125, 270), card("kpiMinimumCash", "Minimum Forecast Cash", 895, 125, 360),
      chart("cashflowForecast", "lineChart", ["Daily Cashflow", "forecast_date"], ["Forecast Closing Cash", "Expected Inflows", "Expected Outflows"], 25, 285, 1230, 380),
      tableVisual("settlementTable", [["column", "Settlements", "settlement_id"], ["column", "Settlements", "status"], ["column", "Settlements", "settlement_date"], ["column", "Settlements", "gross_amount"], ["column", "Settlements", "settled_amount"]], 25, 690, 1230, 260),
    ],
  },
  {
    name: "pgRiskActions",
    displayName: "Risk & Recommendations",
    visuals: [
      slicer("slicerMerchantRisk", "Merchants", "business_name", "Merchant", "All risk-and-actions page visuals through the merchant relationship graph.", 25, 25, 360, 80, "MerchantShieldMerchant"),
      slicer("slicerAlertDateRisk", "Risk Alerts", "generated_at", "Risk alert generated date", "Page-scoped alert-generation date; recommendation generation dates remain a distinct role.", 405, 25, 420, 80),
      card("kpiRiskScore", "Refund Risk Score", 25, 125, 280), card("kpiOpenAlerts", "Open Risk Alerts", 325, 125, 280),
      card("kpiRefunds", "Refunds", 625, 125, 280), card("kpiHealthyOrders", "Healthy Orders", 925, 125, 330),
      tableVisual("riskAlertTable", [["column", "Risk Alerts", "risk_level"], ["column", "Risk Alerts", "title"], ["column", "Risk Alerts", "risk_score"], ["column", "Risk Alerts", "reason"], ["column", "Risk Alerts", "recommended_action"], ["column", "Risk Alerts", "status"]], 25, 285, 1230, 320),
      tableVisual("recommendationTable", [["column", "Recommendations", "severity"], ["column", "Recommendations", "subject"], ["column", "Recommendations", "recommendation"], ["column", "Recommendations", "potential_impact"], ["column", "Recommendations", "status"]], 25, 630, 1230, 320),
    ],
  },
];

await fs.mkdir(MODEL_DIR, { recursive: true });
await fs.mkdir(PAGES_DIR, { recursive: true });

async function writeJson(filePath, value) {
  await fs.mkdir(path.dirname(filePath), { recursive: true });
  const text = `${JSON.stringify(value, null, 2)}\n`;
  JSON.parse(text);
  await fs.writeFile(filePath, text, "utf8");
}

await writeJson(path.join(POWERBI, "MerchantShield.pbip"), {
  $schema: schema.pbip,
  version: "1.0",
  artifacts: [{ report: { path: "MerchantShield.Report" } }],
  settings: { enableAutoRecovery: true },
});
await writeJson(path.join(MODEL_DIR, "definition.pbism"), {
  $schema: schema.pbism,
  version: "1.0",
  settings: { qnaEnabled: true },
});
await writeJson(path.join(MODEL_DIR, "model.bim"), modelBim);
await writeJson(path.join(REPORT_DIR, "definition.pbir"), {
  $schema: schema.pbir,
  version: "4.0",
  datasetReference: { byPath: { path: "../MerchantShield.SemanticModel" } },
});
await writeJson(path.join(DEFINITION_DIR, "version.json"), { $schema: schema.version, version: "2.0.0" });
await writeJson(path.join(DEFINITION_DIR, "report.json"), {
  $schema: schema.report,
  themeCollection: {
    baseTheme: {
      name: "CY26SU02",
      reportVersionAtImport: { visual: "2.7.0", report: "3.2.0", page: "2.1.0" },
      type: "SharedResources",
    },
  },
  settings: {
    useStylableVisualContainerHeader: true,
    exportDataMode: "AllowSummarized",
    defaultDrillFilterOtherVisuals: true,
    useEnhancedTooltips: true,
  },
});
await writeJson(path.join(PAGES_DIR, "pages.json"), {
  $schema: schema.pages,
  pageOrder: pages.map((page) => page.name),
  activePageName: pages[0].name,
});

for (const page of pages) {
  const pageDir = path.join(PAGES_DIR, page.name);
  await writeJson(path.join(pageDir, "page.json"), {
    $schema: schema.page,
    name: page.name,
    displayName: page.displayName,
    displayOption: "FitToPage",
    width: 1280,
    height: 980,
  });
  for (const visual of page.visuals) {
    await writeJson(path.join(pageDir, "visuals", visual.name, "visual.json"), visual);
  }
}

await fs.writeFile(path.join(POWERBI, "PBIP-README.md"), `# MerchantShield Power BI Project\n\nOpen \`MerchantShield.pbip\` in Power BI Desktop with the PBIP/PBIR preview features enabled. The project contains a source-controlled semantic model and three report pages with 26 authored visuals.\n\nEach page starts with two real classic dropdown slicers. The merchant slicers all bind to \`Merchants[business_name]\` and share the \`MerchantShieldMerchant\` sync group. The date slicers are deliberately page-scoped because the compact CSV demo model has distinct date roles and no unsafe catch-all calendar relationship:\n\n- Executive Overview: \`Orders[order_date]\`;\n- Cash Flow & Settlements: \`Daily Cashflow[forecast_date]\`;\n- Risk & Recommendations: \`Risk Alerts[generated_at]\`.\n\nA page-scoped date filters only visuals reachable from that field's relationship context. It must not be described as filtering unrelated event-date roles. The production-target model in \`model.md\` documents the governed role-playing-date design for broader date analysis.\n\nThe semantic model imports the generated CSV assets from:\n\n\`${FINAL_DATA_ROOT}\`\n\nIf the project is moved, update the \`File.Contents\` paths in \`MerchantShield.SemanticModel/model.bim\` or use Power BI's data source settings. Import \`merchantshield-theme.json\` for the navy, teal and risk-orange visual language.\n\nThe model includes explainable DAX measures for true contribution profit, settlements, refund risk, cash runway and forecast cash. All data is synthetic.\n\nThe JSON project, relationships, slicer field bindings, visual bounds, and Microsoft schemas are validated in CI. Power BI Desktop is still required for the final refresh-and-render check.\n`, "utf8");

console.log(JSON.stringify({
  pbip: path.join(POWERBI, "MerchantShield.pbip"),
  modelTables: modelBim.model.tables.length,
  relationships: relationships.length,
  measures: daxMeasures.length,
  pages: pages.length,
  visuals: pages.reduce((sum, page) => sum + page.visuals.length, 0),
}, null, 2));
