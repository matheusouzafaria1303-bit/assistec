"""Prévia da importação de produtos.

Importar planilha é operação que mexe no cadastro inteiro de uma vez. Por isso
nada é gravado antes de a pessoa ver, linha a linha, o que vai entrar, o que vai
mudar e o que foi recusado — e por quê.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..importacao import Leitura, LinhaLida
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    Etiqueta,
    celula,
    celula_numero,
    celula_valor,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)


class DialogoImportacao(QDialog):
    """Mostra o que a planilha traria e só grava depois do "Importar"."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, leitura: Leitura) -> None:
        super().__init__(pai)
        self.repo = repo
        self.leitura = leitura

        self.setWindowTitle("Conferir a importação")
        self.setModal(True)
        self.resize(900, 620)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 16, 18, 16)
        raiz.setSpacing(12)

        raiz.addWidget(self._montar_resumo())

        self.abas = QTabWidget()
        self.abas.addTab(
            self._aba(leitura.novos, "Nenhum produto novo nesta planilha."),
            f"Vão entrar ({len(leitura.novos)})",
        )
        self.abas.addTab(
            self._aba(leitura.atualizados, "Nenhum produto já cadastrado foi encontrado."),
            f"Vão ser atualizados ({len(leitura.atualizados)})",
        )
        self.abas.addTab(self._aba_recusados(), f"Recusados ({len(leitura.recusados)})")
        raiz.addWidget(self.abas, 1)

        self.atualizar_existentes = QCheckBox(
            "Atualizar os produtos que já existem (nome, preço, custo e categoria)"
        )
        self.atualizar_existentes.setChecked(True)
        raiz.addWidget(self.atualizar_existentes)

        raiz.addWidget(
            rotulo(
                "O saldo em estoque não é sobrescrito: quem manda nele é a movimentação, "
                "e uma planilha desatualizada apagaria a contagem real da prateleira. "
                "Para acertar saldo, use o ajuste de inventário em Produtos.",
                "Fraco",
                quebra=True,
            )
        )

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        importar = botoes.button(QDialogButtonBox.StandardButton.Ok)
        importar.setText(f"Importar {len(leitura.novos) + len(leitura.atualizados)} produto(s)")
        importar.setObjectName("Principal")
        importar.setEnabled(bool(leitura.novos or leitura.atualizados))
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._importar)
        botoes.rejected.connect(self.reject)
        raiz.addWidget(botoes)

        self.resultado: dict = {}

    # ---------------------------------------------------------------- partes

    def _montar_resumo(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(6)

        linha = QHBoxLayout()
        linha.setSpacing(8)
        linha.addWidget(Etiqueta(f"{len(self.leitura.novos)} novos", tema.OK_FUNDO, tema.OK))
        linha.addWidget(
            Etiqueta(f"{len(self.leitura.atualizados)} atualizados", tema.MARCA_FUNDO, tema.MARCA)
        )
        if self.leitura.recusados:
            linha.addWidget(
                Etiqueta(f"{len(self.leitura.recusados)} recusados", tema.PERIGO_FUNDO, tema.PERIGO)
            )
        linha.addStretch(1)
        camada.addLayout(linha)

        reconhecidas = ", ".join(sorted(self.leitura.colunas_reconhecidas))
        texto = f"Colunas reconhecidas: {reconhecidas}."
        if self.leitura.colunas_ignoradas:
            texto += " Ignoradas: " + ", ".join(self.leitura.colunas_ignoradas) + "."
        camada.addWidget(rotulo(texto, "Suave", quebra=True))

        return caixa

    def _aba(self, linhas: list[LinhaLida], vazio: str) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)

        grade = tabela(
            ["Linha", "Código", "Produto", "Tipo", "Qtd.", "Custo", "Preço"],
            estica=2,
            ordenavel=False,
        )
        with preenchendo(grade):
            grade.setRowCount(len(linhas))
            for indice, lida in enumerate(linhas):
                produto = lida.produto
                grade.setItem(indice, 0, celula_numero(lida.numero, cor=tema.TINTA_FRACA))
                grade.setItem(indice, 1, celula(produto.codigo, cor=tema.TINTA_SUAVE))
                grade.setItem(indice, 2, celula(produto.descricao_curta, negrito=True))
                grade.setItem(indice, 3, celula(produto.tipo.rotulo, cor=tema.TINTA_SUAVE))
                grade.setItem(indice, 4, celula_numero(produto.quantidade))
                grade.setItem(indice, 5, celula_valor(produto.custo, tema.TINTA_SUAVE))
                grade.setItem(indice, 6, celula_valor(produto.preco, negrito=True))

        camada.addWidget(grade)
        if not linhas:
            camada.addWidget(mensagem_vazia("Nada aqui", vazio))
            grade.setVisible(False)
        return caixa

    def _aba_recusados(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)

        grade = tabela(["Linha", "Motivo"], estica=1, ordenavel=False)
        with preenchendo(grade):
            grade.setRowCount(len(self.leitura.recusados))
            for indice, lida in enumerate(self.leitura.recusados):
                grade.setItem(indice, 0, celula_numero(lida.numero, cor=tema.TINTA_FRACA))
                grade.setItem(indice, 1, celula(lida.problema, cor=tema.PERIGO))

        camada.addWidget(grade)
        if not self.leitura.recusados:
            camada.addWidget(
                mensagem_vazia("Nada recusado", "Todas as linhas da planilha foram entendidas.")
            )
            grade.setVisible(False)
        return caixa

    # ---------------------------------------------------------------- ação

    def _importar(self) -> None:
        from ..importacao import gravar

        self.resultado = gravar(self.leitura, self.repo, self.atualizar_existentes.isChecked())
        self.accept()


class DialogoBuscaDeCliente(QDialog):
    """Busca de cliente para o balcão, com cadastro rápido no mesmo lugar.

    Uma lista suspensa com todos os clientes deixa de servir na centésima
    linha; aqui se digita parte do nome ou do telefone.
    """

    def __init__(self, pai: QWidget | None, repo: Repositorio) -> None:
        super().__init__(pai)
        self.repo = repo
        self.cliente_id: int | None = None

        self.setWindowTitle("Quem é o cliente")
        self.setModal(True)
        self.resize(560, 480)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 16, 18, 16)
        raiz.setSpacing(10)

        from .widgets import botao, campo_busca

        self.busca = campo_busca("Nome, telefone, documento ou cidade")
        self.busca.textChanged.connect(self._preencher)
        self.busca.returnPressed.connect(self._escolher_primeiro)
        raiz.addWidget(self.busca)

        self.grade = tabela(["Cliente", "Telefone", "Cidade"], estica=0, ordenavel=False)
        self.grade.itemDoubleClicked.connect(lambda _: self._confirmar())
        raiz.addWidget(self.grade, 1)

        self.vazio = mensagem_vazia(
            "Nenhum cliente encontrado", "Cadastre agora mesmo, sem sair da venda."
        )
        raiz.addWidget(self.vazio)

        acoes = QHBoxLayout()
        novo = botao("Cadastrar cliente")
        novo.clicked.connect(self._novo_cliente)
        acoes.addWidget(novo)

        consumidor = botao("Sem cliente (consumidor)")
        consumidor.clicked.connect(self._sem_cliente)
        acoes.addWidget(consumidor)
        acoes.addStretch(1)

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.button(QDialogButtonBox.StandardButton.Ok).setText("Usar este cliente")
        botoes.button(QDialogButtonBox.StandardButton.Ok).setObjectName("Principal")
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._confirmar)
        botoes.rejected.connect(self.reject)
        acoes.addWidget(botoes)
        raiz.addLayout(acoes)

        self._preencher()
        self.busca.setFocus()

    def _preencher(self) -> None:
        clientes = self.repo.listar_clientes(self.busca.text())[:60]

        with preenchendo(self.grade):
            self.grade.setRowCount(len(clientes))
            for linha, cliente in enumerate(clientes):
                from ..formato import telefone as formatar_telefone

                self.grade.setItem(linha, 0, celula(cliente.nome, negrito=True, dado=cliente.id))
                self.grade.setItem(linha, 1, celula(formatar_telefone(cliente.telefone) or "—"))
                self.grade.setItem(linha, 2, celula(cliente.cidade or "—", cor=tema.TINTA_SUAVE))

        self.grade.setVisible(bool(clientes))
        self.vazio.setVisible(not clientes)
        if clientes:
            self.grade.selectRow(0)

    def _escolher_primeiro(self) -> None:
        if self.grade.rowCount():
            self.grade.selectRow(0)
            self._confirmar()

    def _confirmar(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            return
        item = self.grade.item(linha, 0)
        self.cliente_id = int(item.data(Qt.ItemDataRole.UserRole))
        self.accept()

    def _sem_cliente(self) -> None:
        self.cliente_id = None
        self.accept()

    def _novo_cliente(self) -> None:
        from .dialogos import DialogoCliente

        dialogo = DialogoCliente(self, self.repo)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        # O cadastro devolve o id gravado; o cliente já sai escolhido.
        self.cliente_id = dialogo.id_salvo
        self.accept()
