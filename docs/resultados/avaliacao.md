# Resultados da avaliação

Gerado em 2026-12-27 por `extrator avaliar`. Python 3.12.3, 3 leituras por vez. Todos os documentos são sintéticos.

> **As métricas do LLM estão pendentes.** Não havia chave de API. A coluna simulada usa o gabarito como resposta: indica o limite superior da abordagem combinada, não o desempenho da Claude. Para medir de verdade: `extrator avaliar --real`.

## Conjunto de desenvolvimento (layouts A, B e C): 72 documentos

| Métrica | Regras | Combinado (teto com LLM perfeito, simulado) |
|---|---:|---:|
| Tipo do documento | 99% | 100% |
| Número | 94% | 99% |
| Data de emissão | 94% | 100% |
| Nome do emissor | 92% | 97% |
| CNPJ do emissor | 92% | 100% |
| Itens | 83% | 99% |
| Valor total | 93% | 99% |
| Forma de pagamento | 92% | 100% |
| **Totalmente corretos** | **58 de 72** | **68 de 72** |
| Aprovados sem revisão | 48 de 72 | 48 de 72 |
| Erros silenciosos (aprovados, mas errados) | 0 | 0 |
| Chamadas ao LLM | 0 | 14 |
| Chamadas ao LLM com falha | 0 | 0 |
| Tempo por documento (mediana) | 2.69 s | 2.70 s |
| Tempo de CPU por documento | 0.63 s | 0.63 s |

Só regras, por qualidade do arquivo (desenvolvimento):

| Versão | Documentos | Corretos | Aprovados sem revisão | Erros silenciosos | CPU (mediana) |
|---|---:|---:|---:|---:|---:|
| digital | 36 | 36 | 36 | 0 | 0.06 s |
| digitalização leve | 12 | 11 | 6 | 0 | 3.32 s |
| digitalização média | 12 | 11 | 6 | 0 | 3.31 s |
| digitalização pesada | 12 | 0 | 0 | 0 | 3.55 s |

## Conjunto de teste (layout D, reservado): 24 documentos

| Métrica | Regras | Combinado (teto com LLM perfeito, simulado) |
|---|---:|---:|
| Tipo do documento | 100% | 100% |
| Número | 0% | 100% |
| Data de emissão | 92% | 100% |
| Nome do emissor | 83% | 83% |
| CNPJ do emissor | 96% | 100% |
| Itens | 0% | 100% |
| Valor total | 88% | 100% |
| Forma de pagamento | 83% | 100% |
| **Totalmente corretos** | **0 de 24** | **20 de 24** |
| Aprovados sem revisão | 0 de 24 | 13 de 24 |
| Erros silenciosos (aprovados, mas errados) | 0 | 0 |
| Chamadas ao LLM | 0 | 24 |
| Chamadas ao LLM com falha | 0 | 0 |
| Tempo por documento (mediana) | 6.56 s | 6.60 s |
| Tempo de CPU por documento | 1.08 s | 1.08 s |

Só regras, por qualidade do arquivo (teste):

| Versão | Documentos | Corretos | Aprovados sem revisão | Erros silenciosos | CPU (mediana) |
|---|---:|---:|---:|---:|---:|
| digital | 12 | 0 | 0 | 0 | 0.06 s |
| digitalização leve | 4 | 0 | 0 | 0 | 2.20 s |
| digitalização média | 4 | 0 | 0 | 0 | 2.22 s |
| digitalização pesada | 4 | 0 | 0 | 0 | 2.25 s |

## Custo estimado

Com `claude-haiku-5-5`, sobre os textos e imagens reais deste conjunto: US$ 0.0802 enviando tudo ao LLM e US$ 0.0340 no modo combinado.
