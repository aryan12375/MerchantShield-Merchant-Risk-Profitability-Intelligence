-- MerchantShield reference queries. SQLAlchemy-style :named bind parameters are
-- used so each block can be executed safely with sqlalchemy.text().

-- 1. Merchant true-profit bridge for a selected period.
WITH order_bridge AS (
    SELECT merchant_id,
           SUM(gross_sales) AS gross_sales,
           SUM(discounts) AS discounts,
           SUM(cancellation_value) AS cancellation_value,
           SUM(net_sales) AS net_sales,
           SUM(refunds) AS refunds,
           SUM(product_cost) AS product_cost,
           SUM(platform_fee + payment_fee) AS settlement_fees,
           SUM(delivery_cost) AS order_delivery_cost
    FROM v_order_financials
    WHERE merchant_id = :merchant_id
      AND order_date BETWEEN :start_date AND :end_date
    GROUP BY merchant_id
),
expense_bridge AS (
    SELECT merchant_id,
           SUM(CASE WHEN LOWER(expense_type) ~ '(advert|marketing|promotion)'
                    THEN amount ELSE 0 END) AS advertising_cost,
           SUM(CASE WHEN LOWER(expense_type) ~ '(delivery|shipping|courier|logistics)'
                    THEN amount ELSE 0 END) AS delivery_expenses,
           SUM(CASE WHEN LOWER(expense_type) ~ '(platform|marketplace)'
                    THEN amount ELSE 0 END) AS platform_fee_expenses,
           SUM(CASE WHEN LOWER(expense_type) ~ '(payment|gateway)'
                    THEN amount ELSE 0 END) AS payment_fee_expenses,
           SUM(CASE WHEN LOWER(expense_type) ~ '(inventory|supplier|purchase|cost_of_goods|cogs)'
                    THEN amount ELSE 0 END) AS inventory_purchases,
           SUM(
               CASE
                   WHEN LOWER(expense_type) !~ '(advert|marketing|promotion)'
                    AND LOWER(expense_type) !~ '(delivery|shipping|courier|logistics)'
                    AND LOWER(expense_type) !~ '(platform|marketplace)'
                    AND LOWER(expense_type) !~ '(payment|gateway)'
                    AND LOWER(expense_type) !~ '(inventory|supplier|purchase|cost_of_goods|cogs)'
                   THEN amount ELSE 0
               END
           ) AS operating_overhead
    FROM expenses
    WHERE merchant_id = :merchant_id
      AND expense_date BETWEEN :start_date AND :end_date
    GROUP BY merchant_id
),
bridge AS (
    SELECT o.merchant_id,
           o.gross_sales,
           o.discounts,
           o.cancellation_value,
           o.net_sales,
           o.refunds,
           o.net_sales - o.refunds AS return_adjusted_revenue,
           o.product_cost,
           o.settlement_fees
               + COALESCE(e.platform_fee_expenses, 0)
               + COALESCE(e.payment_fee_expenses, 0) AS marketplace_and_payment_fees,
           o.order_delivery_cost + COALESCE(e.delivery_expenses, 0) AS delivery_cost,
           COALESCE(e.advertising_cost, 0) AS advertising_cost,
           COALESCE(e.inventory_purchases, 0) AS inventory_purchases,
           COALESCE(e.operating_overhead, 0) AS operating_overhead,
           o.net_sales
               - o.refunds
               - o.product_cost
               - o.settlement_fees
               - COALESCE(e.platform_fee_expenses, 0)
               - COALESCE(e.payment_fee_expenses, 0)
               - o.order_delivery_cost
               - COALESCE(e.delivery_expenses, 0) AS contribution_before_advertising
    FROM order_bridge o
    LEFT JOIN expense_bridge e ON e.merchant_id = o.merchant_id
)
SELECT *,
       contribution_before_advertising - advertising_cost AS contribution_profit,
       (contribution_before_advertising - advertising_cost)
           / NULLIF(return_adjusted_revenue, 0) AS contribution_margin,
       contribution_before_advertising - advertising_cost - operating_overhead
           AS operating_profit,
       (contribution_before_advertising - advertising_cost - operating_overhead)
           / NULLIF(return_adjusted_revenue, 0) AS operating_margin
FROM bridge;

-- 2. Payout reconciliation and delays requiring review.
SELECT settlement_id,
       order_id,
       payment_method,
       payment_amount,
       gross_amount,
       expected_net_cash,
       settled_amount,
       platform_fee,
       payment_fee,
       reserve_held,
       reconciliation_gap,
       is_received,
       pending_net_cash,
       pending_gross_cash,
       delay_days,
       schedule_delay_days,
       status
FROM v_settlement_reconciliation
WHERE merchant_id = :merchant_id
  AND (ABS(reconciliation_gap) > :gap_tolerance OR delay_days > :delay_threshold)
ORDER BY delay_days DESC, ABS(reconciliation_gap) DESC;

-- 3. Products with attractive sales but weak return-adjusted economics.
SELECT product_id,
       product_name,
       category,
       gross_revenue,
       cancellation_value,
       return_adjusted_revenue,
       contribution_profit,
       contribution_margin,
       return_rate
FROM v_product_profitability_current
WHERE merchant_id = :merchant_id
  AND (contribution_margin < :minimum_margin OR return_rate > :maximum_return_rate)
ORDER BY contribution_profit ASC, return_rate DESC;

-- 4. Customer refund concentration versus the merchant baseline.
WITH eligible AS (
    SELECT customer_id, COUNT(*) AS eligible_orders
    FROM orders
    WHERE merchant_id = :merchant_id
      AND status NOT IN ('cancelled', 'canceled', 'failed', 'rejected')
    GROUP BY customer_id
),
refunded AS (
    SELECT r.customer_id, COUNT(DISTINCT r.order_id) AS refunded_orders, SUM(r.refund_amount) AS refunds
    FROM returns r
    JOIN orders o ON o.id = r.order_id
    WHERE o.merchant_id = :merchant_id
      AND o.status NOT IN ('cancelled', 'canceled', 'failed', 'rejected')
      AND r.status IN ('approved', 'refunded', 'completed', 'processed', 'pending', 'chargeback')
    GROUP BY r.customer_id
),
rates AS (
    SELECT e.customer_id,
           e.eligible_orders,
           COALESCE(r.refunded_orders, 0) AS refunded_orders,
           COALESCE(r.refunds, 0) AS refunds,
           COALESCE(r.refunded_orders, 0)::numeric / NULLIF(e.eligible_orders, 0) AS refund_rate
    FROM eligible e
    LEFT JOIN refunded r ON r.customer_id = e.customer_id
)
SELECT *, AVG(refund_rate) OVER () AS merchant_customer_average
FROM rates
WHERE refunded_orders >= :minimum_refunds
ORDER BY refund_rate DESC, refunds DESC;

-- 5. First projected shortage and minimum cash in a stored scenario.
SELECT MIN(forecast_date) FILTER (WHERE closing_balance < 0) AS first_shortage_date,
       MIN(closing_balance) AS minimum_balance,
       MAX(forecast_date) AS horizon_end,
       (ARRAY_AGG(closing_balance ORDER BY forecast_date DESC))[1] AS projected_closing_balance
FROM daily_cashflow
WHERE merchant_id = :merchant_id
  AND horizon_days = :horizon_days;

-- 6. Open actions ordered for an operations review queue.
SELECT 'risk' AS item_type,
       id,
       risk_level AS priority,
       title,
       recommended_action AS action,
       created_at
FROM risk_alerts
WHERE merchant_id = :merchant_id AND status = 'open'
UNION ALL
SELECT 'recommendation',
       id,
       severity,
       title,
       action,
       generated_at
FROM recommendations
WHERE merchant_id = :merchant_id AND status IN ('open', 'in_progress')
ORDER BY created_at DESC;
