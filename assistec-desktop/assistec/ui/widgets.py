"""Componentes visuais reutilizados pelas telas."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from typing import ClassVar

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dominio import Status
from ..formato import data_curta, normalizar, reais
from . import tema

# ------------------------------------------------------------------ básicos


def rotulo(texto: str, objeto: str = "", negrito: bool = False, quebra: bool = False) -> QLabel:
    """Rótulo de texto. Use ``quebra=True`` em parágrafos: sem isso o texto
    empurra a largura mínima da tela e corta o conteúdo ao lado."""
    etiqueta = QLabel(texto)
    if objeto:
        etiqueta.setObjectName(objeto)
    if negrito:
        fonte = etiqueta.font()
        fonte.setWeight(QFont.Weight.DemiBold)
        etiqueta.setFont(fonte)
    if quebra:
        etiqueta.setWordWrap(True)
        etiqueta.setMinimumWidth(180)
    return etiqueta


def separador() -> QFrame:
    linha = QFrame()
    linha.setObjectName("Separador")
    linha.setFrameShape(QFrame.Shape.HLine)
    linha.setFixedHeight(1)
    return linha


def espacador() -> QWidget:
    vazio = QWidget()
    vazio.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return vazio


def botao(
    texto: str, principal: bool = False, discreto: bool = False, perigo: bool = False
) -> QPushButton:
    b = QPushButton(texto)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if principal:
        b.setObjectName("Principal")
    elif perigo:
        b.setObjectName("Perigo")
    elif discreto:
        b.setObjectName("Discreto")
    return b


class Etiqueta(QLabel):
    """Selo colorido usado para etapas, prioridade e alertas."""

    def __init__(self, texto: str, fundo: str = tema.REALCE, cor: str = tema.TINTA_SUAVE) -> None:
        super().__init__(texto)
        self.aplicar(texto, fundo, cor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)

    def aplicar(self, texto: str, fundo: str, cor: str) -> None:
        self.setText(texto)
        self.setStyleSheet(
            f"background: {fundo}; color: {cor}; border-radius: 6px;"
            f"padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )


def etiqueta_status(status: Status) -> Etiqueta:
    fundo, cor = tema.CORES_STATUS[status.value]
    return Etiqueta(status.rotulo, fundo, cor)


class Cartao(QFrame):
    """Bloco branco com título opcional; o conteúdo entra em :attr:`corpo`.

    A sombra é o que separa o cartão do fundo sem precisar de borda forte —
    é ela que dá a sensação de papel apoiado, e não de caixa desenhada.
    """

    def __init__(self, titulo: str = "", acao: QWidget | None = None) -> None:
        super().__init__()
        self.setObjectName("Cartao")

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        if titulo or acao:
            topo = QHBoxLayout()
            topo.setContentsMargins(18, 15, 16, 14)
            topo.addWidget(rotulo(titulo, "TituloCartao"))
            topo.addStretch(1)
            if acao is not None:
                topo.addWidget(acao)
            raiz.addLayout(topo)
            raiz.addWidget(separador())

        self.corpo = QVBoxLayout()
        self.corpo.setContentsMargins(18, 16, 18, 16)
        self.corpo.setSpacing(12)
        raiz.addLayout(self.corpo)

        aplicar_sombra(self)

    def adicionar(self, item: QWidget | QLayout) -> None:
        if isinstance(item, QLayout):
            self.corpo.addLayout(item)
        else:
            self.corpo.addWidget(item)


class Colunas(QWidget):
    """Colunas lado a lado, empilhadas quando não cabem.

    Num monitor de 1024 as duas colunas das Configurações somavam mais que a
    largura da tela, e a página inteira ganhava barra de rolagem horizontal —
    numa tela de formulário ninguém procura conteúdo para o lado. Abaixo do
    ponto de virada elas viram uma coluna só, e a página rola para baixo, que
    é o que se espera.

    O ponto de virada é a soma das larguras mínimas das colunas, medida uma
    vez: se dependesse do arranjo atual, empilhar mudaria a conta e a tela
    ficaria trocando de arranjo sozinha.
    """

    def __init__(
        self,
        colunas: list[QWidget],
        pesos: list[int] | None = None,
        espaco: int = 12,
    ) -> None:
        super().__init__()
        self._colunas = colunas
        self._pesos = pesos or [1] * len(colunas)
        self._espaco = espaco
        self._empilhado: bool | None = None

        self._camada = QGridLayout(self)
        self._camada.setContentsMargins(0, 0, 0, 0)
        self._camada.setSpacing(espaco)

        self._largura_lado_a_lado = sum(
            coluna.minimumSizeHint().width() for coluna in colunas
        ) + espaco * (len(colunas) - 1)

        self._dispor(empilhado=False)

    def _dispor(self, empilhado: bool) -> None:
        if empilhado == self._empilhado:
            return
        self._empilhado = empilhado

        for coluna in self._colunas:
            self._camada.removeWidget(coluna)

        for indice, coluna in enumerate(self._colunas):
            if empilhado:
                self._camada.addWidget(coluna, indice, 0)
            else:
                self._camada.addWidget(coluna, 0, indice)

        for indice, peso in enumerate(self._pesos):
            self._camada.setColumnStretch(indice, 0 if empilhado else peso)

    def minimumSizeHint(self) -> QSize:
        """A largura da coluna mais larga, e não a soma delas.

        Sem isto o arranjo nunca chega a empilhar: a área de rolagem lê a
        soma como largura mínima, nunca estreita o bloco, e o evento de
        redimensionamento que dispara o empilhamento não acontece.
        """
        largura = max(coluna.minimumSizeHint().width() for coluna in self._colunas)
        return QSize(largura, super().minimumSizeHint().height())

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self._dispor(self.width() < self._largura_lado_a_lado)


def aplicar_sombra(alvo: QWidget, altura: int = 2, desfoque: int = 18) -> None:
    """Sombra baixa e larga, como a de papel sobre a mesa.

    Recriada a cada chamada porque um efeito do Qt pertence a um widget só —
    e refeita na troca de tema, já que a cor muda com o fundo.
    """
    sombra = QGraphicsDropShadowEffect(alvo)
    sombra.setBlurRadius(desfoque)
    sombra.setXOffset(0)
    sombra.setYOffset(altura)
    cor = QColor(tema.SOMBRA)
    cor.setAlpha(90)
    sombra.setColor(cor)
    alvo.setGraphicsEffect(sombra)


class Metrica(QFrame):
    """Número grande do painel, com rótulo e detalhe.

    Nome próprio para a folha de estilo: o ladrilho de número tem degradê, e o
    cartão comum não — se os dois dividissem o nome, toda tabela do sistema
    ficaria dentro de um fundo em degradê.
    """

    #: O fundo de cada matiz, por nome de cor no tema. O ladrilho pega o tom
    #: do assunto — oficina, dinheiro, aviso — e não do número em si, que muda
    #: com os dados e faria o quadro piscar de cor a cada atualização.
    MATIZES: ClassVar[dict[str, str]] = {
        "marca": "MARCA_FUNDO",
        "ok": "OK_FUNDO",
        "alerta": "ALERTA_FUNDO",
        "perigo": "PERIGO_FUNDO",
    }

    def __init__(
        self,
        texto_rotulo: str,
        valor: str,
        detalhe: str = "",
        tom: str | None = None,
        matiz: str = "marca",
    ) -> None:
        super().__init__()
        self.setObjectName("Metrica")
        #: O assunto do ladrilho; define o degradê. Público porque a
        #: conferência do tema o lê para saber que cor esperar.
        self.matiz = matiz

        camada = QVBoxLayout(self)
        camada.setContentsMargins(18, 15, 18, 16)
        camada.setSpacing(3)

        camada.addWidget(rotulo(texto_rotulo.upper(), "RotuloMetrica"))

        self._valor = rotulo(valor, "ValorMetrica")
        camada.addWidget(self._valor)
        self._pintar(tom)

        self._detalhe = rotulo(detalhe, "DetalheMetrica")
        camada.addWidget(self._detalhe)

    def atualizar(self, valor: str, detalhe: str = "", tom: str | None = None) -> None:
        self._valor.setText(valor)
        self._detalhe.setText(detalhe)
        self._pintar(tom)

    def _pintar(self, tom: str | None) -> None:
        """Sem tom, volta à cor de texto do tema — e não à do tema anterior.

        Guardar a cor no construtor deixava o número preto depois de trocar
        para o tema escuro: a folha de estilo não alcança quem tem cor própria.
        O degradê do ladrilho é refeito aqui pelo mesmo motivo.
        """
        self._valor.setStyleSheet(f"color: {tom or tema.TINTA};")

        topo = getattr(tema, self.MATIZES.get(self.matiz, "MARCA_FUNDO"))
        self.setStyleSheet(
            "#Metrica {"
            "  background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1,"
            f"                             stop:0 {topo}, stop:1 {tema.METRICA_BASE});"
            f"  border: 1px solid {tema.CARTAO_BORDA};"
            "  border-radius: 16px;"
            "}"
        )


class CabecalhoPagina(QWidget):
    """Título, descrição e botões de ação no topo de cada tela."""

    def __init__(
        self, titulo: str, descricao: str = "", acoes: list[QWidget] | None = None
    ) -> None:
        super().__init__()

        camada = QHBoxLayout(self)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(10)

        textos = QVBoxLayout()
        textos.setSpacing(1)
        self._titulo = rotulo(titulo, "TituloPagina")
        self._descricao = rotulo(descricao, "DescricaoPagina")
        textos.addWidget(self._titulo)
        textos.addWidget(self._descricao)

        camada.addLayout(textos)
        camada.addStretch(1)

        # As ações vão numa caixa própria, encostadas embaixo.
        #
        # Quando entre elas há um campo com rótulo ("De", "Até", "Vendedor"), o
        # campo é mais alto que um botão: alinhados pelo centro, o botão ficava
        # acima da caixa de texto ao lado. Encostados embaixo, botão e campo
        # ficam na mesma linha — e a caixa inteira segue centrada com o título.
        self.acoes = QWidget()
        linha = QHBoxLayout(self.acoes)
        linha.setContentsMargins(0, 0, 0, 0)
        linha.setSpacing(10)
        for acao in acoes or []:
            linha.addWidget(acao, 0, Qt.AlignmentFlag.AlignBottom)

        camada.addWidget(self.acoes, 0, Qt.AlignmentFlag.AlignVCenter)


def campo_busca(dica: str) -> QLineEdit:
    entrada = QLineEdit()
    entrada.setPlaceholderText(dica)
    entrada.setClearButtonEnabled(True)
    entrada.setMinimumWidth(280)
    return entrada


def campo_dinheiro(maximo: float = 999_999.0) -> QDoubleSpinBox:
    campo = QDoubleSpinBox()
    campo.setDecimals(2)
    campo.setMaximum(maximo)
    campo.setPrefix("R$ ")
    campo.setGroupSeparatorShown(True)
    campo.setAlignment(Qt.AlignmentFlag.AlignRight)
    return campo


def campo_percentual(maximo: float = 100.0, casas: int = 2) -> QDoubleSpinBox:
    """Campo de porcentagem — 3,49% se escreve como 3,49, não como 349."""
    campo = QDoubleSpinBox()
    campo.setDecimals(casas)
    campo.setMaximum(maximo)
    campo.setSuffix("%")
    campo.setSingleStep(0.1)
    campo.setAlignment(Qt.AlignmentFlag.AlignRight)
    return campo


def campo_inteiro(maximo: int = 99_999) -> QSpinBox:
    campo = QSpinBox()
    campo.setMaximum(maximo)
    campo.setAlignment(Qt.AlignmentFlag.AlignRight)
    return campo


#: Marca no próprio campo se ele aceita ficar vazio. Guardar isso no widget
#: evita o erro de criar o campo aceitando vazio e esquecer de dizer o mesmo na
#: hora de ler — o que gravaria a data mínima como se fosse uma data de verdade.
PERMITE_VAZIO = "permite_vazio"


def campo_data(
    valor: date | None = None,
    permitir_vazio: bool = False,
    texto_vazio: str = "sem previsão",
) -> QDateEdit:
    """Campo de data. ``texto_vazio`` é o que aparece quando não há data —
    "sem previsão" na ordem de serviço, "não informada" no nascimento."""
    campo = QDateEdit()
    campo.setCalendarPopup(True)
    campo.setDisplayFormat("dd/MM/yyyy")
    campo.setProperty(PERMITE_VAZIO, permitir_vazio)

    if permitir_vazio:
        campo.setMinimumDate(QDate(1900, 1, 1))
        campo.setSpecialValueText(texto_vazio)

    definir_data(campo, valor)
    return campo


def data_do_campo(campo: QDateEdit) -> date | None:
    """Data escolhida, ou ``None`` quando o campo aceita vazio e está vazio."""
    valor = campo.date()
    if campo.property(PERMITE_VAZIO) and valor == campo.minimumDate():
        return None
    return date(valor.year(), valor.month(), valor.day())


def definir_data(campo: QDateEdit, valor: date | None) -> None:
    if valor is not None:
        campo.setDate(QDate(valor.year, valor.month, valor.day))
    elif campo.property(PERMITE_VAZIO):
        campo.setDate(campo.minimumDate())
    else:
        campo.setDate(QDate.currentDate())


def combo(opcoes: list[tuple[str, object]]) -> QComboBox:
    """Combo com rótulo visível e valor associado em ``userData``."""
    caixa = QComboBox()
    for texto, valor in opcoes:
        caixa.addItem(texto, valor)
    return caixa


# ------------------------------------------------------------------ tabelas


class Celula(QTableWidgetItem):
    """Célula de tabela que sabe se ordenar pelo próprio valor.

    Sem uma chave própria, clicar no cabeçalho ordenaria pelo texto exibido —
    e aí "R$ 1.000,00" viria antes de "R$ 90,00", e "02/01" antes de "10/12".
    """

    def __init__(self, texto: str, chave: object | None = None) -> None:
        super().__init__(texto)
        self.chave = chave

    def __lt__(self, outro: QTableWidgetItem) -> bool:
        minha = self.chave
        dele = getattr(outro, "chave", None)
        if minha is not None and dele is not None:
            return minha < dele
        # A comparação de texto é feita aqui mesmo: chamar a implementação do Qt
        # a partir do override devolveria a chamada para cá, sem fim.
        return normalizar(self.text()) < normalizar(outro.text())


def tabela(
    colunas: list[str],
    estica: int = 0,
    ordenavel: bool = True,
    ordenar_por: tuple[int, Qt.SortOrder] | None = None,
) -> QTableWidget:
    """Tabela pronta para leitura: sem grade, linha inteira selecionável.

    ``ordenar_por`` define a coluna e o sentido iniciais. Sem isso o Qt assume
    a coluna 0 em ordem decrescente, o que inverteria a lista logo na abertura.
    Passe ``ordenavel=False`` quando a ordem das linhas já significa algo — a
    fila da bancada, um histórico em ordem cronológica.
    """
    grade = QTableWidget(0, len(colunas))
    grade.setHorizontalHeaderLabels(colunas)
    grade.verticalHeader().setVisible(False)
    grade.setShowGrid(False)
    grade.setAlternatingRowColors(False)
    grade.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    grade.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    grade.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    grade.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    grade.verticalHeader().setDefaultSectionSize(44)
    grade.horizontalHeader().setHighlightSections(False)
    if ordenavel:
        coluna, sentido = ordenar_por or (0, Qt.SortOrder.AscendingOrder)
        grade.sortByColumn(coluna, sentido)
        grade.horizontalHeader().setSortIndicatorShown(True)
    grade.setSortingEnabled(ordenavel)

    cabecalho = grade.horizontalHeader()
    for indice in range(len(colunas)):
        modo = (
            QHeaderView.ResizeMode.Stretch
            if indice == estica
            else QHeaderView.ResizeMode.ResizeToContents
        )
        cabecalho.setSectionResizeMode(indice, modo)

    return grade


@contextmanager
def preenchendo(grade: QTableWidget):
    """Suspende a ordenação enquanto as linhas são inseridas.

    Com a ordenação ligada, cada linha nova seria reposicionada na hora e as
    células acabariam trocadas de lugar no meio do preenchimento.
    """
    ordenava = grade.isSortingEnabled()
    grade.setSortingEnabled(False)
    try:
        yield grade
    finally:
        grade.setSortingEnabled(ordenava)


def celula(
    texto: str,
    alinhamento: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    cor: str | None = None,
    negrito: bool = False,
    dado: object | None = None,
    dica: str = "",
    chave: object | None = None,
) -> Celula:
    item = Celula(texto, chave)
    item.setTextAlignment(alinhamento)
    if cor:
        item.setForeground(QColor(cor))
    if negrito:
        fonte = item.font()
        fonte.setWeight(QFont.Weight.DemiBold)
        item.setFont(fonte)
    if dado is not None:
        item.setData(Qt.ItemDataRole.UserRole, dado)
    if dica:
        item.setToolTip(dica)
    return item


def celula_valor(centavos: int, cor: str | None = None, negrito: bool = False) -> Celula:
    """Valor alinhado à direita e ordenado pelo número, não pelo texto."""
    return celula(
        reais(centavos),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        cor,
        negrito,
        chave=centavos,
    )


def celula_data(
    valor: date | datetime | None,
    texto: str | None = None,
    cor: str | None = None,
    negrito: bool = False,
) -> Celula:
    """Data exibida em português e ordenada cronologicamente.

    ``texto`` permite mostrar algo diferente da data — "há 3 dias", por exemplo —
    sem perder a ordenação correta.
    """
    return celula(
        texto if texto is not None else data_curta(valor),
        cor=cor,
        negrito=negrito,
        # Sem data, vai para o fim da ordenação crescente.
        chave=valor.isoformat() if valor else "9999",
    )


def celula_numero(
    valor: int, texto: str | None = None, cor: str | None = None, negrito: bool = False
) -> Celula:
    return celula(
        texto if texto is not None else str(valor),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        cor,
        negrito,
        chave=valor,
    )


def selecionar_por_dado(grade: QTableWidget, valor: object, coluna: int = 0) -> int:
    """Seleciona a linha cuja célula guarda ``valor`` e devolve o índice dela.

    A busca é feita depois do preenchimento porque, com a ordenação ligada, a
    posição final de cada linha só é conhecida quando o Qt reordena a tabela.
    """
    for linha in range(grade.rowCount()):
        item = grade.item(linha, coluna)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == valor:
            grade.selectRow(linha)
            return linha
    return -1


def mensagem_vazia(texto: str, detalhe: str = "") -> QWidget:
    """Aviso centralizado quando a lista não tem nada para mostrar."""
    caixa = QWidget()
    camada = QVBoxLayout(caixa)
    camada.setContentsMargins(20, 34, 20, 34)
    camada.setSpacing(4)
    camada.setAlignment(Qt.AlignmentFlag.AlignCenter)

    titulo = rotulo(texto, negrito=True)
    titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
    camada.addWidget(titulo)

    if detalhe:
        sub = rotulo(detalhe, "Suave")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        camada.addWidget(sub)

    return caixa


def alinhar_pela_base(linha: QHBoxLayout) -> QHBoxLayout:
    """Põe todos os controles da linha na mesma base.

    Um campo com rótulo é mais alto que uma busca ou um botão: no alinhamento
    padrão o mais baixo é centralizado e sobe, ficando acima da caixa do
    vizinho. Encostados embaixo, todos terminam na mesma linha.
    """
    for indice in range(linha.count()):
        item = linha.itemAt(indice)
        if item.widget() is not None:
            item.setAlignment(Qt.AlignmentFlag.AlignBottom)
    return linha


def campo_com_rotulo(texto: str, editor: QWidget, dica: str = "") -> QWidget:
    """Rótulo em maiúsculas sobre o campo, como nas telas de cadastro."""
    caixa = QWidget()
    camada = QVBoxLayout(caixa)
    camada.setContentsMargins(0, 0, 0, 0)
    camada.setSpacing(3)

    etiqueta = rotulo(texto.upper(), "RotuloCampo")
    camada.addWidget(etiqueta)
    camada.addWidget(editor)

    if dica:
        camada.addWidget(rotulo(dica, "DicaCampo"))

    # A sobra fica embaixo. Numa grade onde o campo vizinho tem dica e este
    # não tem, a linha fica mais alta que o conteúdo; sem este espaçador a
    # sobra entrava no meio, e o campo sem dica descia sozinho.
    camada.addStretch(1)
    return caixa
