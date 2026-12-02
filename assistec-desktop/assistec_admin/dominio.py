"""Modelo de domínio do sistema de administração.

Aqui o cliente não é quem leva o celular para consertar: é a **loja** que
comprou o AssisTec. Duas coisas justificam este pacote existir separado do
sistema da loja:

* Os dados são de outra natureza. Contrato, mensalidade, licença e certificado
  digital não têm nada a ver com ordem de serviço, e misturá-los num banco só
  faria a cópia de segurança de uma loja carregar o cadastro comercial de
  todas as outras.
* Quem opera é outra pessoa. O sistema de administração roda na máquina de
  quem vende, e é o único lugar onde existe a chave privada que assina as
  licenças.

Como no sistema da loja, dinheiro circula em **centavos** (``int``) e os enums
não herdam ``str``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum

from assistec.licenca import Plano

#: Quantos dias antes do vencimento a licença já aparece como "vencendo" no
#: painel. Uma semana é o que dá para avisar a loja e receber sem susto.
AVISO_DE_VENCIMENTO = 15


class SituacaoCliente(Enum):
    """Em que pé está a relação com a loja."""

    PROSPECTO = "PROSPECTO"
    ATIVO = "ATIVO"
    SUSPENSO = "SUSPENSO"
    CANCELADO = "CANCELADO"

    @property
    def rotulo(self) -> str:
        return ROTULO_SITUACAO_CLIENTE[self]

    @property
    def em_uso(self) -> bool:
        """Se a loja deve estar rodando o sistema hoje."""
        return self is SituacaoCliente.ATIVO


ROTULO_SITUACAO_CLIENTE: dict[SituacaoCliente, str] = {
    SituacaoCliente.PROSPECTO: "Em negociação",
    SituacaoCliente.ATIVO: "Ativo",
    SituacaoCliente.SUSPENSO: "Suspenso",
    SituacaoCliente.CANCELADO: "Cancelado",
}


class Periodicidade(Enum):
    """De quanto em quanto tempo a loja paga — e por quanto a licença vale."""

    MENSAL = "MENSAL"
    TRIMESTRAL = "TRIMESTRAL"
    SEMESTRAL = "SEMESTRAL"
    ANUAL = "ANUAL"

    @property
    def rotulo(self) -> str:
        return ROTULO_PERIODICIDADE[self]

    @property
    def meses(self) -> int:
        return MESES_DA_PERIODICIDADE[self]


ROTULO_PERIODICIDADE: dict[Periodicidade, str] = {
    Periodicidade.MENSAL: "Mensal",
    Periodicidade.TRIMESTRAL: "Trimestral",
    Periodicidade.SEMESTRAL: "Semestral",
    Periodicidade.ANUAL: "Anual",
}

MESES_DA_PERIODICIDADE: dict[Periodicidade, int] = {
    Periodicidade.MENSAL: 1,
    Periodicidade.TRIMESTRAL: 3,
    Periodicidade.SEMESTRAL: 6,
    Periodicidade.ANUAL: 12,
}


class SituacaoCobranca(Enum):
    ABERTA = "ABERTA"
    PAGA = "PAGA"
    CANCELADA = "CANCELADA"

    @property
    def rotulo(self) -> str:
        return ROTULO_SITUACAO_COBRANCA[self]


ROTULO_SITUACAO_COBRANCA: dict[SituacaoCobranca, str] = {
    SituacaoCobranca.ABERTA: "Em aberto",
    SituacaoCobranca.PAGA: "Paga",
    SituacaoCobranca.CANCELADA: "Cancelada",
}


@dataclass(slots=True)
class Cliente:
    """Uma loja que usa o AssisTec.

    ``codigo`` é o que vai dentro da licença como identificador da loja. É
    gerado uma vez e nunca muda: renomear a loja não pode invalidar a licença
    que ela já tem instalada.
    """

    id: int | None = None
    codigo: str = ""
    nome: str = ""
    fantasia: str = ""
    documento: str = ""
    contato: str = ""
    telefone: str = ""
    email: str = ""
    cidade: str = ""
    estado: str = ""
    situacao: SituacaoCliente = SituacaoCliente.PROSPECTO
    observacoes: str = ""
    criado_em: datetime = field(default_factory=datetime.now)

    @property
    def rotulo(self) -> str:
        """Como a loja aparece nas listas."""
        return self.fantasia or self.nome

    @property
    def onde(self) -> str:
        if self.cidade and self.estado:
            return f"{self.cidade}/{self.estado}"
        return self.cidade or self.estado


@dataclass(slots=True)
class Assinatura:
    """O que a loja contratou e quanto paga.

    Uma por cliente: na prática ninguém vende dois contratos para a mesma
    loja, e ter várias abriria a pergunta de qual delas manda na licença.
    """

    id: int | None = None
    cliente_id: int = 0
    plano: Plano = Plano.COMPLETO
    periodicidade: Periodicidade = Periodicidade.MENSAL
    #: Em centavos, por período — não por mês. Um contrato anual de R$ 1.200
    #: guarda 120000, e não 10000.
    valor: int = 0
    inicio: date = field(default_factory=date.today)
    dia_vencimento: int = 10
    tolerancia_dias: int = 7
    ativa: bool = True
    observacoes: str = ""

    @property
    def valor_mensal(self) -> int:
        """Quanto rende por mês, para somar contratos de prazos diferentes.

        A divisão arredonda para baixo; a diferença de centavos fica no
        período, e não no relatório — que é onde ela incomodaria.
        """
        return self.valor // self.periodicidade.meses


@dataclass(slots=True)
class LicencaEmitida:
    """Uma licença que já foi assinada e entregue.

    O texto assinado fica guardado: se a loja perder o arquivo, o vendedor
    reenvia o mesmo em vez de emitir outro — reemitir sem necessidade espalha
    licenças válidas por aí sem controle.
    """

    id: int | None = None
    cliente_id: int = 0
    plano: Plano = Plano.COMPLETO
    emitida_em: date = field(default_factory=date.today)
    vale_ate: date = field(default_factory=date.today)
    tolerancia: int = 7
    maquinas: list[str] = field(default_factory=list)
    texto: str = ""
    observacao: str = ""
    revogada_em: date | None = None

    @property
    def revogada(self) -> bool:
        return self.revogada_em is not None

    def situacao_em(self, hoje: date | None = None) -> str:
        """Como a licença aparece na lista, em uma palavra."""
        hoje = hoje or date.today()
        if self.revogada:
            return "Revogada"
        if hoje <= self.vale_ate:
            return "Vigente"
        if hoje <= self.vale_ate + timedelta(days=max(0, self.tolerancia)):
            return "Na tolerância"
        return "Vencida"

    def vencendo(self, hoje: date | None = None) -> bool:
        hoje = hoje or date.today()
        if self.revogada:
            return False
        return 0 <= (self.vale_ate - hoje).days <= AVISO_DE_VENCIMENTO


@dataclass(slots=True)
class Cobranca:
    """Uma parcela da assinatura."""

    id: int | None = None
    cliente_id: int = 0
    #: Competência no formato AAAA-MM. Texto, e não data, porque o que
    #: identifica a parcela é o mês, não um dia dele.
    competencia: str = ""
    valor: int = 0
    vencimento: date = field(default_factory=date.today)
    pago_em: date | None = None
    situacao: SituacaoCobranca = SituacaoCobranca.ABERTA
    forma: str = ""
    observacoes: str = ""

    @property
    def paga(self) -> bool:
        return self.situacao is SituacaoCobranca.PAGA

    def vencida(self, hoje: date | None = None) -> bool:
        if self.situacao is not SituacaoCobranca.ABERTA:
            return False
        return (hoje or date.today()) > self.vencimento

    def dias_de_atraso(self, hoje: date | None = None) -> int:
        hoje = hoje or date.today()
        if not self.vencida(hoje):
            return 0
        return (hoje - self.vencimento).days


@dataclass(slots=True)
class EmpresaFocus:
    """O cadastro da loja na Focus NFe, com os tokens que ela devolveu.

    A Focus gera um token por empresa e por ambiente. Eles são a credencial
    que a loja usa para emitir: guardá-los aqui é o que permite reenviar
    quando a loja formata o computador.
    """

    id: int | None = None
    cliente_id: int = 0
    empresa_id: str = ""
    cnpj: str = ""
    razao_social: str = ""
    token_producao: str = ""
    token_homologacao: str = ""
    certificado_de: date | None = None
    certificado_ate: date | None = None
    criada_em: datetime = field(default_factory=datetime.now)
    observacoes: str = ""

    @property
    def certificado_vencendo(self) -> bool:
        """Certificado A1 vale um ano; sem aviso, a loja descobre emitindo."""
        if self.certificado_ate is None:
            return False
        return (self.certificado_ate - date.today()).days <= 30

    @property
    def certificado_vencido(self) -> bool:
        if self.certificado_ate is None:
            return False
        return self.certificado_ate < date.today()


@dataclass(slots=True)
class Instalacao:
    """Onde o sistema de uma loja está rodando.

    Serve para responder "esta loja está com o sistema em quantas máquinas?"
    sem depender de a loja contar direito.
    """

    id: int | None = None
    cliente_id: int = 0
    impressao: str = ""
    descricao: str = ""
    versao: str = ""
    primeira_vez: datetime = field(default_factory=datetime.now)
    ultima_vez: datetime = field(default_factory=datetime.now)


@dataclass(slots=True)
class Versao:
    """Uma versão publicada do sistema da loja."""

    id: int | None = None
    numero: str = ""
    publicada_em: date = field(default_factory=date.today)
    obrigatoria: bool = False
    notas: str = ""
    endereco: str = ""


__all__ = [
    "AVISO_DE_VENCIMENTO",
    "Assinatura",
    "Cliente",
    "Cobranca",
    "EmpresaFocus",
    "Instalacao",
    "LicencaEmitida",
    "Periodicidade",
    "Plano",
    "SituacaoCliente",
    "SituacaoCobranca",
    "Versao",
]
