"""Ferramentas do ramo de celular: avaliar um usado, conferir IMEI, taxa de cartão.

São contas que a loja hoje faz de cabeça ou na calculadora do balcão, e que
mudam de resposta conforme quem está atendendo. Aqui viram regra escrita, igual
para todo mundo, e o resultado fica registrado na compra do aparelho.

Nada aqui depende de internet: a checagem de IMEI é a validação do próprio
número (dígito verificador), não a consulta de bloqueio na operadora.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Grau(Enum):
    """Classificação do seminovo, como o mercado brasileiro usa.

    O grau é o que sustenta o preço na hora da revenda: sem um critério
    escrito, o mesmo aparelho vale uma coisa para cada atendente.
    """

    A = "A"
    B = "B"
    C = "C"
    D = "D"

    @property
    def rotulo(self) -> str:
        return ROTULO_GRAU[self]

    @property
    def descricao(self) -> str:
        return DESCRICAO_GRAU[self]

    @property
    def percentual_do_novo(self) -> int:
        """Quanto o aparelho vale, em % do preço de um novo do mesmo modelo."""
        return PERCENTUAL_DO_GRAU[self]


ROTULO_GRAU: dict[Grau, str] = {
    Grau.A: "Grau A — como novo",
    Grau.B: "Grau B — marcas leves",
    Grau.C: "Grau C — uso intenso",
    Grau.D: "Grau D — para peças",
}

DESCRICAO_GRAU: dict[Grau, str] = {
    Grau.A: "Sem risco visível, tela sem marca, bateria boa e tudo funcionando.",
    Grau.B: "Pequenos sinais de uso — riscos leves na tela ou na carcaça —, sem falha.",
    Grau.C: "Marcas evidentes, amassados ou bateria gasta. Funciona, mas aparenta o uso.",
    Grau.D: "Com defeito que impede o uso normal. Vale pelas peças aproveitáveis.",
}

#: Ponto de partida da avaliação, sobre o preço de um aparelho novo. A loja
#: ajusta o valor final; isto evita começar do zero a cada atendimento.
PERCENTUAL_DO_GRAU: dict[Grau, int] = {
    Grau.A: 70,
    Grau.B: 58,
    Grau.C: 42,
    Grau.D: 18,
}


class Criterio(Enum):
    """Os pontos conferidos em um aparelho usado, na ordem da bancada."""

    TELA = "TELA"
    CARCACA = "CARCACA"
    BATERIA = "BATERIA"
    CAMERA = "CAMERA"
    CONECTIVIDADE = "CONECTIVIDADE"
    BIOMETRIA = "BIOMETRIA"
    ORIGINALIDADE = "ORIGINALIDADE"

    @property
    def rotulo(self) -> str:
        return ROTULO_CRITERIO[self]

    @property
    def pergunta(self) -> str:
        return PERGUNTA_CRITERIO[self]


ROTULO_CRITERIO: dict[Criterio, str] = {
    Criterio.TELA: "Tela",
    Criterio.CARCACA: "Carcaça e tampa",
    Criterio.BATERIA: "Bateria",
    Criterio.CAMERA: "Câmeras",
    Criterio.CONECTIVIDADE: "Conectividade",
    Criterio.BIOMETRIA: "Biometria e sensores",
    Criterio.ORIGINALIDADE: "Peças originais",
}

PERGUNTA_CRITERIO: dict[Criterio, str] = {
    Criterio.TELA: "Risco, mancha, pixel queimado ou trinco?",
    Criterio.CARCACA: "Amassado, tampa solta ou vidro traseiro trincado?",
    Criterio.BATERIA: "Segura o dia? Confira a saúde no próprio aparelho.",
    Criterio.CAMERA: "Todas as lentes focam e sem mancha nas fotos?",
    Criterio.CONECTIVIDADE: "Chip, Wi-Fi, Bluetooth e carga funcionando?",
    Criterio.BIOMETRIA: "Digital ou reconhecimento facial respondem?",
    Criterio.ORIGINALIDADE: "Já abriu? Tela ou bateria trocadas por paralela?",
}


class Estado(Enum):
    """Resposta dada a cada critério, com o peso que ela tira do valor."""

    PERFEITO = "PERFEITO"
    LEVE = "LEVE"
    RUIM = "RUIM"
    NAO_FUNCIONA = "NAO_FUNCIONA"

    @property
    def rotulo(self) -> str:
        return {
            Estado.PERFEITO: "Perfeito",
            Estado.LEVE: "Marca leve",
            Estado.RUIM: "Ruim",
            Estado.NAO_FUNCIONA: "Não funciona",
        }[self]

    @property
    def desconto(self) -> int:
        """Pontos percentuais tirados do valor por este estado."""
        return {Estado.PERFEITO: 0, Estado.LEVE: 4, Estado.RUIM: 12, Estado.NAO_FUNCIONA: 25}[self]


#: Alguns critérios pesam mais: tela quebrada custa muito mais que uma câmera
#: com mancha, e aparelho aberto perde valor de revenda independentemente do
#: resto.
PESO_CRITERIO: dict[Criterio, float] = {
    Criterio.TELA: 1.6,
    Criterio.CARCACA: 0.8,
    Criterio.BATERIA: 1.2,
    Criterio.CAMERA: 0.9,
    Criterio.CONECTIVIDADE: 1.4,
    Criterio.BIOMETRIA: 0.7,
    Criterio.ORIGINALIDADE: 1.3,
}

#: Abaixo disto a bateria precisa de troca — o custo entra na conta.
SAUDE_MINIMA = 80

#: O que a loja normalmente cobra para trocar a bateria de um celular comum.
#: Só um ponto de partida: a tela deixa ajustar.
CUSTO_DA_BATERIA = 12000

#: O que agrega quando o cliente traz tudo.
BONUS_CAIXA = 3
BONUS_NOTA = 2
BONUS_ACESSORIOS = 2


@dataclass(slots=True)
class Avaliacao:
    """Uma avaliação de aparelho usado, do jeito que é feita no balcão."""

    modelo: str = ""
    imei: str = ""
    preco_do_novo: int = 0
    saude_bateria: int = 100
    respostas: dict[Criterio, Estado] = field(default_factory=dict)
    tem_caixa: bool = False
    tem_nota: bool = False
    tem_acessorios: bool = False
    custo_de_reparo: int = 0
    observacoes: str = ""

    # ------------------------------------------------------------ resultado

    @property
    def grau(self) -> Grau:
        """O grau sai das respostas, não da impressão de quem atende."""
        estados = list(self.respostas.values())

        if any(e is Estado.NAO_FUNCIONA for e in estados):
            # Um item morto já derruba para peças, salvo se for só estética.
            criticos = {Criterio.TELA, Criterio.CONECTIVIDADE, Criterio.ORIGINALIDADE}
            if any(self.respostas.get(c) is Estado.NAO_FUNCIONA for c in criticos):
                return Grau.D
            return Grau.C

        ruins = sum(1 for e in estados if e is Estado.RUIM)
        leves = sum(1 for e in estados if e is Estado.LEVE)

        if ruins >= 2 or self.saude_bateria < 70:
            return Grau.C
        if ruins == 1 or leves >= 2 or self.saude_bateria < SAUDE_MINIMA:
            return Grau.B
        if leves == 1:
            return Grau.B
        return Grau.A

    @property
    def percentual(self) -> float:
        """Percentual do preço de um novo que este aparelho ainda vale."""
        percentual = float(self.grau.percentual_do_novo)

        for criterio, estado in self.respostas.items():
            percentual -= estado.desconto * PESO_CRITERIO.get(criterio, 1.0)

        if self.tem_caixa:
            percentual += BONUS_CAIXA
        if self.tem_nota:
            percentual += BONUS_NOTA
        if self.tem_acessorios:
            percentual += BONUS_ACESSORIOS

        # A bateria gasta cobra o próprio conserto, sem dobrar o desconto do
        # critério: aqui entra só o quanto falta para a saúde mínima.
        if self.saude_bateria < SAUDE_MINIMA:
            percentual -= (SAUDE_MINIMA - self.saude_bateria) * 0.25

        return round(max(0.0, min(percentual, 95.0)), 1)

    @property
    def valor_de_revenda(self) -> int:
        """Por quanto a loja consegue revender depois de recondicionar."""
        return max(0, round(self.preco_do_novo * self.percentual / 100))

    @property
    def custo_para_revender(self) -> int:
        """O que ainda será gasto para o aparelho ir para a vitrine."""
        custo = self.custo_de_reparo
        if self.saude_bateria < SAUDE_MINIMA:
            custo += CUSTO_DA_BATERIA
        return custo

    def valor_de_compra(self, margem: int = 25) -> int:
        """Quanto oferecer ao cliente para ainda sobrar ``margem`` por cento.

        A conta é a que a loja faz de cabeça: do preço de revenda tira-se o que
        será gasto para recondicionar e a margem que se quer ter.
        """
        liquido = self.valor_de_revenda - self.custo_para_revender
        return max(0, round(liquido * (100 - margem) / 100))

    @property
    def respondida(self) -> bool:
        return len(self.respostas) == len(Criterio)

    def resumo(self) -> list[str]:
        """Frases prontas para o cliente entender de onde saiu o valor."""
        linhas = [f"{self.grau.rotulo}: {self.grau.descricao}"]

        for criterio, estado in self.respostas.items():
            if estado is not Estado.PERFEITO:
                linhas.append(f"{criterio.rotulo}: {estado.rotulo.lower()}.")

        if self.saude_bateria < SAUDE_MINIMA:
            linhas.append(
                f"Bateria em {self.saude_bateria}% de saúde — abaixo de {SAUDE_MINIMA}%, "
                "precisa de troca antes da revenda."
            )

        extras = [
            nome
            for nome, tem in (
                ("caixa", self.tem_caixa),
                ("nota fiscal", self.tem_nota),
                ("acessórios", self.tem_acessorios),
            )
            if tem
        ]
        if extras:
            linhas.append("Acompanha " + ", ".join(extras) + ".")

        return linhas


# ------------------------------------------------------------------- IMEI


def imei_valido(numero: str) -> bool:
    """Confere o dígito verificador do IMEI (algoritmo de Luhn).

    Não diz se o aparelho é roubado — isso exige consulta à operadora, que
    precisa de internet. O que esta checagem pega é o erro de digitação, que é
    o problema do dia a dia: um número trocado torna o cadastro inútil.
    """
    digitos = [c for c in numero.strip() if c.isdigit()]
    if len(digitos) != 15 or len(digitos) != len(numero.strip()):
        return False

    soma = 0
    for posicao, caractere in enumerate(reversed(digitos)):
        valor = int(caractere)
        if posicao % 2 == 1:
            valor *= 2
            if valor > 9:
                valor -= 9
        soma += valor

    return soma % 10 == 0


def explicar_imei(numero: str) -> str:
    """Mensagem para a tela quando o número não passa na conferência."""
    limpo = numero.strip()
    if not limpo:
        return "Informe o IMEI."
    if not limpo.isdigit():
        return "O IMEI tem apenas números — 15 dígitos, sem espaço nem traço."
    if len(limpo) != 15:
        return f"O IMEI tem 15 dígitos; este tem {len(limpo)}."
    return (
        "Este número não passa na conferência do dígito verificador. "
        "Quase sempre é erro de digitação — confira em *#06# no aparelho."
    )


# --------------------------------------------------------- taxa de cartão


#: Taxas típicas da maquininha, em percentual. Cada loja negocia as suas; estes
#: valores são só o ponto de partida da tela.
TAXAS_PADRAO: dict[str, float] = {
    "Débito": 1.99,
    "Crédito à vista": 3.49,
    "Crédito 2x a 6x": 4.99,
    "Crédito 7x a 12x": 6.49,
    "Pix": 0.0,
}


@dataclass(slots=True)
class Taxa:
    """O que sobra de uma venda depois da maquininha."""

    valor: int = 0
    percentual: float = 0.0
    #: Alguns adquirentes cobram um fixo por transação, além do percentual.
    fixo: int = 0

    @property
    def custo(self) -> int:
        return round(self.valor * self.percentual / 100) + self.fixo

    @property
    def liquido(self) -> int:
        return self.valor - self.custo

    def preco_para_receber(self, desejado: int) -> int:
        """Quanto cobrar para receber ``desejado`` limpo, já com a taxa dentro.

        Repassar a taxa somando o percentual em cima do preço erra para menos:
        a taxa incide sobre o total cobrado, não sobre o valor original.
        """
        if self.percentual >= 100:
            return 0
        return max(0, round((desejado + self.fixo) * 100 / (100 - self.percentual)))
