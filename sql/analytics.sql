-- Grain-safe rollups. Every dashboard metric can be recomputed from SQLite.
-- OTIF = full requested quantity delivered on/before promise / all orders.
-- On-time rate can use delivered_orders as denominator, not all orders.
CREATE VIEW v_order_detail AS
SELECT o.order_id,substr(o.ordered_date,1,7) AS month,o.ordered_date,o.promised_date,o.delivered_date,
       p.product_id,p.product,p.category,s.supplier,c.cd,c.region,o.destination_uf AS uf,
       t.carrier,o.requested_units,o.fulfilled_units,o.status,
       CASE WHEN o.delivered_date IS NOT NULL THEN 1 ELSE 0 END AS delivered,
       CASE WHEN o.delivered_date<=o.promised_date THEN 1 ELSE 0 END AS on_time,
       CASE WHEN o.delivered_date<=o.promised_date AND o.fulfilled_units=o.requested_units THEN 1 ELSE 0 END AS otif,
       COALESCE(CAST(julianday(o.delivered_date)-julianday(o.ordered_date) AS INTEGER),0) AS delivery_days,
       o.freight_cents,o.handling_cents,o.fulfilled_units*p.unit_price_cents AS sales_cents,
       o.fulfilled_units*p.unit_cost_cents AS cogs_cents,o.cd_id
FROM fact_order o JOIN dim_product p USING(product_id) JOIN dim_supplier s USING(supplier_id)
JOIN dim_cd c USING(cd_id) LEFT JOIN dim_carrier t USING(carrier_id);

CREATE VIEW v_order_month AS
SELECT month,product_id,cd_id,SUM(requested_units) AS demand_units,SUM(fulfilled_units) AS fulfilled_units,
 COUNT(*) AS orders,SUM(delivered) AS delivered_orders,SUM(on_time) AS on_time_orders,SUM(otif) AS otif_orders,
 SUM(delivery_days) AS delivery_days_sum,SUM(freight_cents) AS freight_cents,
 SUM(handling_cents) AS handling_cents,SUM(sales_cents) AS sales_cents,SUM(cogs_cents) AS cogs_cents
FROM v_order_detail GROUP BY month,product_id,cd_id;

CREATE VIEW v_purchase_month AS
SELECT month,product_id,cd_id,SUM(received_units) AS receipts,COUNT(*) AS supplier_orders,
       SUM(CASE WHEN received_date<=promised_date THEN 1 ELSE 0 END) AS supplier_on_time_orders
FROM fact_purchase GROUP BY month,product_id,cd_id;

CREATE VIEW v_monthly AS
SELECT i.month,p.product_id,p.product,p.category,s.supplier,c.region,c.cd,
 COALESCE(o.demand_units,0) AS demand_units,COALESCE(o.fulfilled_units,0) AS fulfilled_units,
 COALESCE(o.orders,0) AS orders,COALESCE(o.delivered_orders,0) AS delivered_orders,
 COALESCE(o.on_time_orders,0) AS on_time_orders,COALESCE(o.otif_orders,0) AS otif_orders,
 COALESCE(o.delivery_days_sum,0) AS delivery_days_sum,
 COALESCE(o.freight_cents,0)/100.0 AS freight_cost,
 COALESCE(o.handling_cents,0)/100.0 AS handling_cost,i.storage_cents/100.0 AS storage_cost,
 (COALESCE(o.freight_cents,0)+COALESCE(o.handling_cents,0)+i.storage_cents)/100.0 AS total_logistics_cost,
 COALESCE(o.sales_cents,0)/100.0 AS sales_value,COALESCE(o.cogs_cents,0)/100.0 AS cogs,
 i.beginning_stock,COALESCE(b.receipts,0) AS receipts,i.ending_stock,
 (i.beginning_stock+i.ending_stock)/2.0 AS average_stock,
 COALESCE(o.demand_units,0)-COALESCE(o.fulfilled_units,0) AS stockout_units,
 p.unit_cost_cents/100.0 AS unit_cost,i.lead_days,
 COALESCE(b.supplier_orders,0) AS supplier_orders,
 COALESCE(b.supplier_on_time_orders,0) AS supplier_on_time_orders
FROM fact_inventory i JOIN dim_product p USING(product_id) JOIN dim_supplier s USING(supplier_id)
JOIN dim_cd c USING(cd_id)
LEFT JOIN v_order_month o ON o.cd_id=i.cd_id AND o.product_id=i.product_id AND o.month=i.month
LEFT JOIN v_purchase_month b ON b.cd_id=i.cd_id AND b.product_id=i.product_id AND b.month=i.month;

-- State telemetry: direct freight/handling + exactly apportioned storage by
-- request units within CD×SKU×month. If no demand, all storage assigned to
-- the distribution center state. Window differences preserve integer cents.
CREATE VIEW v_uf_monthly AS
WITH orders_uf AS (
 SELECT month,product_id,cd_id,uf,COUNT(*) AS orders,SUM(delivered) AS delivered_orders,
 SUM(on_time) AS on_time_orders,SUM(otif) AS otif_orders,SUM(freight_cents) AS freight_cents,
 SUM(handling_cents) AS handling_cents,SUM(requested_units) AS demand_units,
 SUM(fulfilled_units) AS fulfilled_units FROM v_order_detail GROUP BY month,product_id,cd_id,uf
), joined AS (
 SELECT i.month,i.product_id,i.cd_id,c.region,u.uf,c.uf AS cd_uf,i.storage_cents,
 COALESCE(o.orders,0) AS orders,COALESCE(o.delivered_orders,0) AS delivered_orders,
 COALESCE(o.on_time_orders,0) AS on_time_orders,COALESCE(o.otif_orders,0) AS otif_orders,
 COALESCE(o.freight_cents,0) AS freight_cents,COALESCE(o.handling_cents,0) AS handling_cents,
 COALESCE(o.demand_units,0) AS demand_units,COALESCE(o.fulfilled_units,0) AS fulfilled_units
 FROM fact_inventory i JOIN dim_cd c USING(cd_id) JOIN dim_uf u ON u.region=c.region
 LEFT JOIN orders_uf o ON o.month=i.month AND o.product_id=i.product_id AND o.cd_id=i.cd_id AND o.uf=u.uf
), weights AS (
 SELECT *,SUM(demand_units) OVER(PARTITION BY month,product_id,cd_id) AS total_units,
 SUM(demand_units) OVER(PARTITION BY month,product_id,cd_id ORDER BY uf ROWS UNBOUNDED PRECEDING) AS cumulative_units
 FROM joined
)
SELECT month,uf,region,product_id,orders,delivered_orders,on_time_orders,otif_orders,
 freight_cents/100.0 AS freight_cost,
 (freight_cents+handling_cents+ CASE WHEN total_units=0 THEN CASE WHEN uf=cd_uf THEN storage_cents ELSE 0 END
 ELSE (storage_cents*cumulative_units)/total_units - (storage_cents*(cumulative_units-demand_units))/total_units END)/100.0 AS total_logistics_cost,
 demand_units,fulfilled_units
FROM weights;

CREATE VIEW v_flows AS
SELECT b.month,b.product_id,c.region,s.supplier||' · '||s.uf AS origin,c.cd||' · '||c.uf AS destination,
 SUM(b.received_units) AS units,'inbound' AS kind
FROM fact_purchase b JOIN dim_product p USING(product_id) JOIN dim_supplier s USING(supplier_id)
JOIN dim_cd c USING(cd_id) GROUP BY b.month,b.product_id,c.region,origin,destination
HAVING SUM(b.received_units)>0
UNION ALL
SELECT substr(o.ordered_date,1,7),o.product_id,c.region,c.cd||' · '||c.uf,o.destination_uf,
 SUM(o.fulfilled_units),'outbound' FROM fact_order o JOIN dim_cd c USING(cd_id)
GROUP BY substr(o.ordered_date,1,7),o.product_id,c.region,c.cd,c.uf,o.destination_uf
HAVING SUM(o.fulfilled_units)>0;

-- Monthly region/SKU rates for analytical use (null means denominator zero).
CREATE VIEW v_monthly_kpis AS
SELECT *,
 100.0*otif_orders/NULLIF(orders,0) AS otif_pct,
 100.0*on_time_orders/NULLIF(delivered_orders,0) AS on_time_pct,
 100.0*stockout_units/NULLIF(demand_units,0) AS stockout_pct,
 1.0*delivery_days_sum/NULLIF(delivered_orders,0) AS average_delivery_days,
 total_logistics_cost/NULLIF(orders,0) AS logistics_cost_order,
 fulfilled_units/NULLIF(average_stock,0) AS turnover_month,
 ending_stock*1.0*(SELECT days FROM dim_month m WHERE m.month=v_monthly.month)/NULLIF(demand_units,0) AS coverage_days,
 100.0*total_logistics_cost/NULLIF(sales_value,0) AS log_cost_sales_pct,
 100.0*supplier_on_time_orders/NULLIF(supplier_orders,0) AS supplier_on_time_pct
FROM v_monthly;
-- Example windows: cumulative ABC share and chronological trend, suitable for Power BI.
CREATE VIEW v_abc_all AS
WITH totals AS (
 SELECT product_id,product,category,SUM(sales_value) AS sales_value FROM v_monthly GROUP BY product_id,product,category
), running AS (
 SELECT *,1.0*SUM(sales_value) OVER(ORDER BY sales_value DESC,product_id ROWS UNBOUNDED PRECEDING)/
 NULLIF(SUM(sales_value) OVER(),0) AS cumulative_share FROM totals
)
SELECT *,CASE WHEN cumulative_share-sales_value/NULLIF((SELECT SUM(sales_value) FROM totals),0)<0.8 THEN 'A'
 WHEN cumulative_share-sales_value/NULLIF((SELECT SUM(sales_value) FROM totals),0)<0.95 THEN 'B' ELSE 'C' END AS abc
FROM running;
CREATE VIEW v_inventory_audit AS
WITH balances AS (
 SELECT *,LAG(ending_stock) OVER(PARTITION BY product_id,region ORDER BY month) AS previous_ending_stock
 FROM v_monthly
)
SELECT month,product_id,region,ending_stock-(beginning_stock+receipts-fulfilled_units) AS stock_balance_diff,
 CASE WHEN previous_ending_stock IS NULL THEN 0 ELSE beginning_stock-previous_ending_stock END AS continuity_diff
FROM balances;
