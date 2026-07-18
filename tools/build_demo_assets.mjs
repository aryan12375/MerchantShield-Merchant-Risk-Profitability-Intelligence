import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const ROOT = path.resolve(import.meta.dirname, "..");
const DEMO_DIR = path.join(ROOT, "sample_data", "demo");
const TEMPLATE_DIR = path.join(ROOT, "sample_data", "templates");
const QUALITY_DIR = path.join(ROOT, "sample_data", "quality_test");
const PREVIEW_DIR = path.join(ROOT, "tmp", "spreadsheet_previews");

const COLORS = {
  navy: "#062F64",
  navyDark: "#041F43",
  teal: "#0EA58A",
  tealSoft: "#E8F8F5",
  orange: "#FF7A33",
  orangeSoft: "#FFF2E8",
  red: "#EF4444",
  ink: "#14233B",
  muted: "#64748B",
  border: "#DFE6EE",
  surface: "#FFFFFF",
  canvas: "#F5F8FC",
};

function rngFactory(seed = 20260717) {
  let state = seed >>> 0;
  return () => {
    state = (1664525 * state + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

const rng = rngFactory();
const pick = (items) => items[Math.floor(rng() * items.length)];
const round = (value, digits = 2) => Number(value.toFixed(digits));
const pad = (value, width = 4) => String(value).padStart(width, "0");
const iso = (date) => date.toISOString().slice(0, 10);
const addDays = (date, days) => {
  const copy = new Date(date);
  copy.setUTCDate(copy.getUTCDate() + days);
  return copy;
};

function csvEscape(value) {
  if (value === null || value === undefined) return "";
  const text = value instanceof Date ? iso(value) : String(value);
  return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function toCsv(headers, rows) {
  return [headers.join(","), ...rows.map((row) => headers.map((key) => csvEscape(row[key])).join(","))].join("\n") + "\n";
}

const merchants = [
  {
    merchant_id: "M001",
    business_name: "Acme Merchants",
    marketplace: "Multi-channel",
    opening_cash_balance: 286400,
    reserve_balance: 24000,
    plan: "Pro Plan",
    currency: "INR",
  },
];

const products = [
  ["P001", "MS-RUN-01", "UrbanFlex Running Shoes", "Footwear", 1050, 2499, 145, 152, 55, 14, 0.17],
  ["P002", "MS-TEE-02", "Everyday Cotton Tee", "Apparel", 310, 899, 75, 286, 90, 9, 0.07],
  ["P003", "MS-DEN-03", "Essential Denim Jacket", "Apparel", 1450, 3299, 125, 86, 35, 18, 0.13],
  ["P004", "MS-AUD-04", "Aura Wireless Earbuds", "Electronics", 1320, 2799, 85, 134, 42, 12, 0.05],
  ["P005", "MS-TOT-05", "Minimal Leather Tote", "Accessories", 890, 2199, 110, 101, 38, 16, 0.11],
  ["P006", "MS-WAT-06", "SmartFit Watch S2", "Electronics", 2720, 4999, 95, 74, 28, 21, 0.04],
  ["P007", "MS-LMP-07", "HomeDesk Focus Lamp", "Home", 730, 1899, 140, 118, 40, 13, 0.06],
  ["P008", "MS-FLS-08", "Travel Hydration Flask", "Home", 390, 1199, 90, 242, 75, 8, 0.03],
].map(([product_id, sku, product_name, category, unit_cost, selling_price, delivery_cost, inventory_on_hand, reorder_point, supplier_lead_days, return_rate]) => ({
  product_id,
  merchant_id: "M001",
  sku,
  product_name,
  category,
  unit_cost,
  selling_price,
  delivery_cost,
  inventory_on_hand,
  reorder_point,
  supplier_lead_days,
  return_rate,
}));

const regions = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Kochi", "Mumbai", "Pune"];
const segments = ["New", "Repeat", "VIP"];
const customers = Array.from({ length: 72 }, (_, index) => ({
  customer_id: `C${pad(index + 1, 3)}`,
  merchant_id: "M001",
  customer_segment: index < 5 ? "Review watchlist" : pick(segments),
  city: pick(regions),
  account_age_days: 45 + Math.floor(rng() * 1280),
  device_id: `DVC-${pad(1 + Math.floor(rng() * 88), 4)}`,
}));

const orders = [];
const payments = [];
const settlements = [];
const returns = [];
const startDate = new Date(Date.UTC(2026, 0, 17));
const marketplaces = ["Amazon", "Flipkart", "Shopify", "Meesho"];
const paymentMethods = ["UPI", "Card", "Net Banking", "Wallet", "COD"];
const returnReasons = ["Size or fit issue", "Changed mind", "Damaged in transit", "Not as described", "Quality concern"];

for (let index = 0; index < 480; index += 1) {
  const orderDate = addDays(startDate, Math.floor(rng() * 180));
  const product = products[Math.floor(Math.pow(rng(), 1.12) * products.length)];
  const suspicious = index % 91 === 0 || index % 137 === 0;
  const customer = suspicious ? customers[index % 5] : pick(customers);
  const quantity = rng() < 0.86 ? 1 : 2;
  const discount = round(product.selling_price * quantity * (rng() < 0.42 ? pick([0.05, 0.08, 0.1, 0.12]) : 0));
  const returnChance = product.return_rate + (suspicious ? 0.58 : 0);
  const random = rng();
  let status = "delivered";
  if (random < 0.035) status = "cancelled";
  else if (random < 0.06) status = "processing";
  else if (random < 0.06 + returnChance) status = "returned";
  const orderId = `ORD-${pad(index + 1, 5)}`;
  const deliveryDate = status === "cancelled" || status === "processing" ? "" : iso(addDays(orderDate, 2 + Math.floor(rng() * 5)));
  const marketplace = pick(marketplaces);
  orders.push({
    order_id: orderId,
    merchant_id: "M001",
    order_date: iso(orderDate),
    product_id: product.product_id,
    quantity,
    sale_price: product.selling_price,
    discount,
    customer_id: customer.customer_id,
    status,
    delivery_date: deliveryDate,
    marketplace,
    city: customer.city,
    device_id: customer.device_id,
  });

  const paymentId = `PAY-${pad(index + 1, 5)}`;
  let paymentStatus = status === "processing" ? "pending" : "paid";
  if (status === "cancelled") paymentStatus = rng() < 0.55 ? "failed" : "refunded";
  if (status === "returned") paymentStatus = "refunded";
  const amount = round(product.selling_price * quantity - discount);
  payments.push({
    payment_id: paymentId,
    order_id: orderId,
    payment_date: iso(orderDate),
    method: pick(paymentMethods),
    amount,
    payment_status: paymentStatus,
    failure_reason: paymentStatus === "failed" ? pick(["Issuer declined", "Authentication failed", "Insufficient funds"]) : "",
  });

  if (paymentStatus !== "failed") {
    const baseDelay = marketplace === "Shopify" ? 2 : 4;
    const delayed = index % 37 === 0 || index % 71 === 0;
    const settlementDelay = baseDelay + Math.floor(rng() * 4) + (delayed ? 6 : 0);
    const platformRate = marketplace === "Shopify" ? 0.021 : 0.105;
    const platformFee = round(amount * platformRate);
    const paymentFee = round(amount * (paymentMethods[index % paymentMethods.length] === "COD" ? 0.012 : 0.018));
    const reserveHeld = round(delayed || product.product_id === "P001" ? amount * 0.035 : 0);
    const settlementDate = addDays(orderDate, settlementDelay);
    const pending = settlementDate > new Date(Date.UTC(2026, 6, 15)) || status === "processing";
    settlements.push({
      settlement_id: `STL-${pad(settlements.length + 1, 5)}`,
      payment_id: paymentId,
      settlement_date: pending ? "" : iso(settlementDate),
      gross_amount: amount,
      platform_fee: platformFee,
      payment_fee: paymentFee,
      reserve_held: reserveHeld,
      settled_amount: pending ? 0 : round(amount - platformFee - paymentFee - reserveHeld),
      status: pending ? (delayed ? "on_hold" : "pending") : delayed ? "delayed" : "settled",
    });
  }

  if (status === "returned" || (status === "cancelled" && paymentStatus === "refunded")) {
    const refundDateBase = deliveryDate ? new Date(`${deliveryDate}T00:00:00Z`) : orderDate;
    const inflated = suspicious && index % 182 === 0;
    returns.push({
      return_id: `RET-${pad(returns.length + 1, 4)}`,
      order_id: orderId,
      product_id: product.product_id,
      customer_id: customer.customer_id,
      return_date: iso(addDays(refundDateBase, 1 + Math.floor(rng() * 10))),
      refund_amount: round(amount * (inflated ? 1.12 : pick([0.55, 0.8, 1]))),
      reason: suspicious ? "Repeated refund pattern" : pick(returnReasons),
      status: rng() < 0.18 ? "pending" : "processed",
    });
  }
}

const expenses = [];
let expenseIndex = 1;
for (let month = 0; month < 7; month += 1) {
  const monthDate = new Date(Date.UTC(2026, month, 1));
  for (const product of products) {
    const adAmount = round(3200 + rng() * 4200 + (product.product_id === "P001" ? 3200 : 0));
    expenses.push({
      expense_id: `EXP-${pad(expenseIndex++, 4)}`,
      merchant_id: "M001",
      expense_date: iso(addDays(monthDate, 4)),
      expense_type: "Advertising",
      amount: adAmount,
      due_date: iso(addDays(monthDate, 11)),
      status: month < 6 ? "paid" : "scheduled",
      product_id: product.product_id,
    });
  }
  for (const [type, amount, day] of [["Payroll", 78000, 27], ["Warehouse rent", 42000, 5], ["Software", 12500, 9], ["Packaging", 18000, 18]]) {
    expenses.push({
      expense_id: `EXP-${pad(expenseIndex++, 4)}`,
      merchant_id: "M001",
      expense_date: iso(addDays(monthDate, day - 1)),
      expense_type: type,
      amount,
      due_date: iso(addDays(monthDate, day + 1)),
      status: month < 6 ? "paid" : "scheduled",
      product_id: "",
    });
  }
  if (month % 2 === 0) {
    expenses.push({
      expense_id: `EXP-${pad(expenseIndex++, 4)}`,
      merchant_id: "M001",
      expense_date: iso(addDays(monthDate, 13)),
      expense_type: "Inventory purchase",
      amount: 146000 + month * 8500,
      due_date: iso(addDays(monthDate, 21)),
      status: month < 6 ? "paid" : "scheduled",
      product_id: "",
    });
  }
}

const inventory = products.map((product, index) => {
  const soldUnits = orders.filter((row) => row.product_id === product.product_id && row.status !== "cancelled").reduce((sum, row) => sum + row.quantity, 0);
  const returnedUnits = returns.filter((row) => row.product_id === product.product_id).length;
  const purchases = 180 + index * 15;
  const openingStock = product.inventory_on_hand + soldUnits - returnedUnits - purchases;
  return {
    inventory_id: `INV-${pad(index + 1, 3)}`,
    product_id: product.product_id,
    snapshot_date: "2026-07-15",
    opening_stock: Math.max(40, openingStock),
    purchases,
    sold_units: soldUnits,
    returned_units: returnedUnits,
    closing_stock: product.inventory_on_hand,
    reorder_point: product.reorder_point,
  };
});

const productById = new Map(products.map((product) => [product.product_id, product]));
const orderById = new Map(orders.map((order) => [order.order_id, order]));
const paymentById = new Map(payments.map((payment) => [payment.payment_id, payment]));
const excludedOrderStatuses = new Set(["cancelled", "failed", "rejected"]);
const activeOrders = orders.filter((row) => !excludedOrderStatuses.has(row.status));
const activeOrderIds = new Set(activeOrders.map((row) => row.order_id));
const activeReturns = returns.filter((row) => activeOrderIds.has(row.order_id));
const activeSettlements = settlements.filter((row) => {
  const payment = paymentById.get(row.payment_id);
  return payment && activeOrderIds.has(payment.order_id);
});
const grossSales = round(orders.reduce((sum, row) => sum + row.quantity * row.sale_price, 0));
const totalDiscounts = round(orders.reduce((sum, row) => sum + row.discount, 0));
const cancellationValue = round(
  orders
    .filter((row) => excludedOrderStatuses.has(row.status))
    .reduce((sum, row) => sum + row.quantity * row.sale_price - row.discount, 0),
);
const netSales = round(grossSales - totalDiscounts - cancellationValue);
const totalRefunds = round(activeReturns.reduce((sum, row) => sum + row.refund_amount, 0));
const totalProductCost = round(activeOrders.reduce((sum, row) => sum + row.quantity * productById.get(row.product_id).unit_cost, 0));
const totalDeliveryCost = round(activeOrders.reduce((sum, row) => sum + row.quantity * productById.get(row.product_id).delivery_cost, 0));
const totalPlatformFees = round(activeSettlements.reduce((sum, row) => sum + row.platform_fee, 0));
const totalPaymentFees = round(activeSettlements.reduce((sum, row) => sum + row.payment_fee, 0));
const totalAdvertising = round(expenses.filter((row) => row.expense_type === "Advertising").reduce((sum, row) => sum + row.amount, 0));
const contributionProfit = round(netSales - totalRefunds - totalProductCost - totalDeliveryCost - totalPlatformFees - totalPaymentFees - totalAdvertising);
const returnAdjustedRevenue = round(netSales - totalRefunds);
const operatingOverhead = round(
  expenses
    .filter((row) => !["Advertising", "Inventory purchase"].includes(row.expense_type))
    .reduce((sum, row) => sum + row.amount, 0),
);
const operatingProfit = round(contributionProfit - operatingOverhead);
const hasReceivedCash = (row) =>
  ["settled", "paid", "completed"].includes(row.status)
  || (Boolean(row.settlement_date) && row.settled_amount > 0);
const settledCash = round(
  settlements.filter(hasReceivedCash).reduce((sum, row) => sum + row.settled_amount, 0),
);
const pendingRows = settlements.filter((row) => !hasReceivedCash(row));
const pendingSettlementsGross = round(pendingRows.reduce((sum, row) => sum + row.gross_amount, 0));
const pendingSettlements = round(
  pendingRows
    .reduce(
      (sum, row) => sum + Math.max(row.gross_amount - row.platform_fee - row.payment_fee - row.reserve_held, 0),
      0,
    ),
);

const productProfitability = products.map((product) => {
  const bookedProductOrders = orders.filter((row) => row.product_id === product.product_id);
  const productOrders = activeOrders.filter((row) => row.product_id === product.product_id);
  const productReturns = activeReturns.filter((row) => row.product_id === product.product_id);
  const productPayments = new Set(productOrders.map((row) => `PAY-${row.order_id.slice(4)}`));
  const productSettlements = activeSettlements.filter((row) => productPayments.has(row.payment_id));
  const gross_revenue = round(bookedProductOrders.reduce((sum, row) => sum + row.quantity * row.sale_price, 0));
  const discount_amount = round(bookedProductOrders.reduce((sum, row) => sum + row.discount, 0));
  const cancellation_value = round(
    bookedProductOrders
      .filter((row) => excludedOrderStatuses.has(row.status))
      .reduce((sum, row) => sum + row.quantity * row.sale_price - row.discount, 0),
  );
  const refunded_revenue = round(productReturns.reduce((sum, row) => sum + row.refund_amount, 0));
  const product_cost = round(productOrders.reduce((sum, row) => sum + row.quantity * product.unit_cost, 0));
  const delivery_cost = round(productOrders.reduce((sum, row) => sum + row.quantity * product.delivery_cost, 0));
  const platform_fees = round(productSettlements.reduce((sum, row) => sum + row.platform_fee + row.payment_fee, 0));
  const advertising = round(expenses.filter((row) => row.expense_type === "Advertising" && row.product_id === product.product_id).reduce((sum, row) => sum + row.amount, 0));
  const actual_contribution_profit = round(gross_revenue - discount_amount - cancellation_value - refunded_revenue - product_cost - delivery_cost - platform_fees - advertising);
  const returnAdjustedRevenue = gross_revenue - discount_amount - cancellation_value - refunded_revenue;
  return {
    merchant_id: "M001",
    product_id: product.product_id,
    sku: product.sku,
    product_name: product.product_name,
    category: product.category,
    gross_revenue,
    discount_amount,
    cancellation_value,
    refunded_revenue,
    product_cost,
    platform_fees,
    delivery_cost,
    advertising,
    actual_contribution_profit,
    contribution_margin: returnAdjustedRevenue ? round(actual_contribution_profit / returnAdjustedRevenue, 4) : 0,
    return_rate: productOrders.length ? round(productReturns.length / productOrders.length, 4) : 0,
    inventory_on_hand: product.inventory_on_hand,
    inventory_days: Math.max(1, Math.round(product.inventory_on_hand / Math.max(1, productOrders.reduce((sum, row) => sum + row.quantity, 0) / 180))),
  };
});

const merchantMetrics = [{
  merchant_id: "M001",
  period_start: "2026-01-17",
  period_end: "2026-07-17",
  gross_sales: grossSales,
  discounts: totalDiscounts,
  cancellation_value: cancellationValue,
  net_sales: netSales,
  settled_cash: settledCash,
  pending_settlements: pendingSettlements,
  pending_settlements_gross: pendingSettlementsGross,
  total_refunds: totalRefunds,
  contribution_profit: contributionProfit,
  contribution_margin: returnAdjustedRevenue ? round(contributionProfit / returnAdjustedRevenue, 4) : 0,
  operating_overhead: operatingOverhead,
  operating_profit: operatingProfit,
  operating_margin: returnAdjustedRevenue ? round(operatingProfit / returnAdjustedRevenue, 4) : 0,
  refund_risk_score: 68,
  merchant_health_score: 74,
  cash_runway_days: 12,
  healthy_orders_pct: round(1 - activeReturns.length / activeOrders.length, 4),
  last_updated: "2026-07-17",
}];

const dailyCashflow = [];
let openingBalance = 286400;
const recurringSalesByWeekday = {
  0: 4057.03,
  1: 8449.43,
  2: 7280.01,
  3: 9717.82,
  4: 8299.06,
  5: 6615.39,
  6: 8889.32,
};
const recurringRefundsByWeekday = {
  0: 290.60,
  1: 605.23,
  2: 521.46,
  3: 696.08,
  4: 594.45,
  5: 473.85,
  6: 636.73,
};
const recurringFeesByWeekday = {
  0: 397.32,
  1: 827.48,
  2: 712.96,
  3: 951.70,
  4: 812.76,
  5: 647.87,
  6: 870.56,
};
// The API forecasts with full-precision rates and rounds each field only for
// presentation. Consequently, a displayed refund plus a displayed fee can
// differ from the displayed daily outflow by one paisa. Keep the API's
// displayed daily totals and expose the balance carry explicitly below.
const recurringOutflowsByWeekday = {
  0: 687.92,
  1: 1432.71,
  2: 1234.42,
  3: 1647.78,
  4: 1407.21,
  5: 1121.72,
  6: 1507.30,
};
const roundingAdjustmentByDate = {
  "2026-07-27": 0.01,
  "2026-08-01": 0.01,
  "2026-08-04": 0.01,
  "2026-08-10": 0.01,
  "2026-08-15": 0.01,
  "2026-08-16": -0.01,
};
const scheduledSettlementsByDate = { "2026-07-20": 58412.36 };
const scheduledRefundsByDate = {
  "2026-07-18": 8005.45,
  "2026-07-19": 1979.10,
};
const operatingExpensesByDate = {
  "2026-07-18": 96984.66,
  "2026-07-20": 18000,
  "2026-07-29": 78000,
};
const supplierPaymentsByDate = { "2026-07-22": 197000 };
for (let index = 0; index < 30; index += 1) {
  const forecastDate = addDays(new Date(Date.UTC(2026, 6, 18)), index);
  const forecastDateIso = iso(forecastDate);
  const weekday = forecastDate.getUTCDay();
  const usesRecurringEstimate = forecastDateIso >= "2026-07-23";
  const scheduledSettlements = scheduledSettlementsByDate[forecastDateIso] ?? 0;
  const estimatedSales = usesRecurringEstimate ? recurringSalesByWeekday[weekday] : 0;
  const expectedRefunds = scheduledRefundsByDate[forecastDateIso]
    ?? (usesRecurringEstimate ? recurringRefundsByWeekday[weekday] : 0);
  const advertisingPayments = 0;
  const supplierPayments = supplierPaymentsByDate[forecastDateIso] ?? 0;
  const operatingExpenses = operatingExpensesByDate[forecastDateIso] ?? 0;
  const estimatedFees = usesRecurringEstimate ? recurringFeesByWeekday[weekday] : 0;
  const inflows = round(scheduledSettlements + estimatedSales);
  const recurringOutflows = usesRecurringEstimate
    ? recurringOutflowsByWeekday[weekday]
    : expectedRefunds + estimatedFees;
  const outflows = round(recurringOutflows + advertisingPayments + supplierPayments + operatingExpenses);
  const roundingAdjustment = roundingAdjustmentByDate[forecastDateIso] ?? 0;
  const closingBalance = round(openingBalance + inflows - outflows + roundingAdjustment);
  dailyCashflow.push({
    merchant_id: "M001",
    forecast_date: forecastDateIso,
    opening_balance: openingBalance,
    scheduled_settlements: scheduledSettlements,
    estimated_sales: estimatedSales,
    expected_refunds: expectedRefunds,
    advertising_payments: advertisingPayments,
    supplier_payments: supplierPayments,
    operating_expenses: operatingExpenses,
    estimated_fees: estimatedFees,
    expected_inflows: inflows,
    expected_outflows: outflows,
    closing_balance: closingBalance,
    is_shortage: closingBalance < 0,
    rounding_adjustment: roundingAdjustment,
  });
  openingBalance = closingBalance;
}

const firstShortage = dailyCashflow.find((row) => row.is_shortage);
if (firstShortage?.forecast_date !== "2026-07-29") {
  throw new Error(`Cash-flow fixture drifted: expected first shortage on 2026-07-29, received ${firstShortage?.forecast_date ?? "none"}.`);
}
const minimumForecastCash = Math.min(...dailyCashflow.map((row) => row.closing_balance));
if (minimumForecastCash !== -10887.84) {
  throw new Error(`Cash-flow fixture drifted: expected minimum closing cash of -10887.84, received ${minimumForecastCash}.`);
}
const totalForecastInflows = round(dailyCashflow.reduce((total, row) => total + row.expected_inflows, 0));
const totalForecastOutflows = round(dailyCashflow.reduce((total, row) => total + row.expected_outflows, 0));
const finalForecastCash = dailyCashflow.at(-1).closing_balance;
if (totalForecastInflows !== 246197.34 || totalForecastOutflows !== 431810.54 || finalForecastCash !== 100786.84) {
  throw new Error(
    `Cash-flow fixture totals drifted: expected inflows 246197.34, outflows 431810.54 and closing cash 100786.84; received ${totalForecastInflows}, ${totalForecastOutflows} and ${finalForecastCash}.`,
  );
}
const shortageIndex = dailyCashflow.findIndex((row) => row.is_shortage);
if (!dailyCashflow.slice(shortageIndex + 1).some((row) => row.closing_balance > 0)) {
  throw new Error("Cash-flow fixture must recover above zero after the temporary shortage.");
}
if (merchantMetrics[0].last_updated !== "2026-07-17" || merchantMetrics[0].cash_runway_days !== 12) {
  throw new Error("Merchant-metric fixture must remain anchored to 2026-07-17 with a 12-day runway.");
}

const riskAlerts = [
  ["RA-001", "customer", "C001", 81, "high", "Repeated refunds", "Six orders were followed by five refunds in nine days; 4.1x the merchant average.", "Review the linked orders and return reasons manually.", "open"],
  ["RA-002", "product", "P001", 76, "high", "Return-rate spike", "UrbanFlex Running Shoes has the highest return concentration and repeated fit complaints.", "Review sizing guidance, listing content and quality before increasing ads.", "open"],
  ["RA-003", "settlement", "Marketplace payouts", 72, "high", "Settlement delays", "Seventeen settlements exceeded the normal payout window.", "Reconcile payout IDs and follow up with the acquiring channel.", "open"],
  ["RA-004", "refund", "Refund exception", 88, "critical", "Refund exceeds payment", "A synthetic test refund is greater than its matching paid amount.", "Hold for manual validation before processing.", "open"],
  ["RA-005", "payment", "Device cluster", 64, "medium", "Failed-payment cluster", "Multiple failures share a device identifier in a short time window.", "Review velocity and authentication logs.", "reviewed"],
  ["RA-006", "order", "Cancellation cluster", 57, "medium", "Rapid cancellations", "Cancellation volume increased above the recent daily baseline.", "Monitor the affected channel and customer cohort.", "open"],
].map(([alert_id, entity_type, entity_id, risk_score, risk_level, title, reason, recommended_action, status]) => ({
  alert_id,
  merchant_id: "M001",
  entity_type,
  entity_id,
  risk_score,
  risk_level,
  title,
  reason,
  recommended_action,
  status,
  generated_at: "2026-07-17",
}));

const recommendations = [
  ["REC-001", "high", "P001", "Reduce advertising for UrbanFlex Running Shoes until return-adjusted margin improves.", "₹38,400", "open"],
  ["REC-002", "critical", "Cash reserve", "Keep at least ₹118,000 aside for expected refunds before the next payout.", "Avoid cash shortfall", "open"],
  ["REC-003", "high", "Settlements", "Follow up on the 17 delayed settlements and reconcile payout references.", `₹${Math.round(pendingSettlements).toLocaleString("en-IN")}`, "open"],
  ["REC-004", "medium", "P002", "Delay the next Cotton Tee reorder; current inventory covers approximately 41 days.", "₹56,000 working capital", "open"],
  ["REC-005", "high", "C001", "Review the repeated-refund customer cohort and return reasons manually.", "Lower refund risk", "reviewed"],
  ["REC-006", "medium", "Listings", "Update size guidance and delivery expectations for high-return listings.", "Improve healthy orders", "open"],
].map(([recommendation_id, severity, subject, recommendation, potential_impact, status]) => ({
  recommendation_id,
  merchant_id: "M001",
  severity,
  subject,
  recommendation,
  potential_impact,
  status,
  generated_at: "2026-07-17",
}));

const definitions = {
  merchants: { headers: Object.keys(merchants[0]), rows: merchants },
  products: { headers: Object.keys(products[0]), rows: products },
  customers: { headers: Object.keys(customers[0]), rows: customers },
  orders: { headers: Object.keys(orders[0]), rows: orders },
  payments: { headers: Object.keys(payments[0]), rows: payments },
  settlements: { headers: Object.keys(settlements[0]), rows: settlements },
  returns: { headers: Object.keys(returns[0]), rows: returns },
  expenses: { headers: Object.keys(expenses[0]), rows: expenses },
  inventory: { headers: Object.keys(inventory[0]), rows: inventory },
  merchant_metrics: { headers: Object.keys(merchantMetrics[0]), rows: merchantMetrics },
  product_profitability: { headers: Object.keys(productProfitability[0]), rows: productProfitability },
  daily_cashflow: { headers: Object.keys(dailyCashflow[0]), rows: dailyCashflow },
  risk_alerts: { headers: Object.keys(riskAlerts[0]), rows: riskAlerts },
  recommendations: { headers: Object.keys(recommendations[0]), rows: recommendations },
};

await Promise.all([DEMO_DIR, TEMPLATE_DIR, QUALITY_DIR, PREVIEW_DIR].map((dir) => fs.mkdir(dir, { recursive: true })));

for (const [name, { headers, rows }] of Object.entries(definitions)) {
  await fs.writeFile(path.join(DEMO_DIR, `${name}.csv`), toCsv(headers, rows), "utf8");
  await fs.writeFile(path.join(TEMPLATE_DIR, `${name}_template.csv`), `${headers.join(",")}\n`, "utf8");
}

const badOrders = orders.slice(0, 30).map((row) => ({ ...row }));
badOrders.push({ ...badOrders[3] });
badOrders[4].order_id = "";
badOrders[7].order_date = "not-a-date";
badOrders[11].quantity = -2;
const badPayments = payments.slice(0, 30).map((row) => ({ ...row }));
badPayments[5].order_id = "ORD-MISSING";
badPayments[9].amount = -499;
const badReturns = returns.slice(0, 12).map((row) => ({ ...row }));
if (badReturns.length) badReturns[0].refund_amount = 99999;
await fs.writeFile(path.join(QUALITY_DIR, "orders_with_errors.csv"), toCsv(definitions.orders.headers, badOrders), "utf8");
await fs.writeFile(path.join(QUALITY_DIR, "payments_with_errors.csv"), toCsv(definitions.payments.headers, badPayments), "utf8");
await fs.writeFile(path.join(QUALITY_DIR, "returns_with_errors.csv"), toCsv(definitions.returns.headers, badReturns), "utf8");

const workbook = Workbook.create();
const dashboard = workbook.worksheets.add("Dashboard");
const checks = workbook.worksheets.add("Checks");
const sheets = {};
for (const name of Object.keys(definitions)) {
  const title = name.charAt(0).toUpperCase() + name.slice(1);
  sheets[name] = workbook.worksheets.add(title);
}

function styleDataSheet(sheet, headers, rows, tableName) {
  const matrix = [headers, ...rows.map((row) => headers.map((header) => {
    const value = row[header];
    if (header.includes("date") && value) return new Date(`${value}T00:00:00Z`);
    return value;
  }))];
  const lastColumn = columnName(headers.length);
  const range = sheet.getRange(`A1:${lastColumn}${matrix.length}`);
  range.values = matrix;
  range.format.font = { name: "Aptos", size: 10, color: COLORS.ink };
  sheet.getRange(`A1:${lastColumn}1`).format = {
    fill: COLORS.navy,
    font: { bold: true, color: "#FFFFFF" },
    rowHeight: 26,
    verticalAlignment: "center",
  };
  range.format.borders = { preset: "insideHorizontal", style: "thin", color: "#EDF1F5" };
  range.format.autofitColumns();
  range.format.autofitRows();
  for (let col = 0; col < headers.length; col += 1) {
    const header = headers[col];
    const colLetter = columnName(col + 1);
    const dataRange = sheet.getRange(`${colLetter}2:${colLetter}${matrix.length}`);
    if (header.includes("date")) dataRange.format.numberFormat = "yyyy-mm-dd";
    if (["amount", "price", "cost", "fee", "discount", "balance", "reserve", "settled"].some((word) => header.includes(word))) {
      dataRange.format.numberFormat = '[$₹-en-IN]#,##0';
    }
    if (header.includes("rate")) dataRange.format.numberFormat = "0.0%";
  }
  sheet.freezePanes.freezeRows(1);
  sheet.showGridLines = false;
  const table = sheet.tables.add(`A1:${lastColumn}${matrix.length}`, true, tableName);
  table.style = "TableStyleMedium2";
}

function columnName(index) {
  let result = "";
  let value = index;
  while (value > 0) {
    const remainder = (value - 1) % 26;
    result = String.fromCharCode(65 + remainder) + result;
    value = Math.floor((value - 1) / 26);
  }
  return result;
}

for (const [name, { headers, rows }] of Object.entries(definitions)) {
  styleDataSheet(sheets[name], headers, rows, `${name[0].toUpperCase()}${name.slice(1)}Table`);
}

const orderSheet = sheets.orders;
const orderLast = orders.length + 1;
orderSheet.getRange("N1:R1").values = [["gross_sales", "net_sales", "product_cost", "delivery_cost", "order_contribution"]];
orderSheet.getRange("N1:R1").format = { fill: COLORS.teal, font: { bold: true, color: "#FFFFFF" } };
orderSheet.getRange("N2").formulas = [["=E2*F2"]];
orderSheet.getRange(`N2:N${orderLast}`).fillDown();
orderSheet.getRange("O2").formulas = [["=IF(OR(LOWER(I2)=\"cancelled\",LOWER(I2)=\"failed\",LOWER(I2)=\"rejected\"),0,N2-G2)"]];
orderSheet.getRange(`O2:O${orderLast}`).fillDown();
orderSheet.getRange("P2").formulas = [["=IF(OR(LOWER(I2)=\"cancelled\",LOWER(I2)=\"failed\",LOWER(I2)=\"rejected\"),0,E2*VLOOKUP(D2,'Products'!$A$2:$L$9,6,FALSE))"]];
orderSheet.getRange(`P2:P${orderLast}`).fillDown();
orderSheet.getRange("Q2").formulas = [["=IF(OR(LOWER(I2)=\"cancelled\",LOWER(I2)=\"failed\",LOWER(I2)=\"rejected\"),0,E2*VLOOKUP(D2,'Products'!$A$2:$L$9,8,FALSE))"]];
orderSheet.getRange(`Q2:Q${orderLast}`).fillDown();
orderSheet.getRange("R2").formulas = [["=O2-P2-Q2"]];
orderSheet.getRange(`R2:R${orderLast}`).fillDown();
orderSheet.getRange(`N2:R${orderLast}`).format.numberFormat = '[$₹-en-IN]#,##0';

dashboard.showGridLines = false;
dashboard.getRange("A1:L2").merge();
dashboard.getRange("A1").values = [["MerchantShield - Merchant Financial Health Workbook"]];
dashboard.getRange("A1:L2").format = {
  fill: COLORS.navy,
  font: { name: "Aptos Display", size: 20, bold: true, color: "#FFFFFF" },
  verticalAlignment: "center",
};
dashboard.getRange("A3:L3").merge();
dashboard.getRange("A3").values = [["Acme Merchants | Synthetic demo data | As of 17 Jul 2026 | INR"]];
dashboard.getRange("A3:L3").format = { fill: COLORS.navyDark, font: { color: "#D7E6F5", size: 10 } };

const kpiTitles = ["Gross sales", "Net sales", "Refunds", "Pending settlements", "Contribution profit", "Refund risk score"];
const kpiAnchors = ["A5:B5", "C5:D5", "E5:F5", "G5:H5", "I5:J5", "K5:L5"];
const kpiValueAnchors = ["A6:B8", "C6:D8", "E6:F8", "G6:H8", "I6:J8", "K6:L8"];
const settlementLast = settlements.length + 1;
const returnLast = returns.length + 1;
const expenseLast = expenses.length + 1;
const paymentLast = payments.length + 1;
const returnSheet = sheets.returns;
returnSheet.getRange("I1").values = [["profit_refund"]];
returnSheet.getRange("I1").format = { fill: COLORS.teal, font: { bold: true, color: "#FFFFFF" } };
returnSheet.getRange("I2").formulas = [[`=IFERROR(IF(OR(LOWER(VLOOKUP(B2,'Orders'!$A$2:$I$${orderLast},9,FALSE))="cancelled",LOWER(VLOOKUP(B2,'Orders'!$A$2:$I$${orderLast},9,FALSE))="failed",LOWER(VLOOKUP(B2,'Orders'!$A$2:$I$${orderLast},9,FALSE))="rejected"),0,F2),F2)`]];
returnSheet.getRange(`I2:I${returnLast}`).fillDown();
returnSheet.getRange(`I2:I${returnLast}`).format.numberFormat = '[$₹-en-IN]#,##0';

const settlementSheet = sheets.settlements;
settlementSheet.getRange("J1:L1").values = [["profit_platform_fee", "profit_payment_fee", "pending_net_cash"]];
settlementSheet.getRange("J1:L1").format = { fill: COLORS.teal, font: { bold: true, color: "#FFFFFF" } };
const settlementStatusLookup = `LOWER(VLOOKUP(VLOOKUP(B2,'Payments'!$A$2:$B$${paymentLast},2,FALSE),'Orders'!$A$2:$I$${orderLast},9,FALSE))`;
settlementSheet.getRange("J2").formulas = [[`=IFERROR(IF(OR(${settlementStatusLookup}="cancelled",${settlementStatusLookup}="failed",${settlementStatusLookup}="rejected"),0,E2),E2)`]];
settlementSheet.getRange(`J2:J${settlementLast}`).fillDown();
settlementSheet.getRange("K2").formulas = [[`=IFERROR(IF(OR(${settlementStatusLookup}="cancelled",${settlementStatusLookup}="failed",${settlementStatusLookup}="rejected"),0,F2),F2)`]];
settlementSheet.getRange(`K2:K${settlementLast}`).fillDown();
settlementSheet.getRange("L2").formulas = [[`=IF(OR(LOWER(I2)="settled",AND(C2<>"",H2>0)),0,MAX(D2-E2-F2-G2,0))`]];
settlementSheet.getRange(`L2:L${settlementLast}`).fillDown();
settlementSheet.getRange(`J2:L${settlementLast}`).format.numberFormat = '[$₹-en-IN]#,##0';
const kpiFormulas = [
  `=SUM('Orders'!$N$2:$N$${orderLast})`,
  `=SUM('Orders'!$O$2:$O$${orderLast})`,
  `=SUM('Returns'!$I$2:$I$${returnLast})`,
  `=SUM('Settlements'!$L$2:$L$${settlementLast})`,
  `=SUM('Orders'!$O$2:$O$${orderLast})-SUM('Orders'!$P$2:$P$${orderLast})-SUM('Orders'!$Q$2:$Q$${orderLast})-SUM('Returns'!$I$2:$I$${returnLast})-SUM('Settlements'!$J$2:$J$${settlementLast})-SUM('Settlements'!$K$2:$K$${settlementLast})-SUMIFS('Expenses'!$E$2:$E$${expenseLast},'Expenses'!$D$2:$D$${expenseLast},"Advertising")`,
  `=MIN(100,ROUND((COUNTIF('Returns'!$G$2:$G$${returnLast},"Repeated refund pattern")*4)+(COUNTIF('Settlements'!$I$2:$I$${settlementLast},"delayed"))+23,0))`,
];
for (let index = 0; index < kpiTitles.length; index += 1) {
  dashboard.getRange(kpiAnchors[index]).merge();
  dashboard.getRange(kpiAnchors[index]).values = [[kpiTitles[index]]];
  dashboard.getRange(kpiAnchors[index]).format = {
    fill: COLORS.canvas,
    font: { size: 10, bold: true, color: COLORS.muted },
    borders: { preset: "outside", style: "thin", color: COLORS.border },
    verticalAlignment: "center",
  };
  dashboard.getRange(kpiValueAnchors[index]).merge();
  dashboard.getRange(kpiValueAnchors[index]).formulas = [[kpiFormulas[index]]];
  dashboard.getRange(kpiValueAnchors[index]).format = {
    fill: COLORS.surface,
    font: { size: 18, bold: true, color: index === 5 ? COLORS.orange : COLORS.ink },
    borders: { preset: "outside", style: "thin", color: COLORS.border },
    verticalAlignment: "center",
  };
  if (index < 5) dashboard.getRange(kpiValueAnchors[index]).format.numberFormat = '[$₹-en-IN]#,##0';
  else dashboard.getRange(kpiValueAnchors[index]).format.numberFormat = '0" /100"';
}

dashboard.getRange("A10:F10").merge();
dashboard.getRange("A10").values = [["Financial trend by month"]];
dashboard.getRange("A10:F10").format = { fill: COLORS.navy, font: { bold: true, color: "#FFFFFF", size: 11 } };
dashboard.getRange("A11:F11").values = [["Month", "Gross sales", "Net sales", "Refunds", "Advertising", "Contribution profit"]];
dashboard.getRange("A11:F11").format = { fill: "#EAF0F7", font: { bold: true, color: COLORS.ink } };
const monthStarts = Array.from({ length: 7 }, (_, i) => new Date(Date.UTC(2026, i, 1)));
for (let i = 0; i < monthStarts.length; i += 1) {
  const row = 12 + i;
  const next = i === monthStarts.length - 1 ? new Date(Date.UTC(2026, 7, 1)) : monthStarts[i + 1];
  dashboard.getRange(`A${row}`).values = [[monthStarts[i].toLocaleString("en-IN", { month: "short", year: "numeric", timeZone: "UTC" })]];
  dashboard.getRange(`G${row}:H${row}`).values = [[monthStarts[i], next]];
  dashboard.getRange(`B${row}`).formulas = [[`=SUMIFS('Orders'!$N$2:$N$${orderLast},'Orders'!$C$2:$C$${orderLast},">="&G${row},'Orders'!$C$2:$C$${orderLast},"<"&H${row})`]];
  dashboard.getRange(`C${row}`).formulas = [[`=SUMIFS('Orders'!$O$2:$O$${orderLast},'Orders'!$C$2:$C$${orderLast},">="&G${row},'Orders'!$C$2:$C$${orderLast},"<"&H${row})`]];
  dashboard.getRange(`D${row}`).formulas = [[`=SUMIFS('Returns'!$I$2:$I$${returnLast},'Returns'!$E$2:$E$${returnLast},">="&G${row},'Returns'!$E$2:$E$${returnLast},"<"&H${row})`]];
  dashboard.getRange(`E${row}`).formulas = [[`=SUMIFS('Expenses'!$E$2:$E$${expenseLast},'Expenses'!$C$2:$C$${expenseLast},">="&G${row},'Expenses'!$C$2:$C$${expenseLast},"<"&H${row},'Expenses'!$D$2:$D$${expenseLast},"Advertising")`]];
  dashboard.getRange(`F${row}`).formulas = [[`=SUMIFS('Orders'!$R$2:$R$${orderLast},'Orders'!$C$2:$C$${orderLast},">="&G${row},'Orders'!$C$2:$C$${orderLast},"<"&H${row})-D${row}-E${row}-SUMIFS('Settlements'!$J$2:$J$${settlementLast},'Settlements'!$C$2:$C$${settlementLast},">="&G${row},'Settlements'!$C$2:$C$${settlementLast},"<"&H${row})-SUMIFS('Settlements'!$K$2:$K$${settlementLast},'Settlements'!$C$2:$C$${settlementLast},">="&G${row},'Settlements'!$C$2:$C$${settlementLast},"<"&H${row})`]];
}
dashboard.getRange("B12:F18").format.numberFormat = '[$₹-en-IN]#,##0';
dashboard.getRange("A11:F18").format.borders = { preset: "insideHorizontal", style: "thin", color: COLORS.border };
dashboard.getRange("G12:H18").format.numberFormat = ";;;";
dashboard.getRange("G12:H18").format.font = { color: "#FFFFFF" };

const salesChart = dashboard.charts.add("line", dashboard.getRange("A11:C18"));
salesChart.title = "Gross and net sales trend (INR)";
salesChart.hasLegend = true;
salesChart.yAxis = { numberFormatCode: '[$₹-en-IN]#,##0' };
salesChart.setPosition("A20", "F35");
const profitChart = dashboard.charts.add("bar", { chartType: "bar", title: "Monthly contribution profit", hasLegend: false });
const profitSeries = profitChart.series.add("Contribution proxy");
profitSeries.categoryFormula = "'Dashboard'!$A$12:$A$18";
profitSeries.formula = "'Dashboard'!$F$12:$F$18";
profitSeries.fill = COLORS.teal;
profitChart.yAxis = { numberFormatCode: '[$₹-en-IN]#,##0' };
profitChart.setPosition("G20", "L35");

dashboard.getRange("A37:L37").merge();
dashboard.getRange("A37").values = [["Decision notes"]];
dashboard.getRange("A37:L37").format = { fill: COLORS.navy, font: { bold: true, color: "#FFFFFF" } };
const decisionNotes = [
  "• Review high-return footwear SKUs before increasing ad spend.",
  "• Keep a refund reserve ahead of the next marketplace payout.",
  "• Investigate delayed and on-hold settlement records.",
  "• Treat risk alerts as manual-review signals, not fraud accusations.",
];
for (let index = 0; index < decisionNotes.length; index += 1) {
  const row = 38 + index;
  dashboard.getRange(`A${row}:L${row}`).merge();
  dashboard.getRange(`A${row}`).values = [[decisionNotes[index]]];
}
dashboard.getRange("A38:L41").format = { fill: "#FAFCFE", font: { color: COLORS.ink, size: 10 }, wrapText: true };
dashboard.freezePanes.freezeRows(3);
dashboard.getRange("A1:L41").format.columnWidth = 14;
dashboard.getRange("A1:A41").format.columnWidth = 16;
dashboard.getRange("D1:F41").format.columnWidth = 16;
dashboard.getRange("A38:L41").format.rowHeight = 24;

checks.showGridLines = false;
checks.getRange("A1:G2").merge();
checks.getRange("A1").values = [["MerchantShield model checks"]];
checks.getRange("A1:G2").format = { fill: COLORS.navy, font: { bold: true, size: 18, color: "#FFFFFF" } };
checks.getRange("A4:G4").values = [["Check", "Actual", "Expected", "Difference", "Tolerance", "Status", "Where to fix"]];
checks.getRange("A4:G4").format = { fill: "#EAF0F7", font: { bold: true, color: COLORS.ink } };
const checksRows = [
  ["Missing order IDs", `=COUNTBLANK('Orders'!$A$2:$A$${orderLast})`, 0, "=B5-C5", 0, '=IF(ABS(D5)<=E5,"OK","FAIL")', "Orders"],
  ["Negative order quantity", `=COUNTIF('Orders'!$E$2:$E$${orderLast},"<0")`, 0, "=B6-C6", 0, '=IF(ABS(D6)<=E6,"OK","FAIL")', "Orders"],
  ["Negative payment amount", `=COUNTIF('Payments'!$E$2:$E$${payments.length + 1},"<0")`, 0, "=B7-C7", 0, '=IF(ABS(D7)<=E7,"OK","FAIL")', "Payments"],
  ["Blank product IDs", `=COUNTBLANK('Products'!$A$2:$A$${products.length + 1})`, 0, "=B8-C8", 0, '=IF(ABS(D8)<=E8,"OK","FAIL")', "Products"],
  ["Refunds present", `=COUNTA('Returns'!$A$2:$A$${returnLast})`, `=COUNTA('Returns'!$A$2:$A$${returnLast})`, "=B9-C9", 0, '=IF(ABS(D9)<=E9,"OK","FAIL")', "Returns"],
  ["No shortage before 29 Jul", `=COUNTIF('Daily_cashflow'!$M$2:$M$12,"<0")`, 0, "=B10-C10", 0, '=IF(ABS(D10)<=E10,"OK","FAIL")', "Daily_cashflow"],
  ["29 Jul shortage flag", `=IF('Daily_cashflow'!$M$13<0,1,0)`, 1, "=B11-C11", 0, '=IF(ABS(D11)<=E11,"OK","FAIL")', "Daily_cashflow"],
  ["Cash runway days", `='Daily_cashflow'!$B$13-DATE(2026,7,17)`, 12, "=B12-C12", 0, '=IF(ABS(D12)<=E12,"OK","FAIL")', "Daily_cashflow"],
  ["Minimum forecast cash", `=MIN('Daily_cashflow'!$M$2:$M$31)`, -10887.84, "=B13-C13", 0.01, '=IF(ABS(D13)<=E13,"OK","FAIL")', "Daily_cashflow"],
  ["Total forecast inflows", `=SUM('Daily_cashflow'!$K$2:$K$31)`, 246197.34, "=B14-C14", 0.01, '=IF(ABS(D14)<=E14,"OK","FAIL")', "Daily_cashflow"],
  ["Total forecast outflows", `=SUM('Daily_cashflow'!$L$2:$L$31)`, 431810.54, "=B15-C15", 0.01, '=IF(ABS(D15)<=E15,"OK","FAIL")', "Daily_cashflow"],
  ["30-day closing cash", `='Daily_cashflow'!$M$31`, 100786.84, "=B16-C16", 0.01, '=IF(ABS(D16)<=E16,"OK","FAIL")', "Daily_cashflow"],
];
checks.getRange("A5:G16").values = checksRows.map((row) => [row[0], null, row[2], null, row[4], null, row[6]]);
for (let index = 0; index < checksRows.length; index += 1) {
  const row = 5 + index;
  checks.getRange(`B${row}`).formulas = [[checksRows[index][1]]];
  checks.getRange(`D${row}`).formulas = [[checksRows[index][3]]];
  checks.getRange(`F${row}`).formulas = [[checksRows[index][5]]];
}
checks.getRange("A18:B18").values = [["MODEL STATUS", null]];
checks.getRange("B18").formulas = [[`=IF(COUNTIF(F5:F16,"FAIL")=0,"PASS","FAIL")`]];
checks.getRange("A18:B18").format = { fill: COLORS.tealSoft, font: { bold: true, color: COLORS.teal } };
checks.getRange("A4:G18").format.borders = { preset: "insideHorizontal", style: "thin", color: COLORS.border };
checks.getRange("A:G").format.columnWidth = 18;
checks.getRange("A:A").format.columnWidth = 28;
checks.getRange("G:G").format.columnWidth = 24;
checks.freezePanes.freezeRows(4);

const workbookInspect = await workbook.inspect({ kind: "sheet", include: "id,name", maxChars: 4000 });
console.log(workbookInspect.ndjson);
const dashboardInspect = await workbook.inspect({
  kind: "table",
  range: "Dashboard!A5:L18",
  include: "values,formulas",
  tableMaxRows: 20,
  tableMaxCols: 12,
});
console.log(dashboardInspect.ndjson);
const checksInspect = await workbook.inspect({
  kind: "table",
  range: "Checks!A4:G18",
  include: "values,formulas",
  tableMaxRows: 18,
  tableMaxCols: 7,
});
console.log(checksInspect.ndjson);
const formulaErrors = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "formula error scan",
});
console.log(formulaErrors.ndjson);

const preview = await workbook.render({ sheetName: "Dashboard", range: "A1:L41", scale: 1.2, format: "png" });
await fs.writeFile(path.join(PREVIEW_DIR, "merchantshield_demo_workbook.png"), new Uint8Array(await preview.arrayBuffer()));
const sheetPreviewDir = path.join(PREVIEW_DIR, "merchantshield_sheets");
await fs.mkdir(sheetPreviewDir, { recursive: true });
const checksPreview = await workbook.render({ sheetName: "Checks", range: "A1:G18", scale: 1, format: "png" });
await fs.writeFile(path.join(sheetPreviewDir, "00_checks.png"), new Uint8Array(await checksPreview.arrayBuffer()));
let previewIndex = 1;
for (const [name, { headers, rows }] of Object.entries(definitions)) {
  const title = name.charAt(0).toUpperCase() + name.slice(1);
  const previewRange = `A1:${columnName(headers.length)}${Math.min(rows.length + 1, 16)}`;
  const sheetPreview = await workbook.render({ sheetName: title, range: previewRange, scale: 0.75, format: "png" });
  const filename = `${String(previewIndex).padStart(2, "0")}_${name}.png`;
  await fs.writeFile(path.join(sheetPreviewDir, filename), new Uint8Array(await sheetPreview.arrayBuffer()));
  previewIndex += 1;
}
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
const workbookPath = path.join(DEMO_DIR, "MerchantShield_demo_data.xlsx");
await xlsx.save(workbookPath);
const exportedWorkbook = await SpreadsheetFile.importXlsx(await FileBlob.load(workbookPath));
const exportedChecks = await exportedWorkbook.inspect({
  kind: "table",
  range: "Checks!A4:G18",
  include: "values,formulas",
  tableMaxRows: 18,
  tableMaxCols: 7,
});
console.log(exportedChecks.ndjson);
const exportedFormulaErrors = await exportedWorkbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "exported workbook formula error scan",
});
console.log(exportedFormulaErrors.ndjson);

await fs.writeFile(path.join(DEMO_DIR, "README.md"), `# MerchantShield synthetic demo data\n\nGenerated deterministically for portfolio demonstrations. All merchants, customers, orders, devices and financial values are synthetic.\n\n- Transaction date range: 17 January 2026 to 15 July 2026\n- Analysis as of: 17 July 2026\n- Currency: INR\n- Clean CSVs are ready for the Upload Data workflow.\n- The Excel workbook contains the same datasets plus an auditable dashboard and checks sheet.\n- \`daily_cashflow.csv\` includes a disclosed \`rounding_adjustment\` (net INR 0.04 over 30 days) so its two-decimal daily presentation reconciles exactly to the API's full-precision balance carry.\n- Use \`../quality_test\` to exercise validation errors.\n`, "utf8");

console.log(JSON.stringify({
  orders: orders.length,
  payments: payments.length,
  settlements: settlements.length,
  returns: returns.length,
  expenses: expenses.length,
  workbook: path.join(DEMO_DIR, "MerchantShield_demo_data.xlsx"),
  preview: path.join(PREVIEW_DIR, "merchantshield_demo_workbook.png"),
}, null, 2));
