"""Configurações: dados da loja, cópia de segurança e manutenção dos dados."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import date
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import backup, configuracao, demonstracao, exportacao, fiscal, importacao
from .. import fotos as arquivo_de_fotos
from ..configuracao import ConfigLoja, ConfigServidor
from ..repositorio import Repositorio
from ..servidor import ServidorDoTecnico, endereco_na_rede
from . import idioma, tema
from .atualizacao import CartaoDeAtualizacao
from .dialogos import DialogoCliente
from .dialogos_importacao import DialogoImportacao
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    alinhar_pela_base,
    botao,
    campo_com_rotulo,
    campo_inteiro,
    celula,
    combo,
    preenchendo,
    rotulo,
    tabela,
)


class PaginaConfiguracoes(QWidget):
    loja_alterada = Signal()
    #: Tema escolhido: a janela aplica na hora, sem esperar o Salvar.
    tema_alterado = Signal(str)
    #: Pedido de navegação — o atalho para o cadastro da equipe.
    ir_para = Signal(str)
    dados_alterados = Signal()

    def __init__(
        self,
        repo: Repositorio,
        caminho_banco: Path,
        servidor: ServidorDoTecnico | None = None,
    ) -> None:
        super().__init__()
        self.repo = repo
        self.caminho_banco = caminho_banco
        self.servidor = servidor

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        raiz.addWidget(
            CabecalhoPagina(
                "Configurações", "Dados da loja, cópia de segurança e manutenção dos registros."
            )
        )

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QHBoxLayout(conteudo)
        camada.setContentsMargins(0, 0, 6, 0)
        camada.setSpacing(0)

        coluna_loja = QWidget()
        esquerda = QVBoxLayout(coluna_loja)
        esquerda.setContentsMargins(0, 0, 0, 0)
        esquerda.setSpacing(12)
        esquerda.addWidget(self._montar_dados_loja())
        esquerda.addWidget(self._montar_nota_fiscal())
        esquerda.addStretch(1)

        camada.addWidget(Colunas([coluna_loja, self._montar_manutencao()]))

    # ------------------------------------------------- aplicativo do técnico

    def _montar_aplicativo_do_tecnico(self) -> Cartao:
        cartao = Cartao("Aplicativo do técnico")

        cartao.adicionar(
            rotulo(
                "Ligue para que os técnicos abram as ordens pelo celular, na mesma rede da "
                "loja: eles preenchem o checklist de bancada, escrevem o laudo e mudam a etapa "
                "sem sair de perto do aparelho.",
                "Suave",
                quebra=True,
            )
        )

        self.servidor_ligado = QCheckBox("Manter o aplicativo do técnico no ar")
        self.servidor_ligado.stateChanged.connect(self._alternar_servidor)
        cartao.adicionar(self.servidor_ligado)

        self.senha_oficina = QLineEdit()
        self.senha_oficina.setPlaceholderText("Deixe em branco para não pedir senha")
        self.porta_servidor = campo_inteiro(65535)

        linha = QHBoxLayout()
        linha.addWidget(
            campo_com_rotulo(
                "Senha da oficina",
                self.senha_oficina,
                "É o que o técnico digita ao abrir o aplicativo.",
            ),
            2,
        )
        linha.addWidget(campo_com_rotulo("Porta", self.porta_servidor), 1)
        cartao.adicionar(linha)

        self.endereco_aplicativo = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.endereco_aplicativo)

        acoes = QHBoxLayout()
        aplicar = botao("Aplicar", principal=True)
        aplicar.clicked.connect(self._aplicar_servidor)
        copiar = botao("Copiar endereço")
        copiar.clicked.connect(self._copiar_endereco)
        acoes.addWidget(aplicar)
        acoes.addWidget(copiar)
        acoes.addStretch(1)
        cartao.adicionar(acoes)

        cartao.adicionar(
            rotulo(
                "A ligação é interna, sem senha de rede: use apenas no Wi-Fi da loja e "
                "mantenha uma senha da oficina cadastrada. Não abra esta porta para a internet.",
                "Fraco",
                quebra=True,
            )
        )
        return cartao

    def _config_servidor_da_tela(self) -> ConfigServidor:
        return ConfigServidor(
            ligado=self.servidor_ligado.isChecked(),
            porta=self.porta_servidor.value() or 8800,
            senha=self.senha_oficina.text().strip(),
        )

    def _aplicar_servidor(self) -> None:
        """Grava a configuração e religa o servidor já com ela."""
        config = self._config_servidor_da_tela()
        configuracao.salvar_servidor(self.repo, config)

        if self.servidor is None:
            QMessageBox.information(self, "Aplicativo do técnico", "Configuração salva.")
            return

        self.servidor.parar()
        self.servidor.porta = config.porta
        self.servidor.contexto.token = config.senha

        if config.ligado:
            try:
                self.servidor.iniciar()
            except OSError as erro:
                self.servidor_ligado.setChecked(False)
                configuracao.salvar_servidor(
                    self.repo, ConfigServidor(False, config.porta, config.senha)
                )
                QMessageBox.critical(
                    self,
                    "Não foi possível ligar",
                    f"A porta {config.porta} não pôde ser usada.\n\n{erro}\n\n"
                    "Escolha outra porta e tente de novo.",
                )

        self._mostrar_endereco()

    def _alternar_servidor(self) -> None:
        # O estado só vale depois de aplicar; aqui apenas o endereço acompanha.
        self._mostrar_endereco()

    def _mostrar_endereco(self) -> None:
        if self.servidor is not None and self.servidor.ligado:
            self.endereco_aplicativo.setText(f"No ar. No celular, abra: {self.servidor.endereco()}")
            return

        porta = self.porta_servidor.value() or 8800
        self.endereco_aplicativo.setText(
            f"Desligado. Quando ligar, o endereço será http://{endereco_na_rede()}:{porta}"
        )

    def _copiar_endereco(self) -> None:
        from PySide6.QtWidgets import QApplication

        porta = self.porta_servidor.value() or 8800
        endereco = (
            self.servidor.endereco()
            if self.servidor is not None and self.servidor.ligado
            else f"http://{endereco_na_rede()}:{porta}"
        )
        QApplication.clipboard().setText(endereco)
        QMessageBox.information(self, "Endereço copiado", endereco)

    # ------------------------------------------------------------ dados loja

    def _montar_dados_loja(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        salvar = botao("Salvar", principal=True)
        salvar.clicked.connect(self._salvar_loja)
        cartao = Cartao("Dados da loja", salvar)

        self.nome = QLineEdit()
        self.documento = QLineEdit()
        self.telefone = QLineEdit()
        self.endereco = QLineEdit()
        # Técnicos, vendedores e comissões viraram cadastro, na tela Equipe.
        # Duas listas para a mesma coisa era pedir para as duas divergirem.
        self.atalho_equipe = botao("Abrir cadastro da equipe")
        self.atalho_equipe.clicked.connect(lambda: self.ir_para.emit("equipe"))

        # O texto dos contratos é longo demais para caber aqui: mora na tela
        # de Contratos, onde dá para ver o resultado ao lado do modelo.
        self.atalho_contratos = botao("Abrir modelos de contrato")
        self.atalho_contratos.clicked.connect(lambda: self.ir_para.emit("contratos"))
        self.idioma = combo([(i.nome, i.codigo) for i in idioma.IDIOMAS])
        self.idioma.currentIndexChanged.connect(self._ao_trocar_idioma)

        self.aviso_idioma = rotulo("", "Fraco", quebra=True)

        self.tema = combo(list(tema.MODOS))
        self.tema.currentIndexChanged.connect(self._ao_trocar_tema)

        self.garantia = campo_inteiro(3650)
        self.garantia_texto = QPlainTextEdit()
        self.garantia_texto.setFixedHeight(100)
        self.cupom_texto = QPlainTextEdit()
        self.cupom_texto.setFixedHeight(80)

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)
        grade.addWidget(campo_com_rotulo("Nome da loja", self.nome), 0, 0, 1, 2)
        grade.addWidget(campo_com_rotulo("CNPJ ou CPF", self.documento), 1, 0)
        grade.addWidget(campo_com_rotulo("Telefone", self.telefone), 1, 1)
        grade.addWidget(campo_com_rotulo("Endereço", self.endereco), 2, 0, 1, 2)
        grade.addWidget(
            campo_com_rotulo(
                "Equipe",
                self.atalho_equipe,
                "Técnicos, vendedores e comissões ficam em Equipe.",
            ),
            3,
            0,
            1,
            2,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Idioma da interface",
                self.idioma,
                "Vale a partir da próxima abertura do sistema.",
            ),
            6,
            0,
        )
        grade.addWidget(self.aviso_idioma, 6, 1)
        grade.addWidget(
            campo_com_rotulo(
                "Garantia padrão (dias)", self.garantia, "Sugerida ao abrir uma nova ordem."
            ),
            7,
            0,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Texto dos contratos",
                self.atalho_contratos,
                "Serviço, garantia, garantia estendida e venda parcelada.",
            ),
            7,
            1,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Logotipo",
                self._montar_logotipo(),
                "Aparece na barra lateral e no alto dos documentos impressos.",
            ),
            4,
            0,
            1,
            2,
        )
        grade.addWidget(
            campo_com_rotulo("Tema da interface", self.tema, "Vale na hora, sem fechar o sistema."),
            5,
            0,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Termo de garantia", self.garantia_texto, "Sai impresso no rodapé da ficha da OS."
            ),
            9,
            0,
            1,
            2,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Rodapé do cupom",
                self.cupom_texto,
                "Sai impresso no cupom da venda: prazo de troca, garantia, avisos.",
            ),
            8,
            0,
            1,
            2,
        )

        cartao.adicionar(grade)
        camada.addWidget(cartao)
        camada.addStretch(1)
        return caixa

    def _salvar_loja(self) -> None:
        # As listas de nomes seguem no arquivo por compatibilidade, mas quem
        # manda nelas é o cadastro da equipe.
        config_atual = configuracao.carregar(self.repo)

        config = ConfigLoja(
            nome=self.nome.text().strip() or "Minha Assistência Técnica",
            documento=self.documento.text().strip(),
            telefone=self.telefone.text().strip(),
            endereco=self.endereco.text().strip(),
            tecnicos=config_atual.tecnicos,
            vendedores=config_atual.vendedores,
            texto_garantia=self.garantia_texto.toPlainText().strip(),
            garantia_padrao_dias=self.garantia.value(),
            texto_cupom=self.cupom_texto.toPlainText().strip(),
            idioma=self.idioma.currentData(),
            tema=self.tema.currentData(),
        )
        configuracao.salvar(self.repo, config)
        self.loja_alterada.emit()
        QMessageBox.information(self, "Configurações", "Dados da loja salvos.")

    # -------------------------------------------------------- nota fiscal

    def _montar_nota_fiscal(self) -> Cartao:
        """O que a nota exige da loja, e a chave de quem a emite.

        Quem emite é a Focus NFe: ela assina com o certificado digital e fala
        com a SEFAZ. Por isso o certificado não precisa estar neste
        computador — o que precisa estar aqui é o token da conta.
        """
        salvar = botao("Salvar", principal=True)
        salvar.clicked.connect(self._salvar_fiscal)
        cartao = Cartao("Nota fiscal", salvar)

        cartao.adicionar(
            rotulo(
                "O sistema monta a nota e a Focus NFe emite: NF-e para o que a loja "
                "vende e NFS-e para o serviço da bancada.",
                "Suave",
                quebra=True,
            )
        )

        self.inscricao_estadual = QLineEdit()
        self.inscricao_estadual.setPlaceholderText("ISENTO, se for o caso")
        self.inscricao_municipal = QLineEdit()
        self.inscricao_municipal.setPlaceholderText("Exigida para a nota de serviço")

        self.regime = combo(fiscal.opcoes(fiscal.REGIMES))
        self.cnae = QLineEdit()
        self.cnae.setPlaceholderText("Atividade principal da loja")

        self.municipio = QLineEdit()
        self.codigo_municipio = QLineEdit()
        self.codigo_municipio.setPlaceholderText("Código IBGE, 7 dígitos")
        self.uf = combo([("UF", "")] + [(sigla, sigla) for sigla in DialogoCliente.ESTADOS])
        self.cep_loja = QLineEdit()

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)
        grade.addWidget(campo_com_rotulo("Inscrição estadual", self.inscricao_estadual), 0, 0)
        grade.addWidget(campo_com_rotulo("Inscrição municipal", self.inscricao_municipal), 0, 1)
        grade.addWidget(
            campo_com_rotulo(
                "Regime tributário", self.regime, "Decide se o produto usa CSOSN ou CST."
            ),
            1,
            0,
            1,
            2,
        )
        grade.addWidget(campo_com_rotulo("Município", self.municipio), 2, 0)
        grade.addWidget(
            campo_com_rotulo("Código IBGE", self.codigo_municipio, "A nota pede o código."),
            2,
            1,
        )
        grade.addWidget(campo_com_rotulo("UF", self.uf), 3, 0)
        grade.addWidget(campo_com_rotulo("CEP", self.cep_loja), 3, 1)
        grade.addWidget(campo_com_rotulo("CNAE", self.cnae), 4, 0, 1, 2)
        cartao.adicionar(grade)

        cartao.adicionar(rotulo("ACESSO À FOCUS NFE", "Secao"))

        self.token_focus = QLineEdit()
        self.token_focus.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_focus.setPlaceholderText("Token gerado no painel da Focus")

        self.mostrar_token = QCheckBox("Mostrar")
        self.mostrar_token.stateChanged.connect(self._ao_mostrar_token)

        self.producao = QCheckBox("Emitir em produção — as notas passam a valer de verdade")
        self.producao.stateChanged.connect(self._ao_trocar_ambiente)

        self.serie_nota = campo_inteiro(999)
        self.serie_nota.setMinimum(1)

        linha_token = QHBoxLayout()
        linha_token.addWidget(campo_com_rotulo("Token", self.token_focus), 3)
        linha_token.addWidget(campo_com_rotulo("Série", self.serie_nota), 1)
        linha_token.addWidget(self.mostrar_token)
        cartao.adicionar(alinhar_pela_base(linha_token))

        cartao.adicionar(self.producao)

        self.aviso_ambiente = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.aviso_ambiente)

        self.aviso_fiscal_loja = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.aviso_fiscal_loja)

        atalho = QHBoxLayout()
        atalho.addStretch(1)
        ver_notas = botao("Abrir notas fiscais")
        ver_notas.clicked.connect(lambda: self.ir_para.emit("notas"))
        atalho.addWidget(ver_notas)
        cartao.adicionar(atalho)

        return cartao

    def _ao_mostrar_token(self) -> None:
        """O token é credencial: fica escondido até alguém pedir para ver."""
        modo = (
            QLineEdit.EchoMode.Normal
            if self.mostrar_token.isChecked()
            else QLineEdit.EchoMode.Password
        )
        self.token_focus.setEchoMode(modo)

    def _ao_trocar_ambiente(self) -> None:
        if self.producao.isChecked():
            self.aviso_ambiente.setText(
                "Em produção: cada nota emitida é um documento fiscal de verdade, "
                "em nome da loja, e só pode ser cancelada em até 24 horas."
            )
            self.aviso_ambiente.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso_ambiente.setText(
                "Em homologação: as notas servem para testar e não têm valor fiscal."
            )
            self.aviso_ambiente.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

    def _mostrar_pendencias_fiscais(self) -> None:
        """O que ainda falta para a primeira nota sair."""
        faltas = fiscal.pendencias_da_loja(self._loja_da_tela())

        if not faltas:
            self.aviso_fiscal_loja.setText("Os dados da loja estão completos para emitir.")
            self.aviso_fiscal_loja.setStyleSheet(f"color: {tema.OK};")
            return

        self.aviso_fiscal_loja.setText("Falta preencher: " + " · ".join(faltas))
        self.aviso_fiscal_loja.setStyleSheet(f"color: {tema.ALERTA};")

    def _loja_da_tela(self) -> ConfigLoja:
        """O que está digitado agora, para conferir sem gravar."""
        atual = configuracao.carregar(self.repo)
        atual.documento = self.documento.text()
        atual.endereco = self.endereco.text()
        atual.inscricao_estadual = self.inscricao_estadual.text()
        atual.inscricao_municipal = self.inscricao_municipal.text()
        atual.regime = self.regime.currentData() or ""
        atual.municipio = self.municipio.text()
        atual.codigo_municipio = self.codigo_municipio.text()
        atual.uf = self.uf.currentData() or ""
        return atual

    def _salvar_fiscal(self) -> None:
        config = configuracao.carregar(self.repo)
        config.inscricao_estadual = self.inscricao_estadual.text().strip()
        config.inscricao_municipal = self.inscricao_municipal.text().strip()
        config.regime = self.regime.currentData() or "1"
        config.cnae = self.cnae.text().strip()
        config.municipio = self.municipio.text().strip()
        config.codigo_municipio = self.codigo_municipio.text().strip()
        config.uf = self.uf.currentData() or ""
        config.cep = self.cep_loja.text().strip()
        configuracao.salvar(self.repo, config)

        configuracao.salvar_focus(
            self.repo,
            configuracao.ConfigFocus(
                token=self.token_focus.text().strip(),
                producao=self.producao.isChecked(),
                serie=self.serie_nota.value(),
            ),
        )

        self._mostrar_pendencias_fiscais()
        self.loja_alterada.emit()
        QMessageBox.information(
            self,
            "Nota fiscal",
            "Dados salvos.\n\n"
            + (
                "O sistema está emitindo em PRODUÇÃO: as próximas notas valem de verdade."
                if self.producao.isChecked()
                else "O sistema está em homologação: dá para testar à vontade."
            ),
        )

    def _preencher_fiscal(self, config: ConfigLoja) -> None:
        self.inscricao_estadual.setText(config.inscricao_estadual)
        self.inscricao_municipal.setText(config.inscricao_municipal)
        self.regime.setCurrentIndex(max(0, self.regime.findData(config.regime)))
        self.cnae.setText(config.cnae)
        self.municipio.setText(config.municipio)
        self.codigo_municipio.setText(config.codigo_municipio)
        self.uf.setCurrentIndex(max(0, self.uf.findData(config.uf)))
        self.cep_loja.setText(config.cep)

        focus = configuracao.carregar_focus(self.repo)
        self.token_focus.setText(focus.token)
        self.serie_nota.setValue(focus.serie)

        self.producao.blockSignals(True)
        self.producao.setChecked(focus.producao)
        self.producao.blockSignals(False)

        self._ao_trocar_ambiente()
        self._mostrar_pendencias_fiscais()

    # ------------------------------------------------------ logotipo e tema

    #: Lado máximo da imagem guardada. O logotipo aparece com 40 pixels de
    #: altura; guardar o arquivo de 4 MB da gráfica só engordaria o banco e a
    #: cópia de segurança.
    LADO_DO_LOGOTIPO = 320

    def _montar_logotipo(self) -> QWidget:
        caixa = QWidget()
        linha = QHBoxLayout(caixa)
        linha.setContentsMargins(0, 0, 0, 0)
        linha.setSpacing(10)

        self.logotipo = QLabel()
        self.logotipo.setFixedHeight(48)
        self.logotipo.setMinimumWidth(120)
        self.logotipo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        linha.addWidget(self.logotipo)

        escolher = botao("Escolher imagem…")
        escolher.clicked.connect(self._escolher_logotipo)
        linha.addWidget(escolher)

        self.apagar_logotipo = botao("Remover", perigo=True)
        self.apagar_logotipo.clicked.connect(self._remover_logotipo)
        linha.addWidget(self.apagar_logotipo)
        linha.addStretch(1)

        return caixa

    def _mostrar_logotipo(self) -> None:
        dado = self.repo.obter_logotipo()
        self.apagar_logotipo.setEnabled(dado is not None)

        if dado is None:
            self.logotipo.setPixmap(QPixmap())
            self.logotipo.setText("Sem logotipo — só o nome da loja")
            self.logotipo.setStyleSheet(f"color: {tema.TINTA_FRACA};")
            return

        imagem = QPixmap()
        imagem.loadFromData(dado)
        self.logotipo.setText("")
        self.logotipo.setPixmap(
            imagem.scaledToHeight(44, Qt.TransformationMode.SmoothTransformation)
        )

    def _escolher_logotipo(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Logotipo da loja", "", "Imagens (*.png *.jpg *.jpeg *.bmp)"
        )
        if not caminho:
            return

        imagem = QImage(caminho)
        if imagem.isNull():
            QMessageBox.warning(
                self,
                "Imagem não reconhecida",
                "Não deu para ler este arquivo como imagem. Tente um PNG ou um JPG.",
            )
            return

        # Reduzida e regravada em PNG: entra no banco pequena e com o fundo
        # transparente preservado, que é o que a barra lateral precisa.
        if max(imagem.width(), imagem.height()) > self.LADO_DO_LOGOTIPO:
            imagem = imagem.scaled(
                self.LADO_DO_LOGOTIPO,
                self.LADO_DO_LOGOTIPO,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        dados = QByteArray()
        buffer = QBuffer(dados)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        imagem.save(buffer, "PNG")
        buffer.close()

        self.repo.salvar_logotipo(bytes(dados))
        self._mostrar_logotipo()
        self.loja_alterada.emit()

    def _remover_logotipo(self) -> None:
        resposta = QMessageBox.question(
            self,
            "Remover logotipo",
            "Tirar a imagem? A barra lateral e os documentos voltam a mostrar só o nome da loja.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.repo.remover_logotipo()
        self._mostrar_logotipo()
        self.loja_alterada.emit()

    def _ao_trocar_tema(self) -> None:
        """Aplica na hora e grava — tema que só vale amanhã ninguém escolhe."""
        escolhido = self.tema.currentData()

        config = configuracao.carregar(self.repo)
        config.tema = escolhido
        configuracao.salvar(self.repo, config)

        self.tema_alterado.emit(escolhido)

    def _ao_trocar_idioma(self) -> None:
        """Diz o que a escolha muda — e o que ela ainda não muda."""
        escolhido = idioma.por_codigo(self.idioma.currentData())

        if escolhido.sistema_traduzido:
            self.aviso_idioma.setText("Muda a interface inteira. Vale ao reabrir o sistema.")
            self.aviso_idioma.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
        else:
            self.aviso_idioma.setText(
                "Muda as caixas do sistema operacional, o calendário e o formato de "
                "números e datas. Os textos das telas seguem em português."
            )
            self.aviso_idioma.setStyleSheet(f"color: {tema.ALERTA};")

    def _salvar_comissoes(self, vendedores: list[str]) -> list[str]:
        """Lê "Bia: 3, Rafael: 2,5" e grava o percentual de cada um.

        Devolve os nomes que ficaram com percentual sem estar na lista de
        vendedores — não é erro, mas quase sempre é engano de digitação.
        """
        percentuais: dict[str, float] = {}
        for pedaco in self.comissoes.text().split(","):
            if ":" not in pedaco:
                continue
            nome, _, valor = pedaco.partition(":")
            nome = nome.strip()
            try:
                percentuais[nome] = float(valor.strip().replace("%", "").replace(",", "."))
            except ValueError:
                continue

        self.repo.gravar_config("comissoes", json.dumps(percentuais, ensure_ascii=False))
        return [nome for nome in percentuais if nome not in vendedores]

    # ------------------------------------------------------------ manutenção

    def _montar_manutencao(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        # ---------------------------------------------------------- backup
        cartao = Cartao("Cópia de segurança")
        cartao.adicionar(
            rotulo(
                "Os registros ficam em um arquivo de banco de dados e as fotos em uma pasta "
                "ao lado dele. A cópia manual junta os dois em um único .zip — é o que "
                "protege a loja se o computador falhar. Guarde um por semana fora daqui.",
                "Suave",
                quebra=True,
            )
        )

        self.caminho = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.caminho)

        self.automaticas = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.automaticas)

        linha = QGridLayout()
        salvar_copia = botao("Salvar cópia…", principal=True)
        salvar_copia.clicked.connect(self._salvar_copia)
        restaurar = botao("Restaurar cópia…")
        restaurar.clicked.connect(self._restaurar_copia)
        abrir_pasta = botao("Abrir pasta")
        abrir_pasta.clicked.connect(self._abrir_pasta)
        for indice, controle in enumerate((salvar_copia, restaurar, abrir_pasta)):
            linha.addWidget(controle, indice // 2, indice % 2)
        cartao.adicionar(linha)
        camada.addWidget(cartao)

        # ------------------------------------------------------- exportação
        cartao_csv = Cartao("Planilhas")
        cartao_csv.adicionar(
            rotulo(
                "Exporta em CSV, que abre no Excel — útil para enviar ao contador — e "
                "importa o cadastro de produtos de outro sistema ou da lista do fornecedor.",
                "Suave",
                quebra=True,
            )
        )
        # Duas fileiras de dois, e não quatro em linha: os quatro lado a lado
        # exigiam mais largura do que a tela tem, e a coluna da direita saía
        # pela borda, com barra de rolagem horizontal na página inteira.
        linha_csv = QGridLayout()
        ordens_csv = botao("Ordens de serviço…")
        ordens_csv.clicked.connect(self._exportar_ordens)
        pagamentos_csv = botao("Entradas de caixa…")
        pagamentos_csv.clicked.connect(self._exportar_pagamentos)
        vendas_csv = botao("Vendas…")
        vendas_csv.clicked.connect(self._exportar_vendas)
        produtos_csv = botao("Produtos…")
        produtos_csv.clicked.connect(self._exportar_produtos)

        for indice, controle in enumerate((ordens_csv, pagamentos_csv, vendas_csv, produtos_csv)):
            linha_csv.addWidget(controle, indice // 2, indice % 2)
        cartao_csv.adicionar(linha_csv)

        linha_importar = QGridLayout()
        importar_csv = botao("Importar produtos de uma planilha…", principal=True)
        importar_csv.clicked.connect(self._importar_produtos)
        linha_importar.addWidget(importar_csv, 0, 0)

        modelo_csv = botao("Baixar planilha modelo…")
        modelo_csv.clicked.connect(self._salvar_modelo)
        linha_importar.addWidget(modelo_csv, 1, 0)
        cartao_csv.adicionar(linha_importar)
        camada.addWidget(cartao_csv)

        self.atualizacoes = CartaoDeAtualizacao(self.repo)
        camada.addWidget(self.atualizacoes)

        camada.addWidget(self._montar_formas_de_recebimento())
        camada.addWidget(self._montar_aplicativo_do_tecnico())

        # ----------------------------------------------------------- dados
        cartao_dados = Cartao("Dados de demonstração")
        cartao_dados.adicionar(
            rotulo(
                "Os dados de exemplo ajudam a treinar a equipe. Apague tudo antes de começar a "
                "usar o sistema de verdade — e salve uma cópia antes, por segurança.",
                "Suave",
                quebra=True,
            )
        )
        linha_dados = QHBoxLayout()
        carregar = botao("Carregar demonstração")
        carregar.clicked.connect(self._carregar_demonstracao)
        apagar = botao("Apagar todos os registros", perigo=True)
        apagar.clicked.connect(self._apagar_tudo)
        linha_dados.addWidget(carregar)
        linha_dados.addWidget(apagar)
        linha_dados.addStretch(1)
        cartao_dados.adicionar(linha_dados)
        camada.addWidget(cartao_dados)

        camada.addStretch(1)
        return caixa

    # -------------------------------------------------------------- backup

    def _salvar_copia(self) -> None:
        hoje = date.today().strftime("%Y-%m-%d")
        sugestao = str(Path.home() / "Documents" / f"assistec-backup-{hoje}.db")

        destino, _ = QFileDialog.getSaveFileName(
            self, "Salvar cópia de segurança", sugestao, "Banco de dados (*.db)"
        )
        if not destino:
            return

        try:
            copia = sqlite3.connect(destino)
            with copia:
                self.repo.conexao.backup(copia)
            copia.close()
        except (sqlite3.Error, OSError) as erro:
            QMessageBox.critical(
                self, "Falha ao salvar", f"Não foi possível gravar a cópia.\n{erro}"
            )
            return

        QMessageBox.information(self, "Cópia salva", f"Cópia de segurança gravada em:\n{destino}")

    def _restaurar_copia(self) -> None:
        aviso = QMessageBox.warning(
            self,
            "Restaurar cópia",
            "Restaurar substitui TODOS os registros atuais pelos do arquivo escolhido.\n\n"
            "Isso não pode ser desfeito. Deseja continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if aviso != QMessageBox.StandardButton.Yes:
            return

        origem_caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Escolher cópia de segurança",
            str(Path.home()),
            "Cópia do AssisTec (*.zip *.db)",
        )
        if not origem_caminho:
            return

        try:
            escolhido = Path(origem_caminho)
            # O pacote traz banco e fotos; o .db avulso é a cópia automática.
            banco_a_restaurar = (
                backup.restaurar_pacote(self.caminho_banco, escolhido)
                if escolhido.suffix.lower() == ".zip"
                else escolhido
            )

            origem = sqlite3.connect(str(banco_a_restaurar))
            # Copia por cima da conexão em uso: o aplicativo continua aberto e
            # apenas recarrega as telas depois.
            origem.backup(self.repo.conexao)
            origem.close()
        except (sqlite3.Error, OSError, ValueError) as erro:
            QMessageBox.critical(
                self, "Falha ao restaurar", f"O arquivo não pôde ser lido.\n{erro}"
            )
            return

        self.dados_alterados.emit()
        self.loja_alterada.emit()
        QMessageBox.information(self, "Cópia restaurada", "Os registros foram restaurados.")

    def _abrir_pasta(self) -> None:
        pasta = self.caminho_banco.parent
        try:
            subprocess.Popen(["explorer", str(pasta)])
        except OSError:
            QMessageBox.information(self, "Pasta dos dados", str(pasta))

    # ---------------------------------------------------------- exportação

    def _exportar_ordens(self) -> None:
        self._exportar(
            "Exportar ordens de serviço",
            "ordens.csv",
            exportacao.CABECALHO_ORDENS,
            exportacao.linhas_de_ordens(self.repo),
        )

    def _exportar_pagamentos(self) -> None:
        self._exportar(
            "Exportar pagamentos",
            "pagamentos.csv",
            exportacao.CABECALHO_PAGAMENTOS,
            exportacao.linhas_de_pagamentos(self.repo),
        )

    def _exportar_vendas(self) -> None:
        self._exportar(
            "Exportar vendas",
            "vendas.csv",
            exportacao.CABECALHO_VENDAS,
            exportacao.linhas_de_vendas(self.repo),
        )

    def _exportar_produtos(self) -> None:
        self._exportar(
            "Exportar produtos",
            "produtos.csv",
            exportacao.CABECALHO_PRODUTOS,
            exportacao.linhas_de_produtos(self.repo),
        )

    # -------------------------------------------------- formas de receber

    def _montar_formas_de_recebimento(self) -> QWidget:
        """As formas que aparecem no balcão são cadastro, não lista fixa."""
        nova = botao("Nova forma", principal=True)
        nova.clicked.connect(self._nova_forma)
        cartao = Cartao("Formas de recebimento", nova)

        cartao.adicionar(
            rotulo(
                "O que aparece no balcão e na baixa das contas. A taxa alimenta o cálculo "
                "do que sobra; “passa pela gaveta” diz o que entra na conferência do caixa.",
                "Suave",
                quebra=True,
            )
        )

        self.grade_formas = tabela(
            ["Forma", "Taxa", "Prazo", "Gaveta", "Situação"], estica=0, ordenavel=False
        )
        self.grade_formas.doubleClicked.connect(self._editar_forma)
        self.grade_formas.setToolTip("Dê dois cliques para editar.")
        self.grade_formas.setMaximumHeight(220)
        cartao.adicionar(self.grade_formas)

        acoes = QHBoxLayout()
        acoes.addStretch(1)
        editar_forma = botao("Editar")
        editar_forma.clicked.connect(self._editar_forma)
        acoes.addWidget(editar_forma)

        excluir_forma = botao("Excluir", perigo=True)
        excluir_forma.clicked.connect(self._excluir_forma)
        acoes.addWidget(excluir_forma)
        cartao.adicionar(acoes)

        return cartao

    def _forma_selecionada(self):
        linha = self.grade_formas.currentRow()
        if linha < 0:
            return None
        item = self.grade_formas.item(linha, 0)
        return self.repo.obter_forma(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _nova_forma(self) -> None:
        from .dialogos_loja import DialogoForma

        if DialogoForma(self, self.repo).exec() == QDialog.DialogCode.Accepted:
            self.loja_alterada.emit()
            self.atualizar()

    def _editar_forma(self) -> None:
        from .dialogos_loja import DialogoForma

        forma = self._forma_selecionada()
        if forma is None:
            QMessageBox.information(
                self, "Nenhuma forma escolhida", "Selecione a forma que quer editar."
            )
            return

        if DialogoForma(self, self.repo, forma).exec() == QDialog.DialogCode.Accepted:
            self.loja_alterada.emit()
            self.atualizar()

    def _excluir_forma(self) -> None:
        forma = self._forma_selecionada()
        if forma is None:
            QMessageBox.information(
                self, "Nenhuma forma escolhida", "Selecione a forma que quer excluir."
            )
            return

        usos = self.repo.forma_foi_usada(forma.codigo)
        if usos:
            resposta = QMessageBox.question(
                self,
                "Forma já usada",
                f"“{forma.rotulo}” aparece em {usos} lançamento(s).\n\n"
                "Excluir deixaria esses lançamentos sem o nome da forma. "
                "O caminho seguro é desativá-la: ela some do balcão e o histórico fica.\n\n"
                "Desativar agora?",
            )
            if resposta == QMessageBox.StandardButton.Yes:
                forma.ativo = False
                self.repo.salvar_forma(forma)
                self.loja_alterada.emit()
                self.atualizar()
            return

        resposta = QMessageBox.question(
            self, "Excluir forma", f"Excluir “{forma.rotulo}” do cadastro?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_forma(forma.codigo)
            self.loja_alterada.emit()
            self.atualizar()

    def _preencher_formas(self) -> None:
        formas = self.repo.listar_formas()

        with preenchendo(self.grade_formas):
            self.grade_formas.setRowCount(len(formas))
            for linha, forma in enumerate(formas):
                self.grade_formas.setItem(
                    linha,
                    0,
                    celula(
                        forma.rotulo,
                        negrito=True,
                        dado=forma.codigo,
                        cor=None if forma.ativo else tema.TINTA_FRACA,
                    ),
                )
                self.grade_formas.setItem(
                    linha,
                    1,
                    celula(
                        f"{str(forma.taxa).replace('.', ',')}%" if forma.taxa else "—",
                        cor=tema.TINTA_SUAVE,
                    ),
                )
                self.grade_formas.setItem(
                    linha,
                    2,
                    celula(
                        f"{forma.prazo_dias} dia(s)" if forma.prazo_dias else "na hora",
                        cor=tema.TINTA_SUAVE,
                    ),
                )
                self.grade_formas.setItem(
                    linha,
                    3,
                    celula("sim" if forma.em_especie else "—", cor=tema.TINTA_SUAVE),
                )

                if forma.a_prazo:
                    texto, cor = "a receber", tema.ALERTA
                elif forma.ativo:
                    texto, cor = "ativa", tema.OK
                else:
                    texto, cor = "desativada", tema.TINTA_FRACA
                self.grade_formas.setItem(linha, 4, celula(texto, cor=cor))

    # ---------------------------------------------------------- importação

    def _importar_produtos(self) -> None:
        """Lê a planilha, mostra o que entendeu e só grava depois da conferência."""
        origem, _ = QFileDialog.getOpenFileName(
            self,
            "Escolher planilha de produtos",
            str(Path.home() / "Documents"),
            "Planilha (*.csv *.txt)",
        )
        if not origem:
            return

        leitura = importacao.ler(origem, self.repo)
        if leitura.erro:
            QMessageBox.warning(self, "Planilha não aceita", leitura.erro)
            return

        dialogo = DialogoImportacao(self, self.repo, leitura)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        resultado = dialogo.resultado
        self.dados_alterados.emit()
        QMessageBox.information(
            self,
            "Importação concluída",
            f"{resultado['criados']} produto(s) cadastrado(s) e "
            f"{resultado['atualizados']} atualizado(s).\n\n"
            f"{resultado['recusados']} linha(s) recusada(s) — o saldo em estoque dos "
            "produtos existentes não foi alterado.",
        )

    def _salvar_modelo(self) -> None:
        """Uma planilha vazia com o cabeçalho certo e uma linha de exemplo."""
        destino, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar planilha modelo",
            str(Path.home() / "Documents" / "modelo-produtos.csv"),
            "Planilha (*.csv)",
        )
        if not destino:
            return

        cabecalho, exemplo = importacao.modelo_csv()
        try:
            exportacao.gravar_csv(destino, cabecalho, exemplo)
        except OSError as erro:
            QMessageBox.critical(self, "Falha ao salvar", str(erro))
            return

        QMessageBox.information(
            self,
            "Modelo salvo",
            f"Preencha o arquivo e importe de volta:\n{destino}\n\n"
            "As colunas podem ter outros nomes — o sistema reconhece os mais comuns.",
        )

    def _exportar(
        self, titulo: str, sugestao: str, cabecalho: list[str], linhas: list[list[str]]
    ) -> None:
        destino, _ = QFileDialog.getSaveFileName(
            self, titulo, str(Path.home() / "Documents" / sugestao), "Planilha (*.csv)"
        )
        if not destino:
            return

        try:
            exportacao.gravar_csv(destino, cabecalho, linhas)
        except OSError as erro:
            QMessageBox.critical(self, "Falha ao exportar", str(erro))
            return

        QMessageBox.information(
            self, "Exportado", f"{len(linhas)} linha(s) gravada(s) em:\n{destino}"
        )

    # --------------------------------------------------------------- dados

    def _carregar_demonstracao(self) -> None:
        if not self.repo.vazio():
            resposta = QMessageBox.question(
                self,
                "Carregar demonstração",
                "Já existem registros. Os dados de exemplo serão somados aos atuais. Continuar?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        demonstracao.carregar(self.repo)
        self.dados_alterados.emit()
        QMessageBox.information(self, "Demonstração", "Dados de exemplo carregados.")

    def _apagar_tudo(self) -> None:
        resposta = QMessageBox.warning(
            self,
            "Apagar todos os registros",
            "Isso apaga clientes, ordens, peças e pagamentos deste computador.\n\n"
            "Salve uma cópia de segurança antes. Deseja continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        demonstracao.limpar(self.repo)
        self.dados_alterados.emit()
        QMessageBox.information(self, "Registros apagados", "O sistema está pronto para começar.")

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        config = configuracao.carregar(self.repo)
        self._preencher_formas()
        self.atualizacoes.atualizar()

        self.nome.setText(config.nome)
        self.documento.setText(config.documento)
        self.telefone.setText(config.telefone)
        self.endereco.setText(config.endereco)
        self.cupom_texto.setPlainText(config.texto_cupom)

        self.idioma.blockSignals(True)
        self.idioma.setCurrentIndex(max(0, self.idioma.findData(config.idioma)))
        self.idioma.blockSignals(False)
        self._ao_trocar_idioma()

        self.tema.blockSignals(True)
        self.tema.setCurrentIndex(max(0, self.tema.findData(config.tema)))
        self.tema.blockSignals(False)

        self._mostrar_logotipo()
        self._preencher_fiscal(config)

        self.garantia.setValue(config.garantia_padrao_dias)
        self.garantia_texto.setPlainText(config.texto_garantia)

        tamanho = self.caminho_banco.stat().st_size / 1024 if self.caminho_banco.exists() else 0
        self.caminho.setText(f"Arquivo dos dados: {self.caminho_banco}  ({tamanho:.0f} KB)")

        servidor = configuracao.carregar_servidor(self.repo)
        self.servidor_ligado.setChecked(servidor.ligado)
        self.senha_oficina.setText(servidor.senha)
        self.porta_servidor.setValue(servidor.porta)
        self._mostrar_endereco()

        quantidade, bytes_fotos = arquivo_de_fotos.espaco_usado(self.caminho_banco)
        if quantidade:
            self.caminho.setText(
                self.caminho.text()
                + f"  ·  {quantidade} foto(s) ocupando {bytes_fotos / 1_048_576:.1f} MB"
            )

        copias = backup.listar(self.caminho_banco)
        if copias:
            self.automaticas.setText(
                f"O sistema também guarda sozinho uma cópia por dia ao ser fechado — "
                f"{len(copias)} guardada(s), a mais recente de "
                f"{copias[0].stem.removeprefix(backup.PREFIXO)}, em "
                f"{backup.pasta_de_backups(self.caminho_banco)}. Como ficam no mesmo "
                f"computador, continue levando uma cópia para fora."
            )
        else:
            self.automaticas.setText(
                "Ao fechar, o sistema guarda sozinho uma cópia do dia na pasta "
                f"{backup.pasta_de_backups(self.caminho_banco)}. Como ela fica no mesmo "
                "computador, continue levando uma cópia para fora."
            )
