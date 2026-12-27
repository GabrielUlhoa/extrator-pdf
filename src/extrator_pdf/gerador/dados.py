"""Dados fictícios e reproduzíveis para os documentos sintéticos."""

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..modelos import Documento, FormaPagamento, Item, TipoDocumento
from ..normalizacao import completar_cnpj

MARCAS = [
    "Aurora Boreal",
    "Pedra Lascada",
    "Rio Sereno",
    "Vento Norte",
    "Lua de Papel",
    "Folha Dourada",
    "Mar Aberto",
    "Trilha Verde",
    "Ponto Cardeal",
    "Casa Violeta",
    "Nuvem Alta",
    "Raiz Forte",
    "Farol Antigo",
    "Areia Clara",
]
RAMOS = {
    TipoDocumento.NOTA_FISCAL: ["Papelaria", "Ferragens", "Utilidades", "Informática"],
    TipoDocumento.NOTA_SERVICO: ["Consultoria", "Manutenção", "Design", "Engenharia"],
    TipoDocumento.RECIBO: ["Mercearia", "Padaria", "Café", "Empório"],
    TipoDocumento.COMPROVANTE: ["Locações", "Eventos", "Transportes", "Treinamentos"],
}
SUFIXOS = ["Ltda", "ME", "EIRELI", "S.A."]
PRODUTOS = {
    TipoDocumento.NOTA_FISCAL: [
        "Caderno universitário 200 folhas",
        "Parafuso sextavado M8",
        "Cabo de rede 5 m",
        "Caixa organizadora 20 L",
        "Lâmpada LED 9 W",
        "Teclado sem fio",
        "Fita isolante 20 m",
        "Resma de papel A4",
        "Suporte para monitor",
        "Chave de fenda 1/4",
        "Mouse óptico",
    ],
    TipoDocumento.NOTA_SERVICO: [
        "Diagnóstico de processos",
        "Manutenção preventiva",
        "Criação de identidade visual",
        "Laudo técnico",
        "Configuração de servidor",
        "Treinamento da equipe",
        "Revisão de projeto elétrico",
        "Hora técnica presencial",
    ],
    TipoDocumento.RECIBO: [
        "Café coado 200 ml",
        "Pão de queijo",
        "Bolo de fubá fatia",
        "Suco de laranja",
        "Queijo minas 500 g",
        "Mel silvestre 300 g",
        "Biscoito de polvilho",
        "Água sem gás",
    ],
    TipoDocumento.COMPROVANTE: [
        "Locação de projetor",
        "Diária de van",
        "Inscrição em oficina",
        "Aluguel de tenda",
        "Frete urbano",
        "Kit de sonorização",
        "Taxa de montagem",
        "Locação de cadeiras",
    ],
}
ROTULOS_PAGAMENTO = {
    FormaPagamento.PIX: "PIX",
    FormaPagamento.BOLETO: "Boleto bancário",
    FormaPagamento.CREDITO: "Cartão de crédito",
    FormaPagamento.DEBITO: "Cartão de débito",
    FormaPagamento.DINHEIRO: "Dinheiro",
    FormaPagamento.TRANSFERENCIA: "Transferência bancária",
}


@dataclass
class DadosDocumento:
    """Tudo que um layout pode desenhar. `gabarito` é a resposta certa; o resto é contexto."""

    gabarito: Documento
    cliente_nome: str
    cliente_cnpj: str
    vencimento: date
    endereco: str
    telefone: str
    rng: random.Random = field(repr=False)

    @property
    def pagamento(self) -> str:
        return ROTULOS_PAGAMENTO[self.gabarito.forma_pagamento]


def moeda(valor: Decimal) -> str:
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _cnpj(rng: random.Random) -> str:
    # Raiz 99.9xx e filial 9xxx: faixa sem uso conhecido, para não coincidir com empresa real.
    if rng.random() < 0.15:
        raiz = "9Z" + "".join(rng.choice("ACEFHJKMNPRTUVWXY0123456789") for _ in range(6))
    else:
        raiz = f"999{rng.randrange(100_000):05d}"
    return completar_cnpj(f"{raiz}9{rng.randrange(1000):03d}")


def gerar_dados(tipo: TipoDocumento, rng: random.Random) -> DadosDocumento:
    itens = []
    for descricao in rng.sample(PRODUTOS[tipo], rng.randint(1, 6)):
        quantidade = Decimal(rng.choice([1, 1, 2, 3, 4, 5, 10, 12]))
        teto = 180_000 if tipo is TipoDocumento.NOTA_SERVICO else 25_000
        unitario = Decimal(rng.randrange(150, teto)) / 100
        itens.append(
            Item(
                descricao=descricao,
                quantidade=quantidade,
                valor_unitario=unitario,
                valor_total=quantidade * unitario,
            )
        )
    marca, outra = rng.sample(MARCAS, 2)
    emissao = date(2025, 1, 2) + timedelta(days=rng.randrange(660))
    gabarito = Documento(
        tipo=tipo,
        numero=f"{rng.randrange(100, 999_999):06d}",
        data_emissao=emissao,
        emissor_nome=f"{rng.choice(RAMOS[tipo])} {marca} {rng.choice(SUFIXOS)}",
        emissor_cnpj=_cnpj(rng),
        itens=itens,
        valor_total=sum(i.valor_total for i in itens),
        forma_pagamento=rng.choice(list(FormaPagamento)),
    )
    return DadosDocumento(
        gabarito=gabarito,
        cliente_nome=f"Comercial {outra} Ltda",
        cliente_cnpj=_cnpj(rng),
        vencimento=emissao + timedelta(days=rng.choice([10, 15, 30])),
        endereco=f"Rua Imaginária, {rng.randint(1, 999)} - Cidade Exemplo/XX",
        telefone=f"(00) 0000-{rng.randrange(10_000):04d}",
        rng=rng,
    )
