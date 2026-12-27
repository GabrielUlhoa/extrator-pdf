> Primeira execução, com as regras da tag `regras-congeladas`: é o único teste cego do layout D. Os resultados da versão atual estão em [avaliacao.md](avaliacao.md).
>
> O layout D foi criado por um agente separado, que não viu as regras. Quem escreveu as regras só viu dois títulos de coluna dele, em uma saída do lint, depois de terminá-las; nada foi ajustado por causa disso.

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
| Tempo por documento (mediana) | 1.37 s | 1.37 s |

Só regras, por qualidade do arquivo (desenvolvimento):

| Versão | Documentos | Corretos | Aprovados sem revisão | Erros silenciosos | Tempo mediano |
|---|---:|---:|---:|---:|---:|
| digital | 36 | 36 | 36 | 0 | 0.10 s |
| digitalização leve | 12 | 11 | 6 | 0 | 6.85 s |
| digitalização média | 12 | 11 | 6 | 0 | 6.01 s |
| digitalização pesada | 12 | 0 | 0 | 0 | 8.38 s |

## Conjunto de teste (layout D, reservado): 24 documentos

| Métrica | Regras | Combinado (teto com LLM perfeito, simulado) |
|---|---:|---:|
| Tipo do documento | 100% | 100% |
| Número | 0% | 100% |
| Data de emissão | 92% | 100% |
| Nome do emissor | 83% | 83% |
| CNPJ do emissor | 96% | 100% |
| Itens | 0% | 100% |
| Valor total | 100% | 100% |
| Forma de pagamento | 83% | 100% |
| **Totalmente corretos** | **0 de 24** | **20 de 24** |
| Aprovados sem revisão | 0 de 24 | 17 de 24 |
| Erros silenciosos (aprovados, mas errados) | 0 | 0 |
| Chamadas ao LLM | 0 | 24 |
| Chamadas ao LLM com falha | 0 | 0 |
| Tempo por documento (mediana) | 1.26 s | 1.27 s |

Só regras, por qualidade do arquivo (teste):

| Versão | Documentos | Corretos | Aprovados sem revisão | Erros silenciosos | Tempo mediano |
|---|---:|---:|---:|---:|---:|
| digital | 12 | 0 | 0 | 0 | 0.08 s |
| digitalização leve | 4 | 0 | 0 | 0 | 4.75 s |
| digitalização média | 4 | 0 | 0 | 0 | 4.04 s |
| digitalização pesada | 4 | 0 | 0 | 0 | 4.80 s |

## Custo estimado

Com `claude-haiku-5-5`, sobre os textos e imagens reais deste conjunto: US$ 0.0802 enviando tudo ao LLM e US$ 0.0340 no modo combinado.
