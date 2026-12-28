"""Build offline HTML and Excel from central SQLite and audited analytical outputs."""
from pathlib import Path
import argparse
import hashlib
import json
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DB = DATA / "supply_chain.sqlite"
KEYS = ["monthly", "uf_monthly", "flows", "forecast", "forecast_metrics", "policies", "forecast_backtest"]
UI_KEYS = KEYS[:-1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_analytics():
    """Persist SQL-derived monthly exports and model output as versioned analytical snapshots."""
    with sqlite3.connect(DB) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        result = {}
        for key in KEYS:
            table = f"analytics_{key}"
            path = DATA / f"{key}.csv"
            frame = pd.read_csv(path, dtype={"month": str,"product_id": str, "uf": str})
            if frame.empty:
                raise ValueError(f"Empty analytical snapshot: {key}")
            frame.to_sql(table, conn, if_exists="replace", index=False)
            cols = set(frame.columns)
            idx = [c for c in ["month","product_id","region"] if c in cols]
            if idx:
                conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_filters ON {table} ({','.join(idx)})")
            read = pd.read_sql_query(f'SELECT * FROM "{table}" ORDER BY rowid', conn)
            pd.testing.assert_frame_equal(frame, read, check_dtype=False, check_exact=False, atol=1e-8, rtol=1e-10)
            result[key] = read
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        return result

def build_html(frames):
    payload = {key: json.loads(frames[key].to_json(orient="records", double_precision=12)) for key in UI_KEYS}
    payload["geojson"] = json.loads((ROOT/"assets/brazil_uf.geojson").read_text())
    payload["meta"] = {"version":"1.0","seed":42,"source":"Simulação educacional sintética", "cutoff":str(frames["monthly"]["month"].max()),"first_month":str(frames["monthly"]["month"].min())}
    substitutions = {
        "__CSS__": ROOT/"frontend/styles.css",
        "__PLOTLY__": ROOT/"vendor/plotly.min.js",
        "__SIMULATOR__": ROOT/"frontend/simulator.js",
        "__APP__": ROOT/"frontend/app.js",
    }
    template = (ROOT/"frontend/template.html").read_text()
    for marker, path in substitutions.items():
        if template.count(marker) != 1:
            raise ValueError(f"Expected exactly one {marker}")
        template = template.replace(marker, path.read_text())
    if template.count("__DATA__") != 1: raise ValueError("Missing payload marker")
    raw = json.dumps(payload, ensure_ascii=False, separators=(",",":"), allow_nan=False).replace("</", "<\\/")
    html = template.replace("__DATA__",raw)
    (ROOT/"index.html").write_text(html, encoding="utf-8")
    return payload

def build_excel(frames):
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    path = DATA/"Supply_Chain_Intelligence.xlsx"
    with pd.ExcelWriter(path,engine="openpyxl") as writer:
        info = pd.DataFrame({"item":["Origem","Período","Chave analítica","Atenção","Mapa","Forecast","OTIF","Giro e cobertura","Uso"],"descrição":[
            "Dados operacionais sintéticos reproduzíveis (seed 42). Empresas, produtos e fornecedores fictícios.",
            f"{frames['monthly'].month.min()} a {frames['monthly'].month.max()} (histórico simulado).",
            "Mês × produto × região, exceto geografia, fluxos e backtest.",
            "Não representa uma cadeia real; estimativas não são garantias operacionais.",
            "UF do destino; leia docs/geography.md e docs/sources.md.",
            "Projeções experimentais, intervalos marginais e métricas temporais; consulte metodologia.",
            "Pedidos no prazo e completos / pedidos elegíveis; veja dicionário e metodologia.",
            "Use medidas ponderadas; não some taxas, estoques finais ou percentuais ao longo do tempo.",
            "Importe CSV/SQLite no Power BI; dimensões sem duplicar fatos."]})
        info.to_excel(writer,sheet_name="Leia-me",index=False)
        for key, frame in frames.items():
            frame.to_excel(writer,sheet_name=key[:31],index=False)
        # Include dimensions from original database (not repeated operational facts).
        with sqlite3.connect(DB) as conn:
            tables = [x[0] for x in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            for t in tables:
                if t.startswith("dim_"):
                    frame=pd.read_sql_query(f'SELECT * FROM "{t}"',conn)
                    frame.to_excel(writer,sheet_name=t[:31],index=False)
        for ws in writer.book.worksheets:
            ws.freeze_panes="A2"; ws.auto_filter.ref=ws.dimensions
            for cell in ws[1]:
                cell.font=Font(bold=True,color="FFFFFF")
                cell.fill=PatternFill("solid",fgColor="131D30")
                cell.alignment=Alignment(vertical="center")
            for i, col in enumerate(ws.iter_cols(min_row=1,max_row=min(ws.max_row,101)),1):
                max_len=max(len(str(c.value or "")) for c in col)
                ws.column_dimensions[get_column_letter(i)].width=min(max(12,max_len+2),55 if ws.title!="Leia-me" else 100)
    return path

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--skip-excel",action="store_true")
    args=parser.parse_args()
    frames=load_analytics()
    build_html(frames)
    if not args.skip_excel: build_excel(frames)
    manifest={"dataset":"synthetic", "cutoff": str(frames['monthly'].month.max()),
        "rows":{k:len(v) for k,v in frames.items()},
        "hashes":{p.relative_to(ROOT).as_posix():sha(p) for p in [DB,ROOT/"index.html",ROOT/"assets/brazil_uf.geojson",ROOT/"vendor/plotly.min.js",*(DATA/f"{key}.csv" for key in KEYS)]},
        "publication":"not published"}
    (DATA/"build_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
    print(json.dumps(manifest,indent=2,ensure_ascii=False))
if __name__=="__main__": main()
