-- SQLite snapshots reconstruídos pelo build. Use parâmetros que o BI controla.
WITH period AS (
  SELECT * FROM analytics_monthly WHERE month BETWEEN :start_month AND :end_month
), product_cost AS (
  SELECT product_id, product, SUM(total_logistics_cost) AS logistics_cost, SUM(orders) AS orders,
         SUM(stockout_units) AS unfulfilled, SUM(demand_units) AS requested
  FROM period GROUP BY product_id, product
)
SELECT *, logistics_cost/NULLIF(orders,0) AS cost_per_order,
       1.0*unfulfilled/NULLIF(requested,0) AS shortage_rate,
       RANK() OVER(ORDER BY logistics_cost DESC) AS cost_rank
FROM product_cost ORDER BY cost_rank;

-- ABC: valor de venda acumulado ordenado, classe por participação acumulada anterior.
WITH totals AS (
  SELECT product_id, SUM(sales_value) AS value FROM analytics_monthly
  GROUP BY product_id
), rank_value AS (
  SELECT *, SUM(value) OVER() AS total,
         COALESCE(SUM(value) OVER(ORDER BY value DESC,product_id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) AS prior
  FROM totals
)
SELECT product_id,value,1.0*prior/NULLIF(total,0) AS prior_share,
       CASE WHEN prior<.8*total THEN 'A' WHEN prior<.95*total THEN 'B' ELSE 'C' END AS abc
FROM rank_value ORDER BY value DESC,product_id;
