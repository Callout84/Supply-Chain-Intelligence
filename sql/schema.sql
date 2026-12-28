-- Supply Chain Intelligence • Synthetic operational star schema • v1.0
-- Monetary amounts persisted as INTEGER centavos; all exported costs in nominal BRL.
PRAGMA foreign_keys=ON;
CREATE TABLE dim_region(
 region TEXT PRIMARY KEY, cd_weight REAL NOT NULL CHECK(cd_weight>0 AND cd_weight<=1)
) WITHOUT ROWID;
CREATE TABLE dim_uf(
 uf TEXT PRIMARY KEY, region TEXT NOT NULL REFERENCES dim_region(region),
 state_name TEXT NOT NULL, demand_weight REAL NOT NULL CHECK(demand_weight>0),
 zone_factor REAL NOT NULL CHECK(zone_factor>0)
) WITHOUT ROWID;
CREATE TABLE dim_cd(
 cd_id TEXT PRIMARY KEY, cd TEXT NOT NULL UNIQUE, region TEXT NOT NULL UNIQUE REFERENCES dim_region(region),
 uf TEXT NOT NULL REFERENCES dim_uf(uf), base_delivery_days INTEGER NOT NULL CHECK(base_delivery_days>=1),
 base_freight_cents INTEGER NOT NULL CHECK(base_freight_cents>=0)
) WITHOUT ROWID;
CREATE TABLE dim_supplier(
 supplier_id TEXT PRIMARY KEY, supplier TEXT NOT NULL UNIQUE,
 uf TEXT NOT NULL REFERENCES dim_uf(uf), reliability REAL NOT NULL CHECK(reliability BETWEEN 0 AND 1),
 planned_lead_days INTEGER NOT NULL CHECK(planned_lead_days>=1)
) WITHOUT ROWID;
CREATE TABLE dim_carrier(
 carrier_id TEXT PRIMARY KEY, carrier TEXT NOT NULL UNIQUE,
 cost_factor REAL NOT NULL CHECK(cost_factor>0), late_risk REAL NOT NULL CHECK(late_risk BETWEEN 0 AND 1)
) WITHOUT ROWID;
CREATE TABLE dim_product(
 product_id TEXT PRIMARY KEY, product TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
 supplier_id TEXT NOT NULL REFERENCES dim_supplier(supplier_id),
 unit_cost_cents INTEGER NOT NULL CHECK(unit_cost_cents>0),
 unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents>=unit_cost_cents),
 weight_kg REAL NOT NULL CHECK(weight_kg>0),
 base_demand INTEGER NOT NULL CHECK(base_demand>0)
) WITHOUT ROWID;
CREATE TABLE dim_month(
 month TEXT PRIMARY KEY CHECK(length(month)=7), year INTEGER NOT NULL,
 month_number INTEGER NOT NULL CHECK(month_number BETWEEN 1 AND 12),
 days INTEGER NOT NULL CHECK(days BETWEEN 28 AND 31)
) WITHOUT ROWID;
CREATE TABLE dim_calendar(
 date TEXT PRIMARY KEY CHECK(length(date)=10), month TEXT NOT NULL REFERENCES dim_month(month),
 day INTEGER NOT NULL CHECK(day BETWEEN 1 AND 31), weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6)
) WITHOUT ROWID;
-- Fact grain: one fictional single-SKU order; order date is the reporting cohort.
CREATE TABLE fact_order(
 order_id INTEGER PRIMARY KEY,
 ordered_date TEXT NOT NULL REFERENCES dim_calendar(date),
 promised_date TEXT NOT NULL REFERENCES dim_calendar(date),
 delivered_date TEXT REFERENCES dim_calendar(date),
 cd_id TEXT NOT NULL REFERENCES dim_cd(cd_id),
 destination_uf TEXT NOT NULL REFERENCES dim_uf(uf),
 product_id TEXT NOT NULL REFERENCES dim_product(product_id),
 carrier_id TEXT REFERENCES dim_carrier(carrier_id),
 requested_units INTEGER NOT NULL CHECK(requested_units>0),
 fulfilled_units INTEGER NOT NULL CHECK(fulfilled_units BETWEEN 0 AND requested_units),
 freight_cents INTEGER NOT NULL CHECK(freight_cents>=0),
 handling_cents INTEGER NOT NULL CHECK(handling_cents>=0),
 status TEXT NOT NULL CHECK(status IN ('entregue','parcial','ruptura')),
 CHECK(promised_date>=ordered_date),
 CHECK(delivered_date IS NULL OR delivered_date>=ordered_date),
 CHECK((fulfilled_units=0 AND delivered_date IS NULL AND carrier_id IS NULL AND freight_cents=0 AND handling_cents=0 AND status='ruptura')
   OR (fulfilled_units>0 AND delivered_date IS NOT NULL AND carrier_id IS NOT NULL
       AND ((fulfilled_units=requested_units AND status='entregue') OR (fulfilled_units<requested_units AND status='parcial'))))
);
-- One SKU, distribution center and month. Receipts and dispatches are derived
-- separately from the purchase and sales facts. Closing inventory is persisted.
CREATE TABLE fact_inventory(
 month TEXT NOT NULL REFERENCES dim_month(month),
 product_id TEXT NOT NULL REFERENCES dim_product(product_id),
 cd_id TEXT NOT NULL REFERENCES dim_cd(cd_id),
 beginning_stock INTEGER NOT NULL CHECK(beginning_stock>=0),
 ending_stock INTEGER NOT NULL CHECK(ending_stock>=0),
 storage_cents INTEGER NOT NULL CHECK(storage_cents>=0),
 lead_days INTEGER NOT NULL CHECK(lead_days>0),
 PRIMARY KEY(month, product_id, cd_id)
) WITHOUT ROWID;
-- One synthetic purchase order (supplier on-time refers to receipt date, not full quantity).
CREATE TABLE fact_purchase(
 purchase_id INTEGER PRIMARY KEY,
 month TEXT NOT NULL REFERENCES dim_month(month),
 product_id TEXT NOT NULL REFERENCES dim_product(product_id),
 cd_id TEXT NOT NULL REFERENCES dim_cd(cd_id),
 placed_date TEXT NOT NULL REFERENCES dim_calendar(date),
 promised_date TEXT NOT NULL REFERENCES dim_calendar(date),
 received_date TEXT REFERENCES dim_calendar(date),
 requested_units INTEGER NOT NULL CHECK(requested_units>0),
 received_units INTEGER NOT NULL CHECK(received_units BETWEEN 0 AND requested_units),
 CHECK(promised_date>=placed_date),
 CHECK(received_date IS NULL OR received_date>=placed_date),
 CHECK((received_date IS NULL AND received_units=0) OR (received_date IS NOT NULL AND received_units>0))
);
CREATE TABLE quality_audit(
 rule TEXT PRIMARY KEY, observed INTEGER NOT NULL, expected INTEGER NOT NULL, status TEXT NOT NULL CHECK(status IN ('PASS','FAIL')),
 details TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX idx_order_date_cd_product ON fact_order(ordered_date,cd_id,product_id);
CREATE INDEX idx_order_uf_product ON fact_order(destination_uf,product_id,ordered_date);
CREATE INDEX idx_order_carrier ON fact_order(carrier_id);
CREATE INDEX idx_purchase_month_cd_product ON fact_purchase(month,cd_id,product_id);
CREATE INDEX idx_inventory_cd_month ON fact_inventory(cd_id,month);
