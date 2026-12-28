-- Examples to run in SQLite or adapt in Power BI. Rates are ratios of sums.
-- 1. Logistics indicators for Jan-Nov 2026, by region.
SELECT region, SUM(orders) AS orders,
       ROUND(100.0*SUM(otif_orders)/NULLIF(SUM(orders),0),2) AS otif_pct,
       ROUND(SUM(delivery_days_sum)*1.0/NULLIF(SUM(delivered_orders),0),2) AS days,
       ROUND(100.0*SUM(stockout_units)/NULLIF(SUM(demand_units),0),2) AS shortage_pct,
       ROUND(SUM(total_logistics_cost)/NULLIF(SUM(orders),0),2) AS cost_per_order
FROM v_monthly WHERE month BETWEEN '2026-01' AND '2026-11'
GROUP BY region ORDER BY cost_per_order DESC;
-- 2. Window and CTE: monthly demand evolution and change year-over-year.
WITH monthly_demand AS (
 SELECT month, product_id, SUM(demand_units) AS units FROM v_monthly GROUP BY month,product_id
), lagged AS (
 SELECT *,LAG(units,12) OVER(PARTITION BY product_id ORDER BY month) AS prev_year
 FROM monthly_demand
)
SELECT month,product_id,units,prev_year,
 ROUND(100.0*(units-prev_year)/NULLIF(prev_year,0),2) AS yoy_pct
FROM lagged ORDER BY product_id,month;
-- 3. ABC over entire dataset (for current filter, replace input of ABC CTE with filtered data).
SELECT * FROM v_abc_all ORDER BY sales_value DESC;
-- 4. Reconciliation stock continuity.
SELECT * FROM v_inventory_audit WHERE stock_balance_diff<>0 OR continuity_diff<>0;
-- 5. Carrier service/cost; LEFT JOIN separates unfulfilled orders without a carrier.
SELECT carrier,COUNT(*) AS orders,SUM(delivered) AS delivered_orders,
 ROUND(100.0*SUM(otif)/NULLIF(COUNT(*),0),2) AS otif_pct,
 ROUND(SUM(freight_cents)/100.0/NULLIF(SUM(delivered),0),2) AS freight_delivered
FROM v_order_detail GROUP BY carrier ORDER BY otif_pct DESC;
-- 6. Rolling-3-month demand and end-of-month stock as a snapshot.
SELECT month,region,product_id,ending_stock,
 ROUND(AVG(demand_units) OVER(PARTITION BY region,product_id ORDER BY month ROWS 2 PRECEDING),2) AS rolling_monthly_demand
FROM v_monthly ORDER BY region,product_id,month;
