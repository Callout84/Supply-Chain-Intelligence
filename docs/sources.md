# Fontes pesquisadas e decisão de dados

**Consulta de metadados: 28/12/2026.** Este projeto usa uma operação logística fictícia, sem dados operacionais de empresas reais. Os nomes de produtos, fornecedores, CDs e transportadoras são rótulos educacionais; as siglas das UFs e macrorregiões representam geografia brasileira. As bases abaixo foram investigadas, mas seus registros não foram importados nem utilizados para calibrar a simulação.

| Fonte, detentor e acesso | Cobertura observada | Licença declarada | Limitação para este projeto |
|---|---|---|---|
| [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/olistbr/brazilian-ecommerce/home/) (publicação do Olist em Kaggle) | Cerca de 100 mil pedidos anonimizados entre 2016 e 2018 em marketplaces brasileiros; preços, fretes, status, datas, atributos e geolocalização, entre outras tabelas. | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) | Útil para estudar desempenho histórico de entrega e demanda observada. Não contém o estoque físico mensal, saldo inicial/final, demanda perdida, compras de fornecedores e estrutura de custos de CD necessária aos indicadores conjuntos. A entrega pública do portfólio deve respeitar as condições de uso não comercial e compartilhamento sob mesma licença; por prudência, não redistribuímos o dataset nem uma base derivada. Metadados conferidos; arquivo bruto não baixado. |
| [ANTT — RNTRC](https://dados.antt.gov.br/dataset/rntrc) (ANTT/SUROC) | Cadastro nacional de transportadores rodoviários remunerados. Metadados indicam atualização mensal, disponibilidade desde agosto/2020, abrangência nacional e atualização registrada em 10/11/2026. | Creative Commons Atribuição (rótulo do portal). | Fonte contextual da oferta formal de transporte; não mede OTIF, ruptura, custos privados ou pedidos de uma empresa simulada. Não usar nomes/cadastros de agentes reais para atribuir resultados fictícios. |
| [ANTT — Histórico dos Transportadores e Veículos Ativos](https://dados.antt.gov.br/pt_BR/dataset/rntrc-historico/resource/d7318b38-81a0-4579-a158-8fd7e5d3aa2f?inner_span=True) | Série mensal sobre transportadores e veículos ativos; referência temporal e categorias na documentação do portal. | Creative Commons Atribuição (portal ANTT/RNTRC). | Potencial contexto setorial agregado, não é desempenho comercial por produto e CD. Tentativa de download do CSV oficial e consulta à API CKAN em 28/12/2026 retornaram HTTP 503 neste ambiente; a cobertura completa e os valores brutos não puderam ser validados. |
| [ANTT — CIOT, recurso setembro/2026](https://dados.antt.gov.br/dataset/ciot/resource/7372a7e6-d046-483a-8d42-7d4d290a96bd?inner_span=True) | Metadados de quantidade mensal de CIOTs emitidos; recurso referente a setembro/2026, atualizado em 10/10/2026. | Creative Commons Atribuição (rótulo do recurso). | Operações registradas de transporte; não substituem pedidos comerciais individuais de uma rede de CDs e sua posição de estoque. Registro bruto não foi coletado. |

A fonte operacional escolhida foi a simulação integral com semente 42. Assim se preservam integridade referencial, coerência de denominadores e licenciamento do portfólio, evitando misturar registros reais com métricas inventadas de empresas reais. Nenhum número das fontes externas é usado como medida nacional, parâmetro estimado ou resultado operacional deste painel.

Uma extensão futura poderá incorporar Olist para análise histórica separada de pedidos/entregas, sob sua licença específica, e ANTT para contexto setorial com atribuição, documentação de cobertura e arquivo bruto validado. Ambas devem ter identificação de origem e recortes próprios; não podem ser unidas a pedidos sintéticos fingindo chaves reais. A simulação não informa posição em tempo real, volumes oficiais de transporte ou desempenho de empresas brasileiras.

## Fonte operacional do v1.0

- Gerador: `src/data_pipeline.py`, NumPy RNG `default_rng(42)`, dados únicos e reproduzíveis por semente na mesma versão de dependências.
- Período operacional: **01/01/2023–30/11/2026**; 2026 é parcial, janeiro a novembro. Dezembro/2022 existe somente no calendário como apoio às datas de emissão de compras iniciais.
- Grão: pedido fictício, um SKU com 1–9 unidades; inventário mensal por SKU/CD; ordem de compra por SKU/CD; todas as 27 UFs atendidas pelos 5 CDs fictícios (uma macrorregião por CD).
- Preços e custos unitários nominais BRL fixos por SKU; premissas geográficas, custos, atrasos, demanda e quantidades explicitamente simulados, não estimados a partir das fontes reais acima.
- Dados brutos operacionais em `data/supply_chain.sqlite` (tabelas `fact_*` e dimensões); exportações provêm de views SQL. `data/data_manifest.json` registra semente, período, quantidade de linhas, SHA-256 dos arquivos emitidos e validações. O hash original do SQLite representa o checkpoint ETL anterior ao acréscimo de tabelas analíticas; o pacote final registra separadamente o hash final, quando aplicável.
- Sem cadastro de consumidores, endereços, CNPJs, nomes de pessoas, credenciais ou rastreamento de ativos reais.

## Reprodutibilidade

```bash
python src/data_pipeline.py --seed 42
```

A geração verifica regras de integridade e só promove os arquivos após os 18 controles SQL passarem. A saída apresenta contagens; ver `data/quality_audit.csv` para os resultados. A simulação de alguns produtos/estados gera zero pedidos em meses específicos, mas a grade agregada UF é completada com zero, não com dados reais imputados. Os nulos em datas de entrega/transportadora indicam pedidos não atendidos, e os nulos em datas de recebimento indicam compras não recebidas; são ausências estruturais válidas.
