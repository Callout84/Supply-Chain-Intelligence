# Futuristic Control Center v2.0 — arquitetura da refatoração

O projeto reaproveita integralmente a base sintética e os resultados já validados da v1.0. A imagem "Central de Inteligência Logística Brasileira" foi usada como referência de composição, ritmo visual e hierarquia. Não foi incorporada ao pacote, nem usada como fonte numérica. Os valores, intervalos, datas, categorias e locais ilustrados nela não foram copiados.

## Checkpoint sem processamento repetido
- O ZIP v1.0 original foi verificado por SHA-256 antes de extrair uma cópia de trabalho independente. O manifesto `docs/v1_checkpoint.json` registra o ZIP e os 69 arquivos originais.
- A v2.0 mantém **todos** os arquivos em `data/`, SQL, os módulos Python de engenharia e ciência de dados em `src/`, a biblioteca Plotly, GeoJSON e o motor `frontend/simulator.js` byte a byte.
- `python run.py` usa `scripts/build_frontend.py`, que abre o banco SQLite com `mode=ro` / `PRAGMA query_only=ON` e lê snapshots existentes. Não chama a ETL, ajuste de modelos nem gera Excel. Compara o conteúdo de cada componente analítico JSON incorporado com `docs/v1_payload_hashes.json` (hash canônico do HTML v1.0). Acrescenta apenas metadados da versão e as cinco linhas de centros já existentes na dimensão `dim_cd`.
- O manifesto `docs/v2_build_manifest.json` registra hashes imutáveis e da interface nova. O manifesto de dados `data/build_manifest.json` continua sendo evidência da v1.0 e não deve ser interpretado como hash do HTML v2.0.

## Reproduzir somente a interface
```bash
python -m pip install -r requirements.txt
python run.py
python -m pytest -q
```
Os scripts originais de ETL e ML foram preservados para auditoria e aprendizagem. Não é necessário (nem recomendado para reproduzir a interface v2.0) executá-los novamente. Use sempre a cópia validada da base que acompanha o ZIP.

## Dados e tempo
- Operações fictícias, jan/2023–nov/2026, agregações mensais; projeções de dez/2026 a nov/2027. Não há gráficos diários inventados, taxas em tempo real, telemetria ou localização de caminhões.
- O mapa representa associações sintéticas fornecedor/UF → centro/UF → UF de destino. Centros são identificados pela UF cadastrada na dimensão fictícia; coordenadas de referência não representam instalações precisas. Limites geográficos Natural Earth são uma aproximação cartográfica de 27 UFs, não demarcação oficial em escala cadastral.
- O simulador usa as políticas e o motor de cálculo da v1.0. Comparações e alertas são descritivos e educacionais, não SLA ou probabilidade operacional validada no mundo real. Não inferimos impacto causal em OTIF ou prazo.

## Publicação
O destino planejado continua `Callout84/Supply-Chain-Intelligence`; o HTML é estático, offline e pronto para GitHub Pages. Nenhuma alteração remota, criação de repositório ou publicação foi autorizada ou executada na refatoração.
