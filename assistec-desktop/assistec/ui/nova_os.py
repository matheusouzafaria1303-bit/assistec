"""Abertura de ordem de serviço: cliente, aparelho e o que o cliente relatou."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import checklist
from ..configuracao import ConfigLoja
from ..dominio import OrdemServico, Papel, Prioridade
from ..formato import centavos, data_curta
from ..formato import telefone as formatar_telefone
from ..repositorio import Repositorio
from . import tema
from .dialogos import DialogoAparelho, DialogoCliente
from .widgets import (
    Cartao,
    botao,
    campo_busca,
    campo_com_rotulo,
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    combo,
    data_do_campo,
    rotulo,
)


class DialogoNovaOS(QDialog):
    """Passo a passo curto: quem trouxe, o que trouxe, qual o problema."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__(pai)
        self.repo = repo
        self.loja = loja
        self.ordem_id: int | None = None

        self.setWindowTitle("Nova ordem de serviço")
        self.setModal(True)
        self.resize(940, 680)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 16, 18, 16)
        raiz.setSpacing(12)

        raiz.addWidget(rotulo("Nova ordem de serviço", "TituloPagina"))
        raiz.addWidget(
            rotulo(
                "Registre o cliente, o aparelho e o defeito relatado na entrada.", "DescricaoPagina"
            )
        )

        # --------------------------------------------- escolha de cliente
        colunas = QHBoxLayout()
        colunas.setSpacing(12)
        raiz.addLayout(colunas, 1)

        novo_cliente = botao("Cadastrar")
        novo_cliente.clicked.connect(self._novo_cliente)
        cartao_cliente = Cartao("1. Cliente", novo_cliente)

        self.busca = campo_busca("Buscar por nome, telefone ou documento…")
        self.busca.textChanged.connect(self._carregar_clientes)
        cartao_cliente.adicionar(self.busca)

        self.lista_clientes = QListWidget()
        self.lista_clientes.setMinimumHeight(210)
        self.lista_clientes.currentItemChanged.connect(self._ao_trocar_cliente)
        cartao_cliente.adicionar(self.lista_clientes)

        # -------------------------------------------- escolha de aparelho
        self.novo_aparelho = botao("Cadastrar")
        self.novo_aparelho.clicked.connect(self._novo_aparelho)
        self.novo_aparelho.setEnabled(False)
        cartao_aparelho = Cartao("2. Aparelho", self.novo_aparelho)

        self.lista_aparelhos = QListWidget()
        self.lista_aparelhos.setMinimumHeight(210)
        self.lista_aparelhos.currentItemChanged.connect(self._conferir_garantia)
        cartao_aparelho.adicionar(self.lista_aparelhos)
        self.aviso_aparelho = rotulo("Escolha o cliente primeiro.", "Fraco")
        cartao_aparelho.adicionar(self.aviso_aparelho)

        # Avisa se o aparelho voltou dentro da garantia do último serviço.
        self.aviso_garantia = rotulo("", quebra=True)
        self.aviso_garantia.setVisible(False)
        cartao_aparelho.adicionar(self.aviso_garantia)

        colunas.addWidget(cartao_cliente, 1)
        colunas.addWidget(cartao_aparelho, 1)

        # ----------------------------------------------------- atendimento
        cartao_dados = Cartao("3. Atendimento")
        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)

        self.defeito = QPlainTextEdit()
        self.defeito.setPlaceholderText(
            "Descreva com as palavras do cliente: quando começou, "
            "o que já tentaram, se caiu ou molhou…"
        )
        self.defeito.setFixedHeight(72)

        self.prioridade = combo([("Normal", Prioridade.NORMAL), ("Urgente", Prioridade.URGENTE)])
        # Os técnicos vêm do cadastro da equipe, não de uma lista de texto.
        self.tecnico = combo(
            [("A definir", "")]
            + [
                (p.tratamento, p.nome)
                for p in repo.listar_pessoas(papel=Papel.TECNICO, apenas_ativas=True)
            ]
        )
        self.previsao = campo_data(date.today() + timedelta(days=3), permitir_vazio=True)
        self.garantia = campo_inteiro(3650)
        self.garantia.setValue(loja.garantia_padrao_dias)
        self.valor = campo_dinheiro()

        grade.addWidget(
            campo_com_rotulo(
                "Defeito relatado pelo cliente",
                self.defeito,
                "Este texto sai na ficha de entrada assinada pelo cliente.",
            ),
            0,
            0,
            1,
            4,
        )
        grade.addWidget(campo_com_rotulo("Prioridade", self.prioridade), 1, 0)
        grade.addWidget(campo_com_rotulo("Técnico", self.tecnico), 1, 1)
        grade.addWidget(campo_com_rotulo("Previsão de entrega", self.previsao), 1, 2)
        grade.addWidget(campo_com_rotulo("Garantia (dias)", self.garantia), 1, 3)
        grade.addWidget(
            campo_com_rotulo(
                "Mão de obra estimada", self.valor, "As peças entram depois, na tela da OS."
            ),
            2,
            0,
        )

        self.observacoes = QPlainTextEdit()
        self.observacoes.setPlaceholderText(
            "Combinações com o cliente, estado do aparelho, riscos…"
        )
        self.observacoes.setFixedHeight(52)
        grade.addWidget(campo_com_rotulo("Observações internas", self.observacoes), 2, 1, 1, 3)

        cartao_dados.adicionar(grade)
        raiz.addWidget(cartao_dados)

        # ---------------------------------------------------------- rodapé
        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.confirmar = botoes.button(QDialogButtonBox.StandardButton.Ok)
        self.confirmar.setText("Abrir ordem de serviço")
        self.confirmar.setObjectName("Principal")
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._abrir)
        botoes.rejected.connect(self.reject)

        rodape = QHBoxLayout()
        rodape.addWidget(
            rotulo("A ordem é aberta em “Em orçamento” e fica gravada neste computador.", "Fraco")
        )
        rodape.addStretch(1)
        rodape.addWidget(botoes)
        raiz.addLayout(rodape)

        self._carregar_clientes()

    # ------------------------------------------------------------- clientes

    def _carregar_clientes(self) -> None:
        self.lista_clientes.clear()
        for cliente in self.repo.listar_clientes(self.busca.text()):
            item = QListWidgetItem(f"{cliente.nome}\n{formatar_telefone(cliente.telefone)}")
            item.setData(Qt.ItemDataRole.UserRole, cliente.id)
            self.lista_clientes.addItem(item)

        if self.lista_clientes.count() == 1:
            self.lista_clientes.setCurrentRow(0)

    def _cliente_atual(self) -> int | None:
        item = self.lista_clientes.currentItem()
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _ao_trocar_cliente(self) -> None:
        cliente_id = self._cliente_atual()
        self.novo_aparelho.setEnabled(cliente_id is not None)
        self._carregar_aparelhos()

    def _novo_cliente(self) -> None:
        dialogo = DialogoCliente(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted and dialogo.id_salvo:
            self.busca.clear()
            self._carregar_clientes()
            self._selecionar(self.lista_clientes, dialogo.id_salvo)

    # ------------------------------------------------------------ aparelhos

    def _carregar_aparelhos(self) -> None:
        self.lista_aparelhos.clear()
        cliente_id = self._cliente_atual()

        if cliente_id is None:
            self.aviso_aparelho.setText("Escolha o cliente primeiro.")
            self.aviso_aparelho.setVisible(True)
            return

        aparelhos = self.repo.listar_aparelhos(cliente_id)
        for aparelho in aparelhos:
            detalhe = " · ".join(filter(None, [aparelho.tipo, aparelho.serie, aparelho.cor]))
            item = QListWidgetItem(f"{aparelho.descricao}\n{detalhe}")
            item.setData(Qt.ItemDataRole.UserRole, aparelho.id)
            self.lista_aparelhos.addItem(item)

        if aparelhos:
            self.lista_aparelhos.setCurrentRow(0)
            self.aviso_aparelho.setVisible(False)
        else:
            self.aviso_aparelho.setText("Nenhum aparelho cadastrado para este cliente.")
            self.aviso_aparelho.setVisible(True)

    def _conferir_garantia(self) -> None:
        item = self.lista_aparelhos.currentItem()
        if item is None:
            self.aviso_garantia.setVisible(False)
            return

        anterior = self.repo.garantia_vigente(int(item.data(Qt.ItemDataRole.UserRole)))
        if anterior is None:
            self.aviso_garantia.setVisible(False)
            return

        self.aviso_garantia.setText(
            f"Atenção: este aparelho está na garantia da {anterior.identificacao}, "
            f"entregue em {data_curta(anterior.entregue_em)} — "
            f"vale até {data_curta(anterior.garantia_ate)} "
            f"({anterior.dias_de_garantia_restantes} dias restantes)."
        )
        self.aviso_garantia.setStyleSheet(
            f"background: {tema.ALERTA_FUNDO}; color: {tema.ALERTA};"
            f"border-radius: 6px; padding: 7px 9px;"
        )
        self.aviso_garantia.setVisible(True)

    def _novo_aparelho(self) -> None:
        cliente_id = self._cliente_atual()
        if cliente_id is None:
            return

        dialogo = DialogoAparelho(self, self.repo, cliente_id)
        if dialogo.exec() == QDialog.DialogCode.Accepted and dialogo.id_salvo:
            self._carregar_aparelhos()
            self._selecionar(self.lista_aparelhos, dialogo.id_salvo)

    @staticmethod
    def _selecionar(lista: QListWidget, identificador: int) -> None:
        for indice in range(lista.count()):
            if lista.item(indice).data(Qt.ItemDataRole.UserRole) == identificador:
                lista.setCurrentRow(indice)
                return

    # -------------------------------------------------------------- criação

    def _abrir(self) -> None:
        cliente_id = self._cliente_atual()
        item_aparelho = self.lista_aparelhos.currentItem()

        if cliente_id is None:
            QMessageBox.warning(self, "Falta o cliente", "Escolha ou cadastre o cliente.")
            return
        if item_aparelho is None:
            QMessageBox.warning(self, "Falta o aparelho", "Escolha ou cadastre o aparelho.")
            return
        if not self.defeito.toPlainText().strip():
            QMessageBox.warning(
                self, "Falta o defeito", "Descreva o defeito relatado pelo cliente."
            )
            self.defeito.setFocus()
            return

        self.ordem_id = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=cliente_id,
                aparelho_id=int(item_aparelho.data(Qt.ItemDataRole.UserRole)),
                defeito=self.defeito.toPlainText(),
                prioridade=self.prioridade.currentData(),
                tecnico=self.tecnico.currentData() or "",
                entrada_em=date.today(),
                previsao_em=data_do_campo(self.previsao),
                valor_servico=centavos(self.valor.value()),
                garantia_dias=self.garantia.value(),
                observacoes=self.observacoes.toPlainText(),
            )
        )

        # O checklist de entrada precisa existir agora: é preenchido no balcão,
        # com o cliente ainda presente.
        checklist.criar_para_ordem(self.repo, self.ordem_id)
        self.accept()
