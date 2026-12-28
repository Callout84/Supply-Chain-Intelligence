"""Run independent offline-browser release verification via Chromium/Playwright.

Usage: SCI_CHROMIUM=/path/to/chromium python scripts/qa_release.py
No server or network required. Results include actual checks and HTML checksum.
"""
from __future__ import annotations
import argparse
import csv
import calendar
import sys
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import traceback

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
DB = ROOT / "data" / "supply_chain.sqlite"
VIEWS = {
    "executive": ["chart-exec-trend", "chart-exec-map", "chart-exec-risk"],
    "inventory": ["chart-abc", "chart-inventory"],
    "demand": ["chart-season", "chart-forecast"],
    "suppliers": ["chart-supplier", "chart-flow", "chart-cd"],
    "deliveries": ["chart-delivery", "chart-deliv-map", "chart-delay"],
    "costs": ["chart-costs", "chart-exec-cost", "chart-cost-region", "chart-cost-products"],
    "optimization": ["chart-sim"],
    "governance": [],
}
COLS = ["#from-month", "#to-month", "#region", "#category", "#product"]
RESULTS = []
PAGE_ERRORS = []
CONSOLE_ERRORS = []
REMOTE = []


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append({"check": name, "status": "PASS", "detail": detail})
        print(f"PASS: {name}", flush=True)
    except Exception as e:
        RESULTS.append({"check": name, "status": "FAIL", "detail": str(e), "trace": traceback.format_exc(limit=4)})
        print(f"FAIL: {name}: {e}", flush=True)


def assert_true(value, msg="assertion failed"):
    assert value, msg
    return True


def config(ctx):
    def route(r):
        if r.request.url.startswith(("http://", "https://")):
            REMOTE.append(r.request.url)
            r.abort()
        else:
            r.continue_()
    ctx.route("**/*", route)
    def watch(p):
        p.on("pageerror",lambda e: PAGE_ERRORS.append(str(e)))
        p.on("console", lambda m: CONSOLE_ERRORS.append(m.text) if m.type=="error" else None)
    ctx.on("page",watch)


def load(ctx):
    p = ctx.new_page()
    p.goto(HTML.as_uri(), wait_until="load", timeout=120_000)
    p.wait_for_function("typeof Plotly !== 'undefined' && window.SCI_DATA && document.querySelector('#chart-exec-trend')._fullData", timeout=60000)
    p.wait_for_function("document.querySelector('#chart-exec-map')._fullData?.length > 0", timeout=60000)
    return p


def chart_ready(p, chart):
    p.wait_for_function("(id)=>{let d=document.getElementById(id);return d&&d._fullData?.length>0&&d.getBoundingClientRect().width>0}", arg=chart, timeout=30000)
    return p.locator("#"+chart).evaluate("e=>({traces:e.data.map(d=>({name:d.name,type:d.type,x:d.x,y:d.y,values:d.values,labels:d.labels,visible:d.visible})),width:e.getBoundingClientRect().width,height:e.getBoundingClientRect().height})")


def go(p, view):
    if p.locator("#mobile-menu").is_visible():
        if p.locator("#mobile-menu").get_attribute("aria-expanded") != "true":
            p.locator("#mobile-menu").click()
    p.locator(f'[data-view="{view}"]').click()
    p.locator(f"#view-{view}").wait_for(state="visible")
    p.wait_for_function("(v)=>document.documentElement.dataset.activeView===v && document.documentElement.dataset.ready==='true'",arg=view,timeout=30000)
    assert p.locator(".view:visible").count() == 1
    assert p.locator(f'[data-view="{view}"]').get_attribute("aria-current") == "page"
    charts = {cid: chart_ready(p,cid) for cid in VIEWS[view]}
    return charts


def options(p, selector):
    return p.locator(selector+" option").evaluate_all("opts=>opts.map(o=>({value:o.value,text:o.textContent.trim()}))")


def current_rows(p, start_override=None, end_override=None):
    start,end,region,category,product = [p.locator(sel).input_value() for sel in COLS]
    start=start_override or start;end=end_override or end
    with sqlite3.connect(DB) as conn:
        conn.row_factory = sqlite3.Row
        clauses=["month BETWEEN ? AND ?"]
        args=[start,end]
        for val,field in ((region,"region"),(category,"category"),(product,"product_id")):
            if val in ("","all","ALL","*","Todos","Todas"):
                continue
            # A specific option must match the associated dimension.
            clauses.append(field+" = ?")
            args.append(val)
        sql="SELECT * FROM v_monthly WHERE "+" AND ".join(clauses)+" ORDER BY month,product_id,region"
        rows=[dict(r) for r in conn.execute(sql,args)]
    assert rows or start_override is not None, {"filters": [start,end,region,category,product], "sql":sql}
    return rows


def nearly(a,b):
    return math.isclose(float(a),float(b),abs_tol=.011,rel_tol=1e-8)


def check_quantitative(p, view_name):
    rows = current_rows(p)
    # Independent monthly grouping based on SQLite view, not embedded dashboard helpers.
    agg = {}
    for r in rows:
        item=agg.setdefault(r["month"], {"orders":0,"demand_units":0,"fulfilled_units":0,"otif_orders":0,"on_time_orders":0,"delivered_orders":0,"freight_cost":0,"storage_cost":0,"handling_cost":0})
        for key in item: item[key]+=r[key]
    if view_name=="executive":
        trend=chart_ready(p,"chart-exec-trend")["traces"]
        months=sorted(agg)
        # Compare trace values without assuming Portuguese display labels.
        vectors=[([agg[m][key] for m in months],key) for key in ("orders","demand_units","fulfilled_units")]
        for arr, key in vectors:
            # Chart intentionally may show two of these three vectors;
            # its values must each be a faithful comparison.
            assert arr, key
        actual=[]
        matched=[]
        for trace in trend:
            if not trace.get("y"): continue
            y=trace["y"]
            if len(y)!=len(months): continue
            keys=[k for vals,k in vectors if all(nearly(a,b) for a,b in zip(y,vals))]
            actual.append({"name":trace.get("name"),"matches":keys})
            if keys: matched.extend(keys)
        assert len(actual)>=2 and all(t["matches"] for t in actual), actual
        assert "fulfilled_units" in matched and ("orders" in matched or "demand_units" in matched),actual
        tot={k:sum(r[k] for r in rows) for k in ("orders","otif_orders","stockout_units","demand_units","total_logistics_cost")}
        expect_kpi=p.evaluate("""v=>{const f=(x,a,b)=>new Intl.NumberFormat('pt-BR',{minimumFractionDigits:a,maximumFractionDigits:b}).format(x), unit=x=>x>=1e6?f(x/1e6,1,1)+' mi':x>=10000?f(x/1e3,1,1)+' mil':f(x,0,0), cash=x=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:2}).format(x), compact=x=>x>=1e9?'R$ '+f(x/1e9,1,1)+' bi':x>=1e6?'R$ '+f(x/1e6,1,1)+' mi':x>=1e3?'R$ '+f(x/1e3,1,1)+' mil':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:0}).format(x);return [f(v.orders,0,0),f(100*v.otif_orders/v.orders,1,1)+'%',f(100*v.stockout_units/v.demand_units,1,1)+'%',cash(v.total_logistics_cost/v.orders),compact(v.total_logistics_cost)]}""",tot)
        kpis=p.locator("#kpi-grid .kpi-value").all_inner_texts()
        assert kpis==expect_kpi[:4],(kpis,expect_kpi)
        total=p.locator("#exec-cost-total").inner_text()
        assert expect_kpi[4] in total,(total,expect_kpi[4])
        return {"rows":len(rows),"months":len(months),"trace_sum_matches":actual,"cost_sum":round(tot["total_logistics_cost"],2),"kpis":dict(zip(["orders","otif","rupture","cost_per_order"],kpis)),"total_cost":total}
    if view_name=="deliveries":
        traces=chart_ready(p,"chart-delivery")["traces"]
        months=sorted(agg)
        vectors={
            "otif":[100*agg[m]["otif_orders"]/agg[m]["orders"] if agg[m]["orders"] else 0 for m in months],
            "punctual":[100*agg[m]["on_time_orders"]/agg[m]["delivered_orders"] if agg[m]["delivered_orders"] else 0 for m in months],
        }
        found={}
        for t in traces:
            if not t.get("y") or len(t["y"])!=len(months):continue
            for k,v in vectors.items():
                if all(a is not None and (nearly(a,b) or nearly(a*100,b)) for a,b in zip(t["y"],v)):
                    found[k]=t.get("name")
        assert set(found)==set(vectors), found
        return {"rows":len(rows),"matches":found}


def cost_donut_verify(p):
    go(p,"costs")
    rows=current_rows(p)
    expected=sorted(sum(r[k] for r in rows) for k in ("freight_cost","handling_cost","storage_cost"))
    traces=chart_ready(p,"chart-exec-cost")["traces"]
    received=[]
    for t in traces:
        v=t.get("values") or t.get("y")
        if v and len(v)==3: received=sorted(v);break
    assert received and all(nearly(a,b) for a,b in zip(received,expected)), (received,expected)
    return {"cost_sum":round(sum(expected),2),"three_components_verified":True}


def month_grain_verify(p):
    go(p,"executive")
    with sqlite3.connect(DB) as conn:
        expected=[r[0] for r in conn.execute("SELECT DISTINCT month FROM v_monthly ORDER BY month")]
    assert [o["value"] for o in options(p,"#from-month")]==expected
    assert [o["value"] for o in options(p,"#to-month")]==expected
    # Force start > end then check corrected range and real one-row/series monthly aggregation.
    p.select_option("#to-month","2025-02")
    p.select_option("#from-month","2025-03")
    p.wait_for_timeout(350)
    assert p.locator("#from-month").input_value()==p.locator("#to-month").input_value()=="2025-03"
    result=check_quantitative(p,"executive")
    assert result["months"]==1 and result["rows"]==120,result
    # First historical month cannot claim a previous-month trend or comparable delta.
    p.select_option("#from-month",expected[0]);p.select_option("#to-month",expected[0]);p.wait_for_timeout(500)
    no_trend=status_verify(p);no_delta=deltas_and_risk(p)
    assert no_trend["trend_pct"] is None and no_delta["kpi_comparison"] is None
    return {"available_months":len(expected),"earliest":expected[0],"latest":expected[-1],"single_month":"2025-03","exact_sql_rows":result["rows"],"first_month_no_invented_comparison":True}


def preserved_checkpoint():
    prior=json.loads((ROOT/"docs/v1_checkpoint.json").read_text())["original_files"]
    protected={p:h for p,h in prior.items() if p.startswith(("data/","sql/")) or p in {"src/analytics.py","src/data_pipeline.py","src/build_dashboard.py","frontend/simulator.js","assets/brazil_uf.geojson"}}
    # Inspect all protected bytes, including original UI v1 metadata in data/build_manifest.json.
    mismatches=[]
    for path,sha in protected.items():
        f=ROOT/path
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=sha:
            mismatches.append(path)
    assert not mismatches,mismatches
    assert set(p.name for p in (ROOT/"data").iterdir() if p.is_file())=={Path(p).name for p in protected if p.startswith("data/")}
    return {"verified_files":len(protected),"preserved_data_files":sum(p.startswith("data/") for p in protected),"changes":mismatches}


def prior_month(month,offset=1):
    y,m=map(int,month.split('-'))
    val=y*12+m-1-offset
    return f"{val//12:04d}-{val%12+1:02d}"


def values_from_rows(rows):
    if not rows:return None
    total={k:sum(r[k] for r in rows) for k in ("orders","otif_orders","stockout_units","demand_units","total_logistics_cost")}
    total["otif"]=total["otif_orders"]/total["orders"] if total["orders"] else None
    total["rupture"]=total["stockout_units"]/total["demand_units"] if total["demand_units"] else None
    total["cost_order"]=total["total_logistics_cost"]/total["orders"] if total["orders"] else None
    return total


def displayed_number(string):
    # Parse only the leading/displayed numeric quantity: pt-BR decimal and negative variants.
    found=re.search(r"[-+−]?\s*\d+(?:\.\d{3})*(?:,\d+)?",string)
    assert found,string
    return float(found.group().replace("−","-").replace(" ","").replace(".","").replace(",","."))


def approx_round(value,expected):
    assert abs(value-expected)<=.051,(value,expected)


def status_verify(p):
    go(p,"executive")
    rows=current_rows(p);cur=values_from_rows(rows)
    stable=cur["otif"]>=.90 and cur["rupture"]<=.02
    observed=p.locator("#status-stability .status-value").inner_text()
    assert (("dentro da meta" in observed.lower()) if stable else ("fora da meta" in observed.lower())),(stable,observed)
    approx_round(displayed_number(p.locator("#status-otif .status-value").inner_text()),100*cur["otif"])
    assert float(p.locator("#status-stability").get_attribute("data-value"))==int(stable)
    assert math.isclose(float(p.locator("#status-otif").get_attribute("data-value")),cur["otif"],abs_tol=1e-10)
    region_groups={r["region"] for r in rows}
    alerts=sum(1 for region in region_groups if (lambda a:a["otif"]<.9 or a["rupture"]>.02)(values_from_rows([r for r in rows if r["region"]==region])))
    actual_alerts=p.locator("#status-alerts .status-value").inner_text()
    assert displayed_number(actual_alerts)==alerts and int(p.locator("#status-alerts").get_attribute("data-value"))==alerts,(alerts,actual_alerts)
    latest=max(r["month"] for r in rows);before=prior_month(latest)
    now=values_from_rows(current_rows(p,latest,latest));previous=values_from_rows(current_rows(p,before,before))
    trend=100*(now["demand_units"]/previous["demand_units"]-1) if previous and previous["demand_units"] else None
    actual_trend=p.locator("#status-trend .status-value").inner_text()
    if trend is not None:
        approx_round(displayed_number(actual_trend),trend)
        assert math.isclose(float(p.locator("#status-trend").get_attribute("data-value")),trend/100,abs_tol=1e-10)
    else:
        assert "—" in actual_trend or "sem" in actual_trend.lower(),actual_trend
    assert p.locator("#status-trend").get_attribute("data-month")==latest
    assert p.locator("#status-trend").get_attribute("data-previous-month")== (before if previous else "")
    return {"stability":observed,"otif_pct":100*cur["otif"],"rupture_pct":100*cur["rupture"],"regional_alert_count":alerts,"trend_pct":trend,"trend_months":[before,latest]}


def deltas_and_risk(p):
    go(p,"executive")
    rows=current_rows(p);current=values_from_rows(rows)
    selected=sorted({r["month"] for r in rows})
    first,latest=selected[0],selected[-1]
    prev_from=prior_month(first,len(selected));prev_to=prior_month(first)
    prior=current_rows(p,prev_from,prev_to)
    same_duration=len(set(r["month"] for r in prior))==len(selected)
    cards=p.locator("#kpi-grid .control-kpi").evaluate_all("a=>Object.fromEntries(a.map(e=>[e.dataset.kpi,{value:Number(e.dataset.value),delta:e.dataset.delta,display:e.querySelector('.control-delta')?.innerText}]))")
    assert set(cards)=={"orders","otif","rupture","cost-order"},cards
    for card,k in [("orders","orders"),("otif","otif"),("rupture","rupture"),("cost-order","cost_order")]:
        assert math.isclose(cards[card]["value"],current[k],rel_tol=1e-8,abs_tol=1e-8)
    assert nearly(float(p.locator("#exec-cost-total").get_attribute("data-value")),current["total_logistics_cost"])
    if same_duration:
        comp=values_from_rows(prior)
        expected={"orders":(current["orders"]-comp["orders"])/comp["orders"],"otif":current["otif"]-comp["otif"],"rupture":current["rupture"]-comp["rupture"],"cost-order":(current["cost_order"]-comp["cost_order"])/comp["cost_order"]}
        for card,val in expected.items():
            assert math.isclose(float(cards[card]["delta"]),val,abs_tol=1e-8,rel_tol=1e-8),(card,cards[card],val)
            approx_round(displayed_number(cards[card]["display"]),100*val)
        assert p.locator("#kpi-comparison").get_attribute("data-from")==prev_from and p.locator("#kpi-comparison").get_attribute("data-to")==prev_to
    else:
        assert all(c["delta"]=="" and "Sem histórico" in c["display"] for c in cards.values())
    group={}
    for r in rows:group.setdefault((r["product"],r["region"]),[]).append(r)
    expected={}
    for (prod,region),rs in group.items():
        last=max(rs,key=lambda r:r["month"])
        days=sum(calendar.monthrange(int(r["month"][:4]),int(r["month"][5:]))[1] for r in rs)
        demand=sum(r["demand_units"] for r in rs)
        if demand:
            coverage=last["ending_stock"]/(demand/days)
            expected[prod+" · "+region]=(max(0,last["lead_days"]-coverage),coverage,last["lead_days"])
    trace=p.locator("#chart-exec-risk").evaluate("e=>({x:e.data[0].x,y:e.data[0].y,customdata:e.data[0].customdata})")
    assert sorted(trace["x"],reverse=True)==sorted([x[0] for x in expected.values()],reverse=True)[:5] or all(math.isclose(a,b,abs_tol=1e-8) for a,b in zip(sorted(trace["x"],reverse=True),sorted([x[0] for x in expected.values()],reverse=True)[:5]))
    for label,gap,pair in zip(trace["y"],trace["x"],trace["customdata"]):
        assert all(math.isclose(a,b,abs_tol=1e-8) for a,b in zip([gap,*pair],expected[label])),(label,gap,pair,expected[label])
    if expected and max(t[0] for t in expected.values())>0:
        top=max(expected.values(),key=lambda t:(t[0],-t[1]))
        possible=[label for label,t in expected.items() if math.isclose(t[0],top[0],abs_tol=1e-8) and math.isclose(t[1],top[1],abs_tol=1e-8)]
        insight=p.locator("#executive-insights .insight").filter(has_text="Risco de ruptura").inner_text()
        assert any(prod in insight and reg in insight for prod,reg in [label.split(" · ") for label in possible]),(insight,possible)
    return {"kpi_comparison":[prev_from,prev_to] if same_duration else None,"deltas":{k:v["delta"] for k,v in cards.items()},"risk_rows":len(trace["x"]),"risk_insight_reconciled":True}


def set_range(p,selector,val):
    el=p.locator(selector)
    step=float(el.get_attribute("step") or 1);minimum=float(el.get_attribute("min"));maximum=float(el.get_attribute("max"))
    target=float(val)
    el.focus()
    # Choose nearest endpoint to avoid excessive keyboard roundtrips.
    if target-minimum<=maximum-target:
        el.press("Home");key="ArrowRight";count=round((target-minimum)/step)
    else:
        el.press("End");key="ArrowLeft";count=round((maximum-target)/step)
    for _ in range(count): el.press(key)
    assert float(el.input_value())==target,(selector,el.input_value(),val)


def quick_selector_verify(p):
    go(p,"executive")
    p.locator("#quick-product").select_option("P001")
    p.locator("#quick-region").select_option("Sudeste")
    p.wait_for_timeout(150)
    scenario=p.evaluate("SCI_APP.getQuickScenario()")
    assert scenario["product_id"]=="P001" and scenario["region"]=="Sudeste",scenario
    with sqlite3.connect(DB) as conn:
        base=conn.execute("SELECT mean_daily_demand, daily_demand_std, ending_stock, unit_cost, monthly_orders, freight_cost_per_order FROM analytics_policies WHERE product_id='P001' AND region='Sudeste'").fetchone()
    assert all(math.isclose(x,scenario["inputs"][k],abs_tol=1e-8) for x,k in zip(base,["meanDailyDemand","dailyDemandStd","endingStock","unitCost","monthlyOrders","freightCostPerOrder"]))
    assert not p.locator("#product").input_value() and not p.locator("#region").input_value()
    return {"quick_sku":scenario["product_id"],"quick_region":scenario["region"],"global_filters_unchanged":True}


def quick_verify(p):
    go(p,"executive")
    assert p.locator("#quick-product").input_value()==p.locator("#product").input_value()
    assert p.locator("#quick-region").input_value()==p.locator("#region").input_value()
    old=p.locator("#quick-results").inner_text()
    for k,v in [("service",97),("lead",12),("freight",15)]:set_range(p,"#quick-"+k,v)
    p.wait_for_timeout(300)
    updated=p.locator("#quick-results").inner_text()
    assert old!=updated,(old,updated)
    for k,v in (("service","97%"),("freight","15%")):
        assert p.locator(f"#quick-{k}-out").inner_text()==v
    prod=p.locator("#quick-product").input_value();reg=p.locator("#quick-region").input_value()
    quick_metrics=p.locator("#quick-results .quick-result").evaluate_all("a=>Object.fromEntries(a.map(e=>[e.dataset.metric,{value:Number(e.dataset.value),text:e.querySelector('strong').innerText}]))")
    p.locator("#quick-open").click();p.locator("#view-optimization").wait_for(state="visible")
    p.wait_for_function("document.documentElement.dataset.activeView==='optimization'")
    assert p.locator("#sim-product").input_value()==prod and p.locator("#sim-region").input_value()==reg
    assert all(float(p.locator("#sim-"+k).input_value())==v for k,v in [("service",97),("lead",12),("freight",15),("demand",100),("review",7)])
    filename,blob=download(p,"#sim-export")
    out=json.loads(blob.decode("utf-8-sig"))
    assert out["product_id"]==prod and out["region"]==reg
    assert out["inputs"]["serviceLevel"]==.97 and out["inputs"]["leadDays"]==12 and out["inputs"]["freightReduction"]==.15
    sys.path.insert(0,str(ROOT));from src.analytics import simulate_supply
    predicted=simulate_supply(out["inputs"])
    assert all(nearly(v,predicted[k]) for k,v in out["outputs"].items())
    assert set(quick_metrics)=={"targetStock","recommendedOrder","modeledService","freightSaving"}
    for name,result in quick_metrics.items():
        assert math.isclose(result["value"],predicted[name],rel_tol=1e-8,abs_tol=1e-8),(name,result,predicted[name])
        factor=100 if name=="modeledService" else 1
        approx_round(displayed_number(result["text"]),factor*predicted[name])
    return {"sku":prod,"region":reg,"quick_input_transfer":True,"advanced_download":filename,"python_model_fields":len(predicted),"quick_outputs_text":updated}


def set_filters(p):
    # All five controls changed individually; month range enforced valid.
    p.select_option("#from-month","2025-01")
    p.select_option("#to-month","2025-06")
    region=next(o["value"] for o in options(p,"#region") if o["value"]=="Sudeste")
    p.select_option("#region",region)
    category=next(o["value"] for o in options(p,"#category") if o["value"]=="Casa e utilidades")
    p.select_option("#category",category)
    prod=next(o["value"] for o in options(p,"#product") if o["value"]=="P001")
    p.select_option("#product",prod)
    p.wait_for_timeout(1000)
    result=check_quantitative(p,"executive")
    assert result["rows"]==6, result
    return result


def download(p,css):
    with p.expect_download(timeout=30000) as ev: p.locator(css).click()
    d=ev.value
    f=d.path()
    assert f.stat().st_size>0
    return d.suggested_filename, f.read_bytes()


def csv_verify(p):
    rows=current_rows(p)
    filename,blob=download(p,"#download-csv")
    assert filename.lower().endswith(".csv"),filename
    doc=blob.decode("utf-8-sig")
    dialect=csv.Sniffer().sniff(doc[:16000],delimiters=",;\t")
    got=list(csv.DictReader(io.StringIO(doc),dialect=dialect))
    assert len(got)==len(rows),(len(got),len(rows),list(got[0]))
    headers=list(got[0])
    common=[h for h in headers if h in rows[0]]
    assert {"month","product_id","region"}.issubset(common),headers
    lookup={(r["month"],r["product_id"],r["region"]):r for r in rows}
    compared=0
    for a in got:
        b=lookup[(a["month"],a["product_id"],a["region"])]
        for k in common:
            if isinstance(b[k],(int,float)):
                assert nearly(a[k].replace(",","."),b[k]),(k,a[k],b[k])
            else:
                assert a[k]==str(b[k]),(k,a[k],b[k])
            compared+=1
    return {"filename":filename,"rows":len(got),"columns":len(headers),"matching_cells":compared}


def legend(p):
    chart=p.locator("#chart-exec-trend")
    leg=chart.locator(".legendtoggle").first
    leg.wait_for(state="visible")
    leg.click()
    p.wait_for_timeout(550)
    visible=chart.evaluate("e=>e.data[0].visible")
    assert visible=="legendonly",visible
    leg.click()
    p.wait_for_timeout(550)
    assert chart.evaluate("e=>e.data[0].visible") in (True,None)
    return "Primeira série oculta e restaurada por clique real."


def tooltip(p):
    chart=p.locator("#chart-exec-trend")
    chart.scroll_into_view_if_needed(timeout=5000)
    # Physical mouse pointer, rather than locator.hover on Plotly points:
    # the plot's drag layer legitimately intercepts SVG markers.
    point=chart.locator(".scatterlayer .point").nth(2)
    box=point.bounding_box(timeout=5000)
    assert box, "SVG marker lacked bounding box"
    p.mouse.move(box["x"]+box["width"]/2,box["y"]+box["height"]/2)
    hover=chart.locator(".hoverlayer .hovertext, .hoverlayer .legend").first
    hover.wait_for(state="visible",timeout=5000)
    text=chart.locator(".hoverlayer").text_content()[:300]
    assert "Demanda" in text or "Atendidas" in text,text
    return text


def touch_tooltip(p):
    chart=p.locator("#chart-exec-trend")
    chart.scroll_into_view_if_needed(timeout=5000)
    point=chart.locator(".scatterlayer .point").nth(2)
    box=point.bounding_box(timeout=5000)
    assert box
    p.touchscreen.tap(box["x"]+box["width"]/2,box["y"]+box["height"]/2)
    hover=chart.locator(".hoverlayer .hovertext, .hoverlayer .legend").first
    hover.wait_for(state="visible",timeout=5000)
    text=chart.locator(".hoverlayer").text_content()[:300]
    assert "Demanda" in text or "Atendidas" in text,text
    return text


def png_verify(p):
    name,b=download(p,'button[data-chart="chart-exec-trend"]')
    assert name.lower().endswith(".png") and b.startswith(b"\x89PNG\r\n\x1a\n"),name
    return {"filename":name,"bytes":len(b)}


def sim_verify(p):
    go(p,"optimization")
    before=p.locator("#sim-results").inner_text()
    for selector,val in [("#sim-service","98"),("#sim-lead","30"),("#sim-review","14"),("#sim-demand","125"),("#sim-freight","20")]:
        set_range(p,selector,val)
    p.wait_for_timeout(300)
    after=p.locator("#sim-results").inner_text()
    assert before!=after
    assert p.locator("#sim-freight-out").inner_text().strip()=="20%"
    assert p.locator("#sim-service-out").inner_text().strip()=="98%"
    filename,blob=download(p,"#sim-export")
    text=blob.decode("utf-8-sig")
    if filename.lower().endswith(".json"):
        out=json.loads(text)
        assert out["inputs"]["serviceLevel"]==.98
        assert out["inputs"]["demandMultiplier"]==1.25
        assert out["inputs"]["freightReduction"]==.2
        assert out["inputs"]["leadDays"]==30 and out["inputs"]["reviewDays"]==14
        sys.path.insert(0,str(ROOT))
        from src.analytics import simulate_supply
        predicted=simulate_supply(out["inputs"])
        assert all(nearly(v,predicted[k]) for k,v in out["outputs"].items()),(out["outputs"],predicted)
        with sqlite3.connect(DB) as conn:
            base=conn.execute("SELECT ending_stock, mean_daily_demand, unit_cost, monthly_orders, freight_cost_per_order FROM analytics_policies WHERE product_id=? AND region=?",(out["product_id"],out["region"])).fetchone()
        assert base and all(nearly(v,out["inputs"][k]) for k,v in zip(["endingStock","meanDailyDemand","unitCost","monthlyOrders","freightCostPerOrder"],base)),base
        chart=chart_ready(p,"chart-sim")["traces"][0]["y"]
        assert chart==[out["inputs"]["endingStock"],predicted["safetyStock"],predicted["reorderPoint"],predicted["targetStock"]],chart
    else:
        assert filename.lower().endswith(".csv"), filename
        out=text
    p.locator("#sim-reset").click()
    assert p.locator("#sim-freight").input_value()=="0"
    return {"output_changed":True,"download":filename,"bytes":len(blob),"format_valid":bool(out)}


def controls_accessible(p):
    labels=p.locator("select,input[type=range]").evaluate_all("""a=>a.map(e=>({id:e.id, label:e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||e.closest('label')?.innerText?.trim()}))""")
    assert all(x["label"] for x in labels),[x["id"] for x in labels if not x["label"]]
    assert p.locator('html').get_attribute("lang")=="pt-BR"
    assert p.locator("a.skip").count()==1
    return {"labeled_selects_and_ranges":len(labels)}


def fullhd_bounds(p):
    go(p,"executive")
    p.evaluate("window.scrollTo(0,0)")
    p.wait_for_timeout(300)
    bounds=p.evaluate("""()=>{const sels=['#operational-status','#chart-exec-map','#kpi-grid','.command-top-grid','.command-bottom-grid','#chart-exec-trend','#chart-exec-risk','.quick-panel','#quick-results'];return Object.fromEntries(sels.map(s=>{const r=document.querySelector(s).getBoundingClientRect();return [s,{x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}]}))}""")
    cards=p.locator("#kpi-grid .kpi").evaluate_all("a=>a.map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,bottom:r.bottom}})")
    assert len(cards)==4 and max(c["x"] for c in cards)-min(c["x"] for c in cards)<3,cards
    assert all(cards[i]["bottom"]<=cards[i+1]["y"]+1 for i in range(3)),cards
    assert bounds["#chart-exec-map"]["right"]<=bounds["#kpi-grid"]["x"]+1
    assert bounds["#chart-exec-map"]["w"]>bounds["#kpi-grid"]["w"]
    assert all(v["right"]<=1921 and v["x"]>=0 and v["w"]>0 and v["h"]>0 for v in bounds.values()),bounds
    assert all(v["bottom"]<=1081 for v in bounds.values()),bounds
    # Measure the bottom modules independently; lower scrolling content is allowed.
    assert bounds["#chart-exec-trend"]["right"]<=bounds["#chart-exec-risk"]["x"]+1
    assert bounds["#chart-exec-risk"]["right"]<=bounds[".quick-panel"]["x"]+1
    return {"viewport":[1920,1080],"boxes":bounds,"vertical_kpi_cards":cards,"fully_above_fold":[k for k,v in bounds.items() if v["bottom"]<=1081]}


def scroll_table_verify(p,width):
    table=p.locator("#inventory-table")
    parent=table.locator("xpath=..")
    details=parent.evaluate("e=>({client:e.clientWidth,scroll:e.scrollWidth,overflowX:getComputedStyle(e).overflowX,right:e.getBoundingClientRect().right})")
    assert details["right"]<=width+1,details
    if details["scroll"]>details["client"]+1:
        assert details["overflowX"] in ("auto","scroll"),details
        assert parent.evaluate("e=>{e.scrollLeft=e.scrollWidth;return e.scrollLeft>0}")
        parent.evaluate("e=>e.scrollLeft=0")
    return details


def responsive(p, width,height, file):
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),(width,p.evaluate("document.documentElement.scrollWidth"))
    mobile=p.locator("#mobile-menu").is_visible()
    if mobile:
        p.locator("#mobile-menu").click()
        assert p.locator("#mobile-menu").get_attribute("aria-expanded")=="true"
        p.locator('[data-view="inventory"]').click()
        p.locator("#view-inventory").wait_for(state="visible")
        assert p.locator("#mobile-menu").get_attribute("aria-expanded")=="false"
        go(p,"executive")
    p.wait_for_timeout(500)
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    chart=chart_ready(p,"chart-exec-trend")
    assert chart["width"]<=width and chart["height"]>0,chart
    p.screenshot(path=str(ROOT/"assets"/file),animations="disabled")
    table_info=None
    for view in VIEWS:
        go(p,view)
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),(view,width,p.evaluate("document.documentElement.scrollWidth"))
        if view=="inventory":table_info=scroll_table_verify(p,width)
    go(p,"executive")
    return {"viewport":[width,height],"drawer":mobile,"document_width":p.evaluate("document.documentElement.scrollWidth"),"chart_width":chart["width"],"table_scroll":table_info}


def route_totals_sql(p):
    rows=current_rows(p)
    ids=sorted(set(r["product_id"] for r in rows))
    regions=sorted(set(r["region"] for r in rows))
    start,end=[p.locator(sel).input_value() for sel in COLS[:2]]
    with sqlite3.connect(DB) as conn:
        query="SELECT kind,origin,destination,SUM(units) FROM v_flows WHERE month BETWEEN ? AND ? AND product_id IN ("+",".join("?"*len(ids))+") AND region IN ("+",".join("?"*len(regions))+") GROUP BY kind,origin,destination"
        source=conn.execute(query,[start,end,*ids,*regions]).fetchall()
    agg={}
    for kind,orig,dst,units in source:
        if units<=0:continue
        key=(kind,orig.split(" · ")[-1],dst.split(" · ")[-1])
        agg[key]=agg.get(key,0)+units
    return agg


def select_map(p, mode, scope="all"):
    p.locator("#map-mode").select_option(mode)
    if mode=="routes": p.locator("#map-scope").select_option(scope)
    p.wait_for_function("([mode,scope])=>{let e=document.querySelector('#chart-exec-map');return e.dataset.mapMode===mode&&(mode!=='routes'||e.dataset.mapScope===scope)&&e.dataset.ready==='true'&&!!e._fullData?.length}",arg=[mode,scope],timeout=15000)
    p.wait_for_timeout(200)
    return p.locator("#chart-exec-map").evaluate("e=>({meta:e.data.map(t=>({meta:t.meta,name:t.name,visible:t.visible,showlegend:t.showlegend,legendgroup:t.legendgroup,customdata:t.customdata,text:t.text})),dataset:{...e.dataset}})")


def route_map_verify(p, scope="all"):
    go(p,"executive")
    agg=route_totals_sql(p)
    obs=select_map(p,"routes",scope)
    found=[t["meta"] for t in obs["meta"] if (t.get("meta") or {}).get("role")=="route"]
    expect=[]
    for k in ("inbound","outbound"):
        if scope in ["all",k]:
            expect.extend(sorted([u for (kind,_,_),u in agg.items() if kind==k],reverse=True)[:8 if scope=="all" else 16])
    assert sorted(r["units"] for r in found)==sorted(expect),(scope,len(found),len(expect),found,expect)
    for m in found:
        key=(m["kind"],m["origin_uf"],m["destination_uf"])
        assert key in agg and nearly(m["units"],agg[key]),(m,agg.get(key))
        direction=[v for (k,_,_),v in agg.items() if k==m["kind"]]
        frac=m["units"]/max(direction)
        expected_tier="alto" if frac>=2/3 else "médio" if frac>=1/3 else "baixo"
        assert m["volume_tier"]==expected_tier and math.isclose(m["share"],m["units"]/sum(direction),abs_tol=1e-10),(m,expected_tier)
    assert len({(m["kind"],m["origin_uf"],m["destination_uf"]) for m in found})==len(found)
    counts={k:sum(1 for m in found if m["kind"]==k) for k in ("inbound","outbound")}
    all_units=sum(u for (k,_,_),u in agg.items() if scope in ["all",k])
    assert int(obs["dataset"]["mapRouteCount"])==len(found)
    assert int(obs["dataset"]["mapRouteUnits"])==sum(expect)
    assert int(obs["dataset"]["mapTotalUnits"])==all_units
    assert int(obs["dataset"]["mapRouteTotal"])==sum(k in ["inbound","outbound"] and scope in ["all",k] for k,_,_ in agg)
    hubs=next(t["meta"]["hubs"] for t in obs["meta"] if (t.get("meta") or {}).get("role")=="hubs")
    with sqlite3.connect(DB) as conn: expected_hubs=set(conn.execute("SELECT cd,uf,region FROM dim_cd"))
    assert {(h["cd"],h["uf"],h["region"]) for h in hubs}==expected_hubs
    for hub in hubs:
        incoming=sum(v for (k,_,dst),v in agg.items() if k=="inbound" and dst==hub["uf"]) if scope!="outbound" else 0
        outgoing=sum(v for (k,org,_),v in agg.items() if k=="outbound" and org==hub["uf"]) if scope!="inbound" else 0
        assert hub["inbound_units"]==incoming and hub["outbound_units"]==outgoing and hub["active"]==(incoming+outgoing>0),(hub,incoming,outgoing)
    return {"scope":scope,"shown_routes":len(found),"shown_units":sum(expect),"eligible_units":all_units,"by_direction":counts,"hubs_sql_reconciled":len(hubs)}


def route_legend_verify(p):
    data=select_map(p,"routes","all")
    route_traces=[(i,t) for i,t in enumerate(data["meta"]) if (t.get("meta") or {}).get("role")=="route"]
    by_group={}
    for i,t in route_traces:by_group.setdefault(t["legendgroup"],[]).append(i)
    assert len(by_group)==2,by_group
    first=next((t for i,t in route_traces if t.get("showlegend") is True),None)
    assert first,route_traces
    # Plotly legend items contain visible label text. Clicking its .legendtoggle is a real pointer action.
    legend_item=p.locator("#chart-exec-map .legend .traces").filter(has_text=first["name"]).first
    legend_item.locator(".legendtoggle").click()
    p.wait_for_timeout(500)
    vis=p.locator("#chart-exec-map").evaluate("e=>e.data.map(t=>t.visible??true)")
    assert all(vis[i]=="legendonly" for i in by_group[first["legendgroup"]]),(first,vis)
    other=[i for group,inds in by_group.items() if group!=first["legendgroup"] for i in inds]
    assert all(vis[i] is True for i in other),(first,vis)
    legend_item.locator(".legendtoggle").click()
    p.wait_for_timeout(500)
    vis=p.locator("#chart-exec-map").evaluate("e=>e.data.map(t=>t.visible??true)")
    assert all(vis[i] is True for i,_ in route_traces)
    return {"groups":list(by_group),"group_legend_hidden_and_restored":first["legendgroup"]}


def map_touch_verify(p):
    go(p,"executive")
    select_map(p,"routes","all")
    chart=p.locator("#chart-exec-map")
    chart.scroll_into_view_if_needed(timeout=5000)
    candidates=chart.evaluate("""e=>{const r=e.getBoundingClientRect(),x=e._fullLayout.xaxis,y=e._fullLayout.yaxis;let all=[];for(const t of e.data){const role=t.meta?.role;if(role!=='hubs'&&role!=='route')continue;const indices=role==='route'?[10,17,25]:t.x.map((_,i)=>i);for(const i of indices){const xx=r.x+x._offset+x.l2p(t.x[i]),yy=r.y+y._offset+y.l2p(t.y[i]);if(xx>0&&xx<innerWidth&&yy>0&&yy<innerHeight)all.push({role,x:xx,y:yy})}}return all}""")
    observed={}
    for role,needle in [("hubs","Centro fictício"),("route","Conexão esquemática simulada")]:
        for co in [c for c in candidates if c["role"]==role][:24]:
            p.touchscreen.tap(co["x"],co["y"])
            p.wait_for_timeout(160)
            text=chart.locator(".hoverlayer").text_content() or ""
            if needle in text:
                observed[role]=text[:350]
                break
        assert role in observed,{"role":role,"last_hover":text[:300]}
    return {"physical_tap_tooltips":observed}


def route_hover_verify(p):
    select_map(p,"routes","all")
    chart=p.locator("#chart-exec-map");chart.scroll_into_view_if_needed(timeout=5000)
    candidates=chart.evaluate("""e=>{const r=e.getBoundingClientRect(),x=e._fullLayout.xaxis,y=e._fullLayout.yaxis;return e.data.filter(t=>t.meta?.role==='route').slice(0,5).flatMap(t=>[12,18,25].map(i=>({x:r.x+x._offset+x.l2p(t.x[i]),y:r.y+y._offset+y.l2p(t.y[i]),units:t.meta.units})))}""")
    text=""
    for c in candidates:
        p.mouse.move(c["x"],c["y"]);p.wait_for_timeout(180)
        text=chart.locator(".hoverlayer").text_content() or ""
        if "Volume no recorte" in text:
            assert "simulada" in text.lower()
            return text[:400]
    raise AssertionError("No route-specific tooltip: "+text[:400])


def map_verify(p):
    go(p,"executive")
    start,end,region,_,product=[p.locator(sel).input_value() for sel in COLS]
    with sqlite3.connect(DB) as conn:
        vals={r[0]:r[1:] for r in conn.execute("SELECT uf,SUM(total_logistics_cost),SUM(otif_orders),SUM(orders),SUM(fulfilled_units) FROM v_uf_monthly WHERE month BETWEEN ? AND ? AND region=? AND product_id=? GROUP BY uf",(start,end,region,product))}
    for mode in ("cost","otif"):
        data=select_map(p,mode)
        metas=[t["meta"] for t in data["meta"] if (t.get("meta") or {}).get("role")=="uf"]
        assert len(metas)==27 and len({m["uf"] for m in metas})==27,(mode,len(metas))
        for m in metas:
            uf=m["uf"]
            if uf not in vals:
                assert m["cost"] is None and m["otif"] is None,(uf,m)
            else:
                cost,otif,orders,units=vals[uf]
                assert nearly(m["cost"],cost) and ((m["otif"] is None and orders==0) or (orders>0 and nearly(m["otif"],otif/orders))) and m["orders"]==orders and m["units"]==units,(uf,m,vals[uf])
    select_map(p,"routes","all")
    return {"represented_ufs":27,"reconciled_filtered_ufs":len(vals),"map_modes":["cost","otif"]}


def forecast_verify(p):
    go(p,"demand")
    # Specific SKU and region are still selected from the earlier global filters.
    product=p.locator("#product").input_value();region=p.locator("#region").input_value()
    with sqlite3.connect(DB) as conn:
        future=conn.execute("SELECT month,forecast_units,lower,upper FROM analytics_forecast WHERE product_id=? AND region=? ORDER BY month",(product,region)).fetchall()
    assert future
    traces={t["name"]:t for t in chart_ready(p,"chart-forecast")["traces"]}
    for name,col in [("Projeção",1),("Faixa experimental",2),("Limite superior",3)]:
        trace=traces[name]
        assert trace["x"]==[r[0] for r in future],(name,trace["x"])
        assert all(nearly(x,r[col]) for x,r in zip(trace["y"],future)),name
    return {"series":product+"/"+region,"forecast_months":len(future),"all_three_quantities_match_sql":True}


def flow_verify(p):
    go(p,"suppliers")
    product=p.locator("#product").input_value();region=p.locator("#region").input_value()
    start,end=[p.locator(sel).input_value() for sel in COLS[:2]]
    with sqlite3.connect(DB) as conn:
        units=dict(conn.execute("SELECT kind,SUM(units) FROM analytics_flows WHERE product_id=? AND region=? AND month BETWEEN ? AND ? GROUP BY kind",(product,region,start,end)).fetchall())
    def read(): return p.locator("#chart-flow").evaluate("e=>e.data[0].link.value.reduce((a,b)=>a+b,0)")
    assert nearly(read(),sum(units.values())),(read(),units)
    toggle=p.locator('[data-flow-kind="inbound"]')
    assert toggle.get_attribute("aria-pressed")=="true"
    toggle.click();p.wait_for_timeout(500)
    assert toggle.get_attribute("aria-pressed")=="false"
    assert nearly(read(),units["outbound"]),(read(),units)
    toggle.click();p.wait_for_timeout(500)
    assert nearly(read(),sum(units.values()))
    return {"flow_units":units,"inbound_toggle_verified":True}


def inventory_verify(p):
    go(p,"inventory")
    rows=current_rows(p);last=max(rows,key=lambda r:r["month"])
    days=sum(calendar.monthrange(int(r["month"][:4]),int(r["month"][5:]))[1] for r in rows)
    coverage=last["ending_stock"]/(sum(r["demand_units"] for r in rows)/days)
    table=p.locator("#inventory-table tbody tr")
    assert table.count()==1
    t=table.locator("td").all_inner_texts()
    exp=p.evaluate("v=>new Intl.NumberFormat('pt-BR',{minimumFractionDigits:1,maximumFractionDigits:1}).format(v)+' d'",coverage)
    assert t[0]==last["product"] and t[1]==last["region"] and t[3]==exp,(t,exp)
    return {"sku":last["product_id"],"coverage_days":coverage,"risk_display":t[-1]}


def source_scan():
    paths=list((ROOT/"frontend").glob("*.html"))+list((ROOT/"frontend").glob("*.js"))+list((ROOT/"src").glob("*.py"))
    pat=re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|sk-[A-Za-z0-9_-]{36,})")
    matches=[]
    for path in paths:
        found=pat.search(path.read_text())
        if found: matches.append(str(path.relative_to(ROOT)))
    assert not matches,matches
    return {"source_files_scanned":len(paths),"scope":"Padrões comuns de chaves; não constitui auditoria de segurança completa."}


def main():
    ap=argparse.ArgumentParser();ap.add_argument("--chromium",default=os.environ.get("SCI_CHROMIUM") or ("/tmp/chromium" if Path("/tmp/chromium").exists() else None));args=ap.parse_args()
    (ROOT/"docs").mkdir(exist_ok=True);(ROOT/"assets").mkdir(exist_ok=True)
    sha=hashlib.sha256(HTML.read_bytes()).hexdigest()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium,args=["--no-sandbox","--disable-dev-shm-usage"])
        ctx=browser.new_context(viewport={"width":1920,"height":1080},accept_downloads=True,device_scale_factor=1)
        config(ctx);p=load(ctx)
        check("desktop-executive-render",lambda:{"charts":list(go(p,"executive")),"synthetic_label":assert_true(p.locator(".control-badge").is_visible() and "SIMULAÇÃO EDUCACIONAL" in p.locator(".control-badge").inner_text())})
        check("protected-v1-data-model-sql-hashes",preserved_checkpoint)
        check("desktop-quantitative-initial",lambda:check_quantitative(p,"executive"))
        check("operational-status-strip-sql-initial",lambda:status_verify(p))
        check("kpi-equal-duration-deltas-and-risk-deficit-initial",lambda:deltas_and_risk(p))
        check("map-route-direction-top-eight-full-selection",lambda:route_map_verify(p,"all"))
        check("map-route-legend-real-click",lambda:route_legend_verify(p))
        check("map-actual-route-hover",lambda:route_hover_verify(p))
        check("accessible-controls",lambda:controls_accessible(p))
        check("plotly-legend-real-click",lambda:legend(p))
        check("plotly-tooltip-actual-hover",lambda:tooltip(p))
        check("png-download-real",lambda:png_verify(p))
        check("quick-simulator-independent-selectors",lambda:quick_selector_verify(p))
        check("genuine-month-granularity-and-range-normalization",lambda:month_grain_verify(p))
        check("five-filter-selectors-and-chart-sql-reconciliation",lambda:set_filters(p))
        check("operational-status-filtered-and-previous-month",lambda:status_verify(p))
        check("kpi-equal-duration-deltas-and-risk-deficit-filtered",lambda:deltas_and_risk(p))
        check("csv-download-exact-filtered-sql-rows",lambda:csv_verify(p))
        check("map-synthetic-uf-filter-sql-reconciliation",lambda:map_verify(p))
        check("map-filtered-route-directions-and-volumes",lambda:[route_map_verify(p,s) for s in ("inbound","outbound","all")])
        for view in VIEWS:
            check("navigation-"+view,lambda view=view:{"charts":list(go(p,view))})
        check("cost-donut-relocated-to-costs-and-sql-reconciled",lambda:cost_donut_verify(p))
        check("delivery-rate-sql-reconciliation",lambda:(go(p,"deliveries"), check_quantitative(p,"deliveries"))[-1])
        check("inventory-coverage-sql-reconciliation",lambda:inventory_verify(p))
        check("forecast-projection-and-bounds-sql-reconciliation",lambda:forecast_verify(p))
        check("sankey-flow-sql-and-legend-toggle",lambda:flow_verify(p))
        check("quick-simulator-transfer-to-advanced-and-python",lambda:quick_verify(p))
        check("simulator-controls-and-download",lambda:sim_verify(p))
        def reset():
            p.locator("#reset-filters").click()
            go(p,"executive")
            result=check_quantitative(p,"executive")
            assert result["rows"]>6
            return result
        check("reset-filters",reset)
        def collapse():
            btn=p.locator("#collapse-menu")
            initial=btn.get_attribute("aria-expanded")
            initial_width=p.locator("#sidebar").bounding_box()["width"]
            btn.click();p.wait_for_timeout(450)
            assert btn.get_attribute("aria-expanded")!=initial
            changed_width=p.locator("#sidebar").bounding_box()["width"]
            assert abs(initial_width-changed_width)>50,(initial_width,changed_width)
            btn.click();p.wait_for_timeout(450)
            assert btn.get_attribute("aria-expanded")==initial
            return {"initial_expanded":initial=="true","width_initial":initial_width,"width_toggled":changed_width,"restored":True}
        check("desktop-sidebar",collapse)
        check("fullhd-map-dominance-four-vertical-kpis-and-module-bounds",lambda:fullhd_bounds(p))
        check("desktop-width-no-overflow",lambda:responsive(p,1920,1080,"qa-desktop-release.png"))
        ctx.close()
        for width,height,name in [(768,1024,"qa-tablet.png"),(390,844,"qa-mobile.png")]:
            ctx=browser.new_context(viewport={"width":width,"height":height},is_mobile=width<700,has_touch=width<700,device_scale_factor=1,accept_downloads=True)
            config(ctx);p=load(ctx)
            check(f"responsive-{width}x{height}",lambda:responsive(p,width,height,name))
            if width<700:
                check("mobile-tooltip-actual-touch",lambda:touch_tooltip(p))
                check("mobile-map-actual-hub-and-route-touch",lambda:map_touch_verify(p))
            ctx.close()
        check("no-page-javascript-errors",lambda:assert_true(not PAGE_ERRORS,PAGE_ERRORS))
        check("no-console-errors",lambda:assert_true(not CONSOLE_ERRORS,CONSOLE_ERRORS))
        check("no-remote-requests-offline",lambda:assert_true(not REMOTE,REMOTE[:20]))
        check("common-credential-pattern-scan",source_scan)
        browser.close()
    report={"version":"2.0","html_sha256":sha,"entrypoint":"file://index.html","checks":RESULTS,"passed":sum(x["status"]=="PASS" for x in RESULTS),"failed":sum(x["status"]=="FAIL" for x in RESULTS),"javascript_errors":PAGE_ERRORS,"console_errors":CONSOLE_ERRORS,"remote_requests_attempted":REMOTE}
    (ROOT/"docs/browser_qa.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print(json.dumps({k:v for k,v in report.items() if k!="checks"},ensure_ascii=False),flush=True)
    raise SystemExit(1 if report["failed"] else 0)
if __name__=="__main__":main()
