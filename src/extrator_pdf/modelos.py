"""Contratos de dados usados por todas as partes do projeto."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Limites folgados para uma nota, que impedem números capazes de esgotar a memória ao exportar.
Numero = Annotated[Decimal, Field(max_digits=15, decimal_places=4, allow_inf_nan=False)]


class TipoDocumento(StrEnum):
    NOTA_FISCAL = "nota_fiscal"
    NOTA_SERVICO = "nota_servico"
    RECIBO = "recibo"
    COMPROVANTE = "comprovante_pagamento"


class FormaPagamento(StrEnum):
    PIX = "pix"
    BOLETO = "boleto"
    CREDITO = "cartao_credito"
    DEBITO = "cartao_debito"
    DINHEIRO = "dinheiro"
    TRANSFERENCIA = "transferencia"


class Modo(StrEnum):
    REGRAS = "regras"
    LLM = "llm"
    COMBINADO = "combinado"


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    descricao: str | None = Field(None, max_length=300)
    quantidade: Numero | None = None
    valor_unitario: Numero | None = None
    valor_total: Numero | None = None


class Documento(BaseModel):
    """Campos extraídos. Tudo que não foi encontrado permanece nulo."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoDocumento | None = None
    numero: str | None = Field(None, max_length=60)
    data_emissao: date | None = None
    emissor_nome: str | None = Field(None, max_length=200)
    emissor_cnpj: str | None = Field(None, max_length=20)
    itens: list[Item] = Field(default_factory=list, max_length=500)
    valor_total: Numero | None = None
    forma_pagamento: FormaPagamento | None = None


CAMPOS = tuple(Documento.model_fields)


class Motivo(BaseModel):
    """Razão pela qual um campo precisa ser conferido por uma pessoa."""

    codigo: str
    campo: str | None = None
    mensagem: str
    # Só problemas de campo ausente ou validação justificam chamar o LLM.
    aciona_llm: bool = False


class Palavra(BaseModel):
    texto: str
    x0: float
    x1: float
    topo: float
    base: float
    confianca: float = 100.0


class Pagina(BaseModel):
    numero: int
    origem: Literal["digital", "ocr"]
    largura: float
    altura: float
    palavras: list[Palavra] = Field(default_factory=list)
    confianca: float = 100.0


class Leitura(BaseModel):
    """Resultado da leitura do PDF, já sem dependência do arquivo."""

    paginas: list[Pagina]
    # JPEG em base64 das páginas com OCR, usado só se o LLM for acionado.
    imagens: list[str] = Field(default_factory=list)
    segundos: float = 0
    segundos_cpu: float = 0

    @property
    def origem(self) -> str:
        origens = {p.origem for p in self.paginas}
        return origens.pop() if len(origens) == 1 else "mista"


class Uso(BaseModel):
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    custo_usd: float = 0
    simulado: bool = False


class Resultado(BaseModel):
    arquivo: str
    modo: Modo
    situacao: Literal["aprovado", "revisao", "revisado", "erro"]
    origem: str | None = None
    documento: Documento = Field(default_factory=Documento)
    motivos: list[Motivo] = Field(default_factory=list)
    fontes: dict[str, str] = Field(default_factory=dict)
    uso: Uso = Field(default_factory=Uso)
    paginas: int = 0
    segundos: float = 0
    segundos_cpu: float = 0


class ItemLLM(BaseModel):
    descricao: str | None = Field(description="Descrição do item, copiada como impressa.")
    quantidade: str | None = Field(description="Quantidade, copiada como impressa.")
    valor_unitario: str | None = Field(description="Valor unitário, copiado como impresso.")
    valor_total: str | None = Field(description="Valor total do item, copiado como impresso.")


# O modelo só transcreve: datas, CNPJ e valores chegam como texto e são interpretados pelos
# mesmos conversores das regras. Todos os campos são obrigatórios e aceitam nulo porque o
# Haiku 5.5 pode pular campos opcionais, segundo a documentação. Fica como comentário, e não
# docstring, porque a docstring seria enviada à API dentro do esquema.
class RespostaLLM(BaseModel):
    tipo: TipoDocumento | None = Field(description="Tipo do documento.")
    numero: str | None = Field(description="Número do documento, copiado como impresso.")
    data_emissao: str | None = Field(description="Data de emissão, copiada como impressa.")
    emissor_nome: str | None = Field(description="Nome de quem emitiu ou recebeu o pagamento.")
    emissor_cnpj: str | None = Field(description="CNPJ do emissor, copiado como impresso.")
    itens: list[ItemLLM] = Field(description="Itens; lista vazia se não houver.")
    valor_total: str | None = Field(description="Valor total do documento, como impresso.")
    forma_pagamento: FormaPagamento | None = Field(description="Forma de pagamento.")

    @field_validator("tipo", "forma_pagamento", mode="before")
    @classmethod
    def _minusculas(cls, valor):
        # A API não garante a caixa dos valores de enum nos modelos 5.5 e anteriores.
        return valor.lower() if isinstance(valor, str) else valor
