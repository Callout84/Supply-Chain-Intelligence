# Validação final — Supply Chain Intelligence v2.0
**Futuristic Control Center | 28/12/2026 | Entrega privada para revisão**

## 1. Preservação do checkpoint: aprovada
- O ZIP original da v1.0 (SHA-256 `90d97f1d3a4def25526a405b1833aea4a4b7dda13239b6f834e6de5372b118d6`) e todos os **69 arquivos originais** foram conferidos byte a byte após a refatoração e permanecem intactos.
- Na cópia v2.0, **26 arquivos imutáveis** verificados por hash (SQLite, todos os CSVs, planilha Excel, manifestos/modelos, SQL, código analítico, simulador, GeoJSON e Plotly). Os sete componentes analíticos do payload JSON continuam canonicamente idênticos ao HTML v1.0.
- O HTML foi compilado a partir de snapshots existentes, com SQLite `mode=ro` e `query_only=ON`. Não se reexecutou ETL, coleta ou treinamento de modelos de produção, e nenhum dado foi gerado ou alterado. A única extensão do payload é a dimensão existente dos cinco CDs e metadados de versão.
- O histórico permanece jan/2023–nov/2026 (47 meses); previsão dez/2026–nov/2027. As 18 regras de qualidade ETL originais permanecem registradas, e os testes de regressão releram a base. As métricas de previsão e as políticas originais não foram reestimadas.
- Evidências: `docs/v1_checkpoint.json`, `docs/v1_payload_hashes.json`, `docs/v2_build_manifest.json`, `docs/v2_build_run.txt`.

## 2. Testes executados no HTML final

| Suíte | Resultado |
|---|---:|
| Pytest (incluindo reconciliação existente, preservação e integração) | **77 aprovados + 10 subtestes** |
| JavaScript: roteamento agregado/geométrico, testes Node | **7/7** |
| Frontend Chromium offline | **54/54** |
| QA independente Chromium offline | **47/47** |
| QA focal de mapa Chromium offline | **14/14** |

As suites de navegador se sobrepõem em funcionalidades; as contagens somadas não representam verificações únicas. A execução Python gerou um aviso de depreciação de plugin externo anyio, não falha. Evidências: `docs/pytest_result.txt`, `docs/frontend_qa.json`, `docs/browser_qa.json`, `docs/map_qa.json`, `docs/map_node_result.txt`.

### Verificações de uso
- Oito módulos, navegação e trilha de menus compacto/expandido, filtros de período mensal, região, categoria e produto.
- Quatro KPIs verticais e custo total secundário, tendências mensais e deltas comparados ao período precedente de igual extensão quando existe. Alertas regionais e déficit de cobertura reconciliados independentemente com SQLite. Primeiro mês sem histórico comparável não recebe uma variação inventada.
- Mapa brasileiro com 27 UFs e 5 centros fictícios. No recorte inicial jan–nov/2026, 16/67 conexões elegíveis são mostradas (233.720 de 440.505 unidades **somadas entre etapas**; não mercadoria única). Rotas esquemáticas de entrada e saída, top-N e filtros de etapa, camada custo e OTIF, agrupamento por UF, marcadores, legendas.
- Mouse **e toque físico em Chromium**: tooltip real de rota, CD e UF. Identificou-se falha de hover por toque no mapa Plotly da revisão inicial; corrigiu-se com reconhecimento de toque estacionário e busca em coordenadas das traces existentes. Validações repetidas sobre o HTML definitivo aprovaram toque real em rota e CD, além de interação desktop e legendas.
- Simulador rápido e transferência das premissas para completo, valores conciliados com o motor de cálculo Python e as políticas do SQLite. O nível de serviço modelado não é OTIF e não é garantia comercial.
- Downloads reais CSV (teste independente: 6 linhas × 29 campos, conciliados com SQL), PNG inclusive do mapa e cenário JSON. Sem dependência de servidor Python.
- Navegador offline: nenhuma requisição externa, erro de console ou JavaScript observado nas suítes finais. A varredura de padrões comuns de credenciais não equivale a auditoria de segurança integral.

### Responsividade e design
Testes Chromium em 1920×1080, 1280×720, 768×1024 e 390×844, em desktop/tablet/celular; menus, controles, gráficos, tabelas roláveis e interação por toque. Sem overflow horizontal nos módulos verificados. Em Full HD, os blocos executivos principais estão acima da dobra (mapa/KPIs e três painéis inferiores terminam antes de y=1000; insights antes de y=1050); captura real em `assets/qa-desktop.png`. A meta de entendimento em ~10 s é um objetivo de design, não um teste cronometrado com pessoas.

### Reproduzir
```bash
python run.py
python -m pytest -q
node --test tests/test_control_map.js
python -m playwright install chromium
python tests/qa_frontend.py
python scripts/qa_release.py
python scripts/qa_control_map.py
```
Pode informar o Chromium instalado por `SCI_CHROMIUM`. Notebook Colab: nbformat verificado e células compiladas localmente; sessão remota do Colab não executada.

## 3. Assets após validação funcional
Capa 1600×900 e GIF de interações reais Full HD 1920×1080, 156 quadros, 12 fps, 13 segundos. Demonstra seleção de fluxo, camada de custo, região, simulador rápido/completo, aba de demanda e exportação CSV. Metadados verificados em `docs/demo_metadata.json`. Capa, GIF e README atualizados após validação funcional.

**HTML final SHA-256:** `3dd679f0d3c1f6d865fb12fb872ae52c151d3b7676308e11ccb9921b3fa95a58`

## 4. Limitações e publicação
Dados exclusivamente sintéticos. Nenhum valor da referência de design foi aproveitado. Não há localização real de hubs, rastreamento ao vivo, distância viária, eventos diários inventados, ERP/WMS/TMS ou operação real. Geometria Natural Earth de referência, não limite oficial cadastral. GitHub Pages público e Power BI Desktop não foram testados nesta etapa; foi validada a experiência HTML local/offline e estrutura de publicação estática. O repositório remoto não foi criado, modificado nem publicado. A autorização de Hewerson é necessária para publicação.
