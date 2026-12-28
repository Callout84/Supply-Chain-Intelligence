"""Focused browser QA for SCI v2 map. Run after building index.html.
Install browser: python -m playwright install chromium
Optional Chromium path: SCI_CHROMIUM=/path/to/chromium python scripts/qa_control_map.py
Uses read-only SQL, actual mouse/touch and actual PNG download; no network.
"""
import hashlib,json,os,sqlite3
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
HTML=ROOT/'index.html'
REPORT=ROOT/'docs/map_qa.json'
checks=[]
errors=[]
requests=[]
def check(name, fn):
    try: result=fn();checks.append({"check":name,"status":"PASS","detail":result if result is not None else True});print(name,"PASS",flush=True)
    except Exception as exc:
        checks.append({"check":name,"status":"FAIL","detail":str(exc)});print(name,"FAIL",str(exc),flush=True)

def wait_map(page,mode='routes',scope='all'):
    page.wait_for_function("""([m,s])=>{const e=document.querySelector('#chart-exec-map');return e?.dataset.ready==='true'&&e.dataset.mapMode===m&&e.dataset.mapScope===s&&e.data?.some(t=>t.meta?.role==='uf');}""",arg=[mode,scope],timeout=60000)
    page.wait_for_timeout(200)

def state_map(page):
    return page.locator('#chart-exec-map').evaluate("""e=>({dataset:{...e.dataset},routes:e.data.filter(t=>t.meta?.role==='route').map(t=>t.meta),ufs:e.data.filter(t=>t.meta?.role==='uf').map(t=>t.meta),hubs:e.data.find(t=>t.meta?.role==='hubs')?.meta.hubs||[],labels:e.data.find(t=>t.meta?.role==='uf-labels')?.text||[]})""")

def expected_routes(start,end,region=None,product=None,scope='all'):
    where=['month BETWEEN ? AND ?'];params=[start,end]
    if region:where.append('region=?');params.append(region)
    if product:where.append('product_id=?');params.append(product)
    if scope!='all':where.append('kind=?');params.append(scope)
    query=f"""SELECT kind,substr(origin,-2),substr(destination,-2),SUM(units)
              FROM analytics_flows WHERE {' AND '.join(where)} GROUP BY kind,substr(origin,-2),substr(destination,-2)
              HAVING SUM(units)>0 ORDER BY SUM(units) DESC,kind,substr(origin,-2),substr(destination,-2)"""
    with sqlite3.connect((ROOT/'data/supply_chain.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        return db.execute(query,params).fetchall()

def reconcile_routes(page,start,end,region=None,product=None,scope='all'):
    a=state_map(page);expected=expected_routes(start,end,region,product,scope)
    selected=[r for kind in ('inbound','outbound') for r in [x for x in expected if x[0]==kind][:8 if scope=='all' else 16]]
    actual=[(m['kind'],m['origin_uf'],m['destination_uf'],m['units']) for m in a['routes']]
    assert sorted(actual)==sorted(selected),(actual,selected)
    assert int(a['dataset']['mapRouteCount'])==len(selected)
    assert int(a['dataset']['mapRouteTotal'])==len(expected)
    assert int(a['dataset']['mapRouteUnits'])==sum(r[3] for r in selected)
    assert int(a['dataset']['mapTotalUnits'])==sum(r[3] for r in expected)
    assert len(a['ufs'])==len(set(a['labels']))==27 and len(a['hubs'])==5
    return {'visible_routes':len(selected),'eligible_routes':len(expected),'visible_units':sum(r[3] for r in selected),'eligible_units':sum(r[3] for r in expected),'uf_count':27,'hub_count':5}

def hover_point(page,role,needle=None,touch=False):
    plot=page.locator('#chart-exec-map');plot.scroll_into_view_if_needed();page.wait_for_timeout(200)
    points=plot.evaluate("""(e,[role,needle])=>{
      const b=e.getBoundingClientRect(),x=e._fullLayout.xaxis,y=e._fullLayout.yaxis;
      return e.data.filter(t=>t.meta?.role===role).sort((a,b)=>(b.meta?.units||0)-(a.meta?.units||0)).flatMap(t=>{
        const i=needle?(role==='uf-labels'?t.text.indexOf(needle):t.meta.hubs.findIndex(h=>h.uf===needle)):-1;
        const indices=i>=0?[i]:role==='route'?[9,18,27]:t.x.map((_,j)=>j);
        return indices.map(j=>({x:b.x+x._offset+x.l2p(t.x[j]),y:b.y+y._offset+y.l2p(t.y[j])}));
      });
    }""",[role,needle])
    found=""
    expected={'route':'Volume no recorte','hubs':'Centro fictício','uf-labels':'Custo logístico'}[role]
    for pt in points:
        if touch:page.touchscreen.tap(pt['x'],pt['y'])
        else:page.mouse.move(pt['x'],pt['y'])
        page.wait_for_timeout(200);found=plot.locator('.hoverlayer').text_content() or ""
        if expected in found:break
    assert expected in found,found
    return found[:350]

def toggle_legend(page):
    plot=page.locator('#chart-exec-map');legend=plot.locator('.legend .traces').filter(has_text='Entrada · fornecedor → CD').first
    legend.locator('.legendtoggle').click();page.wait_for_timeout(500)
    assert plot.evaluate("e=>e.data.filter(t=>t.meta?.role==='route'&&t.meta.kind==='inbound').every(t=>t.visible==='legendonly')")
    legend.locator('.legendtoggle').click();page.wait_for_timeout(500)
    assert plot.evaluate("e=>e.data.filter(t=>t.meta?.role==='route'&&t.meta.kind==='inbound').every(t=>t.visible===true||t.visible===undefined)")
    return 'Grouped inbound route legend hidden and restored by real clicks.'

def png(page):
    with page.expect_download(timeout=20000) as evt:page.locator('button[data-chart="chart-exec-map"]').click()
    dl=evt.value
    data=dl.path().read_bytes();assert dl.suggested_filename.lower().endswith('.png') and data.startswith(b'\x89PNG\r\n\x1a\n') and len(data)>1000
    return {'filename':dl.suggested_filename,'bytes':len(data)}

def mode(scope):
    return scope

def verify_layers(page,start,end,region=None,product=None):
    where=['month BETWEEN ? AND ?'];params=[start,end]
    if region:where.append('region=?');params.append(region)
    if product:where.append('product_id=?');params.append(product)
    with sqlite3.connect((ROOT/'data/supply_chain.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        expected={uf:(cost,otif,orders) for uf,cost,otif,orders in db.execute(f"""SELECT uf,SUM(total_logistics_cost),1.0*SUM(otif_orders)/NULLIF(SUM(orders),0),SUM(orders) FROM analytics_uf_monthly WHERE {' AND '.join(where)} GROUP BY uf""",params)}
    out={}
    for m in ('cost','otif'):
        page.select_option('#map-mode',m);wait_map(page,m,'all')
        a=state_map(page);assert not a['routes'] and len(a['ufs'])==27 and page.locator('#map-scope').is_disabled()
        for t in a['ufs']:
            if t['uf'] not in expected:assert t['cost'] is None and t['otif'] is None
            else:
                cost,otif,orders=expected[t['uf']];assert abs(t['cost']-cost)<1e-6 and t['orders']==orders
                assert (t['otif'] is None and otif is None) or abs(t['otif']-otif)<1e-10
        out[m]={'states':27,'filtered_records_by_uf':len(expected)}
    page.select_option('#map-mode','routes');wait_map(page)
    return out

def observe(page):
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda c:errors.append(c.text) if c.type=='error' else None)
    page.on('request',lambda r:requests.append(r.url) if r.url.startswith(('http:','https:')) else None)

def run():
    browser_path=os.environ.get('SCI_CHROMIUM') or ('/tmp/chromium' if Path('/tmp/chromium').exists() else None)
    with sync_playwright() as p:
      b=p.chromium.launch(executable_path=browser_path,args=['--no-sandbox','--disable-dev-shm-usage'])
      desktop=b.new_context(viewport={'width':1920,'height':1080},offline=True,accept_downloads=True);page=desktop.new_page();observe(page)
      page.goto(HTML.as_uri(),wait_until='load',timeout=120000);wait_map(page)
      check('default routes: exact SQL, 27 UFs, 5 hubs',lambda:reconcile_routes(page,'2026-01','2026-11'))
      check('desktop mouse route tooltip',lambda:hover_point(page,'route'))
      check('real grouped legend clicks',lambda:toggle_legend(page))
      check('actual PNG download',lambda:png(page))
      for scope in ('inbound','outbound'):
        page.select_option('#map-scope',scope);wait_map(page,'routes',scope)
        check('stage '+scope+' exact SQL',lambda scope=scope:reconcile_routes(page,'2026-01','2026-11',scope=scope))
      page.select_option('#map-scope','all');wait_map(page)
      check('cost and OTIF layer exact SQL',lambda:verify_layers(page,'2026-01','2026-11'))
      page.select_option('#from-month','2026-11');page.select_option('#region','Norte');page.select_option('#product','P001');wait_map(page)
      check('region/product/month filtered routes exact SQL',lambda:reconcile_routes(page,'2026-11','2026-11','Norte','P001'))
      check('filtered cost and OTIF layers exact SQL',lambda:verify_layers(page,'2026-11','2026-11','Norte','P001'))
      desktop.close()
      mobile=b.new_context(viewport={'width':390,'height':844},offline=True,has_touch=True,is_mobile=True);page=mobile.new_page();observe(page)
      page.goto(HTML.as_uri(),wait_until='load',timeout=120000);wait_map(page)
      check('mobile physical touch route tooltip',lambda:hover_point(page,'route',touch=True))
      check('mobile physical touch CD Amazônia tooltip',lambda:hover_point(page,'hubs','AM',touch=True))
      page.select_option('#map-mode','cost');wait_map(page,'cost')
      check('mobile physical touch Amazonas cost tooltip',lambda:hover_point(page,'uf-labels','AM',touch=True))
      mobile.close();b.close()
    check('no JavaScript or console errors',lambda:assert_empty(errors))
    check('offline: no remote requests',lambda:assert_empty(requests))
    report={'html_sha256':hashlib.sha256(HTML.read_bytes()).hexdigest(),'checks':checks,'passed':sum(x['status']=='PASS' for x in checks),'failed':sum(x['status']=='FAIL' for x in checks),'javascript_console_errors':errors,'remote_requests':requests}
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='checks'},ensure_ascii=False),flush=True)
    return 1 if report['failed'] else 0

def assert_empty(items):
    assert not items,items
    return True

if __name__=='__main__':raise SystemExit(run())
