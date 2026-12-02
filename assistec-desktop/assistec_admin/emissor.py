"""Emissão de licenças a partir do que a loja contratou.

A licença é o documento; a assinatura comercial é o combinado. Este módulo faz
a ponte entre os dois: pega o plano, a periodicidade e a tolerância que estão
no contrato e produz o texto assinado que a loja instala.

A regra que vale a pena guardar: **renovar continua de onde a anterior parou**,
e não de hoje. Uma loja que paga com três dias de atraso não pode ganhar três
dias de brinde a cada mês — em um ano isso vira mais de um mês de graça.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from assistec.licenca import Licenca, emitir

from .dominio import Assinatura, Cliente, LicencaEmitida
from .repositorio import Repositorio


def somar_meses(inicio: date, meses: int) -> date:
    """A mesma data, ``meses`` à frente, encolhendo o dia quando não existir.

    31 de janeiro mais um mês é 28 de fevereiro — e não 3 de março, que é o que
    somar 31 dias daria.
    """
    total = inicio.month - 1 + meses
    ano = inicio.year + total // 12
    mes = total % 12 + 1
    dia = min(inicio.day, monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def fim_do_periodo(assinatura: Assinatura, comeco: date) -> date:
    """O último dia coberto por um período pago a partir de ``comeco``.

    O período vai até a véspera da data equivalente do mês seguinte: pagando
    dia 10, a licença vale até o dia 9 do mês que vem. Sem o menos um, a loja
    teria dois dias válidos toda virada de período.
    """
    return somar_meses(comeco, assinatura.periodicidade.meses) - timedelta(days=1)


def montar(
    cliente: Cliente,
    assinatura: Assinatura,
    vale_ate: date,
    maquinas: list[str] | None = None,
    observacao: str = "",
    hoje: date | None = None,
) -> Licenca:
    """O conteúdo da licença, ainda sem assinatura."""
    return Licenca(
        loja=cliente.codigo,
        nome=cliente.rotulo,
        documento=cliente.documento,
        plano=assinatura.plano,
        emitida_em=hoje or date.today(),
        vale_ate=vale_ate,
        tolerancia=assinatura.tolerancia_dias,
        maquinas=list(maquinas or []),
        observacao=observacao,
    )


def proximo_vencimento(
    repo: Repositorio,
    cliente: Cliente,
    assinatura: Assinatura,
    hoje: date | None = None,
) -> date:
    """Até quando a próxima licença deve valer.

    Continua de onde a anterior parou enquanto ela estiver dentro da própria
    tolerância — quem paga com três dias de atraso não pode ganhar três dias
    de brinde, que em um ano viram mais de um mês de graça.

    Passada a tolerância, recomeça de hoje: cobrar retroativo por um período
    em que ninguém usou o sistema não interessa a ninguém.
    """
    hoje = hoje or date.today()
    vigente = repo.licenca_vigente(cliente.id or 0)

    comeco = hoje
    if vigente is not None:
        limite = vigente.vale_ate + timedelta(days=max(0, vigente.tolerancia))
        if hoje <= limite:
            comeco = vigente.vale_ate + timedelta(days=1)

    return fim_do_periodo(assinatura, comeco)


def emitir_para(
    repo: Repositorio,
    cliente: Cliente,
    assinatura: Assinatura,
    semente: bytes,
    vale_ate: date | None = None,
    maquinas: list[str] | None = None,
    observacao: str = "",
    hoje: date | None = None,
) -> LicencaEmitida:
    """Assina, guarda e devolve a licença pronta para entregar."""
    hoje = hoje or date.today()
    ate = vale_ate or proximo_vencimento(repo, cliente, assinatura, hoje)

    conteudo = montar(cliente, assinatura, ate, maquinas, observacao, hoje)
    texto = emitir(conteudo, semente)

    return repo.salvar_licenca(
        LicencaEmitida(
            cliente_id=cliente.id or 0,
            plano=assinatura.plano,
            emitida_em=hoje,
            vale_ate=ate,
            tolerancia=assinatura.tolerancia_dias,
            maquinas=list(maquinas or []),
            texto=texto,
            observacao=observacao,
        )
    )


def emitir_avaliacao(
    repo: Repositorio,
    cliente: Cliente,
    assinatura: Assinatura,
    semente: bytes,
    dias: int = 30,
    hoje: date | None = None,
) -> LicencaEmitida:
    """Uma licença curta, para a loja testar antes de fechar.

    Não passa por :func:`proximo_vencimento` de propósito: teste conta de hoje,
    sempre, mesmo que a loja já tenha testado antes.
    """
    hoje = hoje or date.today()
    return emitir_para(
        repo,
        cliente,
        assinatura,
        semente,
        vale_ate=hoje + timedelta(days=dias),
        observacao=f"Avaliação de {dias} dias",
        hoje=hoje,
    )


__all__ = [
    "emitir_avaliacao",
    "emitir_para",
    "fim_do_periodo",
    "montar",
    "proximo_vencimento",
    "somar_meses",
]
