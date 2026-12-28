# Relatório de validação — Supply Chain Intelligence v1.0

**Data:** 28/12/2026 | **Escopo:** pacote local privado, sem publicação.

## Dados, SQL e pipeline

- Geração inteira `python run.py` executada com seed 42; 168.771 pedidos, 7.960 compras, 5.640 posições mensais, 30.456 registros por UF, 32.240 fluxos.
- 18 controles SQL da ETL aprovados: integridade SQLite, chaves estrangeiras, período, saldos de estoque, continuidade, custos em centavos, coortes de pedidos, hierarquia das contagens, grade UF/SKU/mês e reconciliação de unidades e custos.
- Reexecução dos CSVs com os mesmos resultados e hashes; reuso de dados e modelos com checkpoint verificado, sem geração repetida nas revisões de frontend.
- Testes Python incluem comparações de views e snapshots SQLite, todos os campos da carga JSON embutida, Excel (linhas e colunas), integridade, ausência de placeholders e scripts externos. A planilha foi aberta e verificada localmente.
- `docs/pipeline_run.txt`, `docs/pipeline_cached_run.txt`, `data/data_manifest.json`, `data/build_manifest.json` e `data/quality_audit.csv` guardam evidência. O primeiro hash do banco representa checkpoint ETL; o manifesto de build registra o banco final com snapshots analíticos.
- Pytest: **48 testes aprovados, 10 subtestes aprovados**, um aviso de depreciação do plugin externo anyio; consulte `docs/pytest_result.txt`.
- Notebook: estrutura nbformat validada e células Python compiladas. Pipeline e consultas executados localmente; runtime Colab remoto não executado.

## Validação temporal e simulador

- 4 métodos de previsão comparados usando separação temporal: desenvolvimento jan–jun/2025, calibração jul–dez/2025, holdout jan–nov/2026. 8.880 registros de avaliação, 1.440 projeções, 120 políticas de estoque.
- Modelo selecionado no desenvolvimento: sazonal 12 meses, WAPE 20,47%; holdout MAE 33,03, WAPE 19,68%, cobertura marginal 92,27% (alvo 90%). Ridge holdout WAPE 16,19%; não se selecionou modelo com base em resultado de holdout. 
- Testes de desvio de observações futuras, recomputação de evidências, políticas e 108 comparações Python/JavaScript do simulador.
- Não são estimativas de desempenho real e intervalos só são interpretados como marginais no nível SKU-região. Fontes e limitações descritas em `docs/methodology.md` e `docs/sources.md`.

## Verificação funcional de navegador

- **42/42 verificações funcionais do frontend aprovadas** e **32/32 verificações independentes aprovadas** no mesmo HTML final. As duas suítes se sobrepõem em algumas funcionalidades e não devem ser interpretadas como 74 testes únicos.
- Execução real no Chromium, via arquivo local `file://`, com rede externa bloqueada. Nenhuma requisição remota, erro JavaScript ou erro de console nas sessões verificadas.
- Todos os oito módulos, filtros de início/fim, região, categoria e produto; KPIs comparados ao SQLite; séries, donut, heatmap, mapa (27 UFs), fluxo, indicadores de atraso, custos, legendas e tooltip por mouse e toque.
- Exportação CSV real: recorte filtrado de 6 linhas × 29 colunas conciliado com SQLite; PNG Plotly e JSON de cenário efetivamente baixados; cenário comparado à política do SQLite e à fórmula Python.
- Responsividade: 1920×1080, 1280×720, 768×1024 e 390×844; sem overflow horizontal nos módulos verificados; menu recolhível e móvel funcionais. Todos os quatro painéis executivos cabem no viewport Full HD (limite inferior máximo 1007 px).
- Varredura de padrões comuns de credenciais em sete arquivos-fonte aprovada (não é auditoria de segurança completa).
- Evidências: `docs/frontend_qa.json`, `docs/browser_qa.json`, scripts `tests/qa_frontend.py` e `scripts/qa_release.py`.

Reproduzir navegador (Chromium instalado; modo offline):

```bash
python -m playwright install chromium
python tests/qa_frontend.py
python scripts/qa_release.py
```

SHA-256 HTML definitivo: `d96bb80e5d6bf7a44fdae2d1fb313389e3aa03c94454e0ea8d389daeebec9958`.

## Demonstração e pacote
- GIF capturado de interações reais, 1920×1080, 12 fps, 156 quadros, 13 segundos; métricas e SHA do HTML em `docs/demo_metadata.json`.
- Visual executivo em Full HD com KPI, respostas de negócio e quatro painéis no viewport; captura `assets/qa-desktop.png`. O objetivo de compreensão em cerca de 10 segundos é uma intenção de design, não um teste de tempo com usuários reais.
- ZIP preparado com manifesto SHA-256 e verificação de integridade, excluindo caches, credenciais, ambientes virtuais e metadados desnecessários.

## Limites do teste

O projeto opera offline, com dados exclusivamente sintéticos. Não foi testado contra ERP/WMS/TMS real, serviço GPS, operações comerciais reais, Power BI Desktop nem uma sessão pública do GitHub Pages. O Power BI recebe a estrutura de integração e CSV/SQLite; não há arquivo PBIX. Publicação do novo repositório não autorizada nesta etapa e não executada. Não houve modificações nos projetos anteriores.
