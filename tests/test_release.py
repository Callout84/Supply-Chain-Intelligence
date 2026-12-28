"""Verify static/SQLite/Excel release coherence and no unintended external assets."""
import json,re,sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from openpyxl import load_workbook
import pytest

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"

@pytest.fixture(scope="module")
def frames():
    with sqlite3.connect(DATA/"supply_chain.sqlite") as c:
        yield c

@pytest.fixture(scope="module")
def payload():
    source=(ROOT/"index.html").read_text()
    match=re.search(r"window\.SCI_DATA\s*=\s*(\{.*?\})\s*;?\s*</script>",source,re.S)
    assert match, "Embedded payload not found"
    return json.loads(match.group(1))

@pytest.mark.parametrize("name",["monthly","uf_monthly","flows","forecast","forecast_metrics","policies"])
def test_embedded_matches_sqlite(frames,payload,name):
    db=pd.read_sql_query(f"SELECT * FROM analytics_{name} ORDER BY rowid",frames)
    embedded=pd.DataFrame(payload[name])
    pd.testing.assert_frame_equal(db,embedded,check_dtype=False,check_exact=False,rtol=1e-10,atol=1e-7)

@pytest.mark.parametrize("name,view,keys",[
    ("monthly","v_monthly",["month","product_id","region"]),
    ("uf_monthly","v_uf_monthly",["month","product_id","uf"]),
    ("flows","v_flows",["month","product_id","region","kind","origin","destination"])])
def test_source_to_snapshot(frames,name,view,keys):
    snap=pd.read_sql_query(f"SELECT * FROM analytics_{name}",frames)
    sql=pd.read_sql_query(f"SELECT * FROM {view}",frames)[snap.columns]
    a=snap.sort_values(keys).reset_index(drop=True)
    b=sql.sort_values(keys).reset_index(drop=True)
    pd.testing.assert_frame_equal(a,b,check_dtype=False,check_exact=False,atol=1e-6,rtol=1e-9)

def test_excel_rows_and_columns(frames):
    wb=load_workbook(DATA/"Supply_Chain_Intelligence.xlsx",read_only=True,data_only=True)
    for name in ["monthly","uf_monthly","flows","forecast","forecast_metrics","policies","forecast_backtest"]:
        n=frames.execute(f"SELECT COUNT(*) FROM analytics_{name}").fetchone()[0]
        cols=[r[1] for r in frames.execute(f"PRAGMA table_info(analytics_{name})")]
        ws=wb[name]; assert ws.max_row==n+1 and ws.max_column==len(cols)
        assert list(next(ws.values))==cols
    wb.close()

def test_geography_and_metadata(payload):
    assert len(payload["geojson"]["features"])==27
    assert payload["meta"]["source"]=="Simulação educacional sintética"
    assert payload["meta"]["cutoff"]=="2026-11"
    assert payload["meta"]["first_month"]=="2023-01"

def test_no_placeholders_or_external_scripts():
    text=(ROOT/"index.html").read_text()
    for marker in ["__CSS__","__PLOTLY__","__DATA__","__SIMULATOR__","__APP__"]:
        assert marker not in text
    assert not re.search(r'<script[^>]+src\s*=\s*["\']https?://',text,re.I)
    assert not re.search(r'<link[^>]+href\s*=\s*["\']https?://[^>]+rel\s*=\s*["\']stylesheet',text,re.I)

def test_integrity(frames):
    assert frames.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert frames.execute("PRAGMA foreign_key_check").fetchall()==[]
