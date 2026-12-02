"""Painel de conferência usado na entrada e na bancada.

Cada item tem três respostas possíveis e um campo de observação. A resposta é
gravada no instante do clique — no balcão, com o cliente esperando, ninguém vai
lembrar de apertar "salvar" no fim.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dominio import EstadoItem, ItemChecklist, TipoChecklist
from ..formato import data_hora
from ..repositorio import Repositorio
from . import tema
from .widgets import Etiqueta, botao, mensagem_vazia, rotulo, separador

#: Cada resposta com a cor que o balcão reconhece de longe.
#: As três respostas, com o NOME da cor de cada uma — o valor é buscado no
#: tema na hora de desenhar a linha.
RESPOSTAS: list[tuple[EstadoItem, str, str, str]] = [
    (EstadoItem.OK, "Certo", "OK", "OK_FUNDO"),
    (EstadoItem.PROBLEMA, "Problema", "PERIGO", "PERIGO_FUNDO"),
    (EstadoItem.NAO_SE_APLICA, "N/A", "TINTA_SUAVE", "REALCE"),
]


class LinhaItem(QWidget):
    """Um item conferido: descrição, as três respostas e a observação."""

    respondido = Signal(int, EstadoItem)
    observacao_alterada = Signal(int, str)
    remocao_pedida = Signal(int)

    def __init__(self, item: ItemChecklist, somente_leitura: bool = False) -> None:
        super().__init__()
        self.item = item

        camada = QVBoxLayout(self)
        camada.setContentsMargins(0, 6, 0, 6)
        camada.setSpacing(5)

        linha = QHBoxLayout()
        linha.setSpacing(6)

        self.descricao = rotulo(item.descricao, quebra=True)
        self.descricao.setMinimumWidth(220)
        linha.addWidget(self.descricao, 1)

        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)

        for estado, texto, nome_cor, nome_fundo in RESPOSTAS:
            cor, fundo = tema.cores(nome_cor, nome_fundo)
            escolha = QPushButton(texto)
            escolha.setCheckable(True)
            escolha.setCursor(Qt.CursorShape.PointingHandCursor)
            escolha.setChecked(item.estado is estado)
            escolha.setEnabled(not somente_leitura)
            escolha.setStyleSheet(
                f"QPushButton {{ border: 1px solid {tema.BORDA_FORTE}; border-radius: 6px;"
                f"padding: 4px 10px; font-size: 12px; color: {tema.TINTA_SUAVE};"
                f"background: {tema.SUPERFICIE}; }}"
                f"QPushButton:checked {{ background: {fundo}; color: {cor};"
                f"border-color: {cor}; font-weight: 600; }}"
            )
            escolha.clicked.connect(lambda _=False, e=estado: self.respondido.emit(self.item.id, e))
            self.grupo.addButton(escolha)
            linha.addWidget(escolha)

        if not somente_leitura:
            apagar = QPushButton("✕")
            apagar.setCursor(Qt.CursorShape.PointingHandCursor)
            apagar.setFixedSize(26, 26)
            apagar.setToolTip("Remover este item do checklist desta ordem")
            # O preenchimento padrão dos botões esconderia o símbolo neste tamanho.
            apagar.setStyleSheet(
                f"QPushButton {{ border: none; padding: 0; color: {tema.TINTA_FRACA};"
                f"font-size: 13px; background: transparent; }}"
                f"QPushButton:hover {{ color: {tema.PERIGO}; background: {tema.PERIGO_FUNDO};"
                f"border-radius: 6px; }}"
            )
            apagar.clicked.connect(lambda: self.remocao_pedida.emit(self.item.id))
            linha.addWidget(apagar)

        camada.addLayout(linha)

        self.observacao = QLineEdit(item.observacao)
        self.observacao.setPlaceholderText("Observação (o que foi visto, onde, em que estado)")
        self.observacao.setReadOnly(somente_leitura)
        self.observacao.editingFinished.connect(
            lambda: self.observacao_alterada.emit(self.item.id, self.observacao.text())
        )
        camada.addWidget(self.observacao)

        self.assinatura = rotulo("", "Fraco")
        camada.addWidget(self.assinatura)
        self._atualizar_assinatura()

    def _atualizar_assinatura(self) -> None:
        if self.item.conferido_em is None:
            self.assinatura.setVisible(False)
            return

        quem = f" por {self.item.por}" if self.item.por else ""
        self.assinatura.setText(
            f"{self.item.estado.rotulo}{quem} em {data_hora(self.item.conferido_em)}"
        )
        self.assinatura.setVisible(True)


class PainelChecklist(QWidget):
    """Lista completa de um checklist, com resumo no topo."""

    alterado = Signal()

    def __init__(
        self,
        repo: Repositorio,
        ordem_id: int,
        tipo: TipoChecklist,
        autor: str = "",
        somente_leitura: bool = False,
    ) -> None:
        super().__init__()
        self.repo = repo
        self.ordem_id = ordem_id
        self.tipo = tipo
        self.autor = autor
        self.somente_leitura = somente_leitura

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(8)

        topo = QHBoxLayout()
        topo.setSpacing(8)
        self.resumo = rotulo("", "Suave")
        topo.addWidget(self.resumo)
        topo.addStretch(1)

        self.selo_problemas = Etiqueta("", tema.PERIGO_FUNDO, tema.PERIGO)
        self.selo_problemas.setVisible(False)
        topo.addWidget(self.selo_problemas)

        if not somente_leitura:
            marcar_tudo = botao("Marcar tudo certo")
            marcar_tudo.setToolTip("Responde “Certo” em tudo que ainda não foi conferido")
            marcar_tudo.clicked.connect(self._marcar_tudo)
            topo.addWidget(marcar_tudo)

            novo = botao("Item avulso")
            novo.clicked.connect(self._novo_item)
            topo.addWidget(novo)

        raiz.addLayout(topo)
        raiz.addWidget(separador())

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        self.conteudo = QWidget()
        rolagem.setWidget(self.conteudo)
        self.lista = QVBoxLayout(self.conteudo)
        self.lista.setContentsMargins(0, 0, 6, 0)
        self.lista.setSpacing(0)

        self.recarregar()

    # ------------------------------------------------------------------ dados

    def recarregar(self) -> None:
        while self.lista.count():
            filho = self.lista.takeAt(0)
            widget = filho.widget()
            if widget is not None:
                widget.deleteLater()

        itens = self.repo.listar_checklist(self.ordem_id, self.tipo)

        if not itens:
            self.lista.addWidget(
                mensagem_vazia(
                    "Checklist ainda não montado",
                    "Ele é criado junto com a ordem de serviço.",
                )
            )
        else:
            for indice, item in enumerate(itens):
                linha = LinhaItem(item, self.somente_leitura)
                linha.respondido.connect(self._responder)
                linha.observacao_alterada.connect(self._anotar)
                linha.remocao_pedida.connect(self._remover)
                self.lista.addWidget(linha)

                if indice < len(itens) - 1:
                    self.lista.addWidget(separador())

        self.lista.addStretch(1)
        self._atualizar_resumo()

    def _atualizar_resumo(self) -> None:
        resumo = self.repo.resumo_checklist(self.ordem_id, self.tipo)
        faltam = resumo["total"] - resumo["respondidos"]

        if resumo["total"] == 0:
            self.resumo.setText("")
        elif faltam:
            self.resumo.setText(
                f"{resumo['respondidos']} de {resumo['total']} conferidos · faltam {faltam}"
            )
        else:
            self.resumo.setText(f"Checklist completo — {resumo['total']} itens conferidos")

        if resumo["problemas"]:
            self.selo_problemas.aplicar(
                f"{resumo['problemas']} com problema", tema.PERIGO_FUNDO, tema.PERIGO
            )
            self.selo_problemas.setVisible(True)
        else:
            self.selo_problemas.setVisible(False)

    # ----------------------------------------------------------------- ações

    def _responder(self, item_id: int, estado: EstadoItem) -> None:
        self.repo.responder_item(item_id, estado, por=self.autor)
        self.recarregar()
        self.alterado.emit()

    def _anotar(self, item_id: int, texto: str) -> None:
        item = next(
            (i for i in self.repo.listar_checklist(self.ordem_id, self.tipo) if i.id == item_id),
            None,
        )
        if item is None or item.observacao == texto.strip():
            return

        self.repo.responder_item(item_id, item.estado, texto, self.autor or item.por)
        self.alterado.emit()

    def _remover(self, item_id: int) -> None:
        resposta = QMessageBox.question(
            self, "Remover item", "Tirar este item do checklist desta ordem?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_item_checklist(item_id)
            self.recarregar()
            self.alterado.emit()

    def _novo_item(self) -> None:
        texto, confirmou = QInputDialog.getText(
            self, "Item avulso", "O que mais precisa ser conferido nesta ordem?"
        )
        if confirmou and texto.strip():
            self.repo.adicionar_item_checklist(self.ordem_id, self.tipo, texto)
            self.recarregar()
            self.alterado.emit()

    def _marcar_tudo(self) -> None:
        pendentes = [
            item
            for item in self.repo.listar_checklist(self.ordem_id, self.tipo)
            if item.estado is EstadoItem.PENDENTE
        ]
        if not pendentes:
            return

        resposta = QMessageBox.question(
            self,
            "Marcar tudo certo",
            f"Responder “Certo” em {len(pendentes)} item(ns) ainda não conferido(s)?",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        for item in pendentes:
            self.repo.responder_item(item.id, EstadoItem.OK, por=self.autor)

        self.recarregar()
        self.alterado.emit()


class DialogoChecklists(QDialog):
    """Mostra as conferências de uma ordem já feita, para consulta.

    É o que a ficha do cliente abre quando alguém pergunta "mas o aparelho já
    chegou assim?" — as respostas vêm com quem conferiu e quando.
    """

    def __init__(self, pai: QWidget | None, repo: Repositorio, ordem) -> None:
        super().__init__(pai)
        self.setWindowTitle(f"Conferências da {ordem.identificacao}")
        self.setModal(True)
        self.resize(720, 640)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(16, 14, 16, 14)
        raiz.setSpacing(10)

        raiz.addWidget(
            rotulo(f"{ordem.identificacao} · {ordem.aparelho_descricao}", "TituloPagina")
        )
        raiz.addWidget(rotulo(f"{ordem.cliente_nome} · {ordem.status.rotulo}", "DescricaoPagina"))

        abas = QTabWidget()
        for tipo in TipoChecklist:
            painel = PainelChecklist(repo, ordem.id, tipo, somente_leitura=True)
            caixa = QWidget()
            camada = QVBoxLayout(caixa)
            camada.setContentsMargins(12, 12, 12, 12)
            camada.addWidget(painel)

            resumo = repo.resumo_checklist(ordem.id, tipo)
            nome = "Entrada" if tipo is TipoChecklist.ENTRADA else "Bancada"
            abas.addTab(caixa, f"{nome} ({resumo['respondidos']}/{resumo['total']})")

        raiz.addWidget(abas, 1)

        fechar = botao("Fechar", principal=True)
        fechar.clicked.connect(self.accept)
        rodape = QHBoxLayout()
        rodape.addStretch(1)
        rodape.addWidget(fechar)
        raiz.addLayout(rodape)
