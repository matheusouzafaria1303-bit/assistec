"""A janela do caixa: só o balcão, para o computador da frente da loja.

O sistema completo tem catorze telas, e quem está atendendo uma fila não usa
nenhuma delas além de duas: vender e cuidar da gaveta. Este é o mesmo programa
reduzido a isso — mesmo banco, mesmas regras, mesma venda.

Onde o banco está é a primeira pergunta, e é feita uma vez só: no próprio
computador, ou numa pasta da rede compartilhada pela máquina do escritório.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import banco, configuracao, local
from ..configuracao import ConfigLoja
from ..repositorio import Repositorio
from . import icones, tema
from .caixa import PaginaCaixa
from .dialogos import DialogoBase
from .pdv import PaginaPDV
from .widgets import botao, combo, rotulo

#: As duas telas do caixa. Não há mais nada aqui de propósito: relatório,
#: estoque e cadastro são trabalho de escritório, e ficam no sistema completo.
TELAS = [("pdv", "Balcão"), ("caixa", "Caixa")]


class DialogoOndeEstaOBanco(DialogoBase):
    """A primeira pergunta do balcão: de qual banco ele vai trabalhar.

    Errar aqui é o pior engano possível — apontar para a pasta errada faz o
    balcão criar um banco vazio e a loja aparecer sem nenhum produto. Por isso
    a tela avisa antes, e com todas as letras, quando a pasta escolhida ainda
    não tem banco nenhum.
    """

    def __init__(self, pai: QWidget | None = None) -> None:
        super().__init__(pai, "Onde estão os dados da loja?", 620)
        self.caminho: Path | None = None

        self.onde = combo(
            [
                ("Neste computador", "LOCAL"),
                ("Em outro computador da loja, numa pasta compartilhada", "REDE"),
            ]
        )
        self.onde.currentIndexChanged.connect(self._ao_trocar)

        self.pasta = botao("Escolher a pasta…")
        self.pasta.clicked.connect(self._escolher)
        self.escolhida: Path | None = None

        self.adicionar("Os dados ficam", self.onde, 0, 0, 2)
        self.adicionar(
            "Pasta na rede",
            self.pasta,
            1,
            0,
            2,
            dica="A mesma pasta que o computador do escritório usa.",
        )

        self.aviso = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso, 2, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Usar este banco")
        self._ao_trocar()

    # ----------------------------------------------------------------- ações

    def _na_rede(self) -> bool:
        return self.onde.currentData() == "REDE"

    def _ao_trocar(self) -> None:
        self.pasta.setEnabled(self._na_rede())
        self._atualizar_aviso()

    def _escolher(self) -> None:
        escolhida = QFileDialog.getExistingDirectory(
            self, "Pasta compartilhada com os dados da loja"
        )
        if escolhida:
            self.escolhida = Path(escolhida)
            self.pasta.setText(str(self.escolhida))
        self._atualizar_aviso()

    def _alvo(self) -> Path | None:
        if not self._na_rede():
            return banco.caminho_padrao()
        return self.escolhida / "assistec.db" if self.escolhida else None

    def _atualizar_aviso(self) -> None:
        alvo = self._alvo()
        if alvo is None:
            self.aviso.setText("Escolha a pasta onde o sistema da loja guarda os dados.")
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
            return

        if alvo.is_file():
            self.aviso.setText(f"Banco encontrado em {alvo}.")
            self.aviso.setStyleSheet(f"color: {tema.OK};")
        elif self._na_rede():
            self.aviso.setText(
                f"Não há banco em {alvo}.\n\n"
                "Se esta for a pasta certa, confira se o sistema do escritório "
                "já a está usando — seguir assim cria um banco vazio, e o "
                "balcão abrirá sem nenhum produto da loja."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText(
                "Este computador ainda não tem banco: um será criado na primeira venda."
            )
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

    # -------------------------------------------------------------- gravação

    def validar(self) -> bool:
        if self._na_rede() and self.escolhida is None:
            return self.reclamar("Escolha a pasta compartilhada onde estão os dados.")

        alvo = self._alvo()
        if self._na_rede() and not alvo.is_file():
            resposta = QMessageBox.question(
                self,
                "Pasta sem banco",
                f"Não há banco em {alvo}.\n\n"
                "Continuar cria um banco novo e vazio nesta pasta — o balcão "
                "não verá os produtos nem os clientes da loja.\n\nContinuar mesmo assim?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return False

        return True

    def salvar(self) -> None:
        self.caminho = self._alvo()
        local.gravar_banco(self.caminho)


class JanelaBalcao(QMainWindow):
    """Duas telas e uma barra: vender e cuidar da gaveta."""

    def __init__(self, repo: Repositorio, caminho_banco: Path) -> None:
        super().__init__()
        self.repo = repo
        self.caminho_banco = caminho_banco
        self.loja: ConfigLoja = configuracao.carregar(repo)

        self.setWindowTitle(f"{self.loja.nome} — Balcão")
        self.setWindowIcon(icones.icone_janela(tema.MARCA))
        self.resize(1180, 760)
        self.setMinimumSize(980, 620)

        central = QWidget()
        central.setObjectName("Conteudo")
        self.setCentralWidget(central)

        camada = QVBoxLayout(central)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(0)

        camada.addWidget(self._montar_barra())

        self.pdv = PaginaPDV(repo, self.loja)
        self.caixa = PaginaCaixa(repo, self.loja)
        self.paginas = {"pdv": self.pdv, "caixa": self.caixa}

        self.pilha = QStackedWidget()
        for pagina in self.paginas.values():
            self.pilha.addWidget(pagina)
        camada.addWidget(self.pilha, 1)

        self.pdv.dados_alterados.connect(self.atualizar_tudo)
        self.caixa.dados_alterados.connect(self.atualizar_tudo)

        self.statusBar().showMessage(self._mensagem_status())
        self.ir_para("pdv")

    def _montar_barra(self) -> QWidget:
        barra = QWidget()
        barra.setObjectName("BarraBalcao")
        barra.setFixedHeight(52)

        linha = QHBoxLayout(barra)
        linha.setContentsMargins(14, 8, 14, 8)
        linha.setSpacing(8)

        self.botoes = {}
        for chave, texto in TELAS:
            acao = botao(texto)
            acao.setIcon(icones.obter(chave))
            acao.setCheckable(True)
            acao.setCursor(Qt.CursorShape.PointingHandCursor)
            acao.clicked.connect(lambda _=False, destino=chave: self.ir_para(destino))
            self.botoes[chave] = acao
            linha.addWidget(acao)

        linha.addStretch(1)

        self.titulo = rotulo(self.loja.nome, "TituloBarra")
        linha.addWidget(self.titulo)

        trocar = botao("Onde estão os dados")
        trocar.setToolTip("Apontar este caixa para outro banco — pede para reabrir.")
        trocar.clicked.connect(self._trocar_banco)
        linha.addWidget(trocar)

        return barra

    # ------------------------------------------------------------- navegação

    def ir_para(self, chave: str) -> None:
        pagina = self.paginas[chave]
        self.pilha.setCurrentWidget(pagina)
        pagina.atualizar()

        for nome, acao in self.botoes.items():
            acao.setChecked(nome == chave)

    def atualizar_tudo(self) -> None:
        atual = self.pilha.currentWidget()
        if hasattr(atual, "atualizar"):
            atual.atualizar()
        self.statusBar().showMessage(self._mensagem_status())

    def _mensagem_status(self) -> str:
        caixa = self.repo.caixa_aberto()
        gaveta = "caixa aberto" if caixa else "caixa fechado"
        return f"{self.loja.nome}   ·   {gaveta}   ·   dados em {self.caminho_banco}"

    def _trocar_banco(self) -> None:
        dialogo = DialogoOndeEstaOBanco(self)
        if dialogo.exec() != DialogoBase.DialogCode.Accepted:
            return

        QMessageBox.information(
            self,
            "Feche e abra o balcão",
            f"O caixa passará a usar {dialogo.caminho}.\n\n"
            "Feche e abra o programa para a mudança valer — trocar de banco com "
            "uma venda em curso deixaria o carrinho no banco antigo.",
        )


__all__ = ["TELAS", "DialogoOndeEstaOBanco", "JanelaBalcao"]
