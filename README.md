# extrator-pdf

Transforma notas e comprovantes em PDF, digitais ou escaneados, em dados estruturados e validados. Regras resolvem o que é previsível, a API da Claude cobre o que faltar, e o que for duvidoso vai para uma pessoa, com o motivo.

> Todos os documentos são **fictícios**, criados pelo gerador deste repositório. Os resultados valem para esses dados sintéticos, não para notas reais.

![Tela de revisão com o PDF ao lado dos campos](docs/imagens/revisao.png)

## Como funciona

```mermaid
flowchart TD
    A[PDF] --> B{Tem texto utilizável?}
    B -- sim --> D[Palavras com posição]
    B -- não --> C[OCR com Tesseract] --> D
    D --> E[Extração por regras]
    E --> F{Campos completos e válidos?}
    F -- não --> G[Claude completa só o que falta]
    G --> H[Confere se o valor está impresso]
    H --> I{Restou dúvida?}
    F -- sim --> I
    I -- não --> J[Aprovado]
    I -- sim --> K[Revisão humana, com o motivo]
    J --> L[CSV, Excel e JSON]
    K --> L
```

Campos: tipo, número, data de emissão, nome e CNPJ do emissor, itens, valor total e forma de pagamento. Campo não encontrado fica nulo.

A validação confere campos ausentes, dígitos do CNPJ (inclusive o alfanumérico, em vigor desde julho de 2026), datas, quantidade × valor unitário de cada item e soma dos itens contra o total.

## Resultados

A avaliação usa 96 documentos em 4 layouts, metade digital e metade digitalizada com ruído, rotação e baixa resolução. As regras foram ajustadas só com os layouts A, B e C. O layout D ficou reservado para o teste.

**As métricas do LLM estão pendentes**, porque a avaliação foi feita sem chave de API. O comando para medi-las está pronto: `extrator avaliar --real`, com custo estimado de US$ 0,11 no total.

Resultados reais, só com regras:

| | Layouts conhecidos (A, B, C) | Layout novo (D) |
|---|---:|---:|
| Totalmente corretos | 58 de 72 | 0 de 24 |
| Aprovados sem revisão | 48 de 72 | 0 de 24 |
| Aprovados com algum erro | 0 | 0 |
| Digitais totalmente corretos | 36 de 36 | 0 de 12 |
| Digitalizações pesadas totalmente corretas | 0 de 12 | 0 de 4 |

![Acerto por campo, só com regras](docs/resultados/acerto-por-campo.png)

- **As regras não generalizam sozinhas.** No layout D, elas acertam a maioria dos campos, mas erram número e quantidade dos itens em todos os documentos. A validação percebeu e mandou os 24 para revisão.
- **É aí que o LLM entraria.** O modo combinado chamaria a Claude em 38 dos 96 documentos. Em uma simulação com respostas perfeitas, 88 dos 96 ficariam totalmente corretos. Esse é o teto do fluxo, não o desempenho da Claude.
- **Tempo de CPU por documento** (mediana): 0,06 s nos digitais e entre 2,2 e 3,6 s nos digitalizados.
- **"0 aprovados com erro" vale para este conjunto**, que não tem frete, desconto nem várias notas por arquivo. Uma revisão independente achou erros desse tipo, que foram corrigidos e viraram [testes](tests/test_casos_dificeis.py).

As regras mudaram depois dessa revisão, então o resultado atual do layout D não é mais um teste cego. O [primeiro resultado](docs/resultados/primeira-avaliacao.md), obtido às cegas, também foi 0 de 24, sem nenhum erro aprovado.

A revisão teve um custo: no layout D, o acerto do valor total caiu de 24 para 21 dos 24 documentos. Nas três digitalizações pesadas afetadas, o OCR deforma o rótulo "Meio de pagamento", que marca o fim da tabela de itens. A tabela avança até o fim da página, e as regras novas não buscam o total dentro dela. O campo fica nulo e o documento vai para revisão. Isso não foi corrigido para não ajustar as regras ao conjunto de teste.

Tabelas completas: [avaliação atual](docs/resultados/avaliacao.md).

![Exemplos dos quatro layouts](docs/imagens/layouts.png)

## Como rodar

### Com Docker

```bash
docker compose up --build
```

Abra a tela em <http://127.0.0.1:8511> e envie os PDFs de `sample_data/pdf`. A documentação da API fica em <http://127.0.0.1:8010/docs>.

Se as portas estiverem ocupadas: `EXTRATOR_PORTA_API=18010 EXTRATOR_PORTA_TELA=18511 docker compose up --build`.

### Sem Docker

Requer Linux, Python 3.12 e o Tesseract com português:

```bash
sudo apt install tesseract-ocr tesseract-ocr-por python3-venv
python3 -m venv .venv
source .venv/bin/activate
pip install -c requirements.lock -e ".[dev]"
```

Processe um lote pela linha de comando:

```bash
extrator processar sample_data/pdf --saida data/saida
```

Ou use a API e a tela, cada uma em um terminal:

```bash
extrator api
extrator tela
```

### Com a API da Claude

Sem chave, tudo funciona só com regras. Para ligar o LLM, defina a chave antes de iniciar a API ou a linha de comando. Também dá para copiar `.env.example` para `.env`:

```bash
export ANTHROPIC_API_KEY=sua-chave
extrator processar sample_data/pdf --modo combinado
```

### Avaliação e testes

```bash
extrator gerar             # 96 PDFs e gabaritos em data/conjunto
extrator avaliar           # sem custo: regras de verdade, LLM simulado
extrator avaliar --real    # usa a API paga e mede LLM e combinado
pytest
ruff check .
```

`extrator avaliar --real` mostra a estimativa antes de começar e não inicia se ela passar do saldo do limite.

### API

| Método e rota | Uso |
|---|---|
| `POST /documentos` | envia até 20 PDFs (campo `arquivos`); `?modo=regras`, `llm` ou `combinado` |
| `GET /documentos` | lista, com filtro opcional `?situacao=revisao` |
| `GET /documentos/{id}/paginas/{n}` | imagem da página |
| `PUT /documentos/{id}/revisao` | salva os campos corrigidos, depois de validar de novo |
| `DELETE /documentos/{id}` | apaga dados e PDF |
| `GET /exportar` | `?formato=csv`, `xlsx` ou `json`; no CSV, `&tabela=itens` |

```bash
curl -F "arquivos=@sample_data/pdf/a_04_medio.pdf" http://127.0.0.1:8010/documentos
```

## Decisões técnicas

- **Regras primeiro.** São rápidas, gratuitas e previsíveis. O LLM só recebe documentos com campo ausente ou validação reprovada e só preenche os campos com problema.
- **O LLM transcreve, o código interpreta.** A resposta estruturada traz datas, CNPJ e valores como texto, "como impresso". Os conversores são os mesmos das regras.
- **Resposta do LLM precisa de prova.** Cada valor tem de aparecer no texto lido e no contexto certo. CNPJ do cliente, quantidade não impressa ou forma de pagamento longe do rótulo vão para revisão.
- **Haiku 5.5 como modelo padrão.** A [documentação](https://platform.claude.com/docs/en/models/haiku-5-5/overview) o indica para extração em volume, ele aceita saída estruturada e custa US$ 0,10 e US$ 0,50 por milhão de tokens de entrada e saída. Troque com `EXTRATOR_MODELO`.
- **Limite de US$ 5 por reserva.** Antes de cada chamada, o pior caso é reservado em um arquivo com trava; depois, ajustado para o custo real. O registro fica em `~/.local/state/extrator-pdf/` e soma todas as execuções do usuário. No Docker, fica no volume.
- **Leitura em processo separado.** Um PDF malicioso pode travar ou esgotar a memória. O processo filho tem limite de tempo e memória, e seus temporários são apagados mesmo se ele for encerrado à força.
- **O texto do PDF é dado.** Ele vai ao LLM entre marcas aleatórias, sem ferramentas disponíveis e com saída presa ao esquema. O nome do arquivo não é enviado.
- **Exportação sem fórmulas.** Textos que começam com `=`, `+`, `-`, `@` e variantes ganham um apóstrofo, e as células do Excel são gravadas como texto.

## Limitações

- Os layouts são poucos e sintéticos. Notas reais têm mais variação, carimbos, dobras e fotos.
- Frete, desconto e outros ajustes não são campos extraídos: esses documentos vão para revisão. O mesmo vale para arquivos com mais de uma nota.
- Digitalizações pesadas quase sempre precisam de revisão.
- Números de documento e nomes não têm dígito verificador. No OCR, a proteção é a confiança informada pelo Tesseract, que não é infalível.
- A API não tem login. Ela atende só a própria máquina por padrão; para expor em rede, defina `EXTRATOR_TOKEN_API` e use HTTPS na frente.
- PDFs e dados em revisão são apagados após 72 horas (`EXTRATOR_RETENCAO_HORAS`). Exporte antes.
- Na tela, trocar de documento descarta edições não salvas.
- Só funciona em Linux, por causa dos limites de processo. Em outros sistemas, use Docker.

## Estrutura

```text
src/extrator_pdf/
  gerador/          documentos fictícios, digitalização simulada e gabaritos
  leitura.py        texto nativo ou OCR, em processo isolado (isolamento.py)
  regras.py         extração por rótulo e posição
  validacao.py      CNPJ, datas, somas e campos ausentes
  llm.py            chamada à Claude e simulador (orcamento.py limita o gasto)
  pipeline.py       junta as etapas e decide entre aprovar e revisar
  avaliacao.py      comparação com o gabarito
  api.py, tela.py, cli.py, exportacao.py, armazenamento.py
  estilo.css        visual da tela, com as fontes em static/ (licença OFL)
sample_data/        8 PDFs de exemplo com gabarito
docs/resultados/    relatórios e números usados neste README
```
