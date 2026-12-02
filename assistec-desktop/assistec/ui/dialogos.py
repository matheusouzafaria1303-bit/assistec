"""Janelas de cadastro e lançamento."""

from __future__ import annotations

from datetime import date
from typing import ClassVar

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import configuracao, fiscal
from ..dominio import (
    Aparelho,
    Cliente,
    ItemOS,
    OrdemServico,
    Pagamento,
    Produto,
    TipoMovimento,
    TipoProduto,
)
from ..formato import centavos, em_reais, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    campo_com_rotulo,
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    campo_percentual,
    combo,
    data_do_campo,
    rotulo,
)

TIPOS_APARELHO = [
    "Celular",
    "Notebook",
    "Computador",
    "Tablet",
    "Impressora",
    "TV",
    "Console",
    "Outro",
]


class DialogoBase(QDialog):
    """Base dos formulários: título, grade de campos e botões padrão.

    A grade fica dentro de uma área de rolagem e os botões ficam fora dela.
    Cadastro completo, ficha da pessoa e orçamento passam dos 900 pixels de
    altura: num notebook de 768 o Salvar sairia da tela, e o formulário que
    encolhe e cresce ao trocar de opção deixava sobras do desenho anterior no
    espaço recém-aberto — dois "Salvar" na mesma janela.
    """

    def __init__(self, pai: QWidget | None, titulo: str, largura: int = 560) -> None:
        super().__init__(pai)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(largura)
        self.setModal(True)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 16, 18, 16)
        raiz.setSpacing(14)

        self.grade = QGridLayout()
        self.grade.setHorizontalSpacing(12)
        self.grade.setVerticalSpacing(12)

        conteudo = QWidget()
        conteudo.setLayout(self.grade)
        conteudo.setAutoFillBackground(False)

        self.area = QScrollArea()
        self.area.setWidget(conteudo)
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Sem isto a área abriria pequena e o diálogo nasceria espremido: o
        # tamanho natural do formulário tem que chegar até a janela.
        self.area.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
        self.area.viewport().setAutoFillBackground(False)
        raiz.addWidget(self.area, 1)

        self.rodape = QHBoxLayout()
        raiz.addLayout(self.rodape)

        #: A altura é acertada na primeira exibição, quando a subclasse já
        #: terminou de montar os campos.
        self._ajustado = False
        self._limitar_a_tela(pai)

        self.botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        self.botoes.button(QDialogButtonBox.StandardButton.Save).setObjectName("Principal")
        self.botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.botoes.accepted.connect(self._ao_confirmar)
        self.botoes.rejected.connect(self.reject)

        self.rodape.addStretch(1)
        self.rodape.addWidget(self.botoes)

    def _limitar_a_tela(self, pai: QWidget | None) -> None:
        """Nenhum formulário passa da altura útil do monitor."""
        tela = (pai.screen() if pai is not None else None) or QApplication.primaryScreen()
        if tela is None:  # pragma: no cover - só sem monitor nenhum
            return
        self.setMaximumHeight(max(420, tela.availableGeometry().height() - 90))

    def showEvent(self, evento) -> None:
        """Na primeira exibição a janela assume a altura do formulário."""
        super().showEvent(evento)
        if not self._ajustado:
            self._ajustado = True
            self.ajustar_altura()

    def ajustar_altura(self) -> None:
        """Cresce ou encolhe com o conteúdo, sem passar da tela.

        Nem ``adjustSize`` nem o palpite da área de rolagem servem: o primeiro
        limita a janela a dois terços do monitor, e o segundo para de crescer
        em 24 linhas de texto. Os dois encolhiam o formulário alto — e janela
        que encolhe e volta a crescer a cada troca de opção deixa o desenho
        antigo para trás, o que aparecia como dois "Salvar" na mesma tela.
        """
        self.layout().activate()
        # Tudo que fica fora da rolagem: margens, espaçamento e os botões.
        moldura = self.sizeHint().height() - self.area.sizeHint().height()
        desejada = self.area.widget().sizeHint().height() + moldura
        self.resize(self.width(), min(desejada, self.maximumHeight()))

    def adicionar(
        self,
        texto: str,
        editor: QWidget,
        linha: int,
        coluna: int = 0,
        colunas: int = 1,
        dica: str = "",
    ) -> None:
        self.grade.addWidget(campo_com_rotulo(texto, editor, dica), linha, coluna, 1, colunas)

    def _ao_confirmar(self) -> None:
        if self.validar():
            self.salvar()
            self.accept()

    def validar(self) -> bool:
        return True

    def salvar(self) -> None:  # pragma: no cover - implementado nas subclasses
        raise NotImplementedError

    def reclamar(self, mensagem: str) -> bool:
        QMessageBox.warning(self, "Dados incompletos", mensagem)
        return False


# ----------------------------------------------------------------- clientes


class DialogoCliente(DialogoBase):
    """Cadastro de cliente, em dois níveis.

    O **simples** é o do balcão: nome e telefone, e a venda anda. O **completo**
    é o que a nota fiscal exige — documento, endereço destrinchado, e-mail — e
    fica escondido até alguém precisar dele, para não transformar cada
    atendimento em preenchimento de formulário.

    Os dois níveis são o mesmo cadastro: quem começou simples completa depois,
    sem recadastrar nada.
    """

    #: Siglas dos estados, para o campo da nota não aceitar qualquer coisa.
    ESTADOS: ClassVar[tuple[str, ...]] = (
        "AC",
        "AL",
        "AM",
        "AP",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MG",
        "MS",
        "MT",
        "PA",
        "PB",
        "PE",
        "PI",
        "PR",
        "RJ",
        "RN",
        "RO",
        "RR",
        "RS",
        "SC",
        "SE",
        "SP",
        "TO",
    )

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, cliente: Cliente | None = None
    ) -> None:
        super().__init__(pai, "Editar cliente" if cliente else "Novo cliente", 620)
        self.repo = repo
        self.cliente = cliente or Cliente()
        self.id_salvo: int | None = None

        # -------------------------------------------------------- simples
        self.nome = QLineEdit(self.cliente.nome)
        self.telefone = QLineEdit(self.cliente.telefone)
        self.telefone.setPlaceholderText("11987654321")
        self.documento = QLineEdit(self.cliente.documento)
        self.observacoes = QPlainTextEdit(self.cliente.observacoes)
        self.observacoes.setFixedHeight(64)

        self.adicionar("Nome", self.nome, 0, 0, 2)
        self.adicionar("Telefone", self.telefone, 1, 0)
        self.adicionar("CPF ou CNPJ", self.documento, 1, 1, dica="Obrigatório para emitir nota.")
        self.adicionar("Observações", self.observacoes, 2, 0, 2)

        # -------------------------------------------------------- completo
        self.mostrar_completo = QCheckBox("Cadastro completo — para emitir nota fiscal")
        self.mostrar_completo.stateChanged.connect(self._ao_trocar_nivel)
        self.grade.addWidget(self.mostrar_completo, 3, 0, 1, 2)

        self.aviso = rotulo("", "Fraco", quebra=True)
        self.grade.addWidget(self.aviso, 4, 0, 1, 2)

        self.completo = self._montar_completo()
        self.grade.addWidget(self.completo, 5, 0, 1, 2)

        # Já veio completo? Então abre completo — senão o que está preenchido
        # ficaria escondido de quem abriu para conferir.
        self.mostrar_completo.setChecked(self._tem_dados_de_nota())
        self._ao_trocar_nivel()

        self.nome.setFocus()

    # ------------------------------------------------------------- montagem

    def _montar_completo(self) -> QWidget:
        caixa = QWidget()
        grade = QGridLayout(caixa)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)

        self.juridica = QCheckBox("Pessoa jurídica (CNPJ)")
        self.juridica.setChecked(self.cliente.juridica)
        self.juridica.stateChanged.connect(self._ao_trocar_tipo_de_pessoa)

        self.razao_social = QLineEdit(self.cliente.razao_social)
        self.razao_social.setPlaceholderText("Se diferente do nome acima")

        self.inscricao_estadual = QLineEdit(self.cliente.inscricao_estadual)
        self.inscricao_estadual.setPlaceholderText("ISENTO, quando for o caso")

        self.nascimento = campo_data(
            self.cliente.nascimento, permitir_vazio=True, texto_vazio="não informada"
        )

        self.email = QLineEdit(self.cliente.email)
        self.email.setPlaceholderText("cliente@email.com")

        self.whatsapp = QLineEdit(self.cliente.whatsapp)
        self.whatsapp.setPlaceholderText("Se diferente do telefone")
        self.whatsapp_secundario = QLineEdit(self.cliente.whatsapp_secundario)
        self.whatsapp_secundario.setPlaceholderText("Do filho, do responsável…")

        self.cep = QLineEdit(self.cliente.cep)
        self.cep.setPlaceholderText("01000-000")
        self.endereco = QLineEdit(self.cliente.endereco)
        self.numero = QLineEdit(self.cliente.numero)
        self.numero.setPlaceholderText("120 ou S/N")
        self.complemento = QLineEdit(self.cliente.complemento)
        self.complemento.setPlaceholderText("Apto, bloco, fundos…")
        self.bairro = QLineEdit(self.cliente.bairro)
        self.cidade = QLineEdit(self.cliente.cidade)

        self.estado = combo([("UF", "")] + [(uf, uf) for uf in self.ESTADOS])
        self.estado.setCurrentIndex(max(0, self.estado.findData(self.cliente.estado.upper())))

        # Tudo que muda o que a nota vai exigir recalcula o aviso na hora.
        for campo in (
            self.nome,
            self.documento,
            self.endereco,
            self.numero,
            self.bairro,
            self.cidade,
            self.cep,
            self.inscricao_estadual,
        ):
            campo.textChanged.connect(self._atualizar_aviso)
        self.estado.currentIndexChanged.connect(self._atualizar_aviso)

        def por(texto, editor, linha, coluna=0, colunas=1, dica=""):
            grade.addWidget(campo_com_rotulo(texto, editor, dica), linha, coluna, 1, colunas)

        grade.addWidget(self.juridica, 0, 0, 1, 2)
        por("Razão social ou nome social", self.razao_social, 1, 0, 2)
        por("Inscrição estadual", self.inscricao_estadual, 2, 0)
        por("Data de nascimento", self.nascimento, 2, 1)
        por("E-mail", self.email, 3, 0, 2)
        por("WhatsApp", self.whatsapp, 4, 0, dica="Vazio usa o telefone.")
        por("WhatsApp secundário", self.whatsapp_secundario, 4, 1)
        por("CEP", self.cep, 5, 0)
        por("Cidade", self.cidade, 5, 1)
        por("Endereço", self.endereco, 6, 0, 2)
        por("Número", self.numero, 7, 0)
        por("Complemento", self.complemento, 7, 1)
        por("Bairro", self.bairro, 8, 0)
        por("Estado", self.estado, 8, 1)

        return caixa

    def _tem_dados_de_nota(self) -> bool:
        """Se qualquer campo do nível completo já está preenchido."""
        return any(
            (
                self.cliente.documento,
                self.cliente.email,
                self.cliente.endereco,
                self.cliente.cep,
                self.cliente.whatsapp,
                self.cliente.nascimento,
                self.cliente.juridica,
            )
        )

    # --------------------------------------------------------------- ações

    def _ao_trocar_nivel(self) -> None:
        completo = self.mostrar_completo.isChecked()
        self.completo.setVisible(completo)
        self.aviso.setVisible(completo)
        self._ao_trocar_tipo_de_pessoa()
        self._atualizar_aviso()

        # A janela encolhe junto: um espaço vazio embaixo confunde.
        self.ajustar_altura()

    def _ao_trocar_tipo_de_pessoa(self) -> None:
        """Inscrição estadual e nascimento não valem para os dois."""
        if not hasattr(self, "juridica"):
            return

        empresa = self.juridica.isChecked()
        self.inscricao_estadual.setEnabled(empresa)
        self.nascimento.setEnabled(not empresa)
        self.documento.setPlaceholderText("00.000.000/0000-00" if empresa else "000.000.000-00")
        self.razao_social.setPlaceholderText(
            "Razão social, se diferente do nome" if empresa else "Nome social, se houver"
        )

    def _cliente_da_tela(self) -> Cliente:
        """O que está preenchido agora, sem gravar."""
        previa = Cliente(
            nome=self.nome.text(),
            documento=self.documento.text(),
            telefone=self.telefone.text(),
        )
        if self.mostrar_completo.isChecked():
            previa.endereco = self.endereco.text()
            previa.numero = self.numero.text()
            previa.bairro = self.bairro.text()
            previa.cidade = self.cidade.text()
            previa.estado = self.estado.currentData() or ""
            previa.cep = self.cep.text()
            previa.juridica = self.juridica.isChecked()
            previa.inscricao_estadual = self.inscricao_estadual.text()
        return previa

    def _atualizar_aviso(self) -> None:
        """Diz o que ainda falta para a nota — antes, não na hora de emitir."""
        if not self.mostrar_completo.isChecked():
            return

        falta = self._cliente_da_tela().falta_para_nota
        if falta:
            self.aviso.setText("Falta para emitir nota fiscal: " + ", ".join(falta) + ".")
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText("Cadastro completo — pronto para emitir nota fiscal.")
            self.aviso.setStyleSheet(f"color: {tema.OK};")

    # ------------------------------------------------------------ gravação

    def validar(self) -> bool:
        if not self.nome.text().strip():
            return self.reclamar("Informe o nome do cliente.")
        if not self.telefone.text().strip():
            return self.reclamar("Informe um telefone para contato.")

        # O resto do cadastro completo pode ficar pela metade e ser terminado
        # depois; a UF em branco com endereço preenchido é sempre esquecimento.
        endereco_comecado = any(
            campo.text().strip() for campo in (self.endereco, self.numero, self.bairro, self.cep)
        )
        if (
            self.mostrar_completo.isChecked()
            and endereco_comecado
            and not self.estado.currentData()
        ):
            return self.reclamar("Escolha o estado (UF) do endereço.")

        return True

    def salvar(self) -> None:
        self.cliente.nome = self.nome.text()
        self.cliente.telefone = self.telefone.text()
        self.cliente.documento = self.documento.text()
        self.cliente.observacoes = self.observacoes.toPlainText()

        # Os campos do nível completo existem desde a montagem, mesmo escondidos:
        # gravar todos evita apagar o que já estava preenchido.
        self.cliente.razao_social = self.razao_social.text()
        self.cliente.juridica = self.juridica.isChecked()
        self.cliente.inscricao_estadual = self.inscricao_estadual.text()
        self.cliente.nascimento = data_do_campo(self.nascimento)
        self.cliente.email = self.email.text()
        self.cliente.whatsapp = self.whatsapp.text()
        self.cliente.whatsapp_secundario = self.whatsapp_secundario.text()
        self.cliente.cep = self.cep.text()
        self.cliente.endereco = self.endereco.text()
        self.cliente.numero = self.numero.text()
        self.cliente.complemento = self.complemento.text()
        self.cliente.bairro = self.bairro.text()
        self.cliente.cidade = self.cidade.text()
        self.cliente.estado = self.estado.currentData() or ""

        self.id_salvo = self.repo.salvar_cliente(self.cliente)


# ---------------------------------------------------------------- aparelhos


class DialogoAparelho(DialogoBase):
    def __init__(
        self,
        pai: QWidget | None,
        repo: Repositorio,
        cliente_id: int,
        aparelho: Aparelho | None = None,
    ) -> None:
        super().__init__(pai, "Editar aparelho" if aparelho else "Novo aparelho")
        self.repo = repo
        self.aparelho = aparelho or Aparelho(cliente_id=cliente_id)
        self.aparelho.cliente_id = cliente_id
        self.id_salvo: int | None = None

        self.tipo = QComboBox()
        self.tipo.addItems(TIPOS_APARELHO)
        if self.aparelho.tipo in TIPOS_APARELHO:
            self.tipo.setCurrentText(self.aparelho.tipo)

        self.marca = QLineEdit(self.aparelho.marca)
        self.modelo = QLineEdit(self.aparelho.modelo)
        self.serie = QLineEdit(self.aparelho.serie)
        self.cor = QLineEdit(self.aparelho.cor)
        self.senha = QLineEdit(self.aparelho.senha)
        self.acessorios = QLineEdit(self.aparelho.acessorios)

        self.adicionar("Tipo", self.tipo, 0, 0)
        self.adicionar("Marca", self.marca, 0, 1)
        self.adicionar("Modelo", self.modelo, 1, 0)
        self.adicionar("Nº de série / IMEI", self.serie, 1, 1)
        self.adicionar("Cor", self.cor, 2, 0)
        self.adicionar(
            "Senha de desbloqueio", self.senha, 2, 1, dica="Guardada apenas neste computador."
        )
        self.adicionar(
            "Acessórios entregues",
            self.acessorios,
            3,
            0,
            2,
            "Registre tudo que ficou na loja: capa, carregador, cabo, chip.",
        )

        self.marca.setFocus()

    def validar(self) -> bool:
        if not self.marca.text().strip():
            return self.reclamar("Informe a marca do aparelho.")
        if not self.modelo.text().strip():
            return self.reclamar("Informe o modelo do aparelho.")
        return True

    def salvar(self) -> None:
        self.aparelho.tipo = self.tipo.currentText()
        self.aparelho.marca = self.marca.text()
        self.aparelho.modelo = self.modelo.text()
        self.aparelho.serie = self.serie.text()
        self.aparelho.cor = self.cor.text()
        self.aparelho.senha = self.senha.text()
        self.aparelho.acessorios = self.acessorios.text()
        self.id_salvo = self.repo.salvar_aparelho(self.aparelho)


# -------------------------------------------------------------------- peças


class DialogoProduto(DialogoBase):
    """Cadastro de tudo que a loja vende ou usa no reparo."""

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, produto: Produto | None = None
    ) -> None:
        super().__init__(pai, "Editar produto" if produto else "Novo produto", 640)
        self.repo = repo
        self.produto = produto or Produto()

        self.tipo = combo([(t.rotulo, t) for t in TipoProduto])
        self.tipo.setCurrentIndex(list(TipoProduto).index(self.produto.tipo))
        self.tipo.currentIndexChanged.connect(self._ao_trocar_tipo)

        self.codigo = QLineEdit(self.produto.codigo)
        self.codigo_barras = QLineEdit(self.produto.codigo_barras)
        self.codigo_barras.setPlaceholderText("Bipe a etiqueta aqui")
        self.nome = QLineEdit(self.produto.nome)
        self.marca = QLineEdit(self.produto.marca)
        self.categoria = QLineEdit(self.produto.categoria)
        self.fornecedor = QLineEdit(self.produto.fornecedor)
        self.localizacao = QLineEdit(self.produto.localizacao)
        self.localizacao.setPlaceholderText("Gaveta A2, prateleira 3…")

        self.custo = campo_dinheiro()
        self.custo.setValue(em_reais(self.produto.custo))
        self.custo.valueChanged.connect(self._mostrar_margem)
        self.preco = campo_dinheiro()
        self.preco.setValue(em_reais(self.produto.preco))
        self.preco.valueChanged.connect(self._mostrar_margem)

        self.quantidade = campo_inteiro()
        self.quantidade.setValue(self.produto.quantidade)
        self.minimo = campo_inteiro()
        self.minimo.setValue(self.produto.estoque_minimo)

        self.garantia = campo_inteiro(3650)
        self.garantia.setValue(self.produto.garantia_dias)
        self.garantia.setSuffix(" dias")

        self.controla_serie = QCheckBox("Controlar unidade por unidade (IMEI ou nº de série)")
        self.controla_serie.setChecked(self.produto.controla_serie)
        self.controla_serie.stateChanged.connect(self._ao_trocar_tipo)

        self.ativo = QCheckBox("Ativo — aparece nas buscas do balcão")
        self.ativo.setChecked(self.produto.ativo)
        self.ativo.stateChanged.connect(self._ao_trocar_tipo)

        # O saldo só é editável no cadastro; depois muda por movimentação, para
        # que toda alteração de estoque deixe rastro.
        if self.produto.id:
            self.quantidade.setEnabled(False)

        self.adicionar("Tipo", self.tipo, 0, 0)
        self.adicionar("Código interno", self.codigo, 0, 1)
        self.adicionar("Nome", self.nome, 1, 0)
        self.adicionar("Marca", self.marca, 1, 1)
        self.adicionar("Código de barras", self.codigo_barras, 2, 0)
        self.adicionar("Categoria", self.categoria, 2, 1)
        self.adicionar("Custo", self.custo, 3, 0)
        self.adicionar("Preço de venda", self.preco, 3, 1)
        self.adicionar(
            "Quantidade em estoque",
            self.quantidade,
            4,
            0,
            dica="Use Movimentar para alterar depois." if self.produto.id else "",
        )
        self.adicionar(
            "Estoque mínimo", self.minimo, 4, 1, dica="Abaixo disso o produto entra no alerta."
        )
        self.adicionar("Fornecedor habitual", self.fornecedor, 5, 0)
        self.adicionar(
            "Garantia ao cliente", self.garantia, 5, 1, dica="0 usa a garantia do fabricante."
        )
        self.adicionar("Localização na loja", self.localizacao, 6, 0, 2)
        self.grade.addWidget(self.controla_serie, 7, 0, 1, 2)
        self.grade.addWidget(self.ativo, 8, 0, 1, 2)

        self.margem = rotulo("", "Suave")
        self.grade.addWidget(self.margem, 9, 0, 1, 2)

        self._montar_fiscal()

        self._ao_trocar_tipo()
        self._mostrar_margem()
        self.codigo.setFocus()

    # ------------------------------------------------------------- fiscal

    def _montar_fiscal(self) -> None:
        """O que a nota exige. Fica no fim porque não é o dia a dia do balcão.

        Nada aqui é obrigatório para salvar: quem cadastra uma peça às pressas
        no meio do atendimento não pode ser barrado por causa de um NCM. A
        tela de Produtos mostra depois o que ainda falta para emitir a nota.
        """
        self.grade.addWidget(rotulo("DADOS PARA A NOTA FISCAL", "Secao"), 10, 0, 1, 2)

        self.aviso_fiscal = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso_fiscal, 11, 0, 1, 2)

        self.ncm = QLineEdit(self.produto.ncm)
        self.ncm.setPlaceholderText("8 dígitos — ex.: 85177000")
        self.ncm.textChanged.connect(self._atualizar_aviso_fiscal)

        self.cest = QLineEdit(self.produto.cest)
        self.cest.setPlaceholderText("7 dígitos, só se houver ST")

        self.unidade = combo([("Escolha", ""), *fiscal.opcoes(fiscal.UNIDADES)])
        self.unidade.setCurrentIndex(max(0, self.unidade.findData(self.produto.unidade)))
        self.unidade.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.origem = combo([("Escolha", ""), *fiscal.opcoes(fiscal.ORIGENS)])
        self.origem.setCurrentIndex(max(0, self.origem.findData(self.produto.origem)))
        self.origem.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.cfop = combo([("Escolha", ""), *fiscal.opcoes(fiscal.CFOP_DE_VENDA)])
        self.cfop.setEditable(True)
        self.cfop.setCurrentIndex(max(0, self.cfop.findData(self.produto.cfop)))
        self.cfop.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.csosn = combo([("Escolha", ""), *fiscal.opcoes(fiscal.CSOSN)])
        self.csosn.setCurrentIndex(max(0, self.csosn.findData(self.produto.csosn)))
        self.csosn.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.cst_icms = combo([("Escolha", ""), *fiscal.opcoes(fiscal.CST_ICMS)])
        self.cst_icms.setCurrentIndex(max(0, self.cst_icms.findData(self.produto.cst_icms)))
        self.cst_icms.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.cst_pis = combo([("Escolha", ""), *fiscal.opcoes(fiscal.CST_PIS_COFINS)])
        self.cst_pis.setCurrentIndex(max(0, self.cst_pis.findData(self.produto.cst_pis)))
        self.cst_pis.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.cst_cofins = combo([("Escolha", ""), *fiscal.opcoes(fiscal.CST_PIS_COFINS)])
        self.cst_cofins.setCurrentIndex(max(0, self.cst_cofins.findData(self.produto.cst_cofins)))
        self.cst_cofins.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.aliquota_icms = campo_percentual()
        self.aliquota_icms.setValue(self.produto.aliquota_icms)

        self.codigo_servico = combo([("Escolha", ""), *fiscal.opcoes(fiscal.SERVICOS_LC116)])
        self.codigo_servico.setEditable(True)
        self.codigo_servico.setCurrentIndex(
            max(0, self.codigo_servico.findData(self.produto.codigo_servico))
        )
        self.codigo_servico.currentIndexChanged.connect(self._atualizar_aviso_fiscal)

        self.codigo_nbs = QLineEdit(self.produto.codigo_nbs)
        self.codigo_nbs.setPlaceholderText("Nomenclatura Brasileira de Serviços")

        self.aliquota_iss = campo_percentual()
        self.aliquota_iss.setValue(self.produto.aliquota_iss)

        # ------------------------------------------------ mercadoria
        self.campos_de_mercadoria = QWidget()
        grade = QGridLayout(self.campos_de_mercadoria)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)

        def por(texto, editor, linha, coluna, dica=""):
            grade.addWidget(campo_com_rotulo(texto, editor, dica), linha, coluna)

        por("NCM", self.ncm, 0, 0, "Classificação da mercadoria. Obrigatório.")
        por("CEST", self.cest, 0, 1, "Só para produto sujeito a substituição tributária.")
        por("Unidade", self.unidade, 1, 0, "Como o produto é vendido.")
        por("Origem", self.origem, 1, 1, "Nacional, importada ou com conteúdo importado.")
        por("CFOP de venda", self.cfop, 2, 0, "5102 no estado, 6102 para fora.")
        por("Alíquota de ICMS", self.aliquota_icms, 2, 1)
        por("ICMS no Simples (CSOSN)", self.csosn, 3, 0)
        por("ICMS no regime normal (CST)", self.cst_icms, 3, 1)
        por("PIS", self.cst_pis, 4, 0)
        por("COFINS", self.cst_cofins, 4, 1)
        self.grade.addWidget(self.campos_de_mercadoria, 12, 0, 1, 2)

        # --------------------------------------------------- serviço
        self.campos_de_servico = QWidget()
        grade_servico = QGridLayout(self.campos_de_servico)
        grade_servico.setContentsMargins(0, 0, 0, 0)
        grade_servico.setHorizontalSpacing(12)
        grade_servico.setVerticalSpacing(10)
        grade_servico.addWidget(
            campo_com_rotulo(
                "Código do serviço (LC 116)",
                self.codigo_servico,
                "O item da lista que a prefeitura espera na NFS-e.",
            ),
            0,
            0,
        )
        grade_servico.addWidget(campo_com_rotulo("Alíquota de ISS", self.aliquota_iss), 0, 1)
        grade_servico.addWidget(
            campo_com_rotulo(
                "Código NBS",
                self.codigo_nbs,
                "Padrão nacional da NFS-e. Obrigatório para todos a partir de 2027.",
            ),
            1,
            0,
            1,
            2,
        )
        self.grade.addWidget(self.campos_de_servico, 13, 0, 1, 2)

    def _atualizar_aviso_fiscal(self) -> None:
        """Diz, na hora, o que ainda impede este produto de ir para uma nota."""
        faltas = fiscal.pendencias_do_produto(self._produto_da_tela(), self._regime())

        if not faltas:
            self.aviso_fiscal.setText("Pronto para entrar numa nota fiscal.")
            self.aviso_fiscal.setStyleSheet(f"color: {tema.OK};")
            return

        self.aviso_fiscal.setText("Falta para emitir nota: " + " · ".join(faltas))
        self.aviso_fiscal.setStyleSheet(f"color: {tema.ALERTA};")

    def _regime(self) -> str:
        return configuracao.carregar(self.repo).regime

    def _produto_da_tela(self) -> Produto:
        """Uma cópia com o que está digitado, para conferir sem gravar nada."""
        return Produto(
            tipo=self.tipo.currentData(),
            ncm=self.ncm.text(),
            cest=self.cest.text(),
            cfop=self.cfop.currentData() or self.cfop.currentText(),
            unidade=self.unidade.currentData() or "",
            origem=self.origem.currentData() or "",
            csosn=self.csosn.currentData() or "",
            cst_icms=self.cst_icms.currentData() or "",
            cst_pis=self.cst_pis.currentData() or "",
            cst_cofins=self.cst_cofins.currentData() or "",
            codigo_servico=self.codigo_servico.currentData() or self.codigo_servico.currentText(),
        )

    def _guardar_fiscal(self) -> None:
        digitado = self._produto_da_tela()
        self.produto.ncm = digitado.ncm
        self.produto.cest = digitado.cest
        self.produto.cfop = digitado.cfop
        self.produto.unidade = digitado.unidade
        self.produto.origem = digitado.origem
        self.produto.csosn = digitado.csosn
        self.produto.cst_icms = digitado.cst_icms
        self.produto.cst_pis = digitado.cst_pis
        self.produto.cst_cofins = digitado.cst_cofins
        self.produto.aliquota_icms = self.aliquota_icms.value()
        self.produto.codigo_servico = digitado.codigo_servico
        self.produto.codigo_nbs = self.codigo_nbs.text()
        self.produto.aliquota_iss = self.aliquota_iss.value()

    def _ao_trocar_tipo(self) -> None:
        """Cada tipo usa um pedaço diferente do formulário."""
        tipo = self.tipo.currentData()

        # Aparelho quase sempre é controlado por IMEI; serviço nunca.
        self.controla_serie.setEnabled(tipo is TipoProduto.APARELHO)
        if tipo is not TipoProduto.APARELHO:
            self.controla_serie.setChecked(False)

        tem_estoque = tipo.controla_estoque and not self.controla_serie.isChecked()
        self.quantidade.setEnabled(tem_estoque and not self.produto.id)
        self.minimo.setEnabled(tem_estoque)
        self.localizacao.setEnabled(tipo.controla_estoque)

        self.grade.itemAt(0).widget().setToolTip(tipo.explicacao)

        # Mercadoria e serviço vão em notas diferentes, com exigências
        # diferentes: mostrar as duas listas juntas só confundiria.
        e_servico = tipo is TipoProduto.SERVICO
        self.campos_de_mercadoria.setVisible(not e_servico)
        self.campos_de_servico.setVisible(e_servico)
        self._atualizar_aviso_fiscal()

    def _mostrar_margem(self) -> None:
        custo = centavos(self.custo.value())
        preco = centavos(self.preco.value())
        if not preco:
            self.margem.setText("")
            return

        sobra = preco - custo
        percentual = round(sobra * 100 / preco, 1)
        self.margem.setText(
            f"Margem: {reais(sobra)} por unidade — "
            f"{str(percentual).replace('.', ',')}% do preço de venda."
        )

    def validar(self) -> bool:
        if not self.codigo.text().strip():
            return self.reclamar("Informe um código interno para o produto.")
        if not self.nome.text().strip():
            return self.reclamar("Informe o nome do produto.")

        existente = self.repo.conexao.execute(
            "SELECT id FROM produtos WHERE codigo = ? AND id IS NOT ?",
            (self.codigo.text().strip(), self.produto.id),
        ).fetchone()
        if existente:
            return self.reclamar("Já existe outro produto com este código interno.")

        barras = self.codigo_barras.text().strip()
        if barras:
            repetido = self.repo.conexao.execute(
                "SELECT nome FROM produtos WHERE codigo_barras = ? AND id IS NOT ?",
                (barras, self.produto.id),
            ).fetchone()
            if repetido:
                return self.reclamar(
                    f"Este código de barras já é de “{repetido['nome']}”.\n\n"
                    "Dois produtos com o mesmo código fariam o balcão vender o errado."
                )

        if centavos(self.preco.value()) < centavos(self.custo.value()):
            return self.reclamar(
                "O preço de venda está abaixo do custo. Ajuste o preço ou o custo — "
                "se a venda é mesmo no prejuízo, use um desconto na hora da venda."
            )
        return True

    def salvar(self) -> None:
        self._guardar_fiscal()
        self.produto.tipo = self.tipo.currentData()
        self.produto.codigo = self.codigo.text()
        self.produto.codigo_barras = self.codigo_barras.text()
        self.produto.nome = self.nome.text()
        self.produto.marca = self.marca.text()
        self.produto.categoria = self.categoria.text()
        self.produto.fornecedor = self.fornecedor.text()
        self.produto.localizacao = self.localizacao.text()
        self.produto.custo = centavos(self.custo.value())
        self.produto.preco = centavos(self.preco.value())
        self.produto.estoque_minimo = self.minimo.value()
        self.produto.garantia_dias = self.garantia.value()
        self.produto.controla_serie = self.controla_serie.isChecked()
        self.produto.ativo = self.ativo.isChecked()
        if self.quantidade.isEnabled():
            self.produto.quantidade = self.quantidade.value()
        self.repo.salvar_produto(self.produto)


class DialogoMovimento(DialogoBase):
    """Entrada, saída ou ajuste de inventário de uma peça."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, produto: Produto) -> None:
        super().__init__(pai, f"Movimentar — {produto.nome}", 480)
        self.repo = repo
        self.produto = produto

        saldo = rotulo(f"Saldo atual: {produto.quantidade} unidade(s).", "Suave")
        self.grade.addWidget(saldo, 0, 0, 1, 2)

        self.tipo = combo(
            [
                ("Entrada — chegou do fornecedor", TipoMovimento.ENTRADA),
                ("Saída — uso ou perda fora de OS", TipoMovimento.SAIDA),
                ("Ajuste — corrigir para a contagem real", TipoMovimento.AJUSTE),
            ]
        )
        self.tipo.currentIndexChanged.connect(self._ao_trocar_tipo)

        self.quantidade = campo_inteiro()
        self.quantidade.setValue(1)
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("Nota fiscal, inventário, perda…")

        self.caixa_quantidade = campo_com_rotulo("Quantidade", self.quantidade)

        self.adicionar("Tipo", self.tipo, 1, 0, 2)
        self.grade.addWidget(self.caixa_quantidade, 2, 0, 1, 2)
        self.adicionar("Motivo", self.motivo, 3, 0, 2)

    def _ao_trocar_tipo(self) -> None:
        ajuste = self.tipo.currentData() is TipoMovimento.AJUSTE
        etiqueta = self.caixa_quantidade.layout().itemAt(0).widget()
        etiqueta.setText("QUANTIDADE REAL CONTADA" if ajuste else "QUANTIDADE")
        if ajuste:
            self.quantidade.setValue(self.produto.quantidade)

    def salvar(self) -> None:
        tipo: TipoMovimento = self.tipo.currentData()
        padrao = {
            TipoMovimento.ENTRADA: "Compra de fornecedor",
            TipoMovimento.SAIDA: "Baixa manual",
            TipoMovimento.AJUSTE: "Ajuste de inventário",
        }[tipo]
        self.repo.movimentar_estoque(
            self.produto.id,
            tipo,
            self.quantidade.value(),
            self.motivo.text().strip() or padrao,
        )


# --------------------------------------------------------- itens e pagamentos


class DialogoItem(DialogoBase):
    """Adiciona uma peça à ordem, com baixa automática quando vem do catálogo."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, ordem_id: int) -> None:
        super().__init__(pai, "Adicionar peça à OS", 520)
        self.repo = repo
        self.ordem_id = ordem_id

        produtos = repo.listar_produtos()
        opcoes: list[tuple[str, object]] = [("Peça avulsa (fora do estoque)", None)]
        opcoes += [(f"{p.nome} — {p.quantidade} em estoque", p.id) for p in produtos]

        self.produto = combo(opcoes)
        self.produto.currentIndexChanged.connect(self._ao_escolher_produto)

        self.descricao = QLineEdit()
        self.descricao.setPlaceholderText("Ex.: película 3D, cabo flat genérico…")

        self.quantidade = campo_inteiro()
        self.quantidade.setMinimum(1)
        self.quantidade.setValue(1)
        self.quantidade.valueChanged.connect(self._avaliar_saldo)

        self.valor = campo_dinheiro()

        self.aviso = rotulo("", "DicaCampo")
        self.aviso.setWordWrap(True)

        self.adicionar("Peça do estoque", self.produto, 0, 0, 2)
        self.caixa_descricao = campo_com_rotulo("Descrição da peça", self.descricao)
        self.grade.addWidget(self.caixa_descricao, 1, 0, 1, 2)
        self.adicionar("Quantidade", self.quantidade, 2, 0)
        self.adicionar("Valor unitário", self.valor, 2, 1)
        self.grade.addWidget(self.aviso, 3, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Adicionar")

    def _produto_escolhida(self) -> Produto | None:
        produto_id = self.produto.currentData()
        return self.repo.obter_produto(produto_id) if produto_id else None

    def _ao_escolher_produto(self) -> None:
        escolhida = self._produto_escolhida()
        self.caixa_descricao.setVisible(escolhida is None)
        if escolhida:
            self.valor.setValue(em_reais(escolhida.preco))
        self._avaliar_saldo()

    def _avaliar_saldo(self) -> None:
        escolhida = self._produto_escolhida()
        if escolhida and self.quantidade.value() > escolhida.quantidade:
            self.aviso.setText(
                f"O estoque tem apenas {escolhida.quantidade} unidade(s). "
                "O saldo ficará zerado e a diferença precisa ser reposta."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText("")

    def validar(self) -> bool:
        if self._produto_escolhida() is None and not self.descricao.text().strip():
            return self.reclamar("Descreva a peça ou escolha uma do estoque.")
        return True

    def salvar(self) -> None:
        escolhida = self._produto_escolhida()
        self.repo.adicionar_item(
            ItemOS(
                ordem_id=self.ordem_id,
                produto_id=escolhida.id if escolhida else None,
                descricao=escolhida.nome if escolhida else self.descricao.text(),
                quantidade=self.quantidade.value(),
                valor_unitario=centavos(self.valor.value()),
            )
        )


class DialogoPagamento(DialogoBase):
    def __init__(self, pai: QWidget | None, repo: Repositorio, ordem: OrdemServico) -> None:
        super().__init__(pai, "Registrar pagamento", 480)
        self.repo = repo
        self.ordem = ordem

        self.valor = campo_dinheiro()
        self.valor.setValue(em_reais(ordem.saldo))

        # Só as formas que a loja mantém ligadas, e nenhuma a prazo: uma OS
        # com saldo já é a própria conta a receber.
        self.forma = combo(
            [(f.rotulo, f.codigo) for f in repo.listar_formas(apenas_ativas=True) if not f.a_prazo]
        )

        self.data = campo_data(date.today())
        self.observacao = QLineEdit()
        self.observacao.setPlaceholderText("Entrada, sinal, parcela…")

        dica = (
            f"Saldo em aberto: {reais(ordem.saldo)}"
            if ordem.saldo > 0
            else "Esta ordem já está quitada."
        )

        self.adicionar("Valor recebido", self.valor, 0, 0, 2, dica)
        self.adicionar("Forma de pagamento", self.forma, 1, 0, 2)
        self.adicionar("Data do pagamento", self.data, 2, 0)
        self.adicionar("Observação", self.observacao, 2, 1)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Registrar")
        self.valor.setFocus()
        self.valor.selectAll()

    def validar(self) -> bool:
        if centavos(self.valor.value()) <= 0:
            return self.reclamar("Informe um valor maior que zero.")
        return True

    def salvar(self) -> None:
        self.repo.registrar_pagamento(
            Pagamento(
                ordem_id=self.ordem.id,
                valor=centavos(self.valor.value()),
                forma=self.forma.currentData(),
                pago_em=data_do_campo(self.data) or date.today(),
                observacao=self.observacao.text(),
            )
        )
