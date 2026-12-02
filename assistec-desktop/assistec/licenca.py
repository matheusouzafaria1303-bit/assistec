"""A licença de uso do sistema, conferida sem depender de internet.

O AssisTec é vendido para lojas e roda no computador delas, muitas vezes numa
bancada sem rede confiável. Por isso a licença é um **documento assinado**, e
não uma consulta a um servidor: o vendedor emite, entrega, e o sistema da loja
confere sozinho com a chave pública que carrega embutida. Sem a chave privada
não há como fabricar uma licença — e a chave privada nunca sai do sistema de
administração.

O formato é uma linha só, para caber num e-mail ou num WhatsApp::

    AT1.<dados em base64url>.<assinatura em base64url>

Os dados são um JSON com chaves ordenadas: assinar depende de os bytes serem
sempre os mesmos, e a ordem das chaves de um dicionário não é garantia de nada.

**O que acontece quando vence.** A licença vencida põe o sistema em somente
leitura: a loja consulta tudo, imprime tudo, exporta tudo, e não cria nada
novo. Trancar os dados de uma loja por causa de uma mensalidade em atraso
seria, além de hostil, um risco para ela e para quem vendeu o sistema.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

from . import ed25519

#: Marca da versão do formato. Se um dia o conteúdo mudar de forma
#: incompatível, o prefixo vira AT2 e o sistema antigo recusa em vez de
#: interpretar errado.
PREFIXO = "AT1"

#: Dias de uso antes de a loja precisar de licença. É o tempo de instalar,
#: cadastrar os produtos e ver o sistema rodando de verdade.
DIAS_DE_AVALIACAO = 15

#: Tolerância padrão depois do vencimento, quando a licença não diz outra.
#: Existe porque pagamento atrasa, banco cai, e ninguém deve descobrir isso
#: com a loja cheia.
TOLERANCIA_PADRAO = 7

#: A chave pública de quem emite as licenças, em hexadecimal.
#:
#: **Vazia de propósito neste código.** Sem ela não existe autoridade que
#: licencie coisa alguma, e o sistema abre livre: quem baixou o projeto usa
#: tudo, sem prazo. É a única resposta honesta para um código aberto — pedir
#: licença a um fornecedor que não existe deixaria o programa inútil em quinze
#: dias.
#:
#: Quem vende o AssisTec gera o próprio par em Administração → Configurações e
#: cola aqui a metade pública **antes** de gerar o executável que entrega às
#: lojas. A partir daí o sistema passa a exigir licença assinada por essa
#: chave, e só por ela.
#:
#: Trocar a chave depois invalida todas as licenças já emitidas: cada
#: executável confere contra a chave com que foi publicado.
CHAVE_PUBLICA = ""


class Plano(Enum):
    """O que a loja contratou.

    Como os demais enums do sistema, não herda ``str``: o valor vai para o
    JSON da licença por ``.value``, explicitamente.
    """

    BASICO = "BASICO"
    COMPLETO = "COMPLETO"

    @property
    def rotulo(self) -> str:
        return ROTULO_PLANO[self]

    @property
    def recursos(self) -> frozenset[Recurso]:
        return RECURSOS_DO_PLANO[self]


class Recurso(Enum):
    """As partes do sistema que o plano pode abrir ou fechar.

    Só entra aqui o que faz sentido vender separado. O núcleo — ordens,
    balcão, estoque, caixa, clientes — não é recurso: é o sistema.
    """

    NOTAS = "NOTAS"
    CONTRATOS = "CONTRATOS"
    ORCAMENTOS = "ORCAMENTOS"
    APLICATIVO_TECNICO = "APLICATIVO_TECNICO"
    RELATORIOS = "RELATORIOS"

    @property
    def rotulo(self) -> str:
        return ROTULO_RECURSO[self]


ROTULO_PLANO: dict[Plano, str] = {
    Plano.BASICO: "Básico",
    Plano.COMPLETO: "Completo",
}

ROTULO_RECURSO: dict[Recurso, str] = {
    Recurso.NOTAS: "Notas fiscais",
    Recurso.CONTRATOS: "Contratos",
    Recurso.ORCAMENTOS: "Orçamentos",
    Recurso.APLICATIVO_TECNICO: "Aplicativo do técnico",
    Recurso.RELATORIOS: "Relatórios",
}

RECURSOS_DO_PLANO: dict[Plano, frozenset[Recurso]] = {
    Plano.BASICO: frozenset({Recurso.ORCAMENTOS, Recurso.RELATORIOS}),
    Plano.COMPLETO: frozenset(Recurso),
}


class Situacao(Enum):
    """Em que pé está o direito de uso, hoje."""

    #: Não há emissor publicado neste programa, então não há o que licenciar.
    LIVRE = "LIVRE"
    AVALIACAO = "AVALIACAO"
    ATIVA = "ATIVA"
    TOLERANCIA = "TOLERANCIA"
    VENCIDA = "VENCIDA"
    INVALIDA = "INVALIDA"
    SEM_LICENCA = "SEM_LICENCA"

    @property
    def rotulo(self) -> str:
        return ROTULO_SITUACAO[self]

    @property
    def pode_gravar(self) -> bool:
        """Se o sistema aceita criar e alterar registros.

        Consultar, imprimir e exportar valem sempre — inclusive vencida.
        """
        return self in LIBERADAS


ROTULO_SITUACAO: dict[Situacao, str] = {
    Situacao.LIVRE: "Livre",
    Situacao.AVALIACAO: "Em avaliação",
    Situacao.ATIVA: "Ativa",
    Situacao.TOLERANCIA: "Vencida, dentro da tolerância",
    Situacao.VENCIDA: "Vencida",
    Situacao.INVALIDA: "Licença inválida",
    Situacao.SEM_LICENCA: "Sem licença",
}

LIBERADAS = frozenset({Situacao.LIVRE, Situacao.AVALIACAO, Situacao.ATIVA, Situacao.TOLERANCIA})


class ErroDeLicenca(ValueError):
    """A licença não pôde ser lida ou não confere."""


@dataclass(slots=True)
class Licenca:
    """O conteúdo assinado, já conferido."""

    loja: str
    nome: str
    documento: str = ""
    plano: Plano = Plano.COMPLETO
    emitida_em: date = field(default_factory=date.today)
    vale_ate: date = field(default_factory=date.today)
    tolerancia: int = TOLERANCIA_PADRAO
    #: Impressões de máquina autorizadas. Vazio = sem trava, que é o padrão:
    #: prender a licença ao computador só compensa quando há motivo, e o
    #: estrago de travar a loja indevidamente é maior que o da cópia.
    maquinas: list[str] = field(default_factory=list)
    observacao: str = ""

    @property
    def recursos(self) -> frozenset[Recurso]:
        return self.plano.recursos

    @property
    def ultimo_dia(self) -> date:
        """O último dia em que o sistema ainda grava, contada a tolerância."""
        return self.vale_ate + timedelta(days=max(0, self.tolerancia))

    def dados(self) -> dict:
        """O dicionário que vai assinado. A ordem é fixada na serialização."""
        return {
            "documento": self.documento,
            "emitida_em": self.emitida_em.isoformat(),
            "loja": self.loja,
            "maquinas": list(self.maquinas),
            "nome": self.nome,
            "observacao": self.observacao,
            "plano": self.plano.value,
            "tolerancia": int(self.tolerancia),
            "vale_ate": self.vale_ate.isoformat(),
        }


@dataclass(slots=True)
class Estado:
    """A resposta que o sistema usa para decidir o que liberar."""

    situacao: Situacao
    licenca: Licenca | None = None
    #: Dias que ainda faltam para o fim do direito de gravar. Negativo depois.
    dias_restantes: int = 0
    motivo: str = ""

    @property
    def pode_gravar(self) -> bool:
        return self.situacao.pode_gravar

    def tem(self, recurso: Recurso) -> bool:
        """Se o recurso está contratado.

        Em avaliação tudo abre: quem está experimentando precisa ver o que
        está comprando. Vencida, o recurso continua "contratado" — o que muda
        é que nada é gravado.
        """
        if self.situacao in (Situacao.LIVRE, Situacao.AVALIACAO):
            return True
        if self.licenca is None:
            return False
        return recurso in self.licenca.recursos


# ---------------------------------------------------------------- formato


def _codificar(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode("ascii").rstrip("=")


def _decodificar(texto: str) -> bytes:
    resto = len(texto) % 4
    if resto:
        texto += "=" * (4 - resto)
    return base64.urlsafe_b64decode(texto.encode("ascii"))


def _serializar(dados: dict) -> bytes:
    """Os bytes exatos que são assinados e conferidos.

    ``sort_keys`` e separadores sem espaço não são estética: assinar é assinar
    bytes, e qualquer diferença de formatação faria a conferência falhar num
    documento legítimo.
    """
    return json.dumps(dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def emitir(licenca: Licenca, semente: bytes) -> str:
    """Assina a licença com a chave privada e devolve a linha para entregar."""
    corpo = _serializar(licenca.dados())
    assinatura = ed25519.assinar(semente, corpo)
    return f"{PREFIXO}.{_codificar(corpo)}.{_codificar(assinatura)}"


def ler(texto: str, chave_publica: str | None = None) -> Licenca:
    """Confere a assinatura e devolve o conteúdo.

    Levanta :class:`ErroDeLicenca` em qualquer defeito — formato, assinatura,
    campo faltando. Quem chama trata todos do mesmo jeito: não vale.
    """
    chave = (chave_publica if chave_publica is not None else CHAVE_PUBLICA).strip()
    if not chave:
        raise ErroDeLicenca("Este programa não foi publicado com a chave do emissor.")

    partes = (texto or "").strip().split(".")
    if len(partes) != 3 or partes[0] != PREFIXO:
        raise ErroDeLicenca("A licença não está no formato esperado.")

    try:
        corpo = _decodificar(partes[1])
        assinatura = _decodificar(partes[2])
        publica = bytes.fromhex(chave)
    except (ValueError, base64.binascii.Error) as erro:
        raise ErroDeLicenca("A licença está corrompida.") from erro

    if not ed25519.conferir(publica, corpo, assinatura):
        raise ErroDeLicenca("A assinatura da licença não confere.")

    try:
        dados = json.loads(corpo.decode("utf-8"))
        return Licenca(
            loja=str(dados["loja"]),
            nome=str(dados["nome"]),
            documento=str(dados.get("documento", "")),
            plano=Plano(dados["plano"]),
            emitida_em=date.fromisoformat(dados["emitida_em"]),
            vale_ate=date.fromisoformat(dados["vale_ate"]),
            tolerancia=int(dados.get("tolerancia", TOLERANCIA_PADRAO)),
            maquinas=[str(item) for item in dados.get("maquinas", [])],
            observacao=str(dados.get("observacao", "")),
        )
    except (KeyError, TypeError, ValueError) as erro:
        raise ErroDeLicenca("A licença está assinada, mas o conteúdo é de outra versão.") from erro


# ------------------------------------------------------------- julgamento


def avaliar(
    texto: str,
    primeiro_uso: date | None,
    hoje: date | None = None,
    impressao: str = "",
    chave_publica: str | None = None,
) -> Estado:
    """O estado do direito de uso, com tudo o que a tela precisa mostrar.

    ``primeiro_uso`` é a data em que o sistema rodou pela primeira vez neste
    banco; é dela que sai o prazo de avaliação. Sem licença e sem primeiro uso
    registrado, a avaliação começa hoje.
    """
    hoje = hoje or date.today()

    # Sem emissor publicado não há autoridade que licencie: o programa é livre,
    # e nem o prazo de avaliação faz sentido. Esta conferência vem antes de
    # tudo porque é ela que decide se existe licenciamento neste executável.
    chave = chave_publica if chave_publica is not None else CHAVE_PUBLICA
    if not (chave or "").strip():
        return Estado(
            Situacao.LIVRE,
            motivo=(
                "Este programa foi publicado sem chave de emissor: não há licença "
                "a informar, e nada expira."
            ),
        )

    if not (texto or "").strip():
        return _avaliacao(primeiro_uso, hoje)

    try:
        licenca = ler(texto, chave_publica)
    except ErroDeLicenca as erro:
        return Estado(Situacao.INVALIDA, motivo=str(erro))

    if licenca.maquinas and impressao and impressao not in licenca.maquinas:
        return Estado(
            Situacao.INVALIDA,
            licenca=licenca,
            motivo="Esta licença está presa a outro computador.",
        )

    restantes = (licenca.vale_ate - hoje).days
    if restantes >= 0:
        return Estado(Situacao.ATIVA, licenca, restantes)

    na_tolerancia = (licenca.ultimo_dia - hoje).days
    if na_tolerancia >= 0:
        return Estado(
            Situacao.TOLERANCIA,
            licenca,
            na_tolerancia,
            motivo=(
                f"A licença venceu em {licenca.vale_ate.strftime('%d/%m/%Y')}. "
                f"O sistema continua gravando por mais {na_tolerancia} dia(s)."
            ),
        )

    return Estado(
        Situacao.VENCIDA,
        licenca,
        na_tolerancia,
        motivo=(
            f"A licença venceu em {licenca.vale_ate.strftime('%d/%m/%Y')}. "
            "O sistema abre para consulta, impressão e exportação, mas não grava."
        ),
    )


def _avaliacao(primeiro_uso: date | None, hoje: date) -> Estado:
    inicio = primeiro_uso or hoje
    restantes = DIAS_DE_AVALIACAO - (hoje - inicio).days

    if restantes >= 0:
        return Estado(
            Situacao.AVALIACAO,
            dias_restantes=restantes,
            motivo=f"Avaliação: faltam {restantes} dia(s).",
        )

    return Estado(
        Situacao.SEM_LICENCA,
        dias_restantes=restantes,
        motivo=(
            "O período de avaliação terminou. O sistema abre para consulta e "
            "exportação; para voltar a gravar, informe a licença."
        ),
    )


__all__ = [
    "CHAVE_PUBLICA",
    "DIAS_DE_AVALIACAO",
    "PREFIXO",
    "TOLERANCIA_PADRAO",
    "ErroDeLicenca",
    "Estado",
    "Licenca",
    "Plano",
    "Recurso",
    "Situacao",
    "avaliar",
    "emitir",
    "ler",
]
