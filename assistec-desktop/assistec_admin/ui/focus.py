"""Cadastro das lojas na Focus NFe.

O caminho é sempre o mesmo: preencher os dados fiscais, apontar o certificado
A1, **ensaiar**, e só então cadastrar. O ensaio (``dry_run``) valida tudo —
inclusive o certificado e a senha — sem criar a empresa, e é o que evita
descobrir que a senha está errada depois de a empresa já existir.

Quando dá certo, a Focus devolve os tokens daquela empresa. São eles que a
loja põe no AssisTec dela, em Configurações → Nota fiscal.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from assistec.focusnfe import ErroDaFocus
from assistec.ui import tema
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    alinhar_pela_base,
    botao,
    campo_com_rotulo,
    combo,
    rotulo,
)

from .. import focus
from ..dominio import EmpresaFocus, SituacaoCliente
from ..repositorio import Repositorio

CHAVE_TOKEN = "focus_token"


class PaginaFocus(QWidget):
    """Cadastra a empresa da loja e guarda os tokens que a Focus devolve."""

    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo
        self.certificado_base64 = ""
        self.caminho_certificado = ""

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        raiz.addWidget(
            CabecalhoPagina(
                "Nota fiscal das lojas",
                "Cadastro na Focus NFe e os tokens de emissão de cada loja.",
            )
        )

        escolha = QHBoxLayout()
        escolha.setSpacing(10)

        self.loja = combo([])
        self.loja.currentIndexChanged.connect(self.atualizar)
        escolha.addWidget(self.loja, 1)

        self.situacao = rotulo("", "Suave")
        escolha.addWidget(self.situacao)
        raiz.addLayout(alinhar_pela_base(escolha))

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QHBoxLayout(conteudo)
        camada.setContentsMargins(0, 0, 6, 0)
        camada.setSpacing(0)

        camada.addWidget(Colunas([self._montar_dados(), self._montar_lado_direito()]))

        self.atualizar()

    # ------------------------------------------------------------- montagem

    def _montar_dados(self) -> QWidget:
        cartao = Cartao("Dados da empresa")

        self.razao = QLineEdit()
        self.fantasia = QLineEdit()
        self.cnpj = QLineEdit()
        self.inscricao_estadual = QLineEdit()
        self.inscricao_municipal = QLineEdit()
        self.regime = combo([(rotulo_, codigo) for codigo, rotulo_ in focus.REGIMES])
        self.email = QLineEdit()
        self.telefone = QLineEdit()
        self.logradouro = QLineEdit()
        self.numero = QLineEdit()
        self.complemento = QLineEdit()
        self.bairro = QLineEdit()
        self.municipio = QLineEdit()
        self.uf = QLineEdit()
        self.uf.setMaxLength(2)
        self.cep = QLineEdit()
        self.codigo_municipio = QLineEdit()

        self.nfe = QCheckBox("NF-e (venda de produto)")
        self.nfe.setChecked(True)
        self.nfse = QCheckBox("NFS-e (serviço)")
        self.nfse.setChecked(True)
        self.nfce = QCheckBox("NFC-e (cupom)")

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)

        def por(texto, editor, linha, coluna=0, colunas=1, dica=""):
            grade.addWidget(campo_com_rotulo(texto, editor, dica), linha, coluna, 1, colunas)

        por("Razão social", self.razao, 0, 0, 2)
        por("Nome fantasia", self.fantasia, 1, 0)
        por("CNPJ", self.cnpj, 1, 1)
        por("Inscrição estadual", self.inscricao_estadual, 2, 0, dica="Exigida para NF-e.")
        por("Inscrição municipal", self.inscricao_municipal, 2, 1)
        por("Regime tributário", self.regime, 3, 0, 2)
        por("E-mail", self.email, 4, 0)
        por("Telefone", self.telefone, 4, 1)
        por("Logradouro", self.logradouro, 5, 0)
        por("Número", self.numero, 5, 1)
        por("Complemento", self.complemento, 6, 0)
        por("Bairro", self.bairro, 6, 1)
        por("Município", self.municipio, 7, 0)
        por("UF", self.uf, 7, 1)
        por("CEP", self.cep, 8, 0)
        por(
            "Código IBGE do município",
            self.codigo_municipio,
            8,
            1,
            dica="7 dígitos. A NFS-e não sai sem ele.",
        )

        cartao.adicionar(grade)

        documentos = QHBoxLayout()
        documentos.setSpacing(14)
        for controle in (self.nfe, self.nfse, self.nfce):
            documentos.addWidget(controle)
        documentos.addStretch(1)
        cartao.adicionar(documentos)

        preencher = botao("Trazer da loja")
        preencher.setToolTip("Copia razão social, documento e cidade do cadastro da loja.")
        preencher.clicked.connect(self._trazer_da_loja)

        linha = QHBoxLayout()
        linha.addStretch(1)
        linha.addWidget(preencher)
        cartao.adicionar(alinhar_pela_base(linha))

        return cartao

    def _montar_lado_direito(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        # ------------------------------------------------------ certificado
        cartao = Cartao("Certificado digital A1")
        cartao.adicionar(
            rotulo(
                "O arquivo .pfx ou .p12 da loja, com a senha. Ele sobe para a Focus "
                "e fica lá — não é guardado neste computador nem no banco. Vale um "
                "ano; quando vencer, a loja para de emitir.",
                "Suave",
                quebra=True,
            )
        )

        self.arquivo = botao("Escolher certificado…")
        self.arquivo.clicked.connect(self._escolher_certificado)

        self.senha = QLineEdit()
        self.senha.setEchoMode(QLineEdit.EchoMode.Password)

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.addWidget(campo_com_rotulo("Arquivo", self.arquivo), 0, 0)
        grade.addWidget(campo_com_rotulo("Senha", self.senha), 0, 1)
        cartao.adicionar(grade)

        acoes = QHBoxLayout()
        self.aviso = rotulo("", "Suave", quebra=True)
        acoes.addWidget(self.aviso, 1)

        self.botao_ensaio = botao("Ensaiar")
        self.botao_ensaio.setToolTip("Valida tudo na Focus sem criar a empresa.")
        self.botao_ensaio.clicked.connect(self.ensaiar)
        acoes.addWidget(self.botao_ensaio)

        self.botao_cadastrar = botao("Cadastrar na Focus", principal=True)
        self.botao_cadastrar.clicked.connect(self.cadastrar)
        acoes.addWidget(self.botao_cadastrar)

        cartao.adicionar(alinhar_pela_base(acoes))
        camada.addWidget(cartao)

        # ---------------------------------------------------------- tokens
        cartao_tokens = Cartao("Tokens desta loja")
        cartao_tokens.adicionar(
            rotulo(
                "Entregue o token de produção para a loja pôr em Configurações → "
                "Nota fiscal. O de homologação serve para ela testar antes.",
                "Suave",
                quebra=True,
            )
        )

        self.empresa_id = QLineEdit()
        self.empresa_id.setReadOnly(True)
        self.token_producao = QLineEdit()
        self.token_producao.setReadOnly(True)
        self.token_homologacao = QLineEdit()
        self.token_homologacao.setReadOnly(True)
        self.validade = rotulo("", "Fraco", quebra=True)

        grade_tokens = QGridLayout()
        grade_tokens.setHorizontalSpacing(12)
        grade_tokens.setVerticalSpacing(10)
        grade_tokens.addWidget(campo_com_rotulo("ID na Focus", self.empresa_id), 0, 0, 1, 2)
        grade_tokens.addWidget(
            campo_com_rotulo("Token de produção", self.token_producao), 1, 0, 1, 2
        )
        grade_tokens.addWidget(
            campo_com_rotulo("Token de homologação", self.token_homologacao), 2, 0, 1, 2
        )
        cartao_tokens.adicionar(grade_tokens)
        cartao_tokens.adicionar(self.validade)

        linha_tokens = QHBoxLayout()
        linha_tokens.addStretch(1)

        self.botao_consultar = botao("Consultar na Focus")
        self.botao_consultar.clicked.connect(self.consultar)
        linha_tokens.addWidget(self.botao_consultar)

        self.botao_copiar = botao("Copiar token de produção", principal=True)
        self.botao_copiar.clicked.connect(self.copiar_token)
        linha_tokens.addWidget(self.botao_copiar)

        cartao_tokens.adicionar(alinhar_pela_base(linha_tokens))
        camada.addWidget(cartao_tokens)
        camada.addStretch(1)

        return caixa

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        self._recarregar_lojas()

        cliente = self.cliente_atual()
        empresa = self.repo.empresa_focus_do_cliente(cliente.id or 0) if cliente else None

        self.empresa_id.setText(empresa.empresa_id if empresa else "")
        self.token_producao.setText(empresa.token_producao if empresa else "")
        self.token_homologacao.setText(empresa.token_homologacao if empresa else "")

        if empresa is None:
            self.situacao.setText("Ainda não cadastrada na Focus.")
            self.validade.setText("")
        elif empresa.certificado_vencido:
            self.situacao.setText("Certificado vencido.")
            self.situacao.setStyleSheet(f"color: {tema.PERIGO};")
            self.validade.setText(
                f"O certificado venceu em {empresa.certificado_ate.strftime('%d/%m/%Y')}. "
                "A loja não emite até trocar."
            )
        elif empresa.certificado_vencendo:
            self.situacao.setText("Certificado vencendo.")
            self.situacao.setStyleSheet(f"color: {tema.ALERTA};")
            self.validade.setText(
                f"Vence em {empresa.certificado_ate.strftime('%d/%m/%Y')}. "
                "Peça o certificado novo à loja antes disso."
            )
        else:
            self.situacao.setText("Cadastrada na Focus.")
            self.situacao.setStyleSheet(f"color: {tema.OK};")
            if empresa.certificado_ate:
                self.validade.setText(
                    f"Certificado válido até {empresa.certificado_ate.strftime('%d/%m/%Y')}."
                )
            else:
                self.validade.setText("")

        if empresa is not None and not self.razao.text().strip():
            self.razao.setText(empresa.razao_social)
            self.cnpj.setText(empresa.cnpj)

        tem_empresa = empresa is not None and bool(empresa.empresa_id)
        self.botao_consultar.setEnabled(tem_empresa)
        self.botao_copiar.setEnabled(bool(self.token_producao.text()))
        self._acertar_aviso()

    def _recarregar_lojas(self) -> None:
        escolhida = self.loja.currentData()

        self.loja.blockSignals(True)
        self.loja.clear()
        for cliente in self.repo.listar_clientes():
            marca = "" if cliente.situacao is SituacaoCliente.ATIVO else " (inativa)"
            self.loja.addItem(f"{cliente.rotulo}{marca}", cliente.id)
        self.loja.setCurrentIndex(max(0, self.loja.findData(escolhida)))
        self.loja.blockSignals(False)

    def cliente_atual(self):
        cliente_id = self.loja.currentData()
        return self.repo.obter_cliente(cliente_id) if cliente_id else None

    def _acertar_aviso(self) -> None:
        if not self.caminho_certificado:
            self.aviso.setText("Escolha o certificado da loja para cadastrar.")
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
        else:
            self.aviso.setText(f"Certificado: {self.caminho_certificado}")
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

    # --------------------------------------------------------------- dados

    def _trazer_da_loja(self) -> None:
        cliente = self.cliente_atual()
        if cliente is None:
            return
        self.razao.setText(cliente.nome)
        self.fantasia.setText(cliente.fantasia)
        self.cnpj.setText(cliente.documento)
        self.email.setText(cliente.email)
        self.telefone.setText(cliente.telefone)
        self.municipio.setText(cliente.cidade)
        self.uf.setText(cliente.estado)

    def _dados_da_tela(self) -> focus.DadosDaEmpresa:
        return focus.DadosDaEmpresa(
            nome=self.razao.text(),
            nome_fantasia=self.fantasia.text(),
            cnpj=self.cnpj.text(),
            inscricao_estadual=self.inscricao_estadual.text(),
            inscricao_municipal=self.inscricao_municipal.text(),
            regime_tributario=self.regime.currentData() or "1",
            email=self.email.text(),
            telefone=self.telefone.text(),
            logradouro=self.logradouro.text(),
            numero=self.numero.text(),
            complemento=self.complemento.text(),
            bairro=self.bairro.text(),
            municipio=self.municipio.text(),
            uf=self.uf.text(),
            cep=self.cep.text(),
            codigo_municipio=self.codigo_municipio.text(),
            habilita_nfe=self.nfe.isChecked(),
            habilita_nfse=self.nfse.isChecked(),
            habilita_nfce=self.nfce.isChecked(),
        )

    def _escolher_certificado(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Certificado digital A1", "", "Certificado (*.pfx *.p12)"
        )
        if not caminho:
            return

        try:
            self.certificado_base64 = focus.certificado_em_base64(caminho)
        except ErroDaFocus as erro:
            QMessageBox.warning(self, "Certificado", str(erro))
            return

        self.caminho_certificado = caminho
        self.arquivo.setText(caminho.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
        self._acertar_aviso()

    def _empresas(self) -> focus.Empresas:
        return focus.Empresas(self.repo.ler_config(CHAVE_TOKEN, ""))

    def _conferir_antes(self) -> bool:
        cliente = self.cliente_atual()
        if cliente is None:
            QMessageBox.information(self, "Nenhuma loja", "Cadastre a loja primeiro.")
            return False

        if not self._empresas().configurado:
            QMessageBox.information(
                self,
                "Falta o token da conta",
                "O cadastro de empresas usa o token da sua conta na Focus — o do "
                "painel, não o de uma empresa. Informe-o em Configurações.",
            )
            return False

        faltando = focus.pendencias(self._dados_da_tela())
        if faltando:
            QMessageBox.warning(
                self,
                "Faltam dados",
                "A Focus recusaria o cadastro. Falta:\n\n• " + "\n• ".join(faltando),
            )
            return False

        if not self.certificado_base64:
            QMessageBox.warning(
                self,
                "Falta o certificado",
                "Sem o certificado A1 a empresa é criada, mas não emite nada.",
            )
            return False

        return True

    # --------------------------------------------------------------- ações

    def ensaiar(self) -> None:
        if not self._conferir_antes():
            return

        try:
            self._empresas().criar(
                self._dados_da_tela(),
                self.certificado_base64,
                self.senha.text(),
                ensaio=True,
            )
        except ErroDaFocus as erro:
            QMessageBox.warning(self, "A Focus recusou", str(erro))
            return

        QMessageBox.information(
            self,
            "Ensaio aceito",
            "A Focus aceitou os dados e o certificado. Nada foi criado ainda — "
            "use “Cadastrar na Focus” para valer.",
        )

    def cadastrar(self) -> None:
        if not self._conferir_antes():
            return

        cliente = self.cliente_atual()
        ja_existe = self.repo.empresa_focus_do_cliente(cliente.id or 0)
        if ja_existe is not None and ja_existe.empresa_id:
            resposta = QMessageBox.question(
                self,
                "Já cadastrada",
                f"“{cliente.rotulo}” já tem a empresa {ja_existe.empresa_id} na Focus.\n\n"
                "Cadastrar de novo cria uma segunda empresa e uma segunda "
                "numeração de notas. Continuar?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        try:
            resposta = self._empresas().criar(
                self._dados_da_tela(), self.certificado_base64, self.senha.text()
            )
        except ErroDaFocus as erro:
            QMessageBox.warning(self, "A Focus recusou", str(erro))
            return

        self._guardar(cliente.id or 0, resposta)
        self.atualizar()
        self.dados_alterados.emit()

        QMessageBox.information(
            self,
            "Empresa cadastrada",
            f"“{cliente.rotulo}” está cadastrada na Focus.\n\n"
            "Copie o token de produção e entregue à loja: Configurações → "
            "Nota fiscal, no sistema dela.",
        )

    def consultar(self) -> None:
        cliente = self.cliente_atual()
        empresa = self.repo.empresa_focus_do_cliente(cliente.id or 0) if cliente else None
        if empresa is None or not empresa.empresa_id:
            return

        try:
            resposta = self._empresas().consultar(empresa.empresa_id)
        except ErroDaFocus as erro:
            QMessageBox.warning(self, "Não deu para consultar", str(erro))
            return

        self._guardar(cliente.id or 0, resposta)
        self.atualizar()
        self.dados_alterados.emit()

    def _guardar(self, cliente_id: int, resposta: dict) -> None:
        atual = self.repo.empresa_focus_do_cliente(cliente_id) or EmpresaFocus(
            cliente_id=cliente_id
        )

        atual.empresa_id = str(resposta.get("id") or atual.empresa_id)
        atual.cnpj = str(resposta.get("cnpj") or self.cnpj.text())
        atual.razao_social = str(resposta.get("nome") or self.razao.text())
        atual.token_producao = str(resposta.get("token_producao") or atual.token_producao)
        atual.token_homologacao = str(resposta.get("token_homologacao") or atual.token_homologacao)
        atual.certificado_de = (
            focus.data_da_resposta(resposta, "certificado_valido_de") or atual.certificado_de
        )
        atual.certificado_ate = (
            focus.data_da_resposta(resposta, "certificado_valido_ate") or atual.certificado_ate
        )

        self.repo.salvar_empresa_focus(atual)

    def copiar_token(self) -> None:
        token = self.token_producao.text().strip()
        if not token:
            return
        QApplication.clipboard().setText(token)
        self.validade.setText("Token de produção copiado.")

    def ir_para_cliente(self, cliente_id: int) -> None:
        self._recarregar_lojas()
        indice = self.loja.findData(cliente_id)
        if indice >= 0:
            self.loja.setCurrentIndex(indice)
        self.atualizar()


__all__ = ["CHAVE_TOKEN", "PaginaFocus"]
