"""Modelo de domínio da assistência técnica.

Valores em dinheiro circulam sempre como centavos (``int``) para que somas e
descontos não acumulem erro de ponto flutuante. A conversão para texto acontece
apenas na borda, em :mod:`assistec.formato`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum


class Status(Enum):
    """Etapas de uma ordem de serviço.

    Os enums de domínio não herdam ``str`` de propósito: quando herdam, o Qt
    converte o valor guardado nos combos para texto puro e a leitura devolve uma
    string em vez do enum. Onde o texto é necessário — banco, comparações — usa-se
    ``.value`` explicitamente.
    """

    ORCAMENTO = "ORCAMENTO"
    AGUARDANDO_APROVACAO = "AGUARDANDO_APROVACAO"
    APROVADO = "APROVADO"
    AGUARDANDO_PECA = "AGUARDANDO_PECA"
    EM_REPARO = "EM_REPARO"
    PRONTO = "PRONTO"
    ENTREGUE = "ENTREGUE"
    RECUSADO = "RECUSADO"
    CANCELADO = "CANCELADO"

    @property
    def rotulo(self) -> str:
        return ROTULO_STATUS[self]

    @property
    def aberto(self) -> bool:
        """Ordens abertas são as que ainda ocupam a bancada."""
        return self in STATUS_ABERTOS

    @property
    def rotulo_curto(self) -> str:
        """Versão enxuta, para caber em coluna de tabela."""
        return ROTULO_CURTO_STATUS[self]


ROTULO_STATUS: dict[Status, str] = {
    Status.ORCAMENTO: "Em orçamento",
    Status.AGUARDANDO_APROVACAO: "Aguardando cliente aceitar orçamento",
    Status.APROVADO: "Aprovado",
    Status.AGUARDANDO_PECA: "Aguardando peça",
    Status.EM_REPARO: "Em bancada",
    Status.PRONTO: "Pronto para retirada",
    Status.ENTREGUE: "Entregue",
    Status.RECUSADO: "Orçamento recusado",
    Status.CANCELADO: "Cancelado",
}

#: O rótulo completo é claro, mas longo demais para uma coluna estreita.
ROTULO_CURTO_STATUS: dict[Status, str] = {
    Status.ORCAMENTO: "Em orçamento",
    Status.AGUARDANDO_APROVACAO: "Aguarda cliente",
    Status.APROVADO: "Aprovado",
    Status.AGUARDANDO_PECA: "Aguarda peça",
    Status.EM_REPARO: "Em bancada",
    Status.PRONTO: "Pronto",
    Status.ENTREGUE: "Entregue",
    Status.RECUSADO: "Recusado",
    Status.CANCELADO: "Cancelado",
}

STATUS_ABERTOS: frozenset[Status] = frozenset(
    {
        Status.ORCAMENTO,
        Status.AGUARDANDO_APROVACAO,
        Status.APROVADO,
        Status.AGUARDANDO_PECA,
        Status.EM_REPARO,
        Status.PRONTO,
    }
)

#: Ordens canceladas ou recusadas não entram em faturamento nem em contas a receber.
STATUS_SEM_COBRANCA: frozenset[Status] = frozenset({Status.CANCELADO, Status.RECUSADO})

#: Próximos passos sugeridos em cada etapa, na ordem em que aparecem na tela.
#: O primeiro de cada lista é o caminho normal do atendimento.
PROXIMOS_PASSOS: dict[Status, list[tuple[Status, str]]] = {
    Status.ORCAMENTO: [
        (Status.AGUARDANDO_APROVACAO, "Enviar orçamento"),
        (Status.APROVADO, "Cliente já aprovou"),
    ],
    Status.AGUARDANDO_APROVACAO: [
        (Status.APROVADO, "Cliente aprovou"),
        (Status.RECUSADO, "Cliente recusou"),
    ],
    Status.APROVADO: [
        (Status.EM_REPARO, "Iniciar reparo"),
        (Status.AGUARDANDO_PECA, "Aguardar peça"),
    ],
    Status.AGUARDANDO_PECA: [(Status.EM_REPARO, "Peça chegou, retomar reparo")],
    Status.EM_REPARO: [
        (Status.PRONTO, "Concluir serviço"),
        (Status.AGUARDANDO_PECA, "Aguardar peça"),
        # Quando a bancada descobre mais serviço, o orçamento volta ao cliente.
        (Status.AGUARDANDO_APROVACAO, "Reenviar orçamento"),
    ],
    Status.PRONTO: [(Status.ENTREGUE, "Entregar ao cliente")],
    Status.ENTREGUE: [],
    Status.RECUSADO: [(Status.ENTREGUE, "Devolver aparelho")],
    Status.CANCELADO: [],
}


class TipoChecklist(Enum):
    """Os dois momentos em que o aparelho é conferido."""

    ENTRADA = "ENTRADA"
    BANCADA = "BANCADA"

    @property
    def rotulo(self) -> str:
        return "Checklist de entrada" if self is TipoChecklist.ENTRADA else "Checklist de bancada"

    @property
    def descricao(self) -> str:
        if self is TipoChecklist.ENTRADA:
            return "Estado do aparelho no momento em que entrou na loja."
        return "Conferência do técnico durante e ao fim do reparo."


class MomentoFoto(Enum):
    """Em que ponto do atendimento a foto foi tirada.

    Separar por momento é o que permite comparar depois: como o aparelho
    chegou, o que a bancada encontrou e o que justificou o orçamento.
    """

    ENTRADA = "ENTRADA"
    ORCAMENTO = "ORCAMENTO"
    BANCADA = "BANCADA"

    @property
    def rotulo(self) -> str:
        return ROTULO_MOMENTO[self]

    @property
    def explicacao(self) -> str:
        return {
            MomentoFoto.ENTRADA: "Estado do aparelho ao chegar na loja.",
            MomentoFoto.ORCAMENTO: "O que justifica o valor apresentado ao cliente.",
            MomentoFoto.BANCADA: "O que o técnico encontrou e fez durante o reparo.",
        }[self]


ROTULO_MOMENTO: dict[MomentoFoto, str] = {
    MomentoFoto.ENTRADA: "Entrada",
    MomentoFoto.ORCAMENTO: "Orçamento",
    MomentoFoto.BANCADA: "Bancada",
}


class EstadoItem(Enum):
    """Resposta dada a cada item conferido."""

    PENDENTE = "PENDENTE"
    OK = "OK"
    PROBLEMA = "PROBLEMA"
    NAO_SE_APLICA = "NAO_SE_APLICA"

    @property
    def rotulo(self) -> str:
        return ROTULO_ITEM[self]

    @property
    def respondido(self) -> bool:
        return self is not EstadoItem.PENDENTE


ROTULO_ITEM: dict[EstadoItem, str] = {
    EstadoItem.PENDENTE: "Não conferido",
    EstadoItem.OK: "Certo",
    EstadoItem.PROBLEMA: "Com problema",
    EstadoItem.NAO_SE_APLICA: "Não se aplica",
}


class TipoProduto(Enum):
    """O que a loja está cadastrando.

    A mesma tabela guarda tudo que entra em uma venda ou em uma ordem, porque
    na prática o balcão não separa: uma capinha, uma tela e um aparelho novo
    saem pela mesma tela e pelo mesmo estoque.
    """

    PECA = "PECA"
    ACESSORIO = "ACESSORIO"
    APARELHO = "APARELHO"
    SERVICO = "SERVICO"

    @property
    def rotulo(self) -> str:
        return ROTULO_TIPO_PRODUTO[self]

    @property
    def explicacao(self) -> str:
        return {
            TipoProduto.PECA: "Usada no reparo: tela, bateria, conector.",
            TipoProduto.ACESSORIO: "Vendida no balcão: capinha, película, carregador.",
            TipoProduto.APARELHO: "Celular novo ou seminovo, controlado por IMEI.",
            TipoProduto.SERVICO: "Cobrado sem sair do estoque: instalação, limpeza.",
        }[self]

    @property
    def controla_estoque(self) -> bool:
        """Serviço não tem saldo: prestar de novo não consome nada."""
        return self is not TipoProduto.SERVICO


ROTULO_TIPO_PRODUTO: dict[TipoProduto, str] = {
    TipoProduto.PECA: "Peça",
    TipoProduto.ACESSORIO: "Acessório",
    TipoProduto.APARELHO: "Aparelho",
    TipoProduto.SERVICO: "Serviço",
}


class SituacaoSerie(Enum):
    """Onde está cada aparelho identificado por IMEI."""

    ESTOQUE = "ESTOQUE"
    VENDIDO = "VENDIDO"
    DEFEITO = "DEFEITO"
    DEVOLVIDO = "DEVOLVIDO"

    @property
    def rotulo(self) -> str:
        return {
            SituacaoSerie.ESTOQUE: "Em estoque",
            SituacaoSerie.VENDIDO: "Vendido",
            SituacaoSerie.DEFEITO: "Com defeito",
            SituacaoSerie.DEVOLVIDO: "Devolvido pelo cliente",
        }[self]


class StatusVenda(Enum):
    ABERTA = "ABERTA"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"

    @property
    def rotulo(self) -> str:
        return {
            StatusVenda.ABERTA: "Em atendimento",
            StatusVenda.CONCLUIDA: "Concluída",
            StatusVenda.CANCELADA: "Cancelada",
        }[self]


class TipoMovimentoCaixa(Enum):
    """Dinheiro que entra ou sai da gaveta fora de uma venda."""

    SUPRIMENTO = "SUPRIMENTO"
    SANGRIA = "SANGRIA"

    @property
    def rotulo(self) -> str:
        return "Suprimento" if self is TipoMovimentoCaixa.SUPRIMENTO else "Sangria"

    @property
    def explicacao(self) -> str:
        if self is TipoMovimentoCaixa.SUPRIMENTO:
            return "Dinheiro colocado na gaveta — troco, reforço."
        return "Dinheiro retirado da gaveta — depósito, pagamento em espécie."


class OrigemCompra(Enum):
    """De quem a mercadoria veio."""

    FORNECEDOR = "FORNECEDOR"
    CLIENTE = "CLIENTE"

    @property
    def rotulo(self) -> str:
        return "Fornecedor" if self is OrigemCompra.FORNECEDOR else "Cliente (usado)"


class Prioridade(Enum):
    NORMAL = "NORMAL"
    URGENTE = "URGENTE"

    @property
    def rotulo(self) -> str:
        return "Urgente" if self is Prioridade.URGENTE else "Normal"


@dataclass(slots=True, eq=False)
class FormaPagamento:
    """Uma forma de receber, como a loja a cadastrou.

    Deixou de ser lista fixa porque cada loja usa o que negociou: uma tem
    "Stone Débito" a 1,79%, outra recebe por "Pix Nubank" na hora. O código é a
    chave gravada em cada pagamento, então renomear a forma não perde histórico.
    """

    codigo: str = ""
    nome: str = ""
    #: Passa pela gaveta e entra na conferência do caixa.
    em_especie: bool = False
    #: Taxa da maquininha, em percentual sobre o valor recebido.
    taxa: float = 0.0
    #: Em quantos dias o dinheiro cai na conta. 0 = na hora.
    prazo_dias: int = 0
    #: Aceita ser dividida em parcelas no recebimento.
    parcelavel: bool = False
    #: Não é dinheiro recebido: fica anotado para o cliente pagar depois.
    a_prazo: bool = False
    ativo: bool = True
    posicao: int = 0

    # Duas formas com o mesmo código são a mesma forma, tenham vindo de
    # consultas diferentes. Sem isto elas não poderiam agrupar um relatório.
    def __eq__(self, outro: object) -> bool:
        return isinstance(outro, FormaPagamento) and outro.codigo == self.codigo

    def __hash__(self) -> int:
        return hash(self.codigo)

    @property
    def rotulo(self) -> str:
        return self.nome or self.codigo

    def custo_da_taxa(self, valor: int) -> int:
        """Quanto a maquininha fica deste recebimento, em centavos."""
        return round(valor * self.taxa / 100)

    def liquido(self, valor: int) -> int:
        return valor - self.custo_da_taxa(valor)


#: Formas que a loja encontra já cadastradas na primeira abertura. A partir daí
#: são dela: pode renomear, mudar a taxa, desligar ou acrescentar as suas.
FORMAS_PADRAO: tuple[FormaPagamento, ...] = (
    FormaPagamento("DINHEIRO", "Dinheiro", em_especie=True, posicao=0),
    FormaPagamento("PIX", "Pix", posicao=1),
    FormaPagamento("DEBITO", "Cartão de débito", taxa=1.99, prazo_dias=1, posicao=2),
    FormaPagamento(
        "CREDITO", "Cartão de crédito", taxa=3.49, prazo_dias=30, parcelavel=True, posicao=3
    ),
    FormaPagamento("BOLETO", "Boleto", prazo_dias=3, posicao=4),
    FormaPagamento("TRANSFERENCIA", "Transferência", posicao=5),
    FormaPagamento("APARELHO_NA_TROCA", "Aparelho na troca", posicao=6),
    FormaPagamento("CREDIARIO", "Crediário da loja", a_prazo=True, posicao=7),
)


#: Usada quando o pagamento aponta para uma forma que a loja apagou: o valor
#: continua no histórico, com o código no lugar do nome.
def forma_desconhecida(codigo: str) -> FormaPagamento:
    return FormaPagamento(codigo=codigo, nome=codigo.replace("_", " ").capitalize(), ativo=False)


class TipoMovimento(Enum):
    ENTRADA = "ENTRADA"
    SAIDA = "SAIDA"
    AJUSTE = "AJUSTE"

    @property
    def rotulo(self) -> str:
        return {
            TipoMovimento.ENTRADA: "Entrada",
            TipoMovimento.SAIDA: "Saída",
            TipoMovimento.AJUSTE: "Ajuste",
        }[self]


# --------------------------------------------------------------------- registros


@dataclass(slots=True)
class Cliente:
    """Quem compra e quem manda consertar.

    O cadastro tem dois níveis. O **simples** é o do balcão: nome e um telefone
    bastam para abrir uma OS ou fechar uma venda. O **completo** é o que a nota
    fiscal exige — documento, endereço com CEP e número, e-mail. Guardar os dois
    na mesma tabela evita ter que recadastrar quem começou simples e depois
    precisou de nota.
    """

    id: int | None = None
    nome: str = ""
    documento: str = ""
    telefone: str = ""
    email: str = ""
    endereco: str = ""
    cidade: str = ""
    observacoes: str = ""

    # ------------------------------------------------- cadastro completo
    #: Número do WhatsApp, quando é diferente do telefone de contato.
    whatsapp: str = ""
    #: Segundo contato: o filho, a esposa, o responsável pela empresa.
    whatsapp_secundario: str = ""
    nascimento: date | None = None
    #: Pessoa física ou jurídica — muda o que a nota exige.
    juridica: bool = False
    #: Inscrição estadual, obrigatória para empresa que recolhe ICMS.
    inscricao_estadual: str = ""
    #: Nome social ou fantasia, quando difere do nome cadastrado.
    razao_social: str = ""

    # Endereço destrinchado: a nota não aceita tudo em uma linha só.
    cep: str = ""
    numero: str = ""
    complemento: str = ""
    bairro: str = ""
    estado: str = ""

    @property
    def contato(self) -> str:
        """O número para chamar no WhatsApp — o próprio, ou o telefone."""
        return self.whatsapp.strip() or self.telefone.strip()

    @property
    def endereco_completo(self) -> str:
        """O endereço em uma linha, como sai na ficha e na nota."""
        rua = self.endereco.strip()
        if self.numero.strip():
            rua = f"{rua}, {self.numero.strip()}" if rua else self.numero.strip()
        if self.complemento.strip():
            rua = f"{rua} — {self.complemento.strip()}" if rua else self.complemento.strip()

        cidade = self.cidade.strip()
        if self.estado.strip():
            cidade = f"{cidade}/{self.estado.strip()}" if cidade else self.estado.strip()

        partes = [p for p in (rua, self.bairro.strip(), cidade) if p]
        return " · ".join(partes)

    #: O que a emissão de nota fiscal exige de qualquer cliente.
    OBRIGATORIOS_PARA_NOTA = (
        ("nome", "nome"),
        ("documento", "CPF ou CNPJ"),
        ("endereco", "endereço"),
        ("numero", "número"),
        ("bairro", "bairro"),
        ("cidade", "cidade"),
        ("estado", "estado"),
        ("cep", "CEP"),
    )

    @property
    def falta_para_nota(self) -> list[str]:
        """O que ainda impede de emitir nota fiscal para este cliente.

        Lista vazia quer dizer cadastro completo. Serve para a tela avisar
        antes, e não na hora em que o contador devolve a nota.
        """
        faltando = [
            rotulo
            for campo, rotulo in self.OBRIGATORIOS_PARA_NOTA
            if not str(getattr(self, campo, "")).strip()
        ]
        # Empresa sem inscrição estadual até emite, mas quase sempre é esquecimento.
        if self.juridica and not self.inscricao_estadual.strip():
            faltando.append("inscrição estadual")
        return faltando

    @property
    def pronto_para_nota(self) -> bool:
        return not self.falta_para_nota


class StatusOrcamento(Enum):
    """Onde a proposta está.

    O vencimento não é um estado guardado: sai da data de validade, calculada
    toda vez que se olha. Estado gravado que depende do calendário só fica
    certo se alguém rodar uma rotina todo dia — e ninguém roda.
    """

    ABERTO = "ABERTO"
    ENVIADO = "ENVIADO"
    APROVADO = "APROVADO"
    RECUSADO = "RECUSADO"

    @property
    def rotulo(self) -> str:
        return {
            StatusOrcamento.ABERTO: "Em elaboração",
            StatusOrcamento.ENVIADO: "Entregue ao cliente",
            StatusOrcamento.APROVADO: "Aprovado",
            StatusOrcamento.RECUSADO: "Recusado",
        }[self]

    @property
    def rotulo_curto(self) -> str:
        """Versão que cabe no selo da lista. O inteiro vai para a dica."""
        return "Entregue" if self is StatusOrcamento.ENVIADO else self.rotulo.split()[0]

    @property
    def esperando(self) -> bool:
        """Ainda pode virar dinheiro — é o que a loja precisa acompanhar."""
        return self in (StatusOrcamento.ABERTO, StatusOrcamento.ENVIADO)


class TipoItemOrcamento(Enum):
    """A linha do orçamento é mercadoria ou trabalho.

    A separação não é enfeite: produto sai do estoque e tem custo; serviço é
    mão de obra, entra na comissão do técnico e, quando o orçamento vira
    documento, decide se o destino é o balcão ou a bancada.
    """

    PRODUTO = "PRODUTO"
    SERVICO = "SERVICO"

    @property
    def rotulo(self) -> str:
        return "Produto" if self is TipoItemOrcamento.PRODUTO else "Serviço"


class TipoContrato(Enum):
    """O papel que o cliente assina.

    Cada tipo pede dados diferentes — a garantia estendida pede vigência, a
    venda parcelada pede parcelas —, mas todos são o mesmo documento: um texto
    da loja com os dados do atendimento preenchidos.
    """

    SERVICO = "SERVICO"
    GARANTIA = "GARANTIA"
    GARANTIA_ESTENDIDA = "GARANTIA_ESTENDIDA"
    VENDA_PARCELADA = "VENDA_PARCELADA"
    OUTRO = "OUTRO"

    @property
    def rotulo(self) -> str:
        return {
            TipoContrato.SERVICO: "Contrato de serviço",
            TipoContrato.GARANTIA: "Termo de garantia",
            TipoContrato.GARANTIA_ESTENDIDA: "Garantia estendida",
            TipoContrato.VENDA_PARCELADA: "Venda parcelada",
            TipoContrato.OUTRO: "Outro documento",
        }[self]

    @property
    def rotulo_curto(self) -> str:
        return {
            TipoContrato.SERVICO: "Serviço",
            TipoContrato.GARANTIA: "Garantia",
            TipoContrato.GARANTIA_ESTENDIDA: "Garantia est.",
            TipoContrato.VENDA_PARCELADA: "Parcelada",
            TipoContrato.OUTRO: "Outro",
        }[self]

    @property
    def explicacao(self) -> str:
        return {
            TipoContrato.SERVICO: (
                "O que a loja vai fazer, por quanto e em que prazo. Vale para o "
                "serviço combinado antes do conserto."
            ),
            TipoContrato.GARANTIA: (
                "O prazo do serviço entregue e o que ele cobre. Sai junto com o "
                "aparelho, na retirada."
            ),
            TipoContrato.GARANTIA_ESTENDIDA: (
                "A cobertura que o cliente comprou além da garantia de fábrica: "
                "tem começo, fim e preço."
            ),
            TipoContrato.VENDA_PARCELADA: (
                "O parcelamento combinado no balcão: entrada, número de parcelas e vencimentos."
            ),
            TipoContrato.OUTRO: "Qualquer outro documento que a loja precise assinar.",
        }[self]

    @property
    def tem_vigencia(self) -> bool:
        """Só a garantia e a estendida contam prazo de cobertura."""
        return self in (TipoContrato.GARANTIA, TipoContrato.GARANTIA_ESTENDIDA)

    @property
    def tem_parcelamento(self) -> bool:
        return self is TipoContrato.VENDA_PARCELADA


class TipoNota(Enum):
    """Mercadoria vai numa nota; serviço vai em outra.

    Não é escolha do sistema: a NF-e é estadual e a NFS-e é municipal, com
    layouts e destinatários diferentes. Uma ordem que teve peça e mão de obra
    gera as duas.
    """

    NFE = "NFE"
    NFSE = "NFSE"

    @property
    def rotulo(self) -> str:
        return "Nota de produto" if self is TipoNota.NFE else "Nota de serviço"

    @property
    def sigla(self) -> str:
        return "NF-e" if self is TipoNota.NFE else "NFS-e"


class Papel(Enum):
    """O que a pessoa faz na loja. Uma pessoa pode fazer as duas coisas."""

    TECNICO = "TECNICO"
    VENDEDOR = "VENDEDOR"

    @property
    def rotulo(self) -> str:
        return "Técnico" if self is Papel.TECNICO else "Vendedor"


@dataclass(slots=True)
class Pessoa:
    """Quem trabalha na loja.

    O **nome** é a chave: as ordens e as vendas guardam o nome de quem
    atendeu, e é por ele que os relatórios agrupam. Por isso o nome é único e
    renomear alguém arrasta o histórico junto — a troca acontece na mesma
    transação, e não sobra ordem apontando para um nome que não existe mais.
    """

    id: int | None = None
    nome: str = ""
    #: Como a equipe chama a pessoa. Aparece nas listas quando existe.
    apelido: str = ""

    tecnico: bool = False
    vendedor: bool = False

    documento: str = ""
    telefone: str = ""
    whatsapp: str = ""
    email: str = ""
    nascimento: date | None = None
    endereco: str = ""
    cidade: str = ""

    admitido_em: date | None = None
    desligado_em: date | None = None
    observacoes: str = ""

    #: Percentual sobre o total das vendas que a pessoa fecha.
    comissao_venda: float = 0.0
    #: Percentual sobre a mão de obra das ordens que a pessoa entrega.
    #: Um tipo de aparelho pode ter percentual próprio — ver :class:`ComissaoPorTipo`.
    comissao_servico: float = 0.0
    #: Quanto se espera que a pessoa fature no mês, em centavos. 0 = sem meta.
    meta_mensal: int = 0

    @property
    def ativo(self) -> bool:
        """Quem não foi desligado continua na equipe."""
        return self.desligado_em is None

    @property
    def tratamento(self) -> str:
        """O nome curto para as listas: o apelido, quando existe."""
        return self.apelido.strip() or self.nome

    @property
    def papeis(self) -> list[Papel]:
        marcados = []
        if self.tecnico:
            marcados.append(Papel.TECNICO)
        if self.vendedor:
            marcados.append(Papel.VENDEDOR)
        return marcados

    @property
    def descricao_dos_papeis(self) -> str:
        return " e ".join(p.rotulo for p in self.papeis) or "Sem função definida"

    @property
    def tempo_de_casa(self) -> int:
        """Dias desde a admissão. 0 quando a data não foi informada."""
        if self.admitido_em is None:
            return 0
        fim = self.desligado_em or date.today()
        return max(0, (fim - self.admitido_em).days)


@dataclass(slots=True)
class ComissaoPorTipo:
    """Percentual diferente conforme o aparelho que o técnico atendeu.

    Trocar a tela de um celular e recuperar dados de um notebook não dão o
    mesmo trabalho; a loja que quiser pode pagar diferente por tipo.
    """

    id: int | None = None
    pessoa_id: int = 0
    tipo_aparelho: str = ""
    percentual: float = 0.0


@dataclass(slots=True)
class PagamentoComissao:
    """Comissão que já foi paga — é o que fecha o saldo."""

    id: int | None = None
    pessoa_id: int = 0
    valor: int = 0
    pago_em: date = field(default_factory=date.today)
    forma: str = ""
    observacao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)

    # Trazido pelas listagens.
    pessoa_nome: str = ""


@dataclass(slots=True)
class Aparelho:
    id: int | None = None
    cliente_id: int = 0
    tipo: str = "Celular"
    marca: str = ""
    modelo: str = ""
    serie: str = ""
    cor: str = ""
    acessorios: str = ""
    senha: str = ""

    @property
    def descricao(self) -> str:
        return f"{self.marca} {self.modelo}".strip() or "Aparelho"


@dataclass(slots=True)
class Produto:
    id: int | None = None
    codigo: str = ""
    nome: str = ""
    categoria: str = ""
    quantidade: int = 0
    estoque_minimo: int = 0
    custo: int = 0
    preco: int = 0
    fornecedor: str = ""
    localizacao: str = ""
    tipo: TipoProduto = TipoProduto.PECA
    marca: str = ""
    codigo_barras: str = ""
    #: Aparelho vendido tem IMEI: o saldo vem das unidades, uma a uma.
    controla_serie: bool = False
    garantia_dias: int = 0
    ativo: bool = True

    # ----------------------------------------------------------- fiscal
    #
    # O que a nota exige de cada linha. Ver :mod:`assistec.fiscal`, que também
    # diz o que ainda falta em cada produto.
    #
    #: Classificação da mercadoria: 8 dígitos, obrigatória na NF-e.
    ncm: str = ""
    #: Substituição tributária: 7 dígitos, só para o que está sujeito a ela.
    cest: str = ""
    #: Operação de venda. 5102 dentro do estado, 6102 para fora.
    cfop: str = ""
    #: Unidade comercial — como o produto é vendido (UN, PC, CX).
    unidade: str = ""
    #: Origem da mercadoria, de 0 a 8.
    origem: str = ""
    #: Situação do ICMS no Simples Nacional.
    csosn: str = ""
    #: Situação do ICMS no regime normal.
    cst_icms: str = ""
    cst_pis: str = ""
    cst_cofins: str = ""
    aliquota_icms: float = 0.0
    aliquota_pis: float = 0.0
    aliquota_cofins: float = 0.0
    #: Item da lista da LC 116, para o serviço que vai na NFS-e.
    codigo_servico: str = ""
    #: Nomenclatura Brasileira de Serviços, do padrão nacional da NFS-e.
    codigo_nbs: str = ""
    aliquota_iss: float = 0.0

    @property
    def precisa_repor(self) -> bool:
        """Serviço não tem saldo, então nunca falta."""
        return self.tipo.controla_estoque and self.quantidade <= self.estoque_minimo

    @property
    def margem(self) -> int:
        """Quanto sobra em cima do custo, em centavos."""
        return self.preco - self.custo

    @property
    def margem_percentual(self) -> float:
        """Sobre o preço de venda — é como o balcão pensa a margem."""
        return round(self.margem * 100 / self.preco, 1) if self.preco else 0.0

    @property
    def descricao_curta(self) -> str:
        return f"{self.marca} {self.nome}".strip() if self.marca else self.nome


@dataclass(slots=True)
class SerieProduto:
    """Um aparelho individual, identificado pelo IMEI ou número de série."""

    id: int | None = None
    produto_id: int = 0
    serie: str = ""
    custo: int = 0
    situacao: SituacaoSerie = SituacaoSerie.ESTOQUE
    venda_id: int | None = None
    compra_id: int | None = None
    observacao: str = ""
    #: Laudo do seminovo. Guardado na unidade porque é o que justifica o preço
    #: quando o aparelho for para a vitrine semanas depois.
    grau: str = ""
    saude_bateria: int = 0
    avaliacao: str = ""
    entrada_em: datetime = field(default_factory=datetime.now)
    saida_em: datetime | None = None

    # Trazido pelas listagens.
    produto_nome: str = ""

    @property
    def descricao_do_estado(self) -> str:
        """Uma linha com o que se sabe sobre a unidade."""
        partes = []
        if self.grau:
            partes.append(f"Grau {self.grau}")
        if self.saude_bateria:
            partes.append(f"bateria {self.saude_bateria}%")
        if self.observacao:
            partes.append(self.observacao)
        return " · ".join(partes)


@dataclass(slots=True)
class Fornecedor:
    id: int | None = None
    nome: str = ""
    documento: str = ""
    telefone: str = ""
    email: str = ""
    endereco: str = ""
    observacoes: str = ""


@dataclass(slots=True)
class ItemVenda:
    id: int | None = None
    venda_id: int = 0
    produto_id: int | None = None
    serie_id: int | None = None
    descricao: str = ""
    quantidade: int = 1
    valor_unitario: int = 0
    desconto: int = 0
    #: Custo no momento da venda. Guardado aqui porque o custo do produto muda
    #: com as próximas compras e o lucro daquele dia não pode mudar junto.
    custo_unitario: int = 0

    @property
    def subtotal(self) -> int:
        return max(0, self.quantidade * self.valor_unitario - self.desconto)

    @property
    def lucro(self) -> int:
        return self.subtotal - self.quantidade * self.custo_unitario


@dataclass(slots=True)
class Venda:
    id: int | None = None
    numero: int = 0
    cliente_id: int | None = None
    ordem_id: int | None = None
    caixa_id: int | None = None
    vendedor: str = ""
    status: StatusVenda = StatusVenda.ABERTA
    desconto: int = 0
    observacao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)
    concluida_em: datetime | None = None

    itens: list[ItemVenda] = field(default_factory=list)

    # Campos derivados, trazidos pelas consultas de listagem.
    cliente_nome: str = ""
    pago: int = 0
    total_itens_listagem: int = 0
    custo_listagem: int = 0
    unidades_listagem: int = 0

    @property
    def identificacao(self) -> str:
        return f"V-{self.numero:05d}"

    @property
    def total_bruto(self) -> int:
        if self.itens:
            return sum(item.subtotal for item in self.itens)
        return self.total_itens_listagem

    @property
    def total(self) -> int:
        return max(0, self.total_bruto - self.desconto)

    @property
    def custo(self) -> int:
        if self.itens:
            return sum(item.quantidade * item.custo_unitario for item in self.itens)
        return self.custo_listagem

    @property
    def lucro(self) -> int:
        return self.total - self.custo

    @property
    def saldo(self) -> int:
        return max(0, self.total - self.pago)

    @property
    def quantidade_de_itens(self) -> int:
        """Unidades levadas. A listagem traz o número pronto do banco."""
        if self.itens:
            return sum(item.quantidade for item in self.itens)
        return self.unidades_listagem


@dataclass(slots=True)
class ItemOrcamento:
    """Uma linha da proposta: uma peça, um acessório ou um serviço."""

    id: int | None = None
    orcamento_id: int = 0
    tipo: TipoItemOrcamento = TipoItemOrcamento.PRODUTO
    produto_id: int | None = None
    descricao: str = ""
    quantidade: int = 1
    valor_unitario: int = 0
    desconto: int = 0
    #: Custo estimado no dia da proposta — é o que permite mostrar a margem
    #: antes de fechar. O custo real só é conhecido na venda.
    custo_unitario: int = 0
    posicao: int = 0

    @property
    def subtotal(self) -> int:
        return max(0, self.quantidade * self.valor_unitario - self.desconto)

    @property
    def lucro(self) -> int:
        return self.subtotal - self.quantidade * self.custo_unitario


@dataclass(slots=True)
class Orcamento:
    """A proposta que o cliente leva para pensar.

    Cobre os três casos de uma loja que também é assistência: só produto
    (a vitrine), só serviço (o conserto) e os dois na mesma folha — que é o
    comum, porque quase todo conserto leva peça.
    """

    id: int | None = None
    numero: int = 0
    cliente_id: int | None = None
    #: Qual aparelho a proposta trata. Só faz sentido quando há serviço, e é
    #: o que permite transformar o orçamento aprovado em ordem de serviço.
    aparelho_id: int | None = None
    vendedor: str = ""
    status: StatusOrcamento = StatusOrcamento.ABERTO
    desconto: int = 0
    validade_ate: date | None = None
    prazo_entrega: str = ""
    observacao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)
    respondido_em: datetime | None = None
    #: Para onde o orçamento aprovado foi. Um dos dois, nunca os dois.
    venda_id: int | None = None
    ordem_id: int | None = None

    itens: list[ItemOrcamento] = field(default_factory=list)

    # Campos derivados, trazidos pelas consultas de listagem.
    cliente_nome: str = ""
    aparelho_descricao: str = ""
    total_produtos_listagem: int = 0
    total_servicos_listagem: int = 0

    @property
    def identificacao(self) -> str:
        return f"ORC-{self.numero:05d}"

    @property
    def total_produtos(self) -> int:
        if self.itens:
            return sum(i.subtotal for i in self.itens if i.tipo is TipoItemOrcamento.PRODUTO)
        return self.total_produtos_listagem

    @property
    def total_servicos(self) -> int:
        if self.itens:
            return sum(i.subtotal for i in self.itens if i.tipo is TipoItemOrcamento.SERVICO)
        return self.total_servicos_listagem

    @property
    def total_bruto(self) -> int:
        return self.total_produtos + self.total_servicos

    @property
    def total(self) -> int:
        return max(0, self.total_bruto - self.desconto)

    @property
    def custo(self) -> int:
        return sum(i.quantidade * i.custo_unitario for i in self.itens)

    @property
    def lucro(self) -> int:
        return self.total - self.custo

    @property
    def tem_produto(self) -> bool:
        return any(i.tipo is TipoItemOrcamento.PRODUTO for i in self.itens) or bool(
            self.total_produtos_listagem
        )

    @property
    def tem_servico(self) -> bool:
        return any(i.tipo is TipoItemOrcamento.SERVICO for i in self.itens) or bool(
            self.total_servicos_listagem
        )

    @property
    def composicao(self) -> str:
        """Produto, serviço ou misto — o que o orçamento é."""
        if self.tem_produto and self.tem_servico:
            return "Misto"
        if self.tem_servico:
            return "Serviço"
        if self.tem_produto:
            return "Produto"
        return "Vazio"

    @property
    def expirado(self) -> bool:
        """Passou da validade sem resposta. Aprovado ou recusado não expira."""
        if not self.status.esperando or self.validade_ate is None:
            return False
        return self.validade_ate < date.today()

    @property
    def dias_para_vencer(self) -> int | None:
        if self.validade_ate is None:
            return None
        return (self.validade_ate - date.today()).days

    @property
    def situacao(self) -> str:
        """O que mostrar na lista: o vencimento fala mais alto que o status."""
        if self.expirado:
            return "Vencido"
        return self.status.rotulo

    @property
    def situacao_curta(self) -> str:
        return "Vencido" if self.expirado else self.status.rotulo_curto

    @property
    def virou(self) -> str:
        """Em que documento a aprovação se transformou."""
        if self.venda_id:
            return "venda"
        if self.ordem_id:
            return "ordem de serviço"
        return ""


@dataclass(slots=True)
class ModeloContrato:
    """O texto que a loja escreve uma vez e reaproveita.

    O corpo é texto comum com campos entre chaves — ``{cliente}``,
    ``{aparelho}``, ``{valor}`` — que o sistema troca pelos dados do
    atendimento na hora de gerar o contrato.
    """

    id: int | None = None
    tipo: TipoContrato = TipoContrato.SERVICO
    nome: str = ""
    corpo: str = ""
    #: O modelo oferecido primeiro quando alguém escolhe este tipo.
    padrao: bool = False


@dataclass(slots=True)
class Contrato:
    """Um documento assinado, com o texto congelado no dia.

    O corpo é gravado já resolvido, e não como referência ao modelo: mexer no
    modelo depois não pode reescrever o que o cliente assinou.
    """

    id: int | None = None
    numero: int = 0
    tipo: TipoContrato = TipoContrato.SERVICO
    modelo_id: int | None = None

    cliente_id: int | None = None
    aparelho_id: int | None = None
    ordem_id: int | None = None
    venda_id: int | None = None

    titulo: str = ""
    corpo: str = ""

    valor: int = 0
    entrada: int = 0
    parcelas: int = 0
    primeiro_vencimento: date | None = None

    inicio: date | None = None
    fim: date | None = None

    observacao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)
    assinado_em: date | None = None

    # Campos derivados, trazidos pelas consultas de listagem.
    cliente_nome: str = ""
    aparelho_descricao: str = ""

    @property
    def identificacao(self) -> str:
        return f"CT-{self.numero:05d}"

    @property
    def assinado(self) -> bool:
        return self.assinado_em is not None

    @property
    def valor_da_parcela(self) -> int:
        """O que cabe em cada parcela; a diferença de centavos vai na primeira."""
        if self.parcelas <= 0:
            return 0
        return max(0, self.valor - self.entrada) // self.parcelas

    @property
    def valor_da_primeira_parcela(self) -> int:
        if self.parcelas <= 0:
            return 0
        financiado = max(0, self.valor - self.entrada)
        return financiado - self.valor_da_parcela * (self.parcelas - 1)

    @property
    def vencimentos(self) -> list[tuple[date, int]]:
        """As parcelas com data e valor, para escrever no papel.

        São uma conta, não um cadastro: o contrato registra o combinado, e
        quem cobra é o crediário da venda, no Financeiro.
        """
        if self.parcelas <= 0 or self.primeiro_vencimento is None:
            return []

        linhas = []
        for numero in range(self.parcelas):
            mes = self.primeiro_vencimento.month - 1 + numero
            ano = self.primeiro_vencimento.year + mes // 12
            dia = min(self.primeiro_vencimento.day, _ultimo_dia(ano, mes % 12 + 1))
            valor = self.valor_da_primeira_parcela if numero == 0 else self.valor_da_parcela
            linhas.append((date(ano, mes % 12 + 1, dia), valor))
        return linhas

    @property
    def vigente(self) -> bool:
        """Cobertura ainda de pé. Sem fim marcado, não há o que vencer."""
        if self.fim is None:
            return False
        return self.fim >= date.today()

    @property
    def dias_para_vencer(self) -> int | None:
        return (self.fim - date.today()).days if self.fim else None

    @property
    def situacao(self) -> str:
        if not self.assinado:
            return "Sem assinatura"
        if self.tipo.tem_vigencia and self.fim:
            return "Em vigor" if self.vigente else "Vencido"
        return "Assinado"

    @property
    def situacao_curta(self) -> str:
        """Cabe no selo da lista; o texto inteiro fica na dica."""
        return "A assinar" if not self.assinado else self.situacao


def _ultimo_dia(ano: int, mes: int) -> int:
    """Dia 31 em fevereiro vira o último dia do mês, e não uma data inválida."""
    if mes == 12:
        return 31
    return (date(ano, mes + 1, 1) - timedelta(days=1)).day


@dataclass(slots=True)
class NotaFiscal:
    """Uma nota enviada à Focus NFe, e o que ela respondeu.

    O ``status`` é o da Focus, guardado como veio: ``processando_autorizacao``,
    ``autorizado``, ``erro_autorizacao`` ou ``cancelado``. Traduzir aqui
    esconderia o que a SEFAZ realmente disse.
    """

    id: int | None = None
    #: A chave que identifica a nota na Focus — escolhida por nós, e estável.
    referencia: str = ""
    tipo: TipoNota = TipoNota.NFE
    venda_id: int | None = None
    ordem_id: int | None = None

    status: str = ""
    numero: str = ""
    serie: str = ""
    chave: str = ""
    mensagem: str = ""
    caminho_xml: str = ""
    caminho_pdf: str = ""

    #: Onde foi emitida. Nota de homologação não vale nada, e a tela precisa
    #: dizer isso com todas as letras.
    ambiente: str = "homologacao"
    valor: int = 0

    enviada_em: datetime = field(default_factory=datetime.now)
    atualizada_em: datetime | None = None
    cancelada_em: datetime | None = None

    # Trazidos pela consulta de listagem.
    cliente_nome: str = ""
    documento_origem: str = ""

    @property
    def autorizada(self) -> bool:
        return self.status == "autorizado"

    @property
    def processando(self) -> bool:
        return self.status == "processando_autorizacao"

    @property
    def recusada(self) -> bool:
        return self.status == "erro_autorizacao"

    @property
    def cancelada(self) -> bool:
        return self.status == "cancelado"

    @property
    def de_verdade(self) -> bool:
        """Homologação não tem valor fiscal, por mais autorizada que esteja."""
        return self.ambiente == "producao"

    @property
    def identificacao(self) -> str:
        if self.numero:
            return f"{self.tipo.sigla} {self.numero}"
        return f"{self.tipo.sigla} sem número"


@dataclass(slots=True)
class Caixa:
    """Uma sessão de trabalho da gaveta: abre de manhã, fecha no fim do dia."""

    id: int | None = None
    aberto_em: datetime = field(default_factory=datetime.now)
    fechado_em: datetime | None = None
    aberto_por: str = ""
    fechado_por: str = ""
    fundo: int = 0
    #: Quanto o operador contou na gaveta ao fechar.
    contado: int = 0
    observacao: str = ""

    @property
    def aberto(self) -> bool:
        return self.fechado_em is None


@dataclass(slots=True)
class MovimentoCaixa:
    id: int | None = None
    caixa_id: int = 0
    tipo: TipoMovimentoCaixa = TipoMovimentoCaixa.SANGRIA
    valor: int = 0
    motivo: str = ""
    por: str = ""
    criado_em: datetime = field(default_factory=datetime.now)

    @property
    def efeito(self) -> int:
        """Suprimento soma na gaveta; sangria subtrai."""
        return self.valor if self.tipo is TipoMovimentoCaixa.SUPRIMENTO else -self.valor


@dataclass(slots=True)
class ItemCompra:
    id: int | None = None
    compra_id: int = 0
    produto_id: int = 0
    descricao: str = ""
    quantidade: int = 1
    custo_unitario: int = 0
    series: list[str] = field(default_factory=list)

    @property
    def subtotal(self) -> int:
        return self.quantidade * self.custo_unitario


@dataclass(slots=True)
class Compra:
    """Entrada de mercadoria: do fornecedor ou do cliente que troca o aparelho."""

    id: int | None = None
    numero: int = 0
    origem: OrigemCompra = OrigemCompra.FORNECEDOR
    fornecedor_id: int | None = None
    cliente_id: int | None = None
    documento: str = ""
    data: date = field(default_factory=date.today)
    frete: int = 0
    observacao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)

    itens: list[ItemCompra] = field(default_factory=list)

    # Derivados.
    origem_nome: str = ""
    total_listagem: int = 0
    linhas_listagem: int = 0

    @property
    def quantidade_de_linhas(self) -> int:
        return len(self.itens) if self.itens else self.linhas_listagem

    @property
    def identificacao(self) -> str:
        return f"C-{self.numero:05d}"

    @property
    def total_itens(self) -> int:
        if self.itens:
            return sum(item.subtotal for item in self.itens)
        return self.total_listagem

    @property
    def total(self) -> int:
        return self.total_itens + self.frete


@dataclass(slots=True)
class ContaAPagar:
    id: int | None = None
    descricao: str = ""
    categoria: str = ""
    fornecedor_id: int | None = None
    compra_id: int | None = None
    valor: int = 0
    vencimento: date = field(default_factory=date.today)
    pago_em: date | None = None
    #: Código da forma usada na baixa.
    forma: str = ""
    observacao: str = ""

    # Derivado.
    fornecedor_nome: str = ""

    @property
    def paga(self) -> bool:
        return self.pago_em is not None

    @property
    def vencida(self) -> bool:
        return not self.paga and self.vencimento < date.today()

    @property
    def dias_para_vencer(self) -> int:
        return (self.vencimento - date.today()).days


@dataclass(slots=True)
class ItemOS:
    id: int | None = None
    ordem_id: int = 0
    produto_id: int | None = None
    descricao: str = ""
    quantidade: int = 1
    valor_unitario: int = 0

    @property
    def subtotal(self) -> int:
        return self.quantidade * self.valor_unitario


@dataclass(slots=True)
class ItemChecklist:
    id: int | None = None
    ordem_id: int = 0
    tipo: TipoChecklist = TipoChecklist.ENTRADA
    descricao: str = ""
    estado: EstadoItem = EstadoItem.PENDENTE
    observacao: str = ""
    posicao: int = 0
    conferido_em: datetime | None = None
    por: str = ""


@dataclass(slots=True)
class Foto:
    id: int | None = None
    ordem_id: int = 0
    momento: MomentoFoto = MomentoFoto.ENTRADA
    arquivo: str = ""
    descricao: str = ""
    criado_em: datetime = field(default_factory=datetime.now)
    por: str = ""


@dataclass(slots=True)
class Pagamento:
    """Dinheiro que entrou. Vem de uma ordem de serviço **ou** de uma venda.

    Os dois convivem na mesma tabela porque o caixa do dia é um só: separar em
    dois lugares obrigaria a somar tudo de novo em cada relatório.
    """

    id: int | None = None
    ordem_id: int | None = None
    venda_id: int | None = None
    caixa_id: int | None = None
    valor: int = 0
    #: Código da forma cadastrada — "PIX", "DEBITO", o que a loja tiver criado.
    forma: str = "PIX"
    pago_em: date = field(default_factory=date.today)
    observacao: str = ""
    parcelas: int = 1


@dataclass(slots=True)
class EventoOS:
    id: int | None = None
    ordem_id: int = 0
    de_status: Status | None = None
    para_status: Status = Status.ORCAMENTO
    em: datetime = field(default_factory=datetime.now)
    por: str = ""
    nota: str = ""


@dataclass(slots=True)
class OrdemServico:
    id: int | None = None
    numero: int = 0
    cliente_id: int = 0
    aparelho_id: int = 0
    defeito: str = ""
    laudo: str = ""
    solucao: str = ""
    status: Status = Status.ORCAMENTO
    prioridade: Prioridade = Prioridade.NORMAL
    tecnico: str = ""
    entrada_em: date = field(default_factory=date.today)
    previsao_em: date | None = None
    entregue_em: date | None = None
    valor_servico: int = 0
    desconto: int = 0
    garantia_dias: int = 90
    observacoes: str = ""

    # Preenchidos ao carregar a ordem completa.
    itens: list[ItemOS] = field(default_factory=list)
    historico: list[EventoOS] = field(default_factory=list)

    # Campos derivados, trazidos pelas consultas de listagem.
    cliente_nome: str = ""
    aparelho_descricao: str = ""
    pago: int = 0
    #: Soma das peças vinda do banco. As listagens não carregam item por item —
    #: seria uma consulta por linha —, então trazem só este total.
    total_itens_listagem: int = 0

    @property
    def total_itens(self) -> int:
        if self.itens:
            return sum(item.subtotal for item in self.itens)
        return self.total_itens_listagem

    @property
    def total(self) -> int:
        """Mão de obra mais peças, menos desconto — nunca negativo."""
        return max(0, self.valor_servico + self.total_itens - self.desconto)

    @property
    def saldo(self) -> int:
        return max(0, self.total - self.pago)

    @property
    def atrasada(self) -> bool:
        return bool(self.status.aberto and self.previsao_em and self.previsao_em < date.today())

    @property
    def identificacao(self) -> str:
        return f"OS-{self.numero:05d}"

    @property
    def garantia_ate(self) -> date | None:
        """Fim da garantia, contado a partir da entrega."""
        if self.entregue_em is None or not self.garantia_dias:
            return None
        return self.entregue_em + timedelta(days=self.garantia_dias)

    @property
    def em_garantia(self) -> bool:
        fim = self.garantia_ate
        return bool(fim and fim >= date.today())

    @property
    def dias_de_garantia_restantes(self) -> int:
        fim = self.garantia_ate
        return max(0, (fim - date.today()).days) if fim else 0


@dataclass(slots=True)
class Indicadores:
    """Números do painel, calculados em uma única passada pelo banco."""

    abertas: int = 0
    em_reparo: int = 0
    prontas: int = 0
    atrasadas: int = 0
    a_receber: int = 0
    recebido_mes: int = 0
    produtos_para_repor: int = 0
    clientes: int = 0
    #: Lado loja: o que passou pelo balcão hoje e o que o caixa deve ter.
    vendas_hoje: int = 0
    faturamento_vendas_hoje: int = 0
    caixa_aberto: bool = False
    saldo_do_caixa: int = 0
    contas_vencidas: int = 0
