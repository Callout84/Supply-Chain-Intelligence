"""Reproducible fictional supply-chain operations; source of truth: SQLite.

CLI: python src/data_pipeline.py --seed 42 [--output-dir data]
Uses only standard library + numpy. No network access is required.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import math
import os
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIRST_MONTH, LAST_MONTH = '2023-01', '2026-11'
AS_OF = date(2026, 11, 30)
REGIONS = [
    ('Norte', .10), ('Nordeste', .21), ('Centro-Oeste', .12),
    ('Sudeste', .40), ('Sul', .17),
]
# Fictional demand allocation and relative distance multipliers (not market share).
UFS = [
    ('AC','Norte','Acre',.06,1.65),('AP','Norte','Amapá',.06,1.45),
    ('AM','Norte','Amazonas',.28,1.00),('PA','Norte','Pará',.34,1.45),
    ('RO','Norte','Rondônia',.10,1.45),('RR','Norte','Roraima',.05,1.40),
    ('TO','Norte','Tocantins',.11,1.50),
    ('AL','Nordeste','Alagoas',.06,1.10),('BA','Nordeste','Bahia',.25,1.25),
    ('CE','Nordeste','Ceará',.18,1.20),('MA','Nordeste','Maranhão',.10,1.35),
    ('PB','Nordeste','Paraíba',.08,1.10),('PE','Nordeste','Pernambuco',.17,1.00),
    ('PI','Nordeste','Piauí',.06,1.30),('RN','Nordeste','Rio Grande do Norte',.06,1.10),
    ('SE','Nordeste','Sergipe',.04,1.20),
    ('DF','Centro-Oeste','Distrito Federal',.25,1.05),('GO','Centro-Oeste','Goiás',.36,1.00),
    ('MT','Centro-Oeste','Mato Grosso',.22,1.30),('MS','Centro-Oeste','Mato Grosso do Sul',.17,1.25),
    ('ES','Sudeste','Espírito Santo',.09,1.20),('MG','Sudeste','Minas Gerais',.22,1.15),
    ('RJ','Sudeste','Rio de Janeiro',.23,1.15),('SP','Sudeste','São Paulo',.46,1.00),
    ('PR','Sul','Paraná',.37,1.00),('RS','Sul','Rio Grande do Sul',.38,1.20),
    ('SC','Sul','Santa Catarina',.25,1.12),
]
CDS = [
    ('CD01','CD Amazônia','Norte','AM',5,2850),
    ('CD02','CD Atlântico','Nordeste','PE',4,2050),
    ('CD03','CD Cerrado','Centro-Oeste','GO',4,1980),
    ('CD04','CD Horizonte','Sudeste','SP',3,1250),
    ('CD05','CD Araucária','Sul','PR',3,1570),
]
SUPPLIERS = [
    ('F01','Origem Prisma','SP',.93,8),
    ('F02','Origem Ipê','MG',.84,12),
    ('F03','Origem Neblina','PR',.89,10),
    ('F04','Origem Sabiá','SC',.94,7),
    ('F05','Origem Lótus','BA',.80,14),
    ('F06','Origem Vale Azul','GO',.87,11),
    ('F07','Origem Manguezal','PE',.83,13),
    ('F08','Origem Aurora','RS',.92,9),
]
CARRIERS = [
    ('T01','Via Cobalto',1.07,.06),
    ('T02','Via Jatobá',.94,.12),
    ('T03','Via Mandacaru',.88,.19),
    ('T04','Via Andorinha',1.20,.04),
]
# Prices, unit costs and demand are synthetic. fixed nominal BRL prices.
PRODUCTS_RAW = [
    ('Kit Organização','Casa e utilidades','F01',2150,4190,.45,1020),
    ('Luminária Mesa','Casa e utilidades','F01',4600,8990,.9,690),
    ('Garrafa Térmica','Casa e utilidades','F01',3500,7490,.65,875),
    ('Cafeteira Compacta','Eletroportáteis','F02',13800,25990,2.8,485),
    ('Ventilador Compacto','Eletroportáteis','F02',12800,23990,3.5,610),
    ('Liquidificador','Eletroportáteis','F02',11200,20900,2.1,420),
    ('Carregador USB','Eletrônicos','F03',1850,4590,.12,1300),
    ('Mouse Sem Fio','Eletrônicos','F03',3100,6890,.20,1080),
    ('Fone Compacto','Eletrônicos','F03',4200,8990,.18,1180),
    ('Jogo de Toalhas','Têxtil','F04',4300,8990,.8,780),
    ('Capa Almofada','Têxtil','F04',1400,3290,.24,690),
    ('Manta Leve','Têxtil','F04',4900,10990,1.1,330),
    ('Mochila Urbana','Acessórios','F05',5700,11990,.65,490),
    ('Bolsa Térmica','Acessórios','F05',3350,6990,.45,520),
    ('Estojo Modular','Acessórios','F05',1180,2990,.15,760),
    ('Organizador Ferramentas','Ferramentas','F06',4600,9690,1.3,320),
    ('Chaves de Precisão','Ferramentas','F06',2950,6490,.45,460),
    ('Trena Digital','Ferramentas','F06',8800,16990,.55,180),
    ('Pote Hermético','Alimentação e cozinha','F07',1200,2990,.40,1230),
    ('Frigideira Leve','Alimentação e cozinha','F07',5350,10990,1.2,480),
    ('Kit Espátulas','Alimentação e cozinha','F07',1600,3790,.25,850),
    ('Corda de Treino','Esporte e lazer','F08',1700,3990,.28,480),
    ('Tapete Fitness','Esporte e lazer','F08',4500,9590,1.2,560),
    ('Faixa Elástica','Esporte e lazer','F08',1250,3490,.16,700),
]
PRODUCTS = [(f'P{i:03}',*p) for i,p in enumerate(PRODUCTS_RAW,1)]
PRODUCT_LOOKUP = {p[0]: p for p in PRODUCTS}
SUPPLIER_LOOKUP = {s[0]:s for s in SUPPLIERS}
REGION_WEIGHT = dict(REGIONS)
UFS_BY_REGION = {r:[u for u in UFS if u[1]==r] for r,w in REGIONS}
REGION_LEAD_OFFSET = {'Norte':5,'Nordeste':3,'Centro-Oeste':2,'Sudeste':0,'Sul':1}
REGION_LATE_FACTOR = {'Norte':.11,'Nordeste':.045,'Centro-Oeste':.03,'Sudeste':.0,'Sul':.015}
SEASONAL = [1.04,.90,.98,.93,.98,.97,.96,1.00,1.02,1.07,1.38,1.31]


def month_sequence(start: str,end: str):
    y,m = map(int,start.split('-'))
    while f'{y:04}-{m:02}' <= end:
        yield f'{y:04}-{m:02}', y, m, calendar.monthrange(y,m)[1]
        y,m=(y+1,1) if m==12 else (y,m+1)


def expected_demand(product, region, index, m):
    product_id,name,category,supplier,cost,price,weight,base=product
    # Trend of ~4% per year, modest season shifts by category.
    seasonal=SEASONAL[m-1]
    if category=='Eletroportáteis' and m in (11,12,1,2):
        seasonal *= 1.20
    elif category=='Têxtil' and m in (5,6,7):
        seasonal *= 1.18
    elif category=='Acessórios' and m in (1,7):
        seasonal *= 1.24
    elif category=='Esporte e lazer' and m in (1,2,9):
        seasonal *= 1.15
    return base * REGION_WEIGHT[region] * (1+.0035*index) * seasonal


def write_csv(conn, query, path):
    cursor=conn.execute(query)
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow([i[0] for i in cursor.description])
        w.writerows(cursor)


def create_data(conn, seed):
    rng=np.random.default_rng(seed)
    conn.executescript((ROOT/'sql/schema.sql').read_text(encoding='utf8'))
    conn.executemany('INSERT INTO dim_region VALUES(?,?)',REGIONS)
    conn.executemany('INSERT INTO dim_uf VALUES(?,?,?,?,?)',UFS)
    conn.executemany('INSERT INTO dim_cd VALUES(?,?,?,?,?,?)',CDS)
    conn.executemany('INSERT INTO dim_supplier VALUES(?,?,?,?,?)',SUPPLIERS)
    conn.executemany('INSERT INTO dim_carrier VALUES(?,?,?,?)',CARRIERS)
    conn.executemany('INSERT INTO dim_product VALUES(?,?,?,?,?,?,?,?)',PRODUCTS)
    month_dim=list(month_sequence('2022-12',LAST_MONTH))
    conn.executemany('INSERT INTO dim_month VALUES(?,?,?,?)',month_dim)
    calendar_rows=[]
    for mn,y,m,n in month_dim:
        for day in range(1,n+1):
            d=date(y,m,day)
            calendar_rows.append((str(d),mn,day,d.weekday()))
    conn.executemany('INSERT INTO dim_calendar VALUES(?,?,?,?)',calendar_rows)
    stock={}
    order_id=purchase_id=0
    for index,(mn,y,m,ndays) in enumerate(month_sequence(FIRST_MONTH,LAST_MONTH)):
        orders_batch=[]
        purchase_batch=[]
        inv_batch=[]
        for cd_id,cd,region,cd_uf,base_delivery,base_freight in CDS:
            states=UFS_BY_REGION[region]
            state_probs=np.array([u[3] for u in states])
            state_probs=state_probs/state_probs.sum()
            common_month_shock=float(rng.lognormal(-.5*.035**2,.035))
            # Occasional regional congestion in Q4. Not an observation of reality.
            congestion=.035 if m in (10,11,12) else 0
            for product in PRODUCTS:
                pid,name,category,sid,cost,price,weight,base=product
                sup=SUPPLIER_LOOKUP[sid]
                reliability,planned_lead=sup[3],sup[4]+REGION_LEAD_OFFSET[region]
                expectation=expected_demand(product,region,index,m)
                # Some products sourced through longer supply lanes keep less effective buffer.
                buffer_ratio=.45 + (.08 if region=='Norte' else 0) + (.04 if category=='Eletrônicos' else 0)
                beginning=stock.get((cd_id,pid),max(0,round(expectation*buffer_ratio)))
                po_units=max(0,round(expectation*(1+buffer_ratio)-beginning))
                receipts=0
                # Purchase-order splits reduce the severity of a single disruption.
                splits=[po_units] if po_units<150 else [po_units//2,po_units-po_units//2]
                for planned_qty in (q for q in splits if q>0):
                    purchase_id+=1
                    late=float(rng.random())>reliability-REGION_LATE_FACTOR[region]/3
                    severe=late and float(rng.random())<.48
                    if severe:
                        qty=max(0,min(planned_qty,round(planned_qty*float(rng.uniform(.15,.70)))))
                    else:
                        qty=planned_qty
                    if late and float(rng.random())<.025:
                        qty=0
                    promised=date(y,m,1)
                    placed=promised-timedelta(days=planned_lead)
                    received=promised+timedelta(days=int(rng.integers(1,4)) if late else 0) if qty else None
                    receipts+=qty
                    purchase_batch.append((purchase_id,mn,pid,cd_id,str(placed),str(promised),str(received) if received else None,planned_qty,qty))
                # Latent demand is independent of current available stock (no truncated-demand leakage).
                demand_shock=float(rng.lognormal(-.5*.15**2,.15))
                if float(rng.random())<.055:
                    demand_shock *= float(rng.uniform(1.25,1.50))
                demand=max(1,round(expectation*common_month_shock*demand_shock))
                pending=[]
                # Sample single-SKU small wholesale/retail basket quantities, then sort by order date.
                remaining=demand
                while remaining>0:
                    requested=min(remaining,int(rng.integers(2,10)))
                    remaining-=requested
                    state=states[int(rng.choice(len(states),p=state_probs))]
                    carrier=CARRIERS[int(rng.choice(4,p=[.36,.32,.20,.12]))]
                    promise_days=max(1,base_delivery+round((state[4]-1)*2.0))
                    risk=min(.85,carrier[3]+REGION_LATE_FACTOR[region]+congestion+(state[4]-1)*.07)
                    delayed=float(rng.random())<risk
                    actual_days=max(1,promise_days+(int(rng.integers(1,5)) if delayed else int(rng.integers(-1,1))))
                    # Closed order cohorts: all intended timelines fit the same month,
                    # and all receipts (day 1-4) precede sales dispatch (day >=5).
                    ordered=date(y,m,int(rng.integers(5,ndays-max(promise_days,actual_days)+1)))
                    promised_date=ordered+timedelta(days=promise_days)
                    delivered_date=ordered+timedelta(days=actual_days)
                    pending.append((ordered,requested,state,carrier,promised_date,delivered_date))
                pending.sort(key=lambda row:row[0])
                available=beginning+receipts
                for ordered,requested,state,carrier,promised_date,delivered_date in pending:
                    order_id+=1
                    qty=min(requested,available)
                    available-=qty
                    if qty:
                        # No freight for completely unfulfilled orders; shipping cost
                        # increases with dimensions, relative distance and service tier.
                        freight=round((base_freight+qty*(125+135*weight))*state[4]*carrier[2]*float(rng.uniform(.91,1.09)))
                        handling=round((250 + qty*(55+12*weight))*float(rng.uniform(.93,1.07)))
                        status='entregue' if qty==requested else 'parcial'
                    else:
                        freight=handling=0
                        status='ruptura'
                    orders_batch.append((order_id,str(ordered),str(promised_date),str(delivered_date) if qty else None,
                       cd_id,state[0],pid,carrier[0] if qty else None,requested,qty,freight,handling,status))
                close=available
                stock[(cd_id,pid)]=close
                # Proxy carrying cost: 1.5% of monthly midpoint inventory at unit cost,
                # plus R$ 0.22 per average unit, not a balance-sheet valuation.
                average=(beginning+close)/2
                storage=round(average*(.015*cost+22))
                inv_batch.append((mn,pid,cd_id,beginning,close,storage,planned_lead))
        conn.executemany('INSERT INTO fact_order VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',orders_batch)
        conn.executemany('INSERT INTO fact_purchase VALUES(?,?,?,?,?,?,?,?,?)',purchase_batch)
        conn.executemany('INSERT INTO fact_inventory VALUES(?,?,?,?,?,?,?)',inv_batch)
    conn.executescript((ROOT/'sql/analytics.sql').read_text(encoding='utf8'))
    conn.commit()


def validate(conn):
    rules=[]
    def record(name, observed, expected, details):
        rules.append((name,int(observed),int(expected),'PASS' if observed==expected else 'FAIL',details))
    def scalar(sql):
        return conn.execute(sql).fetchone()[0]
    record('integridade_sqlite', int(scalar('PRAGMA integrity_check')=='ok'),1,'PRAGMA integrity_check')
    record('chaves_estrangeiras', len(conn.execute('PRAGMA foreign_key_check').fetchall()),0,'Zero referências órfãs')
    record('grade_mensal',scalar('SELECT COUNT(*) FROM v_monthly'),47*24*5,'47 meses × 24 produtos × 5 regiões')
    record('grade_uf',scalar('SELECT COUNT(*) FROM v_uf_monthly'),47*24*27,'Inclui UFs sem pedidos no recorte')
    record('ufs',scalar('SELECT COUNT(DISTINCT uf) FROM v_uf_monthly'),27,'Todas as 27 UFs')
    record('periodo',scalar("SELECT COUNT(*) FROM v_monthly WHERE month<'2023-01' OR month>'2026-11'"),0,'Fatos operacionais de janeiro/2023 a novembro/2026')
    record('saldo_estoque',scalar('SELECT COUNT(*) FROM v_inventory_audit WHERE stock_balance_diff<>0'),0,'Inicial+recebimentos−expedições=final')
    record('continuidade_estoque',scalar('SELECT COUNT(*) FROM v_inventory_audit WHERE continuity_diff<>0'),0,'Fechamento anterior=abertura atual')
    record('uf_regiao_cd',scalar('SELECT COUNT(*) FROM fact_order o JOIN dim_uf u ON u.uf=o.destination_uf JOIN dim_cd c USING(cd_id) WHERE u.region<>c.region'),0,'Pedidos atendidos pelo CD da mesma macrorregião')
    record('datas_pedidos',scalar("SELECT COUNT(*) FROM fact_order WHERE promised_date>'2026-11-30' OR delivered_date>'2026-11-30' OR substr(ordered_date,1,7)<>substr(promised_date,1,7) OR (delivered_date IS NOT NULL AND substr(delivered_date,1,7)<>substr(ordered_date,1,7))"),0,'Coortes fechadas no mês')
    record('datas_fornecedores',scalar("SELECT COUNT(*) FROM fact_purchase WHERE received_date IS NOT NULL AND (substr(received_date,1,7)<>month OR received_date>month||'-04')"),0,'Recebimentos no início do mês')
    record('pedidos_otif',scalar('SELECT COUNT(*) FROM v_monthly WHERE otif_orders>on_time_orders OR on_time_orders>delivered_orders OR delivered_orders>orders OR stockout_units<>demand_units-fulfilled_units'),0,'Hierarquia de pedidos e ruptura')
    record('custos_mensais',scalar('SELECT COUNT(*) FROM v_monthly WHERE ABS(total_logistics_cost-freight_cost-handling_cost-storage_cost)>0.005 OR ABS(cogs-fulfilled_units*unit_cost)>0.005'),0,'Custos fecham ao centavo')
    record('conciliacao_uf',scalar('''
     WITH agg AS (
       SELECT month,product_id,region,SUM(orders) as orders,SUM(delivered_orders) AS delivered_orders,
       SUM(on_time_orders) AS on_time_orders,SUM(otif_orders) AS otif_orders,SUM(freight_cost) AS freight_cost,
       SUM(total_logistics_cost) AS total_logistics_cost,SUM(demand_units) AS demand_units,
       SUM(fulfilled_units) AS fulfilled_units FROM v_uf_monthly GROUP BY month,product_id,region
     )
     SELECT COUNT(*) FROM v_monthly m LEFT JOIN agg a USING(month,product_id,region)
     WHERE a.orders IS NULL OR m.orders<>a.orders OR m.delivered_orders<>a.delivered_orders OR
     m.on_time_orders<>a.on_time_orders OR m.otif_orders<>a.otif_orders OR
     ABS(m.freight_cost-a.freight_cost)>.005 OR ABS(m.total_logistics_cost-a.total_logistics_cost)>.005 OR
     m.demand_units<>a.demand_units OR m.fulfilled_units<>a.fulfilled_units
    '''),0,'Todos os oito totais UF agregam ao CD/region por produto e mês')
    record('conciliacao_fluxos',scalar('''
      WITH agg AS (
       SELECT month,product_id,region,SUM(CASE WHEN kind='inbound' THEN units ELSE 0 END) AS in_units,
       SUM(CASE WHEN kind='outbound' THEN units ELSE 0 END) AS out_units
       FROM v_flows GROUP BY month,product_id,region
      )
      SELECT COUNT(*) FROM v_monthly m LEFT JOIN agg a USING(month,product_id,region)
      WHERE m.receipts<>COALESCE(in_units,0) OR m.fulfilled_units<>COALESCE(out_units,0)
    '''),0,'Fluxos de entrada=recebimentos e de saída=expedições')
    record('soma_pedidos',scalar('SELECT SUM(orders) FROM v_monthly'),scalar('SELECT COUNT(*) FROM fact_order'),'Sem fanout nas junções')
    record('chave_mensal',scalar('SELECT COUNT(*) FROM (SELECT month,product_id,region FROM v_monthly GROUP BY month,product_id,region HAVING COUNT(*)>1)'),0,'Grão mensal único')
    record('nulos_mensais',scalar('SELECT COUNT(*) FROM v_monthly WHERE product IS NULL OR supplier IS NULL OR region IS NULL OR demand_units IS NULL OR fulfilled_units IS NULL OR total_logistics_cost IS NULL OR ending_stock IS NULL OR lead_days IS NULL'),0,'Nenhum nulo em campos críticos; datas/status nulos somente quando sem entrega')
    conn.executemany('INSERT INTO quality_audit VALUES(?,?,?,?,?)',rules)
    conn.commit()
    failures=[x for x in rules if x[3]=='FAIL']
    if failures:
        raise RuntimeError(f'Data validation failed: {failures}')
    return [{'rule':r,'observed':o,'expected':e,'status':s,'details':d} for r,o,e,s,d in rules]


def build(output_dir=ROOT/'data',seed=42):
    output_dir=Path(output_dir).resolve()
    output_dir.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.sci-data-',dir=output_dir) as tmp:
        stage=Path(tmp)
        conn=sqlite3.connect(stage/'supply_chain.sqlite')
        try:
            create_data(conn,seed)
            quality=validate(conn)
            exports={
                'monthly.csv':'SELECT * FROM v_monthly ORDER BY month,product_id,region',
                'uf_monthly.csv':'SELECT * FROM v_uf_monthly ORDER BY month,product_id,uf',
                'flows.csv':'SELECT * FROM v_flows ORDER BY month,product_id,region,kind,origin,destination',
                'quality_audit.csv':'SELECT * FROM quality_audit ORDER BY rule',
            }
            for file,query in exports.items():
                write_csv(conn,query,stage/file)
            table_counts={name:conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]
                          for name, in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")}
            view_counts={name:conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]
                         for name in ('v_monthly','v_uf_monthly','v_flows')}
            fields=['demand_units','fulfilled_units','orders','delivered_orders','on_time_orders','otif_orders','total_logistics_cost_brl','sales_brl']
            totals=conn.execute('SELECT SUM(demand_units),SUM(fulfilled_units),SUM(orders),SUM(delivered_orders),SUM(on_time_orders),SUM(otif_orders),ROUND(SUM(total_logistics_cost),2),ROUND(SUM(sales_value),2) FROM v_monthly').fetchone()
            summary=dict(zip(fields,totals))
        finally:
            conn.close()
        files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(stage.iterdir()) if p.is_file()}
        metadata={'kind':'synthetic','seed':seed,'period_start':FIRST_MONTH,'period_end':LAST_MONTH,'as_of':str(AS_OF),
                  'currency':'BRL nominal','stage':'ETL checkpoint before optional analytical snapshots','tables':table_counts,'views':view_counts,'summary':summary,
                  'validation':quality,'sha256':files}
        (stage/'data_manifest.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        # Atomic replacement of each finished file. Monthly arrives only after DB and other CSVs.
        for name in ['supply_chain.sqlite','uf_monthly.csv','flows.csv','quality_audit.csv','data_manifest.json','monthly.csv']:
            os.replace(stage/name,output_dir/name)
    print(json.dumps({'seed':seed,'counts':table_counts,'views':view_counts,'quality_passes':len(quality)},ensure_ascii=False))
    return metadata


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'data')
    args=parser.parse_args()
    build(args.output_dir,args.seed)
