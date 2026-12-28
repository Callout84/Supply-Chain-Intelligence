# Metodologia analítica e simulação

**Supply Chain Intelligence v1.0 | finalidade educacional.** O modelo aprende e é
avaliado somente sobre o painel de operações sintéticas do projeto. Os registros
não descrevem empresas, vendas, fornecedores ou entregas reais. Consulte
`sources.md` para a investigação de fontes públicas e o recorte efetivamente usado.

## 1. Diagnóstico de demanda e estoque

- A demanda mensal do SKU na região atendida pelo CD inclui unidades solicitadas,
  inclusive as que não puderam ser atendidas. Vendas realizadas não representam
  necessariamente a demanda; a previsão é da **demanda**, não do faturamento.
- A cobertura de estoque informa quantos dias de demanda média recente o estoque
  final poderia atender, sem novas entradas. Cobertura não é validade garantida.
- Avalie giro por valor de CMV dividido pelo estoque médio a custo no período.
  A agregação temporal usa a média dos estoques mensais, não a soma de snapshots.
- Ruptura por unidades = unidades não atendidas / unidades demandadas. É diferente
  da proporção de pedidos afetados. OTIF mede pedidos que foram entregues no prazo
  **e** integralmente, conforme a regra documentada na engenharia de dados.
- A análise ABC ordena SKUs por valor de vendas do recorte. Classes usuais:
  A até 80% do acumulado; B de 80% a 95%; C demais. A classificação efetivamente
  aplicada pelo dashboard e tratamento dos limites estão documentados nos cálculos
  do frontend/dados, e não representam cenários absolutos de criticidade.
- Nenhuma visualização constitui rastreamento de cargas em tempo real. O território
  representa a agregação dos eventos sintéticos por região/UF.

## 2. Modelagem de demanda: horizonte experimental

Unidade analítica: mês × produto × região de serviço. A entrada `monthly.csv`
tem origem no núcleo SQLite e é validada antes do cálculo: chaves únicas, todos
os meses consecutivos, painel balanceado, campos numéricos finitos/não negativos
e prazos positivos. Não se preenchem silenciosamente observações inexistentes.
Recorte histórico de janeiro de 2023 a novembro de 2026.

### Modelos concorrentes
- `naive_ultimo`: repete a última demanda mensal observada.
- `media_3_meses`: média dos últimos três meses de treinamento, constante no horizonte.
- `sazonal_12_meses`: usa a demanda do mês equivalente do ano anterior.
- `ridge_sazonal`: regressão Ridge (L2, alfa fixado em 5) agrupada. Aprendizagem
  simultânea de todos os pares SKU-região, com indicadores one-hot de cada par,
  tendência linear em anos, seno/cosseno do mês e demanda de 12 meses anteriores.
  Alvo e atraso são escalados pela média da demanda do par **somente no treino**,
  com mínimo de 1 como escala. Desfaz-se a escala para obter unidades. A saída é
  limitada inferiormente a zero. Não há ajuste de hiperparâmetros no holdout.

### Validação temporal sem vazamento

As previsões de cada partição são geradas de uma única origem anterior ao
primeiro mês da partição. O atraso de 12 meses está disponível na origem de
todos os horizontes avaliados. Nenhum dado futuro alimenta as covariáveis.

| Etapa | Treino disponível | Avaliação | Papel |
|---|---|---|---|
| Desenvolvimento | jan/2023–dez/2024 | jan–jun/2025 | Selecionar menor WAPE agregado |
| Calibração | jan/2023–jun/2025 | jul–dez/2025 | Estimar faixa de erro do vencedor |
| Holdout | jan/2023–dez/2025 | jan–nov/2026 | Comparação final; não escolher modelo |
| Projeção | jan/2023–nov/2026 | dez/2026–nov/2027 | Ajuste final, sem observações futuras |

A seleção permanece pelo desenvolvimento mesmo quando outro modelo supera o
vencedor no holdout. O arquivo `forecast_backtest.csv` registra previsão, valor
observado, limites (quando aplicáveis), modelo, partição e chave de cada célula.
`forecast_metrics.csv` consolida as mesmas linhas.

- MAE = média de |observado - previsão|, em unidades por célula.
- WAPE = 100 × soma de erros absolutos / soma de demanda absoluta. Resultado em
  %, indefinido se o denominador for zero. WAPE pondera naturalmente células com
  maior demanda e pode ocultar dificuldades em SKUs de baixo volume.
- Cobertura = 100 × proporção de observações dentro dos limites inclusivos.
  Não é o mesmo que nível de serviço de estoque ou prazo logístico.

### Faixas de incerteza

No conjunto de calibração, calculam-se resíduos absolutos do vencedor divididos
pela média histórica de demanda do SKU-região no respectivo treino (mínimo 1).
Amostra agrupada; usa-se estatística de ordem de posição
`min(n, ceil((n+1) × 0,90))`, em ordem crescente dos resíduos. A largura da
faixa em cada origem é esse raio multiplicado pela escala histórica atual.
Limite inferior truncado em 0. Apenas o vencedor possui faixas. A cobertura
do holdout é medida independentemente, não imposta.

Alvo nominal experimental de 90%; **não é garantia de cobertura**, nem intervalo
de confiança de parâmetros. Dependência temporal, mudança de regime e
heterogeneidade entre grupos limitam a validade; a projeção de 12 meses estende
o horizonte de calibração de seis meses. Os limites marginais podem ser somados
para visualização de envelopes conservadores, mas a soma **não é intervalo
probabilístico conjunto**, porque correlações entre SKUs e regiões não foram
modeladas. A faixa não estima incerteza de negócios reais.

## 3. Política de estoque de segurança e reposição

Para cada SKU × região, usa-se a janela dos últimos 12 meses históricos.
Seja D_m a demanda mensal, n_m os dias corridos do mês e r_m = D_m/n_m.
A demanda média diária é μ = ΣD_m/Σn_m. Como só há granularidade mensal para
este diagnóstico, a variabilidade diária é **aproximada**, não medida
diretamente: σ = sqrt(μ + média ponderada de (r_m - μ)^2, pesos n_m).
A fórmula pressupõe contagens Poisson condicionais à taxa mensal, acrescidas
da variabilidade sazonal entre meses; estoque real exigiria histórico diário
de demanda, prazo e disponibilidade.

L é o prazo planejado de reposição mais recente, em dias. Assumem-se prazo
determinístico, demanda diária independente, sem compras em trânsito, sem
backorders carregados e aproximação normal da demanda acumulada. Para meta
de serviço p (padrão 95%), z é o quantil da normal padrão:

- Estoque de segurança SS = ceil(z σ sqrt(L)).
- Ponto de reposição PR = ceil(μ L + z σ sqrt(L)).
- Cobertura = estoque físico final / μ, indefinida se μ=0.
- Serviço modelado ao estoque atual = Φ((estoque - μ L)/(σ sqrt(L))) para
  L dias; caso σ=0, resulta 1 se há estoque para demanda determinística, 0 caso contrário.

A meta representa **probabilidade aproximada de não ocorrer falta durante um
ciclo de proteção**, não fill rate, OTIF ou probabilidade calibrada de
resultado real. O desvio diário aproximado, o prazo fixo e ausência de
correlação/variabilidade de lead time são limitações importantes.

## 4. Simulador: decisões condicionais

No simulador, o usuário ajusta multiplicador de demanda f, lead time L,
intervalo de revisão R, meta de serviço p e redução percentual de frete q.
O multiplicador atua sobre μ e σ como sensibilidade proporcional; não é
modelo causal de elasticidade. Define-se horizonte de proteção H = L+R:

- Novo estoque de segurança e ponto de reposição conforme fórmulas acima,
  usando μ'=fμ e σ'=fσ.
- Estoque-alvo S = ceil(μ' H + z σ' sqrt(H)), em unidades.
- Compra sugerida = max(0, ceil(S - estoque final atual)).
- Capital imobilizado no estoque-alvo = S × custo unitário mais recente.
- Variação de capital = (S - estoque atual) × custo unitário; é uma diferença
  de posições de estoque a custo, não economia contábil ou caixa observado.
- Nível de serviço aproximado do estoque atual e do alvo no horizonte H:
  Φ((posição - μ'H)/(σ' sqrt(H))). Se σ'=0, aplica-se o caso determinístico.
  O arredondamento pode gerar nível de serviço discretamente superior ao alvo.
- Frete médio por pedido entregue = soma do frete dos 12 meses / soma dos
  pedidos entregues. O volume médio mensal refere-se a pedidos entregues.
- Frete base mensal = pedidos entregues médios/mês × custo de frete/pedido entregue.
- Frete de cenário = pedidos entregues médios/mês × f × custo de frete/pedido × (1-q).
- Diferença de frete = custo base - custo cenário; varia por demanda **e** tarifa.
  Pode ser negativa mesmo reduzindo a tarifa, se o volume modelado crescer.

Não se confunde a compra sugerida com previsão de chegada; não se modelam
capacidade de estoque, lote mínimo, itens em trânsito, custos fixos de emissão,
prazo de pagamento, restrições de veículos, preço por distância, avarias,
preço de venda, impostos ou variação de lead time. O custo de frete histórico
é de pedidos expedidos/entregues; o cenário assume proporcionalidade entre
demanda e quantidades de pedidos entregues, que pode não ocorrer sob ruptura.
Não se estima automaticamente alteração de prazo ou OTIF **por** redução
de tarifa. Para reduzir despesas preservando o prazo, examine rotas e
transportadoras de alto custo dentro do mesmo perfil de serviço, cote cotações,
avalie capacidade, e valide no piloto com OTIF, prazo e perdas contra controle
ou baseline comparável antes de uma migração.

O código Python `src/analytics.py` e JavaScript `frontend/simulator.js` empregam
as mesmas equações, quantil por bisseção (64 iterações) e aproximação
Abramowitz–Stegun 26.2.17 para Φ. Testes comparam 108 cenários, incluindo
resultados unitários/monetários e probabilidades. Não é recomendação comercial;
o objetivo é aprender a avaliar trade-offs de forma explícita.

## 5. Reprodutibilidade

```bash
python src/analytics.py --input data/monthly.csv --output-dir data
python -m pytest -q tests/test_analytics.py
```

Arquivos derivados: `forecast.csv`, `forecast_metrics.csv`,
`forecast_backtest.csv`, `forecast_manifest.json` e `policies.csv`.
Referências metodológicas: fórmulas de estoque sob demanda normal e lead time
determinístico, estatística descritiva, Ridge e validação temporal; as escolhas
simplificadas são hipóteses desta simulação. Não há validação externa da
capacidade de generalização ao mercado brasileiro.

## 6. Resultado da execução v1.0 (base sintética, seed documentada)

120 pares produto–região, 47 meses, 5.640 células históricas. Experimento
produziu 8.880 linhas de evidência temporal e 1.440 projeções (120 × 12);
as políticas mais recentes abrangem os 120 pares.

| Modelo | WAPE desenvolvimento (%) | MAE holdout (un.) | WAPE holdout (%) |
|---|---:|---:|---:|
| Último mês | 42,00 | 52,30 | 31,16 |
| Média 3 meses | 31,99 | 43,47 | 25,90 |
| **Sazonal 12 meses (selecionado)** | **20,47** | **33,03** | **19,68** |
| Ridge sazonal | 32,72 | 27,17 | 16,19 |

O baseline sazonal venceu no desenvolvimento e foi fixado antes de abrir o
holdout. Ridge apresentou melhor erro naquele teste final, o que motiva
experimento futuro com **novo** holdout; não justifica selecionar usando os
resultados que já foram observados. Cobertura do vencedor: 90,14% em 720
células de calibração e 92,27% em 1.320 células de holdout; alvo nominal 90%.
O raio normalizado foi 0,4483037157. Os números podem mudar se a base for
regenerada com outra seed; os CSVs são a evidência canônica da execução.

O teste específico da camada analítica executado após a geração da base
resultou em **19 testes e 10 subtestes aprovados**, incluindo conciliação
dos 8.880 registros de avaliação aos dados originais e métricas, recálculo
das 120 políticas, perturbação do holdout sem alterar previsões de validação,
e comparação de 108 cenários entre Python e JavaScript. O aviso remanescente
do plugin pytest externo indicava depreciação de API, não falha de cálculo.
