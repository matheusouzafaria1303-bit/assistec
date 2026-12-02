"""Compras e fornecedores.

Entrada de mercadoria é o outro lado da venda: sem ela o estoque nunca sobe e o
custo do produto fica congelado no valor do cadastro inicial. Aqui também entra
o aparelho usado que o cliente deixa na troca.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dominio import OrigemCompra
from ..formato import documento as formatar_documento
from ..formato import reais
from ..formato import telefone as formatar_telefone
from ..repositorio import Repositorio
from . import tema
from .dialogos_loja import DialogoCompra, DialogoFornecedor
from .widgets import (
    CabecalhoPagina,
    Cartao,
    alinhar_pela_base,
    botao,
    campo_busca,
    campo_com_rotulo,
    campo_data,
    celula,
    celula_data,
    celula_numero,
    celula_valor,
    data_do_campo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    selecionar_por_dado,
    tabela,
)


class PaginaCompras(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        nova = botao("Nova entrada", principal=True)
        nova.clicked.connect(self._nova_compra)

        novo_fornecedor = botao("Novo fornecedor")
        novo_fornecedor.clicked.connect(self._novo_fornecedor)

        raiz.addWidget(
            CabecalhoPagina(
                "Compras",
                "Entrada de mercadoria, custo atualizado e o cadastro de quem fornece.",
                [nova, novo_fornecedor],
            )
        )

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_entradas(), "Entradas")
        self.abas.addTab(self._aba_fornecedores(), "Fornecedores")
        raiz.addWidget(self.abas, 1)

        self.atualizar()

    # -------------------------------------------------------------- entradas

    def _aba_entradas(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(10)

        hoje = date.today()
        self.de = campo_data(hoje.replace(day=1))
        self.ate = campo_data(hoje)
        self.de.dateChanged.connect(self.atualizar)
        self.ate.dateChanged.connect(self.atualizar)

        self.busca = campo_busca("Número, fornecedor ou documento")
        self.busca.textChanged.connect(self.atualizar)

        filtros = QHBoxLayout()
        filtros.addWidget(self.busca)
        filtros.addWidget(campo_com_rotulo("De", self.de))
        filtros.addWidget(campo_com_rotulo("Até", self.ate))
        filtros.addStretch(1)

        self.total_periodo = rotulo("", negrito=True)
        filtros.addWidget(self.total_periodo)
        camada.addLayout(alinhar_pela_base(filtros))

        cartao = Cartao("Entradas de mercadoria")
        self.grade = tabela(
            ["Entrada", "Data", "Origem", "De quem", "Documento", "Itens", "Total"],
            estica=3,
            ordenar_por=(1, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemDoubleClicked.connect(lambda _: self._ver_itens())
        self.grade.setToolTip("Dê dois cliques para ver o que entrou.")
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhuma entrada no período",
            "Registre a chegada da mercadoria: é o que sobe o estoque e atualiza o custo.",
        )
        cartao.adicionar(self.vazio)

        acoes = QHBoxLayout()
        acoes.addStretch(1)
        ver = botao("Ver o que entrou")
        ver.clicked.connect(self._ver_itens)
        acoes.addWidget(ver)
        cartao.adicionar(acoes)
        camada.addWidget(cartao, 1)

        self.cartao_itens = Cartao("Itens da entrada")
        self.grade_itens = tabela(
            ["Produto", "Quantidade", "Custo unitário", "Subtotal"], estica=0, ordenavel=False
        )
        self.grade_itens.setMaximumHeight(180)
        self.cartao_itens.adicionar(self.grade_itens)
        self.cartao_itens.setVisible(False)
        camada.addWidget(self.cartao_itens)

        return caixa

    # ---------------------------------------------------------- fornecedores

    def _aba_fornecedores(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(10)

        self.busca_fornecedor = campo_busca("Nome, documento, telefone ou e-mail")
        self.busca_fornecedor.textChanged.connect(self._preencher_fornecedores)
        camada.addWidget(self.busca_fornecedor)

        cartao = Cartao("Fornecedores")
        self.grade_fornecedores = tabela(
            ["Nome", "Documento", "Telefone", "E-mail", "Entradas"], estica=0
        )
        self.grade_fornecedores.itemDoubleClicked.connect(lambda _: self._editar_fornecedor())
        self.grade_fornecedores.setToolTip("Dê dois cliques para editar.")
        cartao.adicionar(self.grade_fornecedores)

        self.vazio_fornecedores = mensagem_vazia(
            "Nenhum fornecedor cadastrado",
            "Cadastre quem vende as peças e os aparelhos para a loja.",
        )
        cartao.adicionar(self.vazio_fornecedores)

        acoes = QHBoxLayout()
        acoes.addStretch(1)
        editar = botao("Editar")
        editar.clicked.connect(self._editar_fornecedor)
        acoes.addWidget(editar)
        excluir = botao("Excluir", perigo=True)
        excluir.clicked.connect(self._excluir_fornecedor)
        acoes.addWidget(excluir)
        cartao.adicionar(acoes)

        camada.addWidget(cartao, 1)
        return caixa

    # ---------------------------------------------------------------- ações

    def _nova_compra(self) -> None:
        if not self.repo.listar_produtos(incluir_inativos=False):
            QMessageBox.information(
                self,
                "Nenhum produto cadastrado",
                "Cadastre o produto em Produtos antes de dar entrada nele.",
            )
            return

        dialogo = DialogoCompra(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar()

    def _novo_fornecedor(self) -> None:
        if DialogoFornecedor(self, self.repo).exec() == QDialog.DialogCode.Accepted:
            self.abas.setCurrentIndex(1)
            self.atualizar()

    def _fornecedor_selecionado(self):
        linha = self.grade_fornecedores.currentRow()
        if linha < 0:
            return None
        item = self.grade_fornecedores.item(linha, 0)
        return self.repo.obter_fornecedor(int(item.data(Qt.ItemDataRole.UserRole)))

    def _editar_fornecedor(self) -> None:
        fornecedor = self._fornecedor_selecionado()
        if fornecedor is None:
            QMessageBox.information(
                self, "Nenhum fornecedor escolhido", "Selecione quem você quer editar."
            )
            return

        if DialogoFornecedor(self, self.repo, fornecedor).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _excluir_fornecedor(self) -> None:
        fornecedor = self._fornecedor_selecionado()
        if fornecedor is None:
            QMessageBox.information(
                self, "Nenhum fornecedor escolhido", "Selecione quem você quer excluir."
            )
            return

        entradas = self.repo.fornecedor_tem_compras(fornecedor.id)
        if entradas:
            QMessageBox.warning(
                self,
                "Fornecedor com histórico",
                f"{fornecedor.nome} aparece em {entradas} entrada(s). Excluir apagaria a "
                "origem dessas compras.",
            )
            return

        resposta = QMessageBox.question(
            self, "Excluir fornecedor", f"Excluir {fornecedor.nome} do cadastro?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_fornecedor(fornecedor.id)
            self.atualizar()

    def _ver_itens(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            QMessageBox.information(
                self, "Nenhuma entrada escolhida", "Selecione a entrada que quer conferir."
            )
            return

        item = self.grade.item(linha, 0)
        compra = self.repo.obter_compra(int(item.data(Qt.ItemDataRole.UserRole)))
        if compra is None:
            return

        self.cartao_itens.setVisible(True)
        with preenchendo(self.grade_itens):
            self.grade_itens.setRowCount(len(compra.itens))
            for indice, entrada in enumerate(compra.itens):
                self.grade_itens.setItem(indice, 0, celula(entrada.descricao, negrito=True))
                self.grade_itens.setItem(indice, 1, celula_numero(entrada.quantidade))
                self.grade_itens.setItem(indice, 2, celula_valor(entrada.custo_unitario))
                self.grade_itens.setItem(indice, 3, celula_valor(entrada.subtotal))

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        de = data_do_campo(self.de) or date.today()
        ate = data_do_campo(self.ate) or date.today()
        if de > ate:
            de, ate = ate, de

        compras = self.repo.listar_compras(busca=self.busca.text(), de=de, ate=ate)

        with preenchendo(self.grade):
            self.grade.setRowCount(len(compras))
            for linha, compra in enumerate(compras):
                identificacao = celula(compra.identificacao, negrito=True, chave=compra.numero)
                identificacao.setData(Qt.ItemDataRole.UserRole, compra.id)
                self.grade.setItem(linha, 0, identificacao)
                self.grade.setItem(linha, 1, celula_data(compra.data))
                self.grade.setItem(
                    linha,
                    2,
                    celula(
                        compra.origem.rotulo,
                        cor=(
                            tema.MARCA
                            if compra.origem is OrigemCompra.CLIENTE
                            else tema.TINTA_SUAVE
                        ),
                    ),
                )
                self.grade.setItem(linha, 3, celula(compra.origem_nome))
                self.grade.setItem(linha, 4, celula(compra.documento or "—", cor=tema.TINTA_SUAVE))
                self.grade.setItem(linha, 5, celula_numero(compra.quantidade_de_linhas))
                self.grade.setItem(linha, 6, celula_valor(compra.total, negrito=True))

        self.grade.setVisible(bool(compras))
        self.vazio.setVisible(not compras)
        self.cartao_itens.setVisible(False)

        total = sum(c.total for c in compras)
        self.total_periodo.setText(f"{len(compras)} entrada(s) · {reais(total)}")

        self._preencher_fornecedores()

    def _preencher_fornecedores(self) -> None:
        escolhido = None
        if self.grade_fornecedores.currentRow() >= 0:
            item = self.grade_fornecedores.item(self.grade_fornecedores.currentRow(), 0)
            escolhido = item.data(Qt.ItemDataRole.UserRole) if item else None

        fornecedores = self.repo.listar_fornecedores(self.busca_fornecedor.text())
        entradas = self.repo.entradas_por_fornecedor()

        with preenchendo(self.grade_fornecedores):
            self.grade_fornecedores.setRowCount(len(fornecedores))
            for linha, fornecedor in enumerate(fornecedores):
                nome = celula(fornecedor.nome, negrito=True)
                nome.setData(Qt.ItemDataRole.UserRole, fornecedor.id)
                self.grade_fornecedores.setItem(linha, 0, nome)
                self.grade_fornecedores.setItem(
                    linha, 1, celula(formatar_documento(fornecedor.documento) or "—")
                )
                self.grade_fornecedores.setItem(
                    linha, 2, celula(formatar_telefone(fornecedor.telefone) or "—")
                )
                self.grade_fornecedores.setItem(
                    linha, 3, celula(fornecedor.email or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_fornecedores.setItem(
                    linha, 4, celula_numero(entradas.get(fornecedor.id, 0))
                )

        self.grade_fornecedores.setVisible(bool(fornecedores))
        self.vazio_fornecedores.setVisible(not fornecedores)

        if escolhido is not None:
            selecionar_por_dado(self.grade_fornecedores, escolhido)
