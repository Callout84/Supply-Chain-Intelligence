"""Package the validated private v2.0 without caches, environments or credentials."""
from pathlib import Path
import hashlib,zipfile,sys
ROOT=Path(__file__).resolve().parents[1]
EXCLUDE={'.git','__pycache__','.pytest_cache','.venv','node_modules','.env','.DS_Store','.ipynb_checkpoints'}
def files():
    for p in sorted(ROOT.rglob('*')):
        if not p.is_file() or any(part in EXCLUDE for part in p.relative_to(ROOT).parts) or p.suffix in {'.pyc','.pyo','.sqlite-journal','.sqlite-wal','.sqlite-shm','.zip'}:
            continue
        if p.name.startswith(('.sci-data-','.env.')):continue
        yield p
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    manifest=ROOT/'SHA256SUMS.txt'
    selected=[p for p in files() if p!=manifest]
    manifest.write_text(''.join(f'{digest(p)}  {p.relative_to(ROOT).as_posix()}\n' for p in selected))
    selected.append(manifest)
    output=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parent/'Supply_Chain_Intelligence_v2.0_Completo.zip'
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in selected:z.write(p,arcname=ROOT.name+'/'+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(output) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(selected)
        for p in selected:
            assert hashlib.sha256(z.read(ROOT.name+'/'+p.relative_to(ROOT).as_posix())).hexdigest()==digest(p), p
    print(f'{len(selected)} files; {output.stat().st_size:,} bytes; SHA256 {digest(output)}')
if __name__=='__main__':main()
