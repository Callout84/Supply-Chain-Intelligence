"""v2.0 offline UI compiler. Read validated SQLite snapshots only; no ETL, model fitting or database writes."""
from pathlib import Path
import hashlib
import json
import sqlite3
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/"data/supply_chain.sqlite"
UI_KEYS=["monthly","uf_monthly","flows","forecast","forecast_metrics","policies"]

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def payload_sha(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def immutable_paths():
    original=json.loads((ROOT/"docs/v1_checkpoint.json").read_text())["original_files"]
    return {k:v for k,v in original.items() if k.startswith(("data/","sql/","src/","vendor/")) or k in ("assets/brazil_uf.geojson","frontend/simulator.js")}

def verify():
    original=immutable_paths()
    for rel,expected in original.items():
        if sha(ROOT/rel)!=expected: raise RuntimeError(f"Checkpoint divergiu: {rel}; restaure a versão validada antes de compilar.")
    return original

def build():
    original=verify()
    uri=DB.resolve().as_uri()+"?mode=ro"
    with sqlite3.connect(uri,uri=True) as conn:
        conn.execute("PRAGMA query_only=ON")
        frames={key:pd.read_sql_query(f'SELECT * FROM "analytics_{key}" ORDER BY rowid',conn) for key in UI_KEYS}
        hubs=pd.read_sql_query("SELECT cd,uf,region FROM dim_cd ORDER BY cd_id",conn)
    payload={key:json.loads(frames[key].to_json(orient="records",double_precision=12)) for key in UI_KEYS}
    payload["geojson"]=json.loads((ROOT/"assets/brazil_uf.geojson").read_text())
    old=json.loads((ROOT/"docs/v1_payload_hashes.json").read_text())
    actual={key:payload_sha(payload[key]) for key in old}
    if old!=actual: raise RuntimeError("O conteúdo analítico embutido difere da v1.0.")
    payload["hubs"]=json.loads(hubs.to_json(orient="records"))
    payload["meta"]={"version":"2.0","seed":42,"source":"Simulação educacional sintética","cutoff":str(frames["monthly"]["month"].max()),"first_month":str(frames["monthly"]["month"].min())}
    template=(ROOT/"frontend/template.html").read_text()
    substitutions={
      "__CSS__":"frontend/styles.css",
      "__PLOTLY__":"vendor/plotly.min.js",
      "__SIMULATOR__":"frontend/simulator.js",
      "__CONTROL_MAP__":"frontend/control_map.js",
      "__APP__":"frontend/app.js"
    }
    for token,rel in substitutions.items():
        if template.count(token)!=1: raise ValueError(f"Token esperado uma vez: {token}")
        template=template.replace(token,(ROOT/rel).read_text())
    if template.count("__DATA__")!=1:raise ValueError("Token de dados inválido")
    raw=json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("</","<\\/")
    html=template.replace("__DATA__",raw)
    out=ROOT/"index.html"
    # atomic install; a failed build never replaces the previous working dashboard
    tmp=ROOT/"index.tmp.html";tmp.write_text(html,encoding="utf-8");tmp.replace(out)
    assert verify()==original
    manifest={"version":"2.0","data_origin":"v1.0 synthetic checkpoint, unchanged","no_etl_or_model_fit":True,"readonly_sqlite":True,
      "verified_immutable_files":len(original),"immutable_sha256":original,"payload_sha256":actual,
      "rows":{k:len(v) for k,v in frames.items()},"hubs":len(hubs),
      "reference_design":"Central de Inteligência Logística Brasileira (only visual reference)",
      "html_sha256":sha(out),"publication":"not published"}
    (ROOT/"docs/v2_build_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:manifest[k] for k in ["version","no_etl_or_model_fit","verified_immutable_files","rows","hubs","html_sha256"]},ensure_ascii=False,indent=2))
    return manifest

if __name__=="__main__": build()
