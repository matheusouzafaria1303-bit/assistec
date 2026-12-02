"""Painel: o que está na bancada e como está o caixa hoje."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..dominio import Prioridade
from ..formato import desde, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    botao,
    celula,
    celula_data,
    celula_numero,
    celula_valor,
    mensagem_vazia,
    preenchendo,
    tabela,
)


class PaginaPainel(QWidget):
    abrir_ordem = Signal(int)
    nova_ordem = Signal()
    ir_para = Signal(str)

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        nova = botao("Nova ordem de serviço", principal=True)
        nova.clicked.connect(self.nova_ordem.emit)

        raiz.addWidget(
            CabecalhoPagina("Painel", "A bancada, o balcão e o caixa de hoje em uma tela.", [nova])
        )

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QVBoxLayout(conteudo)
        camada.setContentsMargins(0, 0, 4, 0)
        camada.setSpacing(14)

        # ------------------------------------------------------- indicadores
        self.metricas: dict[str, Metrica] = {
            # A cor do ladrilho diz do que ele fala: a oficina no azul da
            # marca, o dinheiro no verde, o que pede providência no âmbar.
            "abertas": Metrica("Em aberto", "0", "ordens na oficina"),
            "em_reparo": Metrica("Em reparo", "0", "na bancada agora"),
            "prontas": Metrica("Prontas", "0", "aguardando retirada"),
            "atrasadas": Metrica("Atrasadas", "0", "passaram da previsão", matiz="perigo"),
            # Segunda fileira: o balcão.
            "vendas_hoje": Metrica("Vendas hoje", "0", "no balcão", matiz="ok"),
            "caixa": Metrica("Caixa", "fechado", "abra no início do dia", matiz="ok"),
            "a_receber": Metrica("A receber", "R$ 0,00", "saldo em aberto", matiz="ok"),
            "recebido": Metrica("Recebido no mês", "R$ 0,00", "serviços e vendas", matiz="ok"),
            "repor": Metrica("Produtos no mínimo", "0", "repor no fornecedor", matiz="alerta"),
            "contas": Metrica("Contas vencidas", "0", "em contas a pagar", matiz="alerta"),
            "clientes": Metrica("Clientes", "0", "cadastrados"),
        }

        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, indice // 4, indice % 4)
        camada.addLayout(grade)

        # ----------------------------------------------------- listas do dia
        colunas = QHBoxLayout()
        colunas.setSpacing(12)
        camada.addLayout(colunas, 1)

        ver_todas = botao("Ver todas", discreto=True)
        ver_todas.clicked.connect(lambda: self.ir_para.emit("ordens"))
        self.cartao_bancada = Cartao("Na bancada", ver_todas)

        self.grade_bancada = tabela(
            ["OS", "Cliente", "Situação", "Entrada", "Previsão", "Total"],
            estica=1,
            ordenavel=False,
        )
        self.grade_bancada.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grade_bancada.doubleClicked.connect(self._ao_abrir)
        self.grade_bancada.setMinimumHeight(260)
        self.cartao_bancada.adicionar(self.grade_bancada)

        self.vazio_bancada = mensagem_vazia(
            "Nenhuma ordem em aberto",
            "Quando um aparelho entrar na loja, abra uma OS para acompanhar o serviço.",
        )
        self.vazio_bancada.setVisible(False)
        self.cartao_bancada.adicionar(self.vazio_bancada)

        ver_estoque = botao("Produtos", discreto=True)
        ver_estoque.clicked.connect(lambda: self.ir_para.emit("estoque"))
        self.cartao_estoque = Cartao("Reposição de estoque", ver_estoque)
        # Só produto e saldo: o cartão é estreito e o fornecedor cabe na dica.
        self.lista_estoque = tabela(["Produto", "Saldo"], estica=0, ordenavel=False)
        self.lista_estoque.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lista_estoque.setMinimumHeight(260)
        self.cartao_estoque.adicionar(self.lista_estoque)

        self.vazio_estoque = mensagem_vazia(
            "Estoque em dia", "Nenhum produto atingiu o mínimo definido."
        )
        self.vazio_estoque.setVisible(False)
        self.cartao_estoque.adicionar(self.vazio_estoque)

        colunas.addWidget(self.cartao_bancada, 3)
        colunas.addWidget(self.cartao_estoque, 1)

    # ------------------------------------------------------------- interação

    def _ao_abrir(self) -> None:
        linha = self.grade_bancada.currentRow()
        if linha < 0:
            return
        item = self.grade_bancada.item(linha, 0)
        if item is not None:
            self.abrir_ordem.emit(int(item.data(Qt.ItemDataRole.UserRole)))

    # ------------------------------------------------------------ atualização

    def atualizar(self) -> None:
        indicadores = self.repo.indicadores()

        self.metricas["abertas"].atualizar(str(indicadores.abertas), "ordens na oficina")
        self.metricas["em_reparo"].atualizar(str(indicadores.em_reparo), "na bancada agora")
        self.metricas["prontas"].atualizar(
            str(indicadores.prontas),
            "aguardando retirada",
            tema.OK if indicadores.prontas else tema.TINTA,
        )
        self.metricas["atrasadas"].atualizar(
            str(indicadores.atrasadas),
            "passaram da previsão",
            tema.PERIGO if indicadores.atrasadas else tema.TINTA,
        )
        self.metricas["a_receber"].atualizar(
            reais(indicadores.a_receber), "saldo em aberto", tema.ALERTA
        )
        self.metricas["recebido"].atualizar(
            reais(indicadores.recebido_mes), "pagamentos registrados", tema.OK
        )
        self.metricas["repor"].atualizar(
            str(indicadores.produtos_para_repor),
            "repor no fornecedor",
            tema.ALERTA if indicadores.produtos_para_repor else tema.TINTA,
        )
        self.metricas["clientes"].atualizar(str(indicadores.clientes), "cadastrados")

        self.metricas["vendas_hoje"].atualizar(
            str(indicadores.vendas_hoje),
            f"{reais(indicadores.faturamento_vendas_hoje)} no balcão",
            tema.OK if indicadores.vendas_hoje else tema.TINTA,
        )
        # O caixa fechado no meio do expediente é o erro mais caro do balcão:
        # a venda sai sem entrar na conferência da gaveta.
        self.metricas["caixa"].atualizar(
            reais(indicadores.saldo_do_caixa) if indicadores.caixa_aberto else "fechado",
            "esperado na gaveta" if indicadores.caixa_aberto else "abra no início do dia",
            tema.OK if indicadores.caixa_aberto else tema.ALERTA,
        )
        self.metricas["contas"].atualizar(
            str(indicadores.contas_vencidas),
            "em contas a pagar",
            tema.PERIGO if indicadores.contas_vencidas else tema.TINTA,
        )

        self._preencher_bancada()
        self._preencher_estoque()

    def _preencher_bancada(self) -> None:
        # Urgentes primeiro; depois o que está há mais tempo na loja.
        ordens = sorted(
            self.repo.listar_ordens(apenas_abertas=True),
            key=lambda o: (o.prioridade is not Prioridade.URGENTE, o.entrada_em),
        )

        grade = self.grade_bancada
        with preenchendo(grade):
            grade.setRowCount(len(ordens))
            self._linhas_da_bancada(grade, ordens)

        grade.setVisible(bool(ordens))
        self.vazio_bancada.setVisible(not ordens)

    @staticmethod
    def _linhas_da_bancada(grade, ordens) -> None:
        for linha, ordem in enumerate(ordens):
            identificacao = ordem.identificacao
            if ordem.prioridade is Prioridade.URGENTE:
                identificacao += "  ●"

            grade.setItem(
                linha,
                0,
                celula(
                    identificacao,
                    cor=tema.PERIGO if ordem.prioridade is Prioridade.URGENTE else tema.MARCA,
                    negrito=True,
                    dado=ordem.id,
                    dica="Urgente" if ordem.prioridade is Prioridade.URGENTE else "",
                    chave=ordem.numero,
                ),
            )
            grade.setItem(linha, 1, celula(ordem.cliente_nome, negrito=True))
            grade.setItem(
                linha,
                2,
                celula(
                    ordem.status.rotulo_curto,
                    cor=tema.CORES_STATUS[ordem.status.value][1],
                    dica=ordem.status.rotulo,
                ),
            )
            grade.setItem(
                linha,
                3,
                celula_data(ordem.entrada_em, desde(ordem.entrada_em), tema.TINTA_SUAVE),
            )
            grade.setItem(
                linha,
                4,
                celula_data(
                    ordem.previsao_em,
                    cor=tema.PERIGO if ordem.atrasada else tema.TINTA_SUAVE,
                    negrito=ordem.atrasada,
                ),
            )
            grade.setItem(linha, 5, celula_valor(ordem.total, negrito=True))

    def _preencher_estoque(self) -> None:
        produtos = self.repo.listar_produtos(apenas_repor=True)
        grade = self.lista_estoque

        with preenchendo(grade):
            grade.setRowCount(len(produtos))
            for linha, produto in enumerate(produtos):
                grade.setItem(
                    linha,
                    0,
                    celula(
                        produto.nome,
                        negrito=True,
                        dica=f"{produto.codigo} · {produto.fornecedor}"
                        if produto.fornecedor
                        else produto.codigo,
                    ),
                )
                grade.setItem(
                    linha,
                    1,
                    celula_numero(
                        produto.quantidade,
                        f"{produto.quantidade} de {produto.estoque_minimo}",
                        tema.PERIGO if produto.quantidade == 0 else tema.ALERTA,
                        negrito=True,
                    ),
                )

        grade.setVisible(bool(produtos))
        self.vazio_estoque.setVisible(not produtos)
