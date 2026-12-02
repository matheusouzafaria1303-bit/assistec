"""Janela principal: navegação lateral e as telas do sistema."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import assinatura_da_loja, banco, configuracao, demonstracao
from ..repositorio import Repositorio
from ..servidor import ServidorDoTecnico
from . import icones, tema
from .atualizacao import procurar_em_silencio
from .caixa import PaginaCaixa
from .clientes import PaginaClientes
from .compras import PaginaCompras
from .configuracoes import PaginaConfiguracoes
from .contratos import PaginaContratos
from .editor_os import EditorOS
from .equipe import PaginaEquipe
from .estoque import PaginaEstoque
from .ferramentas import PaginaFerramentas
from .financeiro import PaginaFinanceiro
from .licenca import PaginaLicenca
from .notas import PaginaNotas
from .nova_os import DialogoNovaOS
from .orcamentos import PaginaOrcamentos
from .ordens import PaginaOrdens
from .painel import PaginaPainel
from .pdv import PaginaPDV
from .relatorios import PaginaRelatorios
from .vendas import PaginaVendas
from .widgets import botao, rotulo

#: O menu é separado por assunto, e dentro de cada grupo a ordem segue o dia
#: da loja. Dezenove telas numa lista corrida viravam uma parede de nomes: quem
#: está no balcão não procura relatório, e quem fecha o mês não procura o PDV.
#:
#: As ferramentas abrem o menu porque são consultadas no meio do atendimento,
#: com o cliente na frente — "quanto vale o meu?" não espera ninguém procurar.
#: "Balcão" fica no atendimento e "Vendas" no dinheiro de propósito — um é
#: onde a venda acontece, o outro é o registro dela depois de feita.
MENU: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Ferramentas",
        [
            ("ferramenta_avaliacao", "Quanto vale o usado"),
            ("ferramenta_troca", "Simulador de troca"),
            ("ferramenta_taxa", "Taxa de cartão"),
            ("ferramenta_imei", "Conferir IMEI"),
            ("ferramenta_etiquetas", "Etiquetas e catálogo"),
        ],
    ),
    (
        "Atendimento",
        [
            ("painel", "Painel"),
            ("pdv", "Balcão"),
            ("ordens", "Ordens de serviço"),
            ("orcamentos", "Orçamentos"),
            ("clientes", "Clientes"),
        ],
    ),
    (
        "Estoque",
        [
            ("estoque", "Produtos"),
            ("compras", "Compras"),
        ],
    ),
    (
        "Dinheiro",
        [
            ("vendas", "Vendas"),
            ("notas", "Notas fiscais"),
            ("caixa", "Caixa"),
            ("financeiro", "Financeiro"),
        ],
    ),
    (
        "Gestão",
        [
            ("contratos", "Contratos"),
            ("relatorios", "Relatórios"),
            ("equipe", "Equipe"),
        ],
    ),
    (
        "Sistema",
        [
            ("licenca", "Licença"),
            ("config", "Configurações"),
        ],
    ),
]

#: As telas na ordem em que aparecem, sem os títulos de grupo. É por esta
#: lista que as páginas são montadas e que os atalhos numeram.
TELAS = [tela for _, grupo in MENU for tela in grupo]

#: Altura de cada linha do menu e de cada título de grupo. O título é mais
#: alto do que o texto precisa: a sobra vira o respiro que separa um grupo do
#: anterior, já que o texto fica encostado embaixo.
ALTURA_TELA = 32
ALTURA_GRUPO = 30

#: Onde cada linha guarda a que grupo pertence — inclusive o próprio título.
#: É por este dado que o menu sabe o que esconder ao fechar um grupo.
PAPEL_GRUPO = Qt.ItemDataRole.UserRole + 1

#: A seta que abre e fecha. Fechado aponta para a direita, como toda árvore.
SETA_ABERTO = "▾"
SETA_FECHADO = "▸"

#: Chave que guarda, entre uma abertura e outra, quais grupos ficaram fechados.
CHAVE_RECOLHIDOS = "menu_recolhidos"


class JanelaPrincipal(QMainWindow):
    def __init__(self, repo: Repositorio, caminho_banco: Path) -> None:
        super().__init__()
        self.repo = repo
        self.caminho_banco = caminho_banco
        self.loja = configuracao.carregar(repo)

        # O aplicativo do técnico é servido por este mesmo computador.
        preferencias = configuracao.carregar_servidor(repo)
        self.servidor = ServidorDoTecnico(caminho_banco, preferencias.porta, preferencias.senha)
        if preferencias.ligado:
            # Porta ocupada: o sistema abre normalmente e a tela de
            # configurações mostra que o aplicativo está fora do ar.
            with suppress(OSError):
                self.servidor.iniciar()

        self.setWindowTitle("AssisTec — Assistência Técnica")
        self.setWindowIcon(icones.icone_janela(tema.MARCA))
        self.resize(1280, 820)
        # Cabe num monitor de 1024x768, que ainda existe em loja: abaixo
        # deste tamanho as colunas das telas largas passam a se empilhar.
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
        # A folga é o que faz o painel branco parecer solto sobre o fundo. A
        # barra fica sem folga à esquerda: ela tem a cor da janela mesmo.
        linha.setContentsMargins(0, 8, 8, 8)
        linha.setSpacing(6)

        linha.addWidget(self._montar_navegacao())

        self.pilha = QStackedWidget()
        self.pilha.setObjectName("Painel")
        linha.addWidget(self.pilha, 1)

        self._montar_paginas()
        self._montar_atalhos()

        #: A versão publicada, quando há uma mais nova que esta. Consultada na
        #: primeira abertura, para o rodapé avisar sem atrapalhar. Definida
        #: antes de qualquer coisa que escreva no rodapé — e a licença escreve.
        self.versao_nova = None

        assinatura_da_loja.registrar_primeiro_uso(self.repo)
        self.acertar_licenca()

        self.statusBar().showMessage(self._mensagem_status())
        self.ir_para("painel")

    # ------------------------------------------------------------ navegação

    def _montar_navegacao(self) -> QWidget:
        """A barra da esquerda, dentro de uma área de rolagem.

        O menu tem sempre a altura exata do que mostra — sem barra própria e
        sem esticar. Quando a janela é baixa demais para a barra inteira, é ela
        que rola, e não o menu por dentro: assim o rodapé de atalhos acompanha
        em vez de cobrir as últimas telas.
        """
        painel = QWidget()
        painel.setObjectName("Navegacao")

        camada = QVBoxLayout(painel)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(0)

        # O logotipo, quando a loja subiu um. Fica acima do nome, e não no
        # lugar dele: quem imprime a ficha precisa ler o nome, e quem olha a
        # tela reconhece a loja pela imagem.
        self.logotipo = QLabel()
        self.logotipo.setObjectName("LogotipoNav")
        self.logotipo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        camada.addWidget(self.logotipo)

        self.titulo_loja = rotulo(self.loja.nome, "TituloLoja")
        self.titulo_loja.setWordWrap(True)
        camada.addWidget(self.titulo_loja)

        self.subtitulo_loja = rotulo("Ordens de serviço", "SubtituloLoja")
        camada.addWidget(self.subtitulo_loja)

        self._mostrar_logotipo()

        self.menu = QListWidget()
        self.menu.setObjectName("Menu")
        self.menu.setIconSize(QSize(18, 18))
        self.menu.setFrameShape(QListWidget.Shape.NoFrame)
        self.menu.setCursor(Qt.CursorShape.PointingHandCursor)

        #: Grupos fechados pelo operador. Guardados nas preferências: menu que
        #: reabre inteiro toda manhã não serve para nada.
        self.recolhidos = {
            nome
            for nome in self.repo.ler_config(CHAVE_RECOLHIDOS, "").split("|")
            if nome and nome in {titulo for titulo, _ in MENU}
        }

        for titulo, telas in MENU:
            self.menu.addItem(self._titulo_de_grupo(titulo))

            for chave, texto in telas:
                item = QListWidgetItem(texto)
                item.setData(Qt.ItemDataRole.UserRole, chave)
                item.setData(PAPEL_GRUPO, titulo)
                item.setSizeHint(QSize(0, ALTURA_TELA))
                self.menu.addItem(item)

        self.menu.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.menu.currentRowChanged.connect(self._ao_trocar_tela)
        self.menu.itemClicked.connect(self._ao_clicar_no_menu)
        self._aplicar_recolhimento()
        self._pintar_menu()

        camada.addWidget(self.menu)
        # A sobra fica aqui embaixo. Sem este espaçador, fechar um grupo daria o
        # espaço livre para o nome da loja, que se descolaria do menu.
        camada.addStretch(1)

        # Trocar de tema é decisão de quem está olhando a tela, e não ajuste de
        # cadastro: fica à mão, no pé da barra, e não escondido em Configurações.
        self.botao_tema = botao("")
        self.botao_tema.setObjectName("BotaoTema")
        self.botao_tema.clicked.connect(self.alternar_tema)
        camada.addWidget(self.botao_tema)
        self._acertar_botao_do_tema()

        camada.addWidget(rotulo("Ctrl+N  nova OS\nCtrl+F  buscar\nF5  atualizar", "RodapeNav"))

        self.navegacao = QScrollArea()
        self.navegacao.setObjectName("Navegacao")
        self.navegacao.setWidget(painel)
        self.navegacao.setWidgetResizable(True)
        self.navegacao.setFixedWidth(212)
        self.navegacao.setFrameShape(QFrame.Shape.NoFrame)
        self.navegacao.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.navegacao.viewport().setAutoFillBackground(False)
        return self.navegacao

    def _montar_paginas(self) -> None:
        self.painel = PaginaPainel(self.repo)
        self.pdv = PaginaPDV(self.repo, self.loja)
        self.ordens = PaginaOrdens(self.repo)
        self.orcamentos = PaginaOrcamentos(self.repo, self.loja)
        self.contratos = PaginaContratos(self.repo, self.loja)
        self.vendas = PaginaVendas(self.repo, self.loja)
        self.notas = PaginaNotas(self.repo, self.loja)
        self.clientes = PaginaClientes(self.repo)
        self.estoque = PaginaEstoque(self.repo)
        self.compras = PaginaCompras(self.repo)
        self.caixa = PaginaCaixa(self.repo, self.loja)
        self.financeiro = PaginaFinanceiro(self.repo)
        self.relatorios = PaginaRelatorios(self.repo)
        self.equipe = PaginaEquipe(self.repo)
        self.ferramentas = PaginaFerramentas(self.repo, self.loja)
        self.licenca = PaginaLicenca(self.repo)
        self.licenca.licenca_alterada.connect(self.acertar_licenca)

        self.config = PaginaConfiguracoes(self.repo, self.caminho_banco, self.servidor)

        self.paginas = {
            "painel": self.painel,
            "pdv": self.pdv,
            "ordens": self.ordens,
            "orcamentos": self.orcamentos,
            "contratos": self.contratos,
            "vendas": self.vendas,
            "notas": self.notas,
            "clientes": self.clientes,
            "estoque": self.estoque,
            "compras": self.compras,
            "caixa": self.caixa,
            "financeiro": self.financeiro,
            "relatorios": self.relatorios,
            "equipe": self.equipe,
            "licenca": self.licenca,
            "config": self.config,
            # Cada ferramenta é uma tela própria, montada pela mesma peça.
            **self.ferramentas.telas,
        }
        for pagina in self.paginas.values():
            self.pilha.addWidget(pagina)

        self.painel.abrir_ordem.connect(self.abrir_ordem)
        self.painel.nova_ordem.connect(self.nova_ordem)
        self.painel.ir_para.connect(self.ir_para)

        self.ordens.abrir_ordem.connect(self.abrir_ordem)
        self.ordens.nova_ordem.connect(self.nova_ordem)

        self.orcamentos.abrir_ordem.connect(self.abrir_ordem)
        self.orcamentos.abrir_venda.connect(self.abrir_venda)
        self.orcamentos.dados_alterados.connect(self.atualizar_tudo)

        self.contratos.abrir_ordem.connect(self.abrir_ordem)
        self.contratos.dados_alterados.connect(self.atualizar_tudo)

        self.notas.abrir_ordem.connect(self.abrir_ordem)
        self.notas.ir_para.connect(self.ir_para)
        self.notas.dados_alterados.connect(self.atualizar_tudo)

        self.clientes.abrir_ordem.connect(self.abrir_ordem)
        self.financeiro.abrir_ordem.connect(self.abrir_ordem)
        self.relatorios.ver_ordens_do_tecnico.connect(self.filtrar_ordens_por_tecnico)
        self.relatorios.ver_vendas_do_vendedor.connect(self.filtrar_vendas_por_vendedor)

        # Uma venda mexe em estoque, caixa e financeiro: todas as telas
        # precisam saber, senão o operador vê números velhos ao trocar de aba.
        self.pdv.dados_alterados.connect(self.atualizar_tudo)
        self.vendas.dados_alterados.connect(self.atualizar_tudo)
        self.compras.dados_alterados.connect(self.atualizar_tudo)
        self.caixa.dados_alterados.connect(self.atualizar_tudo)
        self.equipe.abrir_ordem.connect(self.abrir_ordem)
        self.equipe.dados_alterados.connect(self.atualizar_tudo)
        self.ferramentas.dados_alterados.connect(self.atualizar_tudo)
        self.ferramentas.ir_para.connect(self.ir_para)

        self.config.ir_para.connect(self.ir_para)
        self.config.loja_alterada.connect(self._recarregar_loja)
        self.config.tema_alterado.connect(self.trocar_tema)
        self.config.dados_alterados.connect(self.atualizar_tudo)

    @staticmethod
    def _titulo_de_grupo(titulo: str) -> QListWidgetItem:
        """Cabeçalho do grupo: clica para abrir e fechar, mas não é uma tela.

        Fica habilitado — senão o clique não chegaria — e sem ser selecionável:
        assim as setas do teclado continuam pulando de tela em tela, e o
        cabeçalho nunca aparece escolhido no lugar de uma delas.
        """
        item = QListWidgetItem()
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setData(PAPEL_GRUPO, titulo)
        item.setSizeHint(QSize(0, ALTURA_GRUPO))
        item.setToolTip("Clique para abrir ou fechar este grupo")

        fonte = item.font()
        fonte.setPointSizeF(8.5)
        fonte.setBold(True)
        fonte.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        item.setFont(fonte)
        # A cor vem de _pintar_menu, que acompanha o tema em uso.
        return item

    # -------------------------------------------------------- grupos do menu

    def _ao_clicar_no_menu(self, item: QListWidgetItem) -> None:
        """Clique no cabeçalho abre ou fecha o grupo; nas telas, não faz nada."""
        if item.data(Qt.ItemDataRole.UserRole) is None:
            self.alternar_grupo(item.data(PAPEL_GRUPO))

    def alternar_grupo(self, titulo: str) -> None:
        if titulo in self.recolhidos:
            self.recolhidos.discard(titulo)
        else:
            self.recolhidos.add(titulo)

        self._aplicar_recolhimento()
        self.repo.gravar_config(CHAVE_RECOLHIDOS, "|".join(sorted(self.recolhidos)))

    def _aplicar_recolhimento(self) -> None:
        """Esconde as telas dos grupos fechados e acerta a altura do menu."""
        altura = 0
        for linha in range(self.menu.count()):
            item = self.menu.item(linha)
            grupo = item.data(PAPEL_GRUPO)
            fechado = grupo in self.recolhidos

            if item.data(Qt.ItemDataRole.UserRole) is None:
                seta = SETA_FECHADO if fechado else SETA_ABERTO
                item.setText(f"{seta}  {grupo.upper()}")
                altura += ALTURA_GRUPO
                continue

            self.menu.setRowHidden(linha, fechado)
            if not fechado:
                altura += ALTURA_TELA

        # Altura exata do que está aberto: fechar um grupo encolhe o menu, e
        # nada aqui dentro precisa rolar.
        self.menu.setFixedHeight(altura + 12)
        self._acertar_barra()

    def _pintar_menu(self) -> None:
        """Repinta ícones e títulos com as cores do tema em uso.

        O ícone era desenhado em branco fixo, o que funcionava sobre a barra
        azul e sumiria sobre a branca. Aqui ele é redesenhado a cada troca de
        tema, e a tela escolhida ganha o ícone na cor da pastilha.
        """
        escolhida = self.menu.currentRow()

        for linha in range(self.menu.count()):
            item = self.menu.item(linha)
            chave = item.data(Qt.ItemDataRole.UserRole)

            if chave is None:
                item.setForeground(QColor(tema.NAV_TITULO))
                continue

            cor = tema.NAV_ATIVO_TINTA if linha == escolhida else tema.NAV_TINTA
            item.setIcon(icones.obter(chave, cor))

    def _acertar_barra(self) -> None:
        """Encolhe a barra junto com o menu, para a rolagem sumir quando sobra.

        A área de rolagem só recalcula sozinha quando ela própria muda de
        tamanho: fechar um grupo encolhia o menu e deixava a barra rolando um
        vazio do tamanho do que tinha sido escondido.
        """
        barra = getattr(self, "navegacao", None)
        if barra is None:  # ainda montando a barra
            return

        painel = barra.widget()
        painel.layout().activate()
        painel.resize(
            painel.width(),
            max(painel.minimumSizeHint().height(), barra.viewport().height()),
        )

    def _mostrar_logotipo(self) -> None:
        """Põe a imagem da loja no alto da barra, se houver uma."""
        dado = self.repo.obter_logotipo()
        imagem = QPixmap()
        if dado:
            imagem.loadFromData(dado)

        if not dado or imagem.isNull():
            self.logotipo.setVisible(False)
            self.subtitulo_loja.setVisible(True)
            return

        # Largura limitada à da barra, menos as margens do rótulo. A altura
        # é curta de propósito: a barra ainda tem quinze telas para mostrar.
        largura = min(imagem.width(), 168)
        self.logotipo.setPixmap(
            imagem.scaled(
                largura,
                52,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.logotipo.setVisible(True)
        # Com a imagem no alto, "Ordens de serviço" vira enfeite — e cada linha
        # a menos aqui é uma tela a mais visível no menu.
        self.subtitulo_loja.setVisible(False)

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self._acertar_barra()

    def _montar_atalhos(self) -> None:
        QShortcut(QKeySequence("Ctrl+N"), self, self.nova_ordem)
        QShortcut(QKeySequence("F5"), self, self.atualizar_tudo)
        QShortcut(QKeySequence("Ctrl+F"), self, self._buscar)

        # Só as nove primeiras: "Ctrl+10" não existe como atalho.
        for indice, (chave, _) in enumerate(TELAS[:9], start=1):
            QShortcut(
                QKeySequence(f"Ctrl+{indice}"),
                self,
                lambda destino=chave: self.ir_para(destino),
            )

    def filtrar_vendas_por_vendedor(self, vendedor: str) -> None:
        """Do número no relatório para as vendas que o formaram."""
        self.ir_para("vendas")
        self.vendas.busca.setText(vendedor)

    def filtrar_ordens_por_tecnico(self, tecnico: str) -> None:
        """Do número no relatório para as ordens que o formaram."""
        self.ir_para("ordens")
        self.ordens.buscar(tecnico)

    def _buscar(self) -> None:
        """Ctrl+F leva para a lista de ordens com o cursor na busca."""
        self.ir_para("ordens")
        self.ordens.focar_busca()

    # ------------------------------------------------------------- navegação

    def ir_para(self, chave: str) -> None:
        """A linha do menu é procurada pela chave, e não pela posição.

        Com os títulos de grupo no meio, posição na lista deixou de ser o
        mesmo que posição entre as telas.
        """
        for linha in range(self.menu.count()):
            item = self.menu.item(linha)
            if item.data(Qt.ItemDataRole.UserRole) != chave:
                continue

            # Ir para uma tela de grupo fechado abre o grupo: senão a tela
            # trocaria sem nada no menu mostrar para onde.
            grupo = item.data(PAPEL_GRUPO)
            if grupo in self.recolhidos:
                self.alternar_grupo(grupo)

            self.menu.setCurrentRow(linha)
            return

    def _ao_trocar_tela(self, linha: int) -> None:
        if linha < 0:
            return

        item = self.menu.item(linha)
        chave = item.data(Qt.ItemDataRole.UserRole) if item else None
        if chave is None:  # título de grupo: não é tela
            return

        pagina = self.paginas[chave]
        self.pilha.setCurrentWidget(pagina)
        pagina.atualizar()
        self._pintar_menu()

    # ---------------------------------------------------------------- ações

    def nova_ordem(self) -> None:
        dialogo = DialogoNovaOS(self, self.repo, self.loja)
        if dialogo.exec() == QDialog.DialogCode.Accepted and dialogo.ordem_id:
            self.atualizar_tudo()
            self.abrir_ordem(dialogo.ordem_id)

    def abrir_ordem(self, ordem_id: int) -> None:
        EditorOS(self, self.repo, ordem_id, self.loja, self.caminho_banco).exec()
        self.atualizar_tudo()

    def abrir_venda(self, venda_id: int) -> None:
        """Leva a venda em atendimento para o balcão, que é onde se recebe."""
        self.ir_para("pdv")
        if not self.pdv.retomar(venda_id):
            self.ir_para("vendas")
        self.atualizar_tudo()

    def _recarregar_loja(self) -> None:
        self.loja = configuracao.carregar(self.repo)
        self.titulo_loja.setText(self.loja.nome)
        self._mostrar_logotipo()
        self.statusBar().showMessage(self._mensagem_status())

    def alternar_tema(self) -> None:
        """Vai para o outro tema e guarda a escolha."""
        outro = "escuro" if tema.modo == "claro" else "claro"

        self.loja.tema = outro
        configuracao.salvar(self.repo, self.loja)
        self.trocar_tema(outro)

    def _acertar_botao_do_tema(self) -> None:
        """O botão anuncia para onde vai, não onde está."""
        indo_para_escuro = tema.modo == "claro"
        self.botao_tema.setText("Modo escuro" if indo_para_escuro else "Modo claro")
        self.botao_tema.setIcon(
            icones.obter("tema_escuro" if indo_para_escuro else "tema_claro", tema.NAV_TINTA)
        )
        self.botao_tema.setToolTip(
            "Trocar para o tema escuro" if indo_para_escuro else "Trocar para o tema claro"
        )

    def trocar_tema(self, nome: str) -> None:
        """Repinta o sistema inteiro sem fechar nada.

        A folha de estilo alcança quase tudo sozinha; o que é colorido na hora
        de desenhar — etiquetas de etapa, valores em vermelho — só troca quando
        a tela se redesenha, e por isso a tela visível é atualizada aqui.
        """
        aplicativo = QApplication.instance()
        if aplicativo is None:  # pragma: no cover - só sem interface
            return

        tema.aplicar(aplicativo, nome)
        self.setWindowIcon(icones.icone_janela(tema.MARCA))
        self._mostrar_logotipo()
        self._acertar_botao_do_tema()
        self._pintar_menu()
        self._repintar_paginas()

    def _repintar_paginas(self) -> None:
        """Refaz as vinte telas, e não só a que está à vista.

        A folha de estilo alcança sozinha quase tudo, mas não o que a tela
        pinta em código: etiqueta de situação, aviso colorido, degradê do
        ladrilho. Esse desenho só é refeito quando a tela se atualiza — e
        atualizar apenas a visível deixaria as outras com as cores do tema
        anterior até alguém abri-las de novo.
        """
        for pagina in self.paginas.values():
            if hasattr(pagina, "atualizar"):
                pagina.atualizar()
        self.statusBar().showMessage(self._mensagem_status())

    def atualizar_tudo(self) -> None:
        """Recarrega a tela visível; as outras se atualizam ao serem abertas."""
        atual = self.pilha.currentWidget()
        if hasattr(atual, "atualizar"):
            atual.atualizar()
        self.statusBar().showMessage(self._mensagem_status())

    def acertar_licenca(self) -> None:
        """Liga ou desliga a trava de escrita conforme a licença de hoje.

        A trava é do próprio SQLite: é a única forma de ser completa. Desligar
        botões um a um sempre deixaria um caminho de fora, e o que este sistema
        não pode fazer é aceitar um registro e perdê-lo depois.
        """
        self.estado_da_licenca = assinatura_da_loja.situacao(self.repo)
        banco.somente_leitura(self.repo.conexao, not self.estado_da_licenca.pode_gravar)
        self.statusBar().showMessage(self._mensagem_status())

    def _mensagem_status(self) -> str:
        indicadores = self.repo.indicadores()
        aplicativo = (
            f"   ·   aplicativo do técnico em {self.servidor.endereco()}"
            if self.servidor.ligado
            else ""
        )
        novidade = (
            f"   ·   versão {self.versao_nova.versao} disponível (Configurações → Atualizações)"
            if self.versao_nova is not None
            else ""
        )
        return (
            f"{self.loja.nome}   ·   {indicadores.abertas} ordem(ns) em aberto   ·   "
            f"dados em {self.caminho_banco}{aplicativo}{novidade}"
        )

    def conferir_atualizacao(self) -> None:
        """Consulta o aviso de versão nova, sem interromper ninguém.

        No rodapé, e não em caixa de mensagem: a loja abre o sistema para
        atender, não para ser perguntada. Quem quiser atualizar vai às
        Configurações quando puder parar.
        """
        self.versao_nova = procurar_em_silencio(self.repo)
        self.statusBar().showMessage(self._mensagem_status())

    def closeEvent(self, evento) -> None:
        """Desliga o servidor junto com a janela."""
        self.servidor.parar()
        super().closeEvent(evento)

    # ------------------------------------------------------------ ciclo de vida

    def primeira_abertura(self) -> None:
        """Oferece os dados de exemplo quando o sistema abre vazio.

        Aproveita para consultar o aviso de versão nova: é o momento em que a
        loja ainda não começou a atender, e a consulta não atrapalha nada.
        """
        self.conferir_atualizacao()

        if not self.repo.vazio():
            return

        resposta = QMessageBox.question(
            self,
            "Primeira abertura",
            "O sistema está vazio.\n\n"
            "Quer carregar dados de demonstração para conhecer as telas? "
            "Você pode apagá-los depois em Configurações.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if resposta == QMessageBox.StandardButton.Yes:
            demonstracao.carregar(self.repo)
            self.atualizar_tudo()
