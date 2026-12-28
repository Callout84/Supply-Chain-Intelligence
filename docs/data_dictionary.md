# Dicionário e modelagem da base sintética

## SQLite (fontes analíticas)

| Tabela | Grão | Chaves e campos |
|---|---|---|
| `dim_region` | Macrorregião (5) | PK region; peso hipotético de demanda regional. |
| `dim_uf` | UF (27) | PK uf; FK region; state_name, demand_weight e zone_factor, dois parâmetros apenas sintéticos. |
| `dim_cd` | Centro de distribuição (5) | PK cd_id; FKs region e uf; nome, dias prometidos e custo-base de frete em centavos. Um CD por macrorregião. |
| `dim_supplier` | Fornecedor fictício (8) | PK supplier_id; FK uf; reliability simulada; planned_lead_days. |
| `dim_carrier` | Transportadora fictícia (4) | PK carrier_id; carrier; cost_factor, late_risk simulados. |
| `dim_product` | SKU fictício (24) | PK product_id; FK supplier_id; nome, categoria, preços/custos unitários em centavos, peso em kg, demanda-base. |
| `dim_month` | Mês | PK month no formato AAAA-MM; year, month_number, days. |
| `dim_calendar` | Dia | PK date no formato ISO; FK month; day, weekday (0 = segunda-feira). |
| `fact_order` | Pedido único, um SKU | PK order_id; datas do pedido, promessa e entrega; FKs cd_id, destino UF, product_id, carrier_id; requested_units, fulfilled_units, freight_cents, handling_cents, status. |
| `fact_purchase` | Ordem de compra | PK purchase_id; FKs mês operacional, SKU, CD e datas de emissão/promessa/recebimento; requested_units, received_units. |
| `fact_inventory` | Mês × SKU × CD | PK composta (month,product_id,cd_id); beginning_stock, ending_stock, storage_cents, lead_days planejado. |
| `quality_audit` | Regra de validação | PK rule; observed, expected, status, details. |

Dinheiro no SQLite é inteiro em centavos. Views convertem para BRL nominal; isso evita erros cumulativos de alocação. Não há identificação de clientes. Em pedidos com ruptura completa, entrega e transportadora são nulas, frete/manuseio zero. Em compras não recebidas, a data de recebimento é nula.

## `data/monthly.csv` / `v_monthly`

Grão completo por mês, SKU e macrorregião. A região corresponde ao CD que atende os destinos da mesma macrorregião. Chave única: `month,product_id,region`.

| Campo | Unidade ou significado |
|---|---|
| month | Mês do pedido e mês do snapshot de estoque, AAAA-MM. |
| product_id, product, category | Código e nomes do SKU/categoria. |
| supplier | Fornecedor fictício único por SKU. |
| region, cd | Macrorregião/CD fictício responsável. |
| demand_units | Soma das unidades pedidas, mesmo não atendidas. |
| fulfilled_units | Unidades expedidas/entregues nas coortes fechadas simuladas. |
| orders | Todos os pedidos, inclusive ruptura total. |
| delivered_orders | Pedidos com alguma unidade entregue (inclusive parcial). |
| on_time_orders | Pedidos entregues até sua data prometida, inclusive parcial. |
| otif_orders | Pedidos totalmente entregues (unidades) até data prometida. |
| delivery_days_sum | Soma de dias corridos entre pedido e entrega, somente entregues. |
| freight_cost | Soma do frete de pedidos atendidos, BRL. |
| handling_cost | Manuseio associado a pedidos atendidos, BRL. |
| storage_cost | Custo de armazenagem estimado (1,5% do custo unitário + R$0,22, aplicados ao estoque médio do mês), BRL. |
| total_logistics_cost | Frete + manuseio + armazenagem, BRL. Não inclui tributos, perdas financeiras, frete de suprimento, devoluções e demais despesas; não é custo contábil completo. |
| sales_value | Unidades atendidas × preço unitário nominal, BRL. |
| cogs | Unidades atendidas × custo unitário nominal, BRL. |
| beginning_stock | Saldo na abertura do mês, unidades. |
| receipts | Unidades efetivamente recebidas de compras no mês. |
| ending_stock | Saldo final = inicial + recebimentos − unidades expedidas. |
| average_stock | Aproximação (inicial + final)/2, unidades; não é média diária realizada. |
| stockout_units | Unidades de demanda não atendida (lost sales, sem backorders). |
| unit_cost | Custo unitário nominal de aquisição, BRL/unidade. |
| lead_days | Prazo planejado de reposição (dias corridos) por fornecedor + adicional regional. Não é média histórica do lead time real. |
| supplier_orders | Compras previstas para o mês operacional, inclusive recebimento zero. |
| supplier_on_time_orders | Compras com recebimento até data prometida, mesmo se parcial. Não corresponde a OTIF de fornecedores. |

## `data/uf_monthly.csv` / `v_uf_monthly`

Grade mês × produto × UF; 27 UFs × 24 produtos × 47 meses, chave `month,product_id,uf`. `uf` é a sigla; `region` a macrorregião responsável. Usa as mesmas definições para orders, delivered_orders, on_time_orders, otif_orders, freight_cost, demand_units, fulfilled_units. `total_logistics_cost` representa frete/manuseio diretos mais armazenagem atribuída à UF proporcionalmente às unidades solicitadas dentro do mesmo SKU/CD/mês; sem pedidos, atribui a armazenagem à UF do CD. Uma diferença de cumulativos inteiros aloca exatamente todos os centavos. A soma dos custos estaduais fecha exatamente no custo do SKU/CD/mês. Esse custo estadual é parcialmente alocado, não uma medição de armazenagem física por UF. O painel geográfico não indica coordenadas/percursos realizados nem GPS.

## `data/flows.csv` / `v_flows`

month, product_id, region, origin, destination, units, kind. Entradas (`inbound`): nome fictício do fornecedor e UF até nome e UF do CD, unidades recebidas. Saídas (`outbound`): nome e UF do CD até UF de destino, unidades expedidas no mês. Rotas de volume zero não compõem esta tabela. Soma de entradas = receipts; soma de saídas = fulfilled_units. O fluxo é conceitual entre nós da rede e não uma rota real.

## Fórmulas e agregações

| Indicador | Fórmula em um recorte |
|---|---|
| OTIF | 100 × soma(otif_orders) / soma(orders) |
| Entregas no prazo | 100 × soma(on_time_orders) / soma(delivered_orders) |
| Prazo médio | soma(delivery_days_sum) / soma(delivered_orders), dias corridos |
| Ruptura por unidades | 100 × soma(stockout_units) / soma(demand_units) |
| Nível de atendimento por unidades | 100 × soma(fulfilled_units)/soma(demand_units) |
| Custo logístico por pedido | soma(total_logistics_cost) / soma(orders), BRL por pedido solicitado; inclusive custos de estoque |
| Frete por entrega | soma(freight_cost)/soma(delivered_orders), BRL |
| Giro mensal por SKU/CD | fulfilled_units / average_stock, vezes por mês. Para múltiplos períodos, usar CMV total / valor médio de estoque mensal e explicitar a janela. |
| Cobertura mensal por SKU/CD | ending_stock / (demand_units / dias do mês). Para vários períodos, usar estoque do fim do recorte e demanda média diária da janela, sem somar snapshots finais. |
| Eficiência logística (peso dos custos) | 100 × soma(total_logistics_cost) / soma(sales_value), percentual da receita de itens atendidos; menor é melhor apenas se nível de serviço for mantido. |
| Pontualidade de fornecedores | 100 × soma(supplier_on_time_orders) / soma(supplier_orders). |
| Curva ABC | Ordenação de SKUs pelo valor de vendas descendente e participação acumulada. A até atravessar 80%, B até atravessar 95%, C restante; `v_abc_all` mostra todo o histórico. |

Denominador zero implica indicador indefinido (SQL NULL), não desempenho zero ou perfeito. Taxas no total são razões entre somas, nunca média aritmética de taxas por UF/SKU. Estoques e valor imobilizado são snapshots, não fluxos acumuláveis no tempo.

## Regras de simulação

- Demanda latente é sorteada sem truncar pela oferta. Tendência, sazonalidade, mix, choques e fatores regionais foram escolhidos didaticamente; datas, quantidades e custos não se referem a negócios reais.
- A política mensal do gerador visa demanda esperada + folga menos estoque inicial; falhas de reposição reduzem recebimentos e o primeiro atendimento por data consome o saldo disponível. Sem pedido pendente transferido ao mês seguinte.
- Pedidos e respectivas entregas são fechados dentro do próprio mês, para evitar censura à direita no corte 30/11/2026. Compras são prometidas no primeiro dia, recebimentos acontecem nos dias 1–4 e pedidos no dia ≥5. Assim, não representa distribuição diária contínua nem SLAs reais.
- Fretes dependem de peso, tier de transportadora, fator de distância e ruído; atrasos dependem de região, tier e congestionamento sazonal simulado. Associação dessas variáveis não demonstra causalidade em operações reais.
- Fornecedores, CDs, transportadoras e demais parâmetros são fictícios. Não há dados coletados em tempo real.
