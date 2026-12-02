"""A janela do sistema de administração.

Mesmo desenho do sistema da loja — barra clara à esquerda, painel branco solto
à direita — porque é o mesmo produto visto do outro lado do balcão. O que muda
é o conteúdo: aqui as lojas são os clientes.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from assistec.ui import icones, tema
from assistec.ui.widgets import botao, rotulo

from ..repositorio import Repositorio
from .clientes import PaginaClientes
from .cobrancas import PaginaCobrancas
from .config import PaginaConfiguracoes
from .focus import PaginaFocus
from .licencas import PaginaLicencas
from .painel import PaginaPainel
from .versoes import PaginaVersoes

#: As telas, na ordem do menu. O ícone reaproveita o do sistema da loja quando
#: o assunto é o mesmo — cliente é cliente dos dois lados.
TELAS: list[tuple[str, str, str]] = [
    ("painel", "Painel", "painel"),
    ("clientes", "Lojas", "clientes"),
    ("licencas", "Licenças", "contratos"),
    ("cobrancas", "Cobranças", "financeiro"),
    ("focus", "Nota fiscal", "notas"),
    ("versoes", "Versões", "aplicativo"),
    ("config", "Configurações", "config"),
]

ALTURA_ITEM = 38

CHAVE_TEMA = "tema"


class JanelaAdmin(QMainWindow):
    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        self.setWindowTitle("AssisTec — Administração")
        self.setWindowIcon(icones.icone_janela(tema.MARCA))
        self.resize(1280, 820)
        self.setMinimumSize(980, 600)

        central = QWidget()
        central.setObjectName("Conteudo")
        self.setCentralWidget(central)

        camada = QVBoxLayout(central)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(0)

        corpo = QWidget()
        camada.addWidget(corpo)

        linha = QHBoxLayout(corpo)
        linha.setContentsMargins(0, 8, 8, 8)
        linha.setSpacing(6)
        linha.addWidget(self._montar_navegacao())

        self.pilha = QStackedWidget()
        self.pilha.setObjectName("Painel")
        linha.addWidget(self.pilha, 1)

        self._montar_paginas()
        self._montar_atalhos()

        self.statusBar().showMessage(self._mensagem_status())
        self.ir_para("painel")

    # ------------------------------------------------------------ navegação

    def _montar_navegacao(self) -> QWidget:
        painel = QWidget()
        painel.setObjectName("Navegacao")

        camada = QVBoxLayout(painel)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(0)

        camada.addWidget(rotulo("AssisTec", "TituloLoja"))
        camada.addWidget(rotulo("Administração", "SubtituloLoja"))

        self.menu = QListWidget()
        self.menu.setObjectName("Menu")
        self.menu.setIconSize(QSize(18, 18))
        self.menu.setFrameShape(QListWidget.Shape.NoFrame)
        self.menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        for chave, texto, _ in TELAS:
            item = QListWidgetItem(texto)
            item.setData(Qt.ItemDataRole.UserRole, chave)
            item.setSizeHint(QSize(0, ALTURA_ITEM))
            self.menu.addItem(item)

        # Altura exata do que o menu mostra: sem isto, o QListWidget assume a
        # altura que couber e as últimas telas somem — sem barra de rolagem
        # para avisar, porque ela está desligada de propósito.
        self.menu.setFixedHeight(len(TELAS) * ALTURA_ITEM + 12)

        self.menu.currentRowChanged.connect(self._ao_trocar_tela)
        camada.addWidget(self.menu)
        camada.addStretch(1)

        self.botao_tema = botao("")
        self.botao_tema.setObjectName("BotaoTema")
        self.botao_tema.clicked.connect(self.alternar_tema)
        camada.addWidget(self.botao_tema)

        camada.addWidget(rotulo("F5  atualizar", "RodapeNav"))

        self.navegacao = QScrollArea()
        self.navegacao.setObjectName("Navegacao")
        self.navegacao.setWidget(painel)
        self.navegacao.setWidgetResizable(True)
        self.navegacao.setFixedWidth(212)
        self.navegacao.setFrameShape(QScrollArea.Shape.NoFrame)

        self._acertar_botao_do_tema()
        self._pintar_menu()
        return self.navegacao

    def _pintar_menu(self) -> None:
        """Repinta os ícones com as cores do tema, como no sistema da loja."""
        escolhida = self.menu.currentRow()
        for linha in range(self.menu.count()):
            item = self.menu.item(linha)
            chave = item.data(Qt.ItemDataRole.UserRole)
            icone = next((i for c, _, i in TELAS if c == chave), "painel")
            cor = tema.NAV_ATIVO_TINTA if linha == escolhida else tema.NAV_TINTA
            item.setIcon(icones.obter(icone, cor))
            item.setForeground(QColor(cor))

    # -------------------------------------------------------------- páginas

    def _montar_paginas(self) -> None:
        self.painel = PaginaPainel(self.repo)
        self.clientes = PaginaClientes(self.repo)
        self.licencas = PaginaLicencas(self.repo)
        self.cobrancas = PaginaCobrancas(self.repo)
        self.focus = PaginaFocus(self.repo)
        self.versoes = PaginaVersoes(self.repo)
        self.config = PaginaConfiguracoes(self.repo)

        self.paginas = {
            "painel": self.painel,
            "clientes": self.clientes,
            "licencas": self.licencas,
            "cobrancas": self.cobrancas,
            "focus": self.focus,
            "versoes": self.versoes,
            "config": self.config,
        }

        for pagina in self.paginas.values():
            self.pilha.addWidget(pagina)
            if hasattr(pagina, "dados_alterados"):
                pagina.dados_alterados.connect(self.atualizar_tudo)

        self.painel.ir_para.connect(self.ir_para)
        self.clientes.abrir_licencas.connect(self._abrir_licencas_da_loja)
        self.clientes.abrir_focus.connect(self._abrir_focus_da_loja)

    def _abrir_licencas_da_loja(self, cliente_id: int) -> None:
        self.ir_para("licencas")
        self.licencas.ir_para_cliente(cliente_id)

    def _abrir_focus_da_loja(self, cliente_id: int) -> None:
        self.ir_para("focus")
        self.focus.ir_para_cliente(cliente_id)

    def _montar_atalhos(self) -> None:
        QShortcut(QKeySequence("F5"), self, activated=self.atualizar_tudo)

    # ----------------------------------------------------------- navegação

    def ir_para(self, chave: str) -> None:
        for linha in range(self.menu.count()):
            if self.menu.item(linha).data(Qt.ItemDataRole.UserRole) == chave:
                self.menu.setCurrentRow(linha)
                return

    def _ao_trocar_tela(self, linha: int) -> None:
        if linha < 0:
            return
        chave = self.menu.item(linha).data(Qt.ItemDataRole.UserRole)
        pagina = self.paginas.get(chave)
        if pagina is None:
            return

        self.pilha.setCurrentWidget(pagina)
        pagina.atualizar()
        self._pintar_menu()

    def atualizar_tudo(self) -> None:
        atual = self.pilha.currentWidget()
        if hasattr(atual, "atualizar"):
            atual.atualizar()
        self.statusBar().showMessage(self._mensagem_status())

    def _mensagem_status(self) -> str:
        clientes = self.repo.listar_clientes()
        ativas = sum(1 for c in clientes if c.situacao.em_uso)
        return f"AssisTec Administração   ·   {len(clientes)} loja(s), {ativas} ativa(s)"

    # --------------------------------------------------------------- tema

    def alternar_tema(self) -> None:
        self.trocar_tema("escuro" if tema.modo == "claro" else "claro")

    def trocar_tema(self, nome: str) -> None:
        from PySide6.QtWidgets import QApplication

        aplicativo = QApplication.instance()
        if aplicativo is None:  # pragma: no cover - só sem aplicação
            return

        tema.aplicar(aplicativo, nome)
        self.repo.gravar_config(CHAVE_TEMA, tema.modo)
        self.setWindowIcon(icones.icone_janela(tema.MARCA))
        self._acertar_botao_do_tema()
        self._pintar_menu()
        self._repintar_paginas()

    def _repintar_paginas(self) -> None:
        """Refaz todas as telas: o que é pintado em código não se refaz sozinho."""
        for pagina in self.paginas.values():
            if hasattr(pagina, "atualizar"):
                pagina.atualizar()
        self.statusBar().showMessage(self._mensagem_status())

    def _acertar_botao_do_tema(self) -> None:
        indo_para_escuro = tema.modo == "claro"
        self.botao_tema.setText("Modo escuro" if indo_para_escuro else "Modo claro")
        self.botao_tema.setIcon(
            icones.obter("tema_escuro" if indo_para_escuro else "tema_claro", tema.NAV_TINTA)
        )


__all__ = ["ALTURA_ITEM", "CHAVE_TEMA", "TELAS", "JanelaAdmin"]
