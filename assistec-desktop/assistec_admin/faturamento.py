"""As parcelas da assinatura: gerar, conferir e somar.

O mês é a unidade. Cada cliente ativo tem no máximo uma parcela por
competência — o banco garante isso com um índice único, e este módulo garante
que gerar duas vezes o mesmo mês não crie a segunda.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from .dominio import Assinatura, Cobranca, SituacaoCliente, SituacaoCobranca
from .emissor import somar_meses
from .repositorio import Repositorio


def competencia_de(quando: date) -> str:
    """A competência no formato AAAA-MM."""
    return f"{quando.year:04d}-{quando.month:02d}"


def primeiro_dia(competencia: str) -> date:
    ano, mes = competencia.split("-")
    return date(int(ano), int(mes), 1)


def vencimento_em(assinatura: Assinatura, competencia: str) -> date:
    """O dia do vencimento dentro da competência, sem estourar o mês.

    Vencimento no dia 31 em fevereiro cai no dia 28 — e não no dia 3 de março,
    que empurraria a cobrança para a competência seguinte.
    """
    base = primeiro_dia(competencia)
    ultimo = monthrange(base.year, base.month)[1]
    return date(base.year, base.month, min(max(1, assinatura.dia_vencimento), ultimo))


def competencias_do_periodo(assinatura: Assinatura, competencia: str) -> list[str]:
    """As competências cobertas por um pagamento.

    Um contrato anual gera uma parcela por ano, e não doze: o que se cobra é o
    combinado. Esta função existe para o relatório saber quantos meses aquela
    parcela cobre.
    """
    inicio = primeiro_dia(competencia)
    return [
        competencia_de(somar_meses(inicio, passo))
        for passo in range(assinatura.periodicidade.meses)
    ]


def gerar_do_mes(
    repo: Repositorio,
    referencia: date | None = None,
    somente_cliente: int | None = None,
) -> list[Cobranca]:
    """Cria as parcelas do mês para quem tem assinatura ativa.

    Devolve só as que foram criadas agora. Quem já tinha a parcela do mês fica
    de fora — rodar duas vezes no mesmo mês não cobra duas.
    """
    referencia = referencia or date.today()
    competencia = competencia_de(referencia)

    criadas: list[Cobranca] = []
    for cliente in repo.listar_clientes():
        if somente_cliente is not None and cliente.id != somente_cliente:
            continue
        if cliente.situacao is not SituacaoCliente.ATIVO:
            continue

        assinatura = repo.assinatura_do_cliente(cliente.id or 0)
        if assinatura is None or not assinatura.ativa or assinatura.valor <= 0:
            continue

        # Contrato de três, seis ou doze meses só gera parcela no mês em que
        # o período recomeça — contado a partir do início do contrato.
        if not _mes_de_cobranca(assinatura, referencia):
            continue

        if repo.cobranca_da_competencia(cliente.id or 0, competencia) is not None:
            continue

        criadas.append(
            repo.salvar_cobranca(
                Cobranca(
                    cliente_id=cliente.id or 0,
                    competencia=competencia,
                    valor=assinatura.valor,
                    vencimento=vencimento_em(assinatura, competencia),
                )
            )
        )

    return criadas


def _mes_de_cobranca(assinatura: Assinatura, referencia: date) -> bool:
    """Se este mês é um mês de cobrança para esta periodicidade."""
    meses = assinatura.periodicidade.meses
    if meses <= 1:
        return True

    decorridos = (referencia.year - assinatura.inicio.year) * 12 + (
        referencia.month - assinatura.inicio.month
    )
    return decorridos >= 0 and decorridos % meses == 0


def marcar_paga(
    repo: Repositorio,
    cobranca: Cobranca,
    quando: date | None = None,
    forma: str = "",
) -> Cobranca:
    cobranca.pago_em = quando or date.today()
    cobranca.situacao = SituacaoCobranca.PAGA
    if forma:
        cobranca.forma = forma
    return repo.salvar_cobranca(cobranca)


def reabrir(repo: Repositorio, cobranca: Cobranca) -> Cobranca:
    cobranca.pago_em = None
    cobranca.situacao = SituacaoCobranca.ABERTA
    return repo.salvar_cobranca(cobranca)


@dataclass(slots=True)
class Resumo:
    """O quadro do mês, em centavos."""

    a_receber: int = 0
    recebido: int = 0
    vencido: int = 0
    clientes_ativos: int = 0
    parcelas_vencidas: int = 0
    #: Soma do valor mensal de todos os contratos ativos — a receita que se
    #: repete, que é o número que importa em assinatura.
    recorrente: int = 0


def resumo(repo: Repositorio, referencia: date | None = None) -> Resumo:
    """Os números do painel, para uma competência."""
    referencia = referencia or date.today()
    competencia = competencia_de(referencia)

    quadro = Resumo()

    for cliente in repo.listar_clientes():
        assinatura = repo.assinatura_do_cliente(cliente.id or 0)
        if cliente.situacao is SituacaoCliente.ATIVO:
            quadro.clientes_ativos += 1
            if assinatura is not None and assinatura.ativa:
                quadro.recorrente += assinatura.valor_mensal

    for cobranca in repo.listar_cobrancas():
        if cobranca.competencia == competencia:
            if cobranca.paga:
                quadro.recebido += cobranca.valor
            elif cobranca.situacao is SituacaoCobranca.ABERTA:
                quadro.a_receber += cobranca.valor

        if cobranca.vencida(referencia):
            quadro.vencido += cobranca.valor
            quadro.parcelas_vencidas += 1

    return quadro


__all__ = [
    "Resumo",
    "competencia_de",
    "competencias_do_periodo",
    "gerar_do_mes",
    "marcar_paga",
    "primeiro_dia",
    "reabrir",
    "resumo",
    "vencimento_em",
]
