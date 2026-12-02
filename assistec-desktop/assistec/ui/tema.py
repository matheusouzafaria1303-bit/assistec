"""Paleta e folha de estilo da aplicação.

O visual segue o Windows — fonte Segoe UI, cantos suaves, densidade de app de
balcão — com uma cor de marca própria para que as etapas da ordem sejam
reconhecidas de relance.

São duas paletas, clara e escura. As cores ficam em constantes **do módulo**, e
trocar de tema reescreve essas constantes: todo o sistema lê ``tema.MARCA`` na
hora de desenhar, então a troca alcança até o que já está montado na tela.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

FONTE = "Segoe UI"

#: Os temas oferecidos, na ordem em que aparecem na tela.
MODOS: tuple[tuple[str, str], ...] = (("claro", "Claro"), ("escuro", "Escuro"))

PADRAO = "claro"

#: São três níveis de fundo, e é deles que vem o visual: a janela inteira e a
#: barra lateral na mesma cor levemente azulada, o painel do conteúdo em branco
#: e solto sobre ela, e os cartões dentro do painel de volta ao azulado. Assim a
#: separação não precisa de borda nem de faixa de cor cheia.
PALETAS: dict[str, dict[str, str]] = {
    "claro": {
        "TELA": "#eef2f8",
        "SUPERFICIE": "#ffffff",
        "CARTAO": "#f3f6fb",
        "CARTAO_BORDA": "#e7ecf4",
        "LINHA_ALTERNADA": "#f7f9fc",
        "BORDA": "#e4e9f0",
        "BORDA_FORTE": "#c8d1dd",
        "REALCE": "#e6ecf5",
        "TINTA": "#131a24",
        "TINTA_SUAVE": "#4d5866",
        "TINTA_FRACA": "#7e8a99",
        "MARCA": "#0b57d0",
        "MARCA_CLARA": "#1a73e8",
        "MARCA_FUNDO": "#e2ecfd",
        "NAV": "#eef2f8",
        "NAV_BORDA": "#eef2f8",
        "NAV_TINTA": "#414d5c",
        "NAV_TITULO": "#7e8a99",
        "NAV_ATIVO": "#c8e2ff",
        "NAV_ATIVO_TINTA": "#00325c",
        "METRICA_TOPO": "#e2ecfd",
        "METRICA_BASE": "#f5f8fd",
        "SOMBRA": "#b9c4d3",
        "OK": "#0f7355",
        "OK_FUNDO": "#e6f4ef",
        "ALERTA": "#a85907",
        "ALERTA_FUNDO": "#fdf1e3",
        "PERIGO": "#b02a20",
        "PERIGO_FUNDO": "#fdeceb",
        "DICA_FUNDO": "#131a24",
        "DICA_TINTA": "#ffffff",
    },
    "escuro": {
        "TELA": "#101317",
        "SUPERFICIE": "#191d22",
        "CARTAO": "#22272d",
        "CARTAO_BORDA": "#2b3138",
        "LINHA_ALTERNADA": "#1e2329",
        "BORDA": "#2b3138",
        "BORDA_FORTE": "#3d444d",
        "REALCE": "#2f353c",
        "TINTA": "#e4e8ee",
        "TINTA_SUAVE": "#a4aebb",
        "TINTA_FRACA": "#78838f",
        # No escuro a marca precisa acender: o azul do tema claro sobre fundo
        # quase preto some, e é ele que diz o que é botão e o que é link.
        "MARCA": "#4a8ff0",
        "MARCA_CLARA": "#6ba6f7",
        "MARCA_FUNDO": "#17304f",
        "NAV": "#101317",
        "NAV_BORDA": "#101317",
        "NAV_TINTA": "#a4aebb",
        "NAV_TITULO": "#78838f",
        "NAV_ATIVO": "#0a3d63",
        "NAV_ATIVO_TINTA": "#c2e7ff",
        "METRICA_TOPO": "#1d3550",
        "METRICA_BASE": "#22272d",
        "SOMBRA": "#05070a",
        "OK": "#34b98b",
        "OK_FUNDO": "#122b23",
        "ALERTA": "#e0973f",
        "ALERTA_FUNDO": "#2e2415",
        "PERIGO": "#f0655a",
        "PERIGO_FUNDO": "#331a1a",
        "DICA_FUNDO": "#e4e8ee",
        "DICA_TINTA": "#101317",
    },
}

#: O tema em uso. Trocar por :func:`usar`, nunca escrevendo direto.
modo = PADRAO

# As constantes nascem com a paleta clara e são reescritas por ``usar``.
TELA = SUPERFICIE = BORDA = BORDA_FORTE = REALCE = ""
CARTAO = CARTAO_BORDA = LINHA_ALTERNADA = METRICA_TOPO = METRICA_BASE = ""
TINTA = TINTA_SUAVE = TINTA_FRACA = ""
MARCA = MARCA_CLARA = MARCA_FUNDO = NAV = ""
NAV_BORDA = NAV_TINTA = NAV_TITULO = NAV_ATIVO = NAV_ATIVO_TINTA = SOMBRA = ""
OK = OK_FUNDO = ALERTA = ALERTA_FUNDO = PERIGO = PERIGO_FUNDO = ""
DICA_FUNDO = DICA_TINTA = ""

#: Cor de cada etapa da ordem: fundo e texto da etiqueta. Reescrito a cada
#: troca de tema, porque é montado a partir das cores acima.
CORES_STATUS: dict[str, tuple[str, str]] = {}


def usar(nome: str) -> None:
    """Passa as cores do tema escolhido para as constantes do módulo.

    Quem desenha lê ``tema.ALERTA`` no momento de pintar, e não guarda a cor:
    por isso reescrever aqui basta para a troca alcançar as telas já montadas,
    assim que elas se atualizarem.
    """
    global modo
    modo = nome if nome in PALETAS else PADRAO
    globals().update(PALETAS[modo])

    CORES_STATUS.clear()
    CORES_STATUS.update(
        {
            "ORCAMENTO": (REALCE, TINTA_SUAVE),
            "AGUARDANDO_APROVACAO": (ALERTA_FUNDO, ALERTA),
            "APROVADO": (MARCA_FUNDO, MARCA),
            "AGUARDANDO_PECA": (ALERTA_FUNDO, ALERTA),
            "EM_REPARO": (MARCA_FUNDO, MARCA),
            "PRONTO": (OK_FUNDO, OK),
            "ENTREGUE": (REALCE, TINTA_SUAVE),
            "RECUSADO": (PERIGO_FUNDO, PERIGO),
            "CANCELADO": (PERIGO_FUNDO, PERIGO),
        }
    )


usar(PADRAO)


def cor(nome: str) -> str:
    """A cor do tema em uso, pelo nome da constante.

    As telas guardam o nome — ``"OK_FUNDO"`` — e chamam isto na hora de
    pintar. Guardar o valor numa tabela de módulo congelaria a paleta lida no
    arranque, e a troca de tema não alcançaria as etiquetas.
    """
    return globals()[nome]


def cores(fundo: str, tinta: str) -> tuple[str, str]:
    """O par fundo/tinta de uma etiqueta, resolvido no tema em uso."""
    return cor(fundo), cor(tinta)


def _pasta_das_setas() -> Path:
    pasta = Path(tempfile.gettempdir()) / "assistec-tema"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _gerar_setas() -> dict[str, str]:
    """Grava as setas em arquivo e devolve os caminhos para a folha de estilo.

    A folha de estilo do Qt só aceita imagens por caminho, então os desenhos
    feitos em código precisam passar por disco. São regravados a cada abertura:
    é rápido e evita ficar com um desenho antigo se a paleta mudar.
    """
    from . import icones

    pasta = _pasta_das_setas()
    caminhos: dict[str, str] = {}

    for nome, sentido, cor in (
        ("cima", "cima", TINTA_SUAVE),
        ("baixo", "baixo", TINTA_SUAVE),
        ("cima_apagada", "cima", TINTA_FRACA),
        ("baixo_apagada", "baixo", TINTA_FRACA),
    ):
        arquivo = pasta / f"seta-{nome}.png"
        icones.seta(sentido, cor).save(str(arquivo), "PNG")
        # A folha de estilo usa barras normais mesmo no Windows.
        caminhos[nome] = arquivo.as_posix()

    return caminhos


def aplicar(aplicativo: QApplication, nome: str = PADRAO) -> None:
    """Fixa estilo, paleta e folha de estilo do aplicativo.

    A paleta precisa ser definida explicitamente: o sistema tem tema próprio, e
    os widgets que a folha de estilo não alcança — fundo de diálogos, menus de
    contexto, caixas de mensagem — seguiriam o tema do Windows e brigariam com
    o resto da interface.
    """
    usar(nome)
    aplicativo.setStyle("Fusion")

    paleta = QPalette()
    paleta.setColor(QPalette.ColorRole.Window, QColor(TELA))
    paleta.setColor(QPalette.ColorRole.WindowText, QColor(TINTA))
    paleta.setColor(QPalette.ColorRole.Base, QColor(SUPERFICIE))
    paleta.setColor(QPalette.ColorRole.AlternateBase, QColor(REALCE))
    paleta.setColor(QPalette.ColorRole.Text, QColor(TINTA))
    paleta.setColor(QPalette.ColorRole.PlaceholderText, QColor(TINTA_FRACA))
    paleta.setColor(QPalette.ColorRole.Button, QColor(SUPERFICIE))
    paleta.setColor(QPalette.ColorRole.ButtonText, QColor(TINTA))
    paleta.setColor(QPalette.ColorRole.Highlight, QColor(MARCA))
    paleta.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    paleta.setColor(QPalette.ColorRole.ToolTipBase, QColor(DICA_FUNDO))
    paleta.setColor(QPalette.ColorRole.ToolTipText, QColor(DICA_TINTA))
    paleta.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(TINTA_FRACA))
    paleta.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(TINTA_FRACA)
    )
    aplicativo.setPalette(paleta)
    aplicativo.setStyleSheet(folha_de_estilo())


def folha_de_estilo(setas: dict[str, str] | None = None) -> str:
    setas = setas or _gerar_setas()
    return f"""
    QWidget {{
        font-family: "{FONTE}", "Segoe UI", Arial, sans-serif;
        font-size: 13px;
        color: {TINTA};
    }}
    QMainWindow, #Conteudo {{ background: {TELA}; }}

    /* ------------------------------------------------- barra de navegação */
    /* A barra tem a cor da janela, sem borda: quem separa o menu do conteúdo
       é o painel branco ao lado, não uma linha. */
    #Navegacao {{ background: {NAV}; border: none; }}

    /* O painel do conteúdo flutua sobre o fundo, com canto largo. É a peça
       que dá o desenho da tela inteira. */
    #Painel {{ background: {SUPERFICIE}; border-radius: 16px; }}
    #LogotipoNav {{ padding: 18px 18px 0 18px; background: transparent; }}
    #TituloLoja {{
        color: {TINTA}; font-size: 15px; font-weight: 600;
        padding: 20px 18px 2px 18px; background: transparent;
    }}
    #SubtituloLoja {{
        color: {NAV_TITULO}; font-size: 11px;
        padding: 0 18px 16px 18px; background: transparent;
    }}
    #Menu {{
        background: transparent; border: none; outline: none;
        padding: 6px 10px;
    }}
    /* A pastilha do item ativo é o que a referência usa no lugar de uma
       barra de cor cheia: só a linha escolhida ganha fundo. */
    #Menu::item {{
        color: {NAV_TINTA};
        padding: 9px 14px; border-radius: 16px; margin: 1px 0;
    }}
    #Menu::item:hover {{ background: {REALCE}; color: {TINTA}; }}
    #Menu::item:selected {{
        background: {NAV_ATIVO}; color: {NAV_ATIVO_TINTA}; font-weight: 600;
    }}
    #RodapeNav {{
        color: {NAV_TITULO}; font-size: 11px;
        padding: 10px 18px; background: transparent;
    }}
    #BotaoTema {{
        background: transparent; color: {NAV_TINTA};
        border: 1px solid {NAV_BORDA}; border-radius: 10px;
        margin: 4px 14px 0 14px; padding: 8px 10px; text-align: left;
    }}
    #BotaoTema:hover {{ background: {REALCE}; color: {TINTA}; }}

    /* --------------------------------- barra do balcão (executável do caixa) */
    #BarraBalcao {{ background: {MARCA}; border: none; }}
    #TituloBarra {{
        color: rgba(255,255,255,0.85); font-size: 13px; font-weight: 600;
        background: transparent; padding: 0 10px;
    }}
    #BarraBalcao QPushButton {{
        background: transparent; color: rgba(255,255,255,0.75);
        border: 1px solid transparent;
    }}
    #BarraBalcao QPushButton:hover {{
        background: rgba(255,255,255,0.10); color: #ffffff;
    }}
    #BarraBalcao QPushButton:checked {{
        background: rgba(255,255,255,0.18); color: #ffffff; font-weight: 600;
    }}

    /* ------------------------------------------------------------ cartões */
    #Cartao {{
        background: {CARTAO};
        border: 1px solid {CARTAO_BORDA};
        border-radius: 16px;
    }}
    /* O cartão de número é um ladrilho com degradê, como os de acesso rápido
       da referência: a cor desce da marca para a do cartão. */
    #Metrica {{
        background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1,
                                    stop:0 {METRICA_TOPO}, stop:1 {METRICA_BASE});
        border: 1px solid {CARTAO_BORDA};
        border-radius: 16px;
    }}
    #TituloCartao {{ font-size: 14px; font-weight: 600; color: {TINTA}; }}
    #RotuloMetrica {{
        font-size: 10px; font-weight: 600; color: {TINTA_SUAVE};
        letter-spacing: 0.7px;
    }}
    #ValorMetrica {{ font-size: 26px; font-weight: 600; }}
    #DetalheMetrica {{ font-size: 11px; color: {TINTA_FRACA}; }}

    #TituloPagina {{ font-size: 22px; font-weight: 600; }}
    #DescricaoPagina {{ font-size: 12.5px; color: {TINTA_SUAVE}; }}
    #Secao {{
        font-size: 10px; font-weight: 600; color: {TINTA_SUAVE};
        letter-spacing: 0.6px;
    }}
    #Fraco {{ color: {TINTA_FRACA}; }}
    #Suave {{ color: {TINTA_SUAVE}; }}
    #Separador {{ background: {BORDA}; max-height: 1px; border: none; }}

    /* ------------------------------------------------------------- botões */
    QPushButton {{
        background: transparent;
        border: 1px solid {BORDA_FORTE};
        border-radius: 16px;
        padding: 8px 16px;
        color: {TINTA};
    }}
    QPushButton:hover {{ background: {REALCE}; }}
    QPushButton:pressed {{ background: {BORDA}; }}
    QPushButton:disabled {{ color: {TINTA_FRACA}; background: {REALCE}; }}

    /* O botão de destaque é uma pílula: é o convite da tela, e a forma
       arredondada o separa do resto sem precisar de mais cor. */
    QPushButton#Principal {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                    stop:0 {MARCA_CLARA}, stop:1 {MARCA});
        color: #ffffff; border: 1px solid {MARCA};
        font-weight: 600; border-radius: 18px; padding: 9px 20px;
    }}
    QPushButton#Principal:hover {{ background: {MARCA_CLARA}; border-color: {MARCA_CLARA}; }}
    QPushButton#Principal:disabled {{
        background: {BORDA_FORTE}; border-color: {BORDA_FORTE}; color: #ffffff;
    }}

    QPushButton#Perigo {{ color: {PERIGO}; }}
    QPushButton#Perigo:hover {{ background: {PERIGO_FUNDO}; }}

    QPushButton#Discreto {{
        border-color: transparent; background: transparent; color: {TINTA_SUAVE};
    }}
    QPushButton#Discreto:hover {{ background: {REALCE}; color: {TINTA}; }}

    /* -------------------------------------------------------- formulários */
    /* O campo é preenchido e sem borda, como a barra de busca da referência:
       o fundo é que diz onde se escreve. A borda só aparece no foco. */
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
        background: {REALCE};
        border: 1px solid {REALCE};
        border-radius: 12px;
        padding: 6px 11px;
        selection-background-color: {MARCA_CLARA};
        selection-color: #ffffff;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus,
    QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {{
        background: {SUPERFICIE};
        border-color: {MARCA};
    }}
    /* Os campos com setas reservam altura para elas e ficavam 3 pixels mais
       altos que uma caixa de texto ao lado. Com este acerto, todo campo de
       formulário tem a mesma altura e as bases se alinham na mesma linha. */
    QSpinBox, QDoubleSpinBox, QDateEdit {{
        padding-top: 5px; padding-bottom: 4px;
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
    QDoubleSpinBox:disabled, QDateEdit:disabled, QPlainTextEdit:disabled {{
        background: transparent;
        border-color: {BORDA};
        color: {TINTA_FRACA};
    }}
    /* ------------------------------------------- setas dos campos e listas */
    /* Estas regras são obrigatórias: ao estilizar o campo, o Qt para de
       desenhar as setas nativas e os botões ficam em branco. */
    QComboBox::drop-down {{
        border: none;
        width: 22px;
        subcontrol-origin: padding;
        subcontrol-position: center right;
    }}
    QComboBox::down-arrow {{
        image: url({setas["baixo"]});
        width: 12px;
        height: 12px;
    }}


    QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 20px;
        margin: 1px 1px 0 0;
        border: none;
        border-left: 1px solid {BORDA};
        border-top-right-radius: 6px;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 20px;
        margin: 0 1px 1px 0;
        border: none;
        border-left: 1px solid {BORDA};
        border-bottom-right-radius: 6px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
    QDateEdit::up-button:hover, QDateEdit::down-button:hover {{
        background: {REALCE};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{
        image: url({setas["cima"]});
        width: 12px;
        height: 12px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{
        image: url({setas["baixo"]});
        width: 12px;
        height: 12px;
    }}
    /* O estado vem depois do subcontrole. Escrito ao contrário
       ("QSpinBox:disabled::up-arrow"), o Qt desenha a seta solta no meio do
       campo, além da que está no botão. ":off" cobre o limite do intervalo. */
    QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled,
    QDateEdit::up-arrow:disabled,
    QSpinBox::up-arrow:off, QDoubleSpinBox::up-arrow:off {{
        image: url({setas["cima_apagada"]});
    }}
    QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled,
    QDateEdit::down-arrow:disabled,
    QSpinBox::down-arrow:off, QDoubleSpinBox::down-arrow:off {{
        image: url({setas["baixo_apagada"]});
    }}
    QComboBox::down-arrow:disabled {{ image: url({setas["baixo_apagada"]}); }}

    /* O campo de data com calendário usa um botão só, no lugar das duas setas. */
    QDateEdit::drop-down {{
        border: none;
        width: 22px;
        subcontrol-origin: padding;
        subcontrol-position: center right;
        image: url({setas["baixo"]});
    }}
    QComboBox QAbstractItemView {{
        background: {SUPERFICIE};
        border: 1px solid {BORDA};
        selection-background-color: {MARCA_FUNDO};
        selection-color: {TINTA};
        outline: none;
    }}
    QLabel#RotuloCampo {{
        font-size: 10px; font-weight: 600; color: {TINTA_SUAVE};
        letter-spacing: 0.6px;
    }}
    QLabel#DicaCampo {{ font-size: 11px; color: {TINTA_FRACA}; }}

    /* ------------------------------------------------------------ tabelas */
    QTableView {{
        background: transparent;
        border: none;
        gridline-color: transparent;
        selection-background-color: {MARCA_FUNDO};
        selection-color: {TINTA};
        alternate-background-color: {LINHA_ALTERNADA};
    }}
    QTableView::item {{ padding: 10px 8px; border-bottom: 1px solid {BORDA}; }}
    QTableView::item:selected {{ color: {TINTA}; }}
    QHeaderView::section {{
        background: transparent;
        color: {TINTA_FRACA};
        font-size: 10px;
        font-weight: 600;
        letter-spacing: 0.7px;
        padding: 10px 8px;
        border: none;
        border-bottom: 1px solid {BORDA};
    }}
    QTableCornerButton::section {{ background: transparent; border: none; }}

    /* ------------------------------------------------------------- listas */
    QListWidget, QListView {{
        background: {SUPERFICIE};
        border: 1px solid {BORDA};
        border-radius: 12px;
        outline: none;
        padding: 4px;
    }}
    QListWidget::item, QListView::item {{
        color: {TINTA};
        padding: 6px 10px;
        border-radius: 10px;
    }}
    QListWidget::item:hover {{ background: {REALCE}; }}
    QListWidget::item:selected {{ background: {MARCA_FUNDO}; color: {TINTA}; }}

    /* -------------------------------------------------------------- abas */
    /* A aba escolhida é uma pastilha, igual à do menu — sem moldura em volta
       do conteúdo, que já está dentro do painel. */
    QTabWidget::pane {{ border: none; background: transparent; top: 2px; }}
    QTabBar::tab {{
        background: transparent; color: {TINTA_SUAVE};
        padding: 8px 18px; margin-right: 4px;
        border: none; border-radius: 16px;
    }}
    QTabBar::tab:selected {{
        background: {NAV_ATIVO}; color: {NAV_ATIVO_TINTA}; font-weight: 600;
    }}
    QTabBar::tab:hover:!selected {{ color: {TINTA}; }}

    /* ------------------------------------------------------------- outros */
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{
        background: {BORDA_FORTE}; border-radius: 5px; min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {TINTA_FRACA}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{
        background: {BORDA_FORTE}; border-radius: 5px; min-width: 30px;
    }}

    QStatusBar {{ background: {TELA}; border: none; color: {TINTA_FRACA}; }}
    QStatusBar::item {{ border: none; }}

    QToolTip {{
        background: {DICA_FUNDO}; color: {DICA_TINTA}; border: none;
        padding: 6px 10px; border-radius: 8px;
    }}

    QMessageBox, QDialog {{ background: {TELA}; }}
    QCheckBox {{ spacing: 7px; color: {TINTA}; }}
    QCheckBox::indicator {{
        width: 15px; height: 15px;
        border: 1px solid {BORDA_FORTE};
        border-radius: 5px;
        background: {SUPERFICIE};
    }}
    QCheckBox::indicator:hover {{ border-color: {MARCA}; }}
    QCheckBox::indicator:checked {{ background: {MARCA}; border-color: {MARCA}; }}
    QProgressBar {{
        background: {REALCE}; border: none; border-radius: 4px;
        height: 6px; text-align: center;
    }}
    QProgressBar::chunk {{ background: {MARCA}; border-radius: 4px; }}
    """
