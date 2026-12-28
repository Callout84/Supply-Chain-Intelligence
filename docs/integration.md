# Arquitetura e integração

```text
Simulação reproduzível → dimensões e fatos SQLite / views SQL
    → recortes mensais SQL (CSV) → estatística / validação temporal
    → snapshots analíticos SQLite → Excel + HTML estático offline
```

Python e SQLite executam a geração/camada de dados. O JavaScript lê snapshots embutidos e executa filtros e simulador; nenhuma API externa, login, servidor Python permanente ou rastreamento ativo são necessários. Plotly.js 2.30.0 está incluído e licenciado em `vendor/`. A geometria de referência está em `assets/`.

## Power BI
- Conecte o SQLite com um driver ODBC SQLite ou importe CSVs `data/monthly.csv`, `data/uf_monthly.csv`, `data/flows.csv`, `data/policies.csv` e `data/forecast.csv` como fatos separados.
- Calendário: use mês convertido como primeiro dia do mês; relacione 1:N a cada fato, sem mesclar previsões futuras e históricos. Relacione produto e região por dimensões com chaves únicas; não una fatos diretamente (replicaria unidades e custos).
- Pedidos, unidades e custos são aditivos dentro da granularidade. Taxas: use DIVIDE(SUM(numerador),SUM(denominador)), nunca média simples de percentuais. Estoque é snapshot; use último mês e não some estoque ao longo de meses. Custo por pedido: DIVIDE(SUM(total_logistics_cost),SUM(orders)). Métricas de previsão: consulte backtest e não misture intervalos com metas.
- Na v2.0, `python run.py` reconstrói somente o HTML, lendo o checkpoint SQLite; o relatório Excel original permanece idêntico e não depende do Power BI. Nenhum .pbix foi criado ou testado.

## GitHub Pages (após autorização)
A estrutura v2.0 tem `index.html` na raiz e `.nojekyll`. O nome planejado é `Callout84/Supply-Chain-Intelligence`. Depois de publicar o repositório autorizado, selecione branch main / raiz no GitHub Pages. A URL planejada não foi ativada nem validada remotamente. Testes locais em file:// e/ou servidor estático são distintos de testes públicos.
