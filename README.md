# Supply Chain Intelligence

![Capa do Supply Chain Intelligence](assets/cover.png)

**Future Intelligence · Supply Chain Analytics & Data Science · Futuristic Control Center v2.0**

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-4479A1?style=flat-square)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3F4F75?style=flat-square&logo=plotly&logoColor=white)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=flat-square&logo=html5&logoColor=white)
![Machine Learning](https://img.shields.io/badge/Machine%20Learning-7C3AED?style=flat-square)
![Dados sintéticos](https://img.shields.io/badge/Dados-Sint%C3%A9ticos-D97706?style=flat-square)
![IA assistida](https://img.shields.io/badge/Desenvolvimento-Assistido%20por%20IA-0E7490?style=flat-square)

## Sobre o projeto

Central de inteligência logística desenvolvida para estudar como a análise de dados pode auxiliar na redução de custos, na gestão de estoques, na previsão de demanda e na melhoria do nível de serviço de uma cadeia de abastecimento.

A versão 2.0 apresenta uma interface futurista e interativa, preservando a base analítica e os modelos da versão anterior.

> **Simulação educacional:** os dados operacionais são inteiramente sintéticos e reproduzíveis (seed 42). Produtos, empresas, centros e rotas logísticas são fictícios. O painel não representa operações reais nem rastreamento em tempo real.

## Dashboard interativo

![Demonstração do dashboard v2.0](assets/demo.gif)

**[Arquivo HTML do dashboard](index.html)** — baixe o projeto e abra o arquivo no navegador. O painel funciona offline, sem servidor Python ativo.

**[🚀 Acessar dashboard interativo no GitHub Pages](https://callout84.github.io/Supply-Chain-Intelligence/)** — publicado e validado sem autenticação.

## Escopo analítico

| Dimensão | Cobertura simulada |
|---|---:|
| Histórico | Jan/2023 – Nov/2026 (47 meses) |
| Pedidos | 168.771 |
| Produtos | 24 |
| Fornecedores / centros de distribuição | 8 / 5 |
| Cobertura territorial | 5 regiões e 27 UFs |
| Projeções experimentais | Dez/2026 – Nov/2027 |

O dashboard reúne oito módulos: **visão executiva, estoques, demanda e previsão, fornecedores e distribuição, entregas e atrasos, custos logísticos, otimização operacional e governança**.

Inclui mapa interativo de fluxos simulados, filtros sincronizados, indicadores dinâmicos, gráficos Plotly, análise de riscos e simulador de reposição e custos.

## Resultados da análise

Comparação de **janeiro a novembro** de cada ano, calculada sobre a base sintética SQLite:

| Indicador | 2025 | 2026 | Variação |
|---|---:|---:|---:|
| Pedidos | 39.565 | 40.890 | +3,35% |
| Custo logístico | R$ 1.617.320,57 | R$ 1.669.873,96 | +3,25% |
| Custo por pedido | R$ 40,88 | R$ 40,84 | −0,10% |
| OTIF (entrega no prazo e completa) | 84,39% | 84,17% | −0,22 p.p. |
| Ruptura de unidades | 1,14% | 1,09% | −0,05 p.p. |

**Insight de negócio:** no cenário simulado, o custo total cresceu junto com o volume de pedidos, enquanto o custo unitário permaneceu praticamente estável. A redução do OTIF indica que controlar custos isoladamente não garante melhor nível de serviço.

**Pontos de atenção e decisões a investigar:**

- Onde reduzir custos? Cruzar frete, quantidade de pedidos e custo por pedido por região. O Sudeste concentra o maior custo absoluto no recorte de 2026, mas o Norte tem o maior custo por pedido.
- Onde priorizar a reposição? Cruzar cobertura de estoque, lead time, ruptura e importância dos produtos pela curva ABC.
- Como preservar a qualidade das entregas? Avaliar conjuntamente o OTIF, os custos de transporte e os cenários de reposição.

## Arquitetura e metodologia

```mermaid
flowchart LR
    A["Dados sintéticos"] --> B["Python · Pandas"]
    B --> C["SQLite · SQL"]
    C --> D["Estatística e ML"]
    C --> E["CSV · Excel"]
    D --> F["HTML · CSS · JS · Plotly"]
    C --> F
    F --> G["Dashboard interativo"]
```

- **Engenharia de dados:** geração reproduzível, tratamento, regras de qualidade, integridade e modelagem relacional.
- **Data Analytics:** indicadores de demanda, OTIF, ruptura, cobertura, custos e sazonalidade.
- **Data Science:** comparação temporal de modelos de previsão com baseline sazonal. WAPE de 19,68% no conjunto de teste independente (jan–nov/2026), conforme documentação do projeto.
- **Business Intelligence:** exportação CSV e Excel, com estrutura de integração prevista para Power BI.

Resultados de modelos sobre dados sintéticos não demonstram desempenho em operações reais. Os cenários são condicionais, não garantias.

## Execução local

Após extrair o pacote completo, execute na pasta do projeto:

```bash
python -m pip install -r requirements.txt
python run.py
python -m pytest -q
```

Abra `index.html`. Na v2.0, `run.py` recompila a interface usando a base SQLite preservada, em modo somente-leitura. Há também um [notebook compatível com Google Colab](notebooks/Supply_Chain_Intelligence_Colab.ipynb).

## Validação e documentação

O relatório de validação entregue com a v2.0 registra **77 testes Python aprovados, 10 subtestes, 7 testes JavaScript e suítes de navegador offline**. As suítes de navegador possuem verificações sobrepostas. O relatório também registra testes em celular, tablet e desktop.

- [Metodologia](docs/methodology.md) · [Dicionário de dados](docs/data_dictionary.md) · [Fontes e licenças](docs/sources.md)
- [Arquitetura v2.0](docs/v2_architecture.md) · [Relatório de validação](docs/validation_report.md)
- [Integração com Excel e Power BI](docs/integration.md)

**Limitações:** Olist e ANTT foram pesquisados, mas seus registros não integram a simulação. O Colab remoto e o Power BI Desktop não foram validados. O GitHub Pages foi validado separadamente após a publicação, com o HTML idêntico ao arquivo homologado e 9/9 verificações públicas aprovadas: [QA público](docs/public_pages_qa.json).

## Sobre o autor

**Hewerson Francelino — Estudante de Data Science na Alura**

Sou iniciante na área de dados, em transição de carreira e em busca da minha primeira oportunidade profissional. Ainda não possuo ensino superior e pretendo ingressar futuramente na faculdade.

Este projeto faz parte da minha jornada de aprendizado. Participei da concepção, definição dos objetivos e acompanhamento do desenvolvimento, utilizando a inteligência artificial como ferramenta de apoio à automação, engenharia de dados, implementação, análise, testes e documentação.

Parte significativa da implementação técnica contou com assistência de IA. Meu objetivo é evoluir continuamente, compreender as metodologias utilizadas e desenvolver competências para atuar como Analista de Dados, Analista de BI ou Cientista de Dados Júnior.

**[Meu portfólio no GitHub](https://github.com/Callout84)**

*Projeto educacional independente. Não representa uma solução operacional de uma empresa real. As licenças de terceiros estão documentadas no projeto.*
