"""v2 UI-only refactoring: protect every original analytical byte and canonical payload."""
import hashlib,json,re,sqlite3
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(data):return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
ORIG=json.loads((ROOT/"docs/v1_checkpoint.json").read_text())["original_files"]
IMMUTABLE={k:v for k,v in ORIG.items() if k.startswith(("data/","sql/","src/","vendor/")) or k in ("assets/brazil_uf.geojson","frontend/simulator.js")}
@pytest.mark.parametrize("name",sorted(IMMUTABLE))
def test_immutable_file(name):assert digest(ROOT/name)==IMMUTABLE[name],name

@pytest.fixture(scope="module")
def payload():
    s=(ROOT/"index.html").read_text()
    m=re.search(r"window\.SCI_DATA\s*=\s*(\{.*?\})\s*;?\s*</script>",s,re.S)
    assert m
    return json.loads(m.group(1))

def test_exact_old_payload(payload):
    expected=json.loads((ROOT/"docs/v1_payload_hashes.json").read_text())
    assert {key:canonical(payload[key]) for key in expected}==expected

def test_v2_metadata_and_hubs(payload):
    assert payload["meta"]=={"version":"2.0","seed":42,"source":"Simulação educacional sintética","cutoff":"2026-11","first_month":"2023-01"}
    with sqlite3.connect((ROOT/"data/supply_chain.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as conn:
        conn.row_factory=sqlite3.Row
        assert payload["hubs"]==[dict(r) for r in conn.execute("SELECT cd,uf,region FROM dim_cd ORDER BY cd_id")]
        assert len(payload["hubs"])==5
    assert all(re.fullmatch(r"\d{4}-\d{2}",r["month"]) for r in payload["monthly"])
    assert not any("date" in r or "day" in r for r in payload["monthly"])

def test_ui_build_manifest():
    m=json.loads((ROOT/"docs/v2_build_manifest.json").read_text())
    assert m["readonly_sqlite"] and m["no_etl_or_model_fit"] and m["version"]=="2.0"
    assert m["immutable_sha256"]==IMMUTABLE
    assert m["html_sha256"]==digest(ROOT/"index.html")
    assert "__CONTROL_MAP__" not in (ROOT/"index.html").read_text()
