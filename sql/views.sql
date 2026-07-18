-- Read-optimised PostgreSQL views for MerchantShield analytics and Power BI.

CREATE OR REPLACE VIEW v_order_financials AS
WITH refund_totals AS (
    SELECT r.order_id, SUM(r.refund_amount) AS refund_amount
    FROM returns r
    JOIN orders refund_order ON refund_order.id = r.order_id
    WHERE r.status IN ('approved', 'refunded', 'completed', 'processed', 'pending', 'chargeback')
      AND refund_order.status NOT IN ('cancelled', 'canceled', 'failed', 'rejected')
    GROUP BY r.order_id
),
fee_totals AS (
    SELECT p.order_id,
           SUM(s.platform_fee) AS platform_fee,
           SUM(s.payment_fee) AS payment_fee,
           SUM(s.reserve_held) AS reserve_held,
           SUM(
               CASE
                   WHEN s.status IN ('settled', 'paid', 'completed')
                     OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
                   THEN s.settled_amount
                   ELSE 0
               END
           ) AS settled_cash,
           SUM(
               CASE
                   WHEN s.status IN ('settled', 'paid', 'completed')
                     OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
                   THEN 0
                   ELSE GREATEST(
                       s.gross_amount - s.platform_fee - s.payment_fee - s.reserve_held,
                       0
                   )
               END
           ) AS pending_cash,
           SUM(
               CASE
                   WHEN s.status IN ('settled', 'paid', 'completed')
                     OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
                   THEN 0
                   ELSE s.gross_amount
               END
           ) AS pending_gross_cash
    FROM payments p
    LEFT JOIN settlements s ON s.payment_id = p.id
    GROUP BY p.order_id
),
item_totals AS (
    SELECT oi.order_id,
           SUM(oi.quantity) AS units,
           SUM(oi.quantity * oi.unit_price) AS item_gross,
           SUM(oi.discount_amount) AS item_discount,
           SUM(
               CASE WHEN oi.product_cost > 0 THEN oi.product_cost
                    ELSE oi.quantity * p.unit_cost
               END
           ) AS product_cost,
           SUM(
               CASE WHEN oi.delivery_cost > 0 THEN oi.delivery_cost
                    ELSE oi.quantity * p.delivery_cost
               END
           ) AS delivery_cost
    FROM order_items oi
    JOIN products p ON p.id = oi.product_id
    GROUP BY oi.order_id
)
SELECT o.id AS order_id,
       o.merchant_id,
       o.customer_id,
       o.order_date,
       o.delivery_date,
       o.status,
       o.marketplace,
       COALESCE(i.units, 0) AS units,
       COALESCE(i.item_gross, o.gross_amount, 0) AS gross_sales,
       COALESCE(i.item_discount, o.discount_amount, 0) AS discounts,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected')
            THEN COALESCE(i.item_gross, o.gross_amount, 0)
                 - COALESCE(i.item_discount, o.discount_amount, 0)
            ELSE 0
       END AS cancellation_value,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected') THEN 0
            ELSE COALESCE(i.item_gross, o.gross_amount, 0)
                 - COALESCE(i.item_discount, o.discount_amount, 0)
       END AS net_sales,
       COALESCE(r.refund_amount, 0) AS refunds,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected') THEN 0
            ELSE COALESCE(i.product_cost, 0)
       END AS product_cost,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected') THEN 0
            ELSE COALESCE(i.delivery_cost, 0)
       END AS delivery_cost,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected') THEN 0
            ELSE COALESCE(f.platform_fee, 0)
       END AS platform_fee,
       CASE WHEN o.status IN ('cancelled', 'canceled', 'failed', 'rejected') THEN 0
            ELSE COALESCE(f.payment_fee, 0)
       END AS payment_fee,
       COALESCE(f.reserve_held, 0) AS reserve_held,
       COALESCE(f.settled_cash, 0) AS settled_cash,
       COALESCE(f.pending_cash, 0) AS pending_cash,
       COALESCE(f.pending_gross_cash, 0) AS pending_gross_cash
FROM orders o
LEFT JOIN item_totals i ON i.order_id = o.id
LEFT JOIN refund_totals r ON r.order_id = o.id
LEFT JOIN fee_totals f ON f.order_id = o.id;

CREATE OR REPLACE VIEW v_settlement_reconciliation AS
SELECT s.id AS settlement_id,
       s.merchant_id,
       p.order_id,
       p.method AS payment_method,
       p.payment_date,
       s.scheduled_date,
       s.settlement_date,
       s.status,
       p.amount AS payment_amount,
       s.gross_amount,
       s.platform_fee,
       s.payment_fee,
       s.reserve_held,
       s.settled_amount,
       s.gross_amount - s.platform_fee - s.payment_fee - s.reserve_held AS expected_net_cash,
       s.gross_amount - s.platform_fee - s.payment_fee - s.reserve_held - s.settled_amount
           AS reconciliation_gap,
       CASE
           WHEN s.status IN ('settled', 'paid', 'completed')
             OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
           THEN TRUE ELSE FALSE
       END AS is_received,
       CASE
           WHEN s.status IN ('settled', 'paid', 'completed')
             OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
           THEN 0
           ELSE GREATEST(
               s.gross_amount - s.platform_fee - s.payment_fee - s.reserve_held,
               0
           )
       END AS pending_net_cash,
       CASE
           WHEN s.status IN ('settled', 'paid', 'completed')
             OR (s.settlement_date IS NOT NULL AND s.settled_amount > 0)
           THEN 0 ELSE s.gross_amount
       END AS pending_gross_cash,
       CASE
           WHEN s.settlement_date IS NULL THEN CURRENT_DATE - COALESCE(s.scheduled_date, p.payment_date)
           ELSE s.settlement_date - p.payment_date
       END AS delay_days,
       CASE
           WHEN s.settlement_date IS NOT NULL AND s.scheduled_date IS NOT NULL
           THEN GREATEST(s.settlement_date - s.scheduled_date, 0)
           ELSE NULL
       END AS schedule_delay_days
FROM settlements s
JOIN payments p ON p.id = s.payment_id;

CREATE OR REPLACE VIEW v_product_profitability_current AS
WITH product_cancellations AS (
    SELECT o.merchant_id,
           oi.product_id,
           SUM(oi.quantity * oi.unit_price - oi.discount_amount) AS cancellation_value
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.id
    WHERE o.status IN ('cancelled', 'canceled', 'failed', 'rejected')
    GROUP BY o.merchant_id, oi.product_id
)
SELECT DISTINCT ON (pp.merchant_id, pp.product_id)
       pp.merchant_id,
       pp.product_id,
       p.name AS product_name,
       p.category,
       pp.as_of_date,
       pp.units_sold,
       pp.gross_revenue,
       pp.discounts,
       COALESCE(pc.cancellation_value, 0) AS cancellation_value,
       pp.refunds,
       pp.gross_revenue
           - pp.discounts
           - COALESCE(pc.cancellation_value, 0)
           - pp.refunds AS return_adjusted_revenue,
       pp.product_cost,
       pp.platform_fees,
       pp.payment_fees,
       pp.delivery_cost,
       pp.advertising_cost,
       pp.contribution_profit,
       pp.contribution_margin,
       pp.return_rate
FROM product_profitability pp
JOIN products p ON p.id = pp.product_id
LEFT JOIN product_cancellations pc
       ON pc.merchant_id = pp.merchant_id AND pc.product_id = pp.product_id
ORDER BY pp.merchant_id, pp.product_id, pp.as_of_date DESC, pp.calculated_at DESC;

CREATE OR REPLACE VIEW v_merchant_health_current AS
SELECT DISTINCT ON (mm.merchant_id)
       mm.*,
       m.name AS merchant_name,
       m.currency,
       COALESCE(alerts.high_risk_alerts, 0) AS high_risk_alerts
FROM merchant_metrics mm
JOIN merchants m ON m.id = mm.merchant_id
LEFT JOIN LATERAL (
    SELECT COUNT(*) AS high_risk_alerts
    FROM risk_alerts ra
    WHERE ra.merchant_id = mm.merchant_id
      AND ra.status = 'open'
      AND ra.risk_level IN ('high', 'critical')
) alerts ON TRUE
ORDER BY mm.merchant_id, mm.as_of_date DESC, mm.calculated_at DESC;
