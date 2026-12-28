# Mapa de operações simuladas — Control Center v2.0

O mapa central é uma camada de apresentação do conjunto já validado na v1.0. Não gera pedidos, posições, distâncias, coordenadas de instalações ou registros de frequência diária. O SQLite, os modelos e as séries existentes permanecem inalterados.

## Limites, posições e conexões

- A geometria é o mesmo `assets/brazil_uf.geojson` validado na v1.0: Natural Earth Admin 1 1:10m (domínio público, veja [geografia e procedência](geography.md)). As 27 UFs permanecem visíveis inclusive nos recortes regionais sem observações. Não substitui a delimitação cartográfica oficial.
- O ponto de cada UF é calculado a partir do centroide de área do maior polígono da própria geometria. Quando o centroide fica fora de um polígono côncavo, seleciona-se deterministicamente um ponto interior em uma grade de 25×25 posições. As siglas de UFs pequenas e de alta densidade visual podem ter deslocamentos cartográficos.
- Os cinco centros de distribuição fictícios são lidos de `dim_cd` no SQLite e representados pelo ponto aproximado da UF. A posição **não** é de uma instalação, endereço, sede, veículo, filial ou dispositivo GPS.
- As conexões curvas e os laços intra-UF são esquemáticos para leitura de fluxos, não trajetórias viárias, rotas ótimas, distâncias, posições em tempo real nem dados de rastreamento.

## Recorte e seleção

Os filtros globais (mês inicial/final, região, categoria, produto) determinam as linhas elegíveis de `analytics_flows` (`flows.csv`) e de `analytics_uf_monthly` (`uf_monthly.csv`). A escala temporal continua mensal. Cada registro de `analytics_flows` informa a etapa (entrada/saída), origem, destino e unidades sintéticas agregadas por mês/SKU/região.

A interface oferece duas seleções de apresentação independentes do recorte global:

| Camada | O que representa |
|---|---|
| Rotas | Conexões positivas agregadas por etapa e par ordenado de UFs |
| Custo | Custo logístico total por UF de destino em R$, no recorte |
| OTIF | Pedidos OTIF ÷ pedidos totais por UF de destino, no recorte |

Na camada de rotas, em cada etapa, a soma das unidades ocorre após agrupar por `kind × UF(origem) × UF(destino)`. Os nomes dos fornecedores/CDs no tooltip refletem os endpoints dos registros agregados. Em escopo **todas**, são mostradas até oito conexões de maior volume em cada etapa (máximo 16); em escopo **somente entrada** ou **somente saída**, até 16 na etapa selecionada. Ordenação por unidades decrescentes, depois chave determinística em empates. O mapa informa quantas conexões são exibidas em relação ao total elegível e, em unidades aproximadas na anotação compacta, o volume visível e total filtrado. Tooltips exibem unidades exatas. O total de conexões e fluxos por etapa não é alterado pelo top-N — ele apenas limita a exibição.

A soma das unidades das etapas representa **volume contabilizado nas etapas**. As entradas e saídas podem corresponder ao mesmo item físico; portanto a soma **não é volume único de mercadorias nem quantidade de pedidos**. O tooltip do CD informa os volumes completos do recorte por etapa (não apenas os visíveis no top-N). Os centros sem fluxo no filtro aparecem discretamente.

As espessuras dos traços classificam o volume relativo ao maior fluxo elegível na mesma etapa: baixo <1/3, médio de 1/3 a <2/3, alto ≥2/3. Não são faixas brasileiras observadas, nem probabilidades ou níveis de serviço. As linhas tracejadas azuis representam entradas fornecedor→CD, e as ciano contínuas, saídas CD→UF.

## Indicadores por UF

- Custo total é a soma de `total_logistics_cost`; as bandas cromáticas expressam frações de 25% do maior custo estadual filtrado. UF sem linha elegível é distinta de custo zero.
- OTIF é `SUM(otif_orders) / SUM(orders)`, sem médias simples de percentuais, igual à regra da v1.0. Se não houver pedidos, a UF fica sem OTIF calculável. Bandas visuais: <60%, 60%–<75%, 75%–<90% e ≥90%, descritivas, não garantias de desempenho.
- Tooltips estaduais mostram pedidos/unidades demandadas e atendidas, OTIF e custo da **UF de destino**. Isso não indica custo real, empresa real ou distribuição geográfica de instalações.

## Interações e exportação

Plotly scatter offline usa os polígonos locais, não basemap e não faz requisições externas. A legenda permite ocultar etapas, marcadores de CDs/UFs ou siglas; controles de camada e de etapa alteram o mapa sem editar dados. Toque ou mouse mostra detalhes; exportação PNG salva a visualização corrente. No toque estacionário, o fallback de hover usa exclusivamente as coordenadas efetivas dos traços, marcadores/UF já desenhados para selecionar o detalhe Plotly; movimentos de rolagem ou toques na legenda não são capturados como seleção de mapa.

## Validação focal

`node --test tests/test_control_map.js` (Node ≥18) testa a camada de cálculo sem rede, usando os CSVs de origem e geometria preservados. Resultado local: **7/7 testes aprovados** — 27 pontos interiores, agregações completas e por etapa, reconciliação dos volumes selecionados, filtros por mês/região/SKU, custo e OTIF ponderado por UF, curvas e laços esquemáticos, seleção determinística e descarte de entradas inválidas.

Complemento: `python scripts/qa_control_map.py` executa a verificação focal em Chromium offline (arquivo local, SQLite somente leitura). **14/14 verificações aprovadas** no HTML final com SHA-256 `3dd679f0d3c1f6d865fb12fb872ae52c151d3b7676308e11ccb9921b3fa95a58`, incluindo reconciliação das rotas e camadas com SQLite, legendas, PNG real, tooltips por mouse e toque (rota, centro e UF), filtros e ausência de erros JavaScript/console ou solicitações externas. Evidências: `docs/map_qa.json`.

**Navegador final:** 14/14 verificações focais aprovadas, incluindo legendas reais, exportação PNG, tooltips físicos por mouse e toque (rota, CD e UF) e reconciliação SQL. A correção por toque estacionário apresenta a trace ou UF existente mais próxima, sem criar dados nem impedir a rolagem. Veja `docs/map_qa.json`.
