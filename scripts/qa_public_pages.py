"""Validate the published v2.0 GitHub Pages dashboard without signing in."""
from pathlib import Path
import csv, hashlib, io, json, os, time, urllib.request
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://callout84.github.io/Supply-Chain-Intelligence/"
REPORT = []
PROXY = os.environ.get("HTTPS_PROXY")
BINARY = os.environ.get("SCI_CHROMIUM") or ("/tmp/chromium" if Path("/tmp/chromium").exists() else None)
def check(name, condition, detail=None):
    REPORT.append({"name":name,"pass":bool(condition),"detail":detail})
    print(name,bool(condition),detail,flush=True)
    if not condition: raise AssertionError(name)
def retrieve(rel):
    req=urllib.request.Request(BASE+rel+"?qa="+str(int(time.time())),headers={"User-Agent":"SCI-public-validation","Cache-Control":"no-cache"})
    with urllib.request.urlopen(req,timeout=60) as r:
        b=r.read()
        return r.status,b
def digest(b):return hashlib.sha256(b).hexdigest()

status,html=retrieve("")
check("Public HTML HTTP 200 and SHA-256 equal to validated file",status==200 and digest(html)==digest((ROOT/"index.html").read_bytes()),{"bytes":len(html),"sha256":digest(html)})
for name in ("assets/cover.png","assets/demo.gif"):
    status,b=retrieve(name)
    with Image.open(io.BytesIO(b)) as img:
        size=img.size;frames=getattr(img,"n_frames",1);img.seek(frames-1);img.load()
    check(name+" public byte-identical and decodable",status==200 and digest(b)==digest((ROOT/name).read_bytes()),{"size":list(size),"frames":frames,"sha256":digest(b)})
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=BINARY,args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"],**({"proxy":{"server":PROXY}} if PROXY else {}))
    ctx=browser.new_context(viewport={"width":1920,"height":1080},accept_downloads=True,ignore_https_errors=bool(PROXY))
    assert ctx.cookies()==[]
    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    resp=page.goto(BASE,wait_until="load",timeout=120000)
    page.wait_for_function("document.documentElement.dataset.activeView==='executive'",timeout=120000)
    page.wait_for_function("document.querySelectorAll('#view-executive .chart[data-ready=true]').length===3",timeout=60000)
    check("Unauthenticated Chromium renders executive and simulated routes",resp.status==200 and page.locator("#kpi-grid .kpi").count()==4 and page.evaluate("document.getElementById('chart-exec-map').data.some(t=>t.meta&&t.meta.role==='route')"),page.locator("#kpi-grid .kpi-value").all_text_contents())
    page.locator("#map-scope").select_option("inbound");page.wait_for_timeout(450)
    check("Route scope and map layer controls",page.evaluate("document.getElementById('chart-exec-map').data.filter(t=>t.meta&&t.meta.role==='route').every(t=>t.meta.kind==='inbound')"))
    page.locator("#region").select_option("Sudeste");page.locator("#product").select_option("P001");page.wait_for_timeout(450)
    with page.expect_download(timeout=30000) as event:page.locator("#download-csv").click()
    data=Path(event.value.path()).read_text(encoding="utf-8-sig")
    rows=page.evaluate("SCI_APP.getRows()")
    check("Synced filters and actual CSV download",bool(rows) and all(r["region"]=="Sudeste" and r["product_id"]=="P001" for r in rows) and data.count("\n")==len(rows),{"rows":len(rows)})
    page.locator("#quick-service").fill("97");page.locator("#quick-lead").fill("12");page.locator("#quick-freight").fill("11")
    q=page.evaluate("SCI_APP.getQuickScenario()")
    page.locator("#quick-open").click();page.wait_for_function("document.documentElement.dataset.activeView==='optimization'")
    full=page.evaluate("SCI_APP.getScenario()")
    check("Quick simulator transfers exact inputs and outputs",q["inputs"]==full["inputs"] and q["outputs"]==full["outputs"])
    for view in ["inventory","demand","suppliers","deliveries","costs","governance"]:
        page.locator("[data-view="+view+"]").click();page.wait_for_function("(v)=>document.documentElement.dataset.activeView===v",arg=view)
    check("All eight modules navigated without JS errors",not errors,errors)
    ctx.close()
    mobile=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,device_scale_factor=1,ignore_https_errors=bool(PROXY))
    p=mobile.new_page();me=[];p.on("pageerror",lambda e:me.append(str(e)));resp=p.goto(BASE,wait_until="load",timeout=120000);p.wait_for_function("document.documentElement.dataset.activeView==='executive'",timeout=120000)
    check("Mobile public dashboard without horizontal overflow",resp.status==200 and p.evaluate("document.documentElement.scrollWidth <= innerWidth") and not me,me)
    mobile.close();browser.close()
(ROOT/"docs/public_pages_qa.json").write_text(json.dumps({"url":BASE,"public_session":True,"transport":"HTTPS with system trust and exact file hashes; Chromium using environment proxy when configured","html_sha256":digest(html),"passed":sum(x["pass"] for x in REPORT),"failed":sum(not x["pass"] for x in REPORT),"checks":REPORT},ensure_ascii=False,indent=2)+"\n")
