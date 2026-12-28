> **Registro da arquitetura v1.0:** os processos descritos foram preservados para auditoria. Na v2.0, o comando `python run.py` recompila apenas a interface, sem ETL ou modelos novos. Consulte [arquitetura v2.0](v2_architecture.md).

# Future Intelligence — implementação em etapas

1. Pesquisa de fontes e engenharia: fontes primárias, licenças e adequação; dados operacionais sintéticos identificados; calendário, dimensões, fatos, views, índices e validações.
2. Ciência de dados: demanda mensal, sazonalidade, experimento temporal, baselines, medidas MAE/WAPE, políticas de estoque e simulador com hipóteses.
3. Frontend: oito módulos, HTML estático, Plotly, gráficos e filtros sincronizados; design original, cores azul-ciano e fundo escuro. O mapa usa geometria pública e dados sintéticos.
4. Integração: snapshots no SQLite, HTML incorporado, CSVs e Excel, notebook Colab, auditoria.
5. QA, correções, testes executados, pacote e checkpoint privado. Publicação exige autorização específica.

## Checkpoints
`data/checkpoint.json` referencia hashes dos CSVs gerados e dos resultados analíticos. `run.py --reuse-data --reuse-models` rejeita arquivos divergentes, evita repetir simulação/previsões e reconstrói HTML/Excel. Alterações de fórmulas ou fontes devem ser seguidas de geração integral, sem reuso. O manifesto registra hashes do banco, HTML, geometria e CSVs.

## Limitações
Não é torre de controle em tempo real. Não há telemetria GPS, integração ERP/WMS/TMS ou dados de clientes. A interface executiva apresenta simulações para ensino, não orientação comercial, níveis de serviço garantidos nem otimização matemática de roteamento.
