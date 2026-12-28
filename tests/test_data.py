"""Independent SQL and CSV reconciliation for the generated educational dataset."""
import csv
import hashlib
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
KEY=['month','product_id','region']

@pytest.fixture(scope='module')
def db():
    with sqlite3.connect(f'file:{DATA/"supply_chain.sqlite"}?mode=ro',uri=True) as c:
        yield c

@pytest.fixture(scope='module')
def monthly():
    return pd.read_csv(DATA/'monthly.csv')


def test_sqlite_integrity(db):
    assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
    assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_dimensional_counts_and_audit(db):
    expected=dict(dim_region=5,dim_uf=27,dim_product=24,dim_supplier=8,dim_carrier=4,dim_cd=5,fact_inventory=5640)
    for table,count in expected.items():
        assert db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==count
    assert db.execute('SELECT COUNT(*) FROM quality_audit WHERE observed<>expected OR status<>"PASS"').fetchone()==(0,)
    assert db.execute('SELECT COUNT(*) FROM quality_audit').fetchone()==(18,)


def test_export_manifest_hashes():
    manifest=json.loads((DATA/'data_manifest.json').read_text())
    assert manifest['kind']=='synthetic' and manifest['period_end']=='2026-11'
    # The SQLite digest is the ETL checkpoint; the final DB can have new analytical snapshots.
    for name,digest in manifest['sha256'].items():
        if name!='supply_chain.sqlite':
            assert hashlib.sha256((DATA/name).read_bytes()).hexdigest()==digest
    assert all(r['status']=='PASS' for r in manifest['validation'])


def test_monthly_grid(monthly):
    assert not monthly.duplicated(KEY).any()
    assert not monthly.isna().any().any()
    assert len(monthly)==47*24*5
    assert set(monthly['month'])==set(pd.period_range('2023-01','2026-11',freq='M').astype(str))
    assert monthly.groupby(['product_id','region']).size().eq(47).all()


def test_monthly_schema(monthly):
    expected='month product_id product category supplier region cd demand_units fulfilled_units orders delivered_orders on_time_orders otif_orders delivery_days_sum freight_cost handling_cost storage_cost total_logistics_cost sales_value cogs beginning_stock receipts ending_stock average_stock stockout_units unit_cost lead_days supplier_orders supplier_on_time_orders'
    assert list(monthly)==expected.split()


def test_monthly_csv_matches_sqlite(db,monthly):
    direct=pd.read_sql('SELECT * FROM v_monthly ORDER BY month,product_id,region',db)
    pd.testing.assert_frame_equal(monthly,direct,check_dtype=False,rtol=1e-12,atol=1e-12)


def test_independent_order_rollup(db,monthly):
    # Rebuild aggregate directly from order fact + product, CD dimensions (not from views).
    q='''
    SELECT substr(ordered_date,1,7) AS month, o.product_id,c.region,
      SUM(requested_units) AS demand_units,SUM(fulfilled_units) AS fulfilled_units,
      COUNT(*) AS orders,SUM(delivered_date IS NOT NULL) AS delivered_orders,
      SUM(CASE WHEN delivered_date<=promised_date THEN 1 ELSE 0 END) AS on_time_orders,
      SUM(CASE WHEN delivered_date<=promised_date AND requested_units=fulfilled_units THEN 1 ELSE 0 END) AS otif_orders,
      SUM(COALESCE(julianday(delivered_date)-julianday(ordered_date),0)) AS delivery_days_sum,
      SUM(freight_cents)/100.0 AS freight_cost,SUM(handling_cents)/100.0 AS handling_cost,
      SUM(fulfilled_units*unit_cost_cents)/100.0 AS cogs,
      SUM(fulfilled_units*unit_price_cents)/100.0 AS sales_value
    FROM fact_order o JOIN dim_product p USING(product_id) JOIN dim_cd c USING(cd_id)
    GROUP BY 1,2,3 ORDER BY 1,2,3
    '''
    direct=pd.read_sql(q,db)
    pd.testing.assert_frame_equal(monthly[direct.columns],direct,check_dtype=False,atol=1e-9,rtol=1e-12)


def test_stock_quantities_and_continuity(monthly):
    assert (monthly.beginning_stock+monthly.receipts-monthly.fulfilled_units==monthly.ending_stock).all()
    assert (monthly.demand_units-monthly.fulfilled_units==monthly.stockout_units).all()
    assert (monthly.average_stock==(monthly.beginning_stock+monthly.ending_stock)/2).all()
    ordered=monthly.sort_values(KEY)
    prev=ordered.groupby(['product_id','region']).ending_stock.shift(1)
    assert (ordered.loc[prev.notna(),'beginning_stock']==prev.dropna()).all()
    assert monthly[['beginning_stock','ending_stock','receipts','stockout_units']].ge(0).all().all()


def test_physical_inventory_reconstructed_from_fact_tables(db,monthly):
    purchase=pd.read_sql('''
      SELECT month,b.product_id,c.region,SUM(received_units) AS receipts,
       COUNT(*) AS supplier_orders,SUM(CASE WHEN received_date<=promised_date THEN 1 ELSE 0 END) AS supplier_on_time_orders
      FROM fact_purchase b JOIN dim_cd c USING(cd_id) GROUP BY 1,2,3
    ''',db)
    result=monthly[KEY].merge(purchase,on=KEY,how='left').fillna(0)
    cols=['receipts','supplier_orders','supplier_on_time_orders']
    pd.testing.assert_frame_equal(monthly[cols],result[cols],check_dtype=False)


def test_logistics_cost_reconciliation(monthly):
    np.testing.assert_allclose(monthly.total_logistics_cost,monthly.freight_cost+monthly.handling_cost+monthly.storage_cost,rtol=0,atol=1e-8)
    np.testing.assert_allclose(monthly.cogs,monthly.fulfilled_units*monthly.unit_cost,rtol=0,atol=1e-8)
    assert monthly[['freight_cost','handling_cost','storage_cost','total_logistics_cost','sales_value','cogs']].ge(0).all().all()
    assert monthly.total_logistics_cost.sum()>0


def test_service_counts(monthly):
    assert (monthly.otif_orders<=monthly.on_time_orders).all()
    assert (monthly.on_time_orders<=monthly.delivered_orders).all()
    assert (monthly.delivered_orders<=monthly.orders).all()
    assert (monthly.supplier_on_time_orders<=monthly.supplier_orders).all()
    assert (monthly.stockout_units>0).any() # educational exceptions
    assert (monthly.otif_orders<monthly.orders).any()


def test_order_date_and_structural_nulls(db):
    invalid=db.execute("""SELECT COUNT(*) FROM fact_order WHERE ordered_date>'2026-11-30'
       OR promised_date>'2026-11-30' OR delivered_date>'2026-11-30'
       OR ordered_date>promised_date OR ordered_date>delivered_date
       OR (fulfilled_units=0 AND (delivered_date IS NOT NULL OR carrier_id IS NOT NULL))
       OR (fulfilled_units>0 AND (delivered_date IS NULL OR carrier_id IS NULL))""").fetchone()[0]
    assert invalid==0
    assert db.execute('SELECT COUNT(*) FROM fact_order WHERE delivered_date IS NULL').fetchone()[0]>0


def test_state_counts_unique_and_full():
    uf=pd.read_csv(DATA/'uf_monthly.csv')
    assert len(uf)==47*24*27
    assert uf.uf.nunique()==27
    assert not uf.duplicated(['month','product_id','uf']).any()
    assert uf.groupby(['month','product_id']).uf.nunique().eq(27).all()


def test_geographic_exact_cents_and_units(monthly):
    uf=pd.read_csv(DATA/'uf_monthly.csv')
    cols=['orders','delivered_orders','on_time_orders','otif_orders','freight_cost','total_logistics_cost','demand_units','fulfilled_units']
    for col in ['freight_cost','total_logistics_cost']:
        uf[col]=np.rint(uf[col]*100).astype('int64')
    direct=uf.groupby(KEY,as_index=False)[cols].sum().sort_values(KEY).reset_index(drop=True)
    target=monthly[KEY+cols].copy().sort_values(KEY).reset_index(drop=True)
    for col in ['freight_cost','total_logistics_cost']:
        target[col]=np.rint(target[col]*100).astype('int64')
    pd.testing.assert_frame_equal(target,direct,check_dtype=False)


def test_flow_totals(monthly):
    flows=pd.read_csv(DATA/'flows.csv')
    assert set(flows.kind)=={'inbound','outbound'}
    assert flows.units.gt(0).all()
    summed=flows.groupby(KEY+['kind']).units.sum().unstack('kind').reset_index()
    merged=monthly.merge(summed,on=KEY,how='left').fillna(0)
    assert (merged.receipts==merged.inbound).all()
    assert (merged.fulfilled_units==merged.outbound).all()


def test_abc_classes_and_monotonicity(db):
    abc=pd.read_sql('SELECT * FROM v_abc_all ORDER BY sales_value DESC,product_id',db)
    assert len(abc)==24 and set(abc.abc)=={'A','B','C'}
    assert abc.cumulative_share.is_monotonic_increasing
    assert abc.cumulative_share.iloc[-1]==pytest.approx(1.0)
    assert abc.abc.iloc[0]=='A' and abc.abc.iloc[-1]=='C'
