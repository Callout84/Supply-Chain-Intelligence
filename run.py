"""Supply Chain Intelligence v2.0 — reconstrução somente da interface.
A v1.0 fornecida contém toda a base, modelos e processos originais; nenhum deles é reexecutado aqui.
"""
from scripts.build_frontend import build
import argparse
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reuse-data",action="store_true",help="Aceito por compatibilidade; dados são sempre reutilizados.")
    p.add_argument("--reuse-models",action="store_true",help="Aceito por compatibilidade; modelos são sempre reutilizados.")
    p.add_argument("--skip-excel",action="store_true",help="Aceito por compatibilidade; Excel original é sempre preservado.")
    p.parse_args()
    build()
