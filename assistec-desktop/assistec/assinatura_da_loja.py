"""A licença desta instalação: onde ela mora e o que ela libera.

Faz a ponte entre :mod:`assistec.licenca`, que só sabe conferir assinatura, e o
banco da loja, que é onde o texto fica guardado. Guardado no banco, e não num
arquivo ao lado: assim a licença viaja junto na cópia de segurança, e restaurar
o backup num computador novo não deixa a loja trancada.
"""

from __future__ import annotations

from datetime import date

from . import licenca as regras_de_licenca
from . import maquina
from .banco import pasta_de_dados
from .repositorio import Repositorio

#: Onde o texto assinado fica no banco da loja.
CHAVE_LICENCA = "licenca"

#: A data da primeira abertura, que dá início ao prazo de avaliação. Gravada
#: uma vez e nunca mais: se fosse recalculada, apagar um arquivo renovaria a
#: avaliação para sempre.
CHAVE_PRIMEIRO_USO = "primeiro_uso"


def impressao_desta_maquina() -> str:
    return maquina.impressao(pasta_de_dados())


def registrar_primeiro_uso(repo: Repositorio, hoje: date | None = None) -> date:
    """A data em que este banco foi aberto pela primeira vez."""
    guardado = repo.ler_config(CHAVE_PRIMEIRO_USO, "")
    if guardado:
        try:
            return date.fromisoformat(guardado)
        except ValueError:
            pass

    primeiro = hoje or date.today()
    repo.gravar_config(CHAVE_PRIMEIRO_USO, primeiro.isoformat())
    return primeiro


def texto_da_licenca(repo: Repositorio) -> str:
    return repo.ler_config(CHAVE_LICENCA, "")


def situacao(repo: Repositorio, hoje: date | None = None) -> regras_de_licenca.Estado:
    """O estado do direito de uso desta instalação, agora."""
    guardado = repo.ler_config(CHAVE_PRIMEIRO_USO, "")
    try:
        primeiro = date.fromisoformat(guardado) if guardado else None
    except ValueError:
        primeiro = None

    return regras_de_licenca.avaliar(
        texto_da_licenca(repo),
        primeiro,
        hoje,
        impressao=impressao_desta_maquina(),
    )


def guardar(repo: Repositorio, texto: str, hoje: date | None = None) -> regras_de_licenca.Estado:
    """Confere e guarda a licença informada pela loja.

    Levanta :class:`assistec.licenca.ErroDeLicenca` sem gravar nada quando o
    texto não confere — guardar uma licença inválida só adiaria a descoberta
    para a próxima abertura.

    ``hoje`` existe pela mesma razão que em :func:`situacao`: sem ele, um teste
    de prazo depende do calendário real e passa a falhar sozinho meses depois.
    """
    limpo = (texto or "").strip()
    if not limpo:
        raise regras_de_licenca.ErroDeLicenca("Cole a licença que o fornecedor enviou.")

    conteudo = regras_de_licenca.ler(limpo)

    minha = impressao_desta_maquina()
    if conteudo.maquinas and minha not in conteudo.maquinas:
        raise regras_de_licenca.ErroDeLicenca(
            "Esta licença foi emitida para outro computador.\n\n"
            f"A impressão deste aqui é {minha}. Informe-a ao fornecedor."
        )

    repo.gravar_config(CHAVE_LICENCA, limpo)
    return situacao(repo, hoje)


def apagar(repo: Repositorio) -> None:
    """Tira a licença guardada — usado ao trocar por outra que não confere."""
    repo.gravar_config(CHAVE_LICENCA, "")


__all__ = [
    "CHAVE_LICENCA",
    "CHAVE_PRIMEIRO_USO",
    "apagar",
    "guardar",
    "impressao_desta_maquina",
    "registrar_primeiro_uso",
    "situacao",
    "texto_da_licenca",
]
