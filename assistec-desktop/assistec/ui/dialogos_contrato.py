"""Geração do contrato e edição dos modelos da loja."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from .. import contratos as modelo_de_texto
from ..configuracao import ConfigLoja
from ..dominio import Contrato, ModeloContrato, TipoContrato
from ..formato import centavos, em_reais
from ..repositorio import Repositorio
from . import tema
from .dialogos import DialogoBase
from .widgets import (
    botao,
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    combo,
    data_do_campo,
    definir_data,
    rotulo,
)

#: Quanto tempo a garantia estendida costuma cobrir, quando ninguém diz outra
#: coisa. Um ano é o que o mercado vende, e é fácil de conferir na conta.
COBERTURA_PADRAO = 365


def _fonte_de_documento() -> QFont:
    """Texto de contrato pede largura fixa: as colunas da tabela de parcelas
    só ficam alinhadas no papel se estiverem alinhadas na tela."""
    fonte = QFont("Consolas")
    fonte.setStyleHint(QFont.StyleHint.Monospace)
    fonte.setPointSize(9)
    return fonte


class DialogoModeloContrato(DialogoBase):
    """O texto que a loja escreve uma vez e reaproveita em cada contrato."""

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, modelo: ModeloContrato | None = None
    ) -> None:
        super().__init__(pai, "Modelo de contrato" if modelo else "Novo modelo", 760)
        self.repo = repo
        self.modelo = modelo or ModeloContrato()
        self.id_salvo: int | None = None

        self.nome = QLineEdit(self.modelo.nome)
        self.nome.setPlaceholderText("Como este modelo aparece na lista")

        self.tipo = combo([(t.rotulo, t) for t in TipoContrato])
        self.tipo.setCurrentIndex(max(0, self.tipo.findData(self.modelo.tipo)))

        self.padrao = QCheckBox("Oferecer este primeiro para o tipo escolhido")
        self.padrao.setChecked(self.modelo.padrao)
        self.padrao.stateChanged.connect(self._atualizar_aviso)

        self.corpo = QPlainTextEdit(self.modelo.corpo)
        self.corpo.setFont(_fonte_de_documento())
        self.corpo.setMinimumHeight(300)
        self.corpo.textChanged.connect(self._atualizar_aviso)

        self.adicionar("Nome do modelo", self.nome, 0, 0)
        self.adicionar("Tipo", self.tipo, 0, 1)
        self.grade.addWidget(self.padrao, 1, 0, 1, 2)

        self.grade.addWidget(rotulo("TEXTO DO CONTRATO", "Secao"), 2, 0, 1, 2)
        self.grade.addWidget(
            rotulo(
                "Escreva como o contrato deve sair. Onde precisar de um dado do "
                "atendimento, use o campo entre chaves — o sistema troca pelo "
                "valor na hora de gerar.",
                "Suave",
                quebra=True,
            ),
            3,
            0,
            1,
            2,
        )
        self.grade.addWidget(self.corpo, 4, 0, 1, 2)

        self.aviso = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso, 5, 0, 1, 2)

        self.grade.addWidget(self._ajuda_dos_campos(), 6, 0, 1, 2)

        self._atualizar_aviso()
        self.nome.setFocus()

    def _ajuda_dos_campos(self) -> QWidget:
        """A lista do que dá para escrever, com um clique para inserir."""
        from PySide6.QtWidgets import QVBoxLayout

        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(6)

        linha = QHBoxLayout()
        self.campo = combo(
            [(f"{{{nome}}} — {descricao}", nome) for nome, descricao in modelo_de_texto.CAMPOS]
        )
        linha.addWidget(self.campo, 1)

        inserir = botao("Inserir no texto")
        inserir.clicked.connect(self._inserir_campo)
        linha.addWidget(inserir)

        camada.addWidget(rotulo("CAMPOS DISPONÍVEIS", "Secao"))
        camada.addLayout(linha)
        return caixa

    def _inserir_campo(self) -> None:
        self.corpo.insertPlainText(f"{{{self.campo.currentData()}}}")
        self.corpo.setFocus()

    def _atualizar_aviso(self) -> None:
        desconhecidos = modelo_de_texto.campos_desconhecidos(self.corpo.toPlainText())
        if desconhecidos:
            nomes = ", ".join(f"{{{nome}}}" for nome in desconhecidos)
            self.aviso.setText(
                f"O sistema não conhece {nomes} — sairá no papel exatamente assim, "
                "escrito. Confira a grafia na lista abaixo."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
            return

        usados = modelo_de_texto.campos_usados(self.corpo.toPlainText())
        self.aviso.setText(
            f"{len(usados)} campo(s) serão preenchidos pelo sistema."
            if usados
            else "Nenhum campo — o texto sairá igual para todos os clientes."
        )
        self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

    def validar(self) -> bool:
        if not self.nome.text().strip():
            return self.reclamar("Dê um nome ao modelo — é como ele aparece na lista.")
        if not self.corpo.toPlainText().strip():
            return self.reclamar("Escreva o texto do contrato.")
        return True

    def salvar(self) -> None:
        self.modelo.nome = self.nome.text()
        self.modelo.tipo = self.tipo.currentData()
        self.modelo.corpo = self.corpo.toPlainText()
        self.modelo.padrao = self.padrao.isChecked()
        self.id_salvo = self.repo.salvar_modelo_de_contrato(self.modelo)


class DialogoContrato(DialogoBase):
    """Gera o documento: escolhe o modelo, junta os dados e mostra o resultado.

    O texto fica visível e editável antes de gravar. É o que o cliente vai
    assinar — ninguém deve assiná-lo sem ler, e a loja também não.
    """

    def __init__(
        self,
        pai: QWidget | None,
        repo: Repositorio,
        loja: ConfigLoja,
        contrato: Contrato | None = None,
    ) -> None:
        super().__init__(
            pai,
            f"Contrato {contrato.identificacao}" if contrato else "Novo contrato",
            820,
        )
        self.repo = repo
        self.loja = loja
        self.contrato = contrato or Contrato()
        self.id_salvo: int | None = contrato.id if contrato else None

        #: Texto mexido à mão não é reescrito por trás do operador.
        self._a_mao = bool(contrato and contrato.corpo)

        self.tipo = combo([(t.rotulo, t) for t in TipoContrato])
        self.tipo.setCurrentIndex(max(0, self.tipo.findData(self.contrato.tipo)))
        self.tipo.currentIndexChanged.connect(self._ao_trocar_tipo)

        self.modelo = combo([])
        self.modelo.currentIndexChanged.connect(self._recompor)

        self.cliente = combo(
            [("Sem cliente", None)] + [(c.nome, c.id) for c in repo.listar_clientes()]
        )
        self.cliente.currentIndexChanged.connect(self._ao_trocar_cliente)

        self.aparelho = combo([("Nenhum aparelho", None)])
        self.aparelho.currentIndexChanged.connect(self._recompor)
        self.ordem = combo([("Nenhuma ordem", None)])
        self.ordem.currentIndexChanged.connect(self._ao_escolher_ordem)
        self.venda = combo([("Nenhuma venda", None)])
        self.venda.currentIndexChanged.connect(self._ao_escolher_venda)

        self.adicionar("Tipo de contrato", self.tipo, 0, 0)
        self.adicionar("Modelo", self.modelo, 0, 1)
        self.adicionar("Cliente", self.cliente, 1, 0)
        self.adicionar("Aparelho", self.aparelho, 1, 1)
        self.adicionar("Ordem de serviço", self.ordem, 2, 0, dica="Traz defeito, laudo e técnico.")
        self.adicionar("Venda", self.venda, 2, 1, dica="Traz o número e quem vendeu.")

        self._montar_valores()
        self._montar_vigencia()

        self.observacao = QLineEdit(self.contrato.observacao)
        self.observacao.setPlaceholderText("Anotação interna — não sai no papel")
        self.adicionar("Observação", self.observacao, 6, 0, 2)

        self.corpo = QPlainTextEdit(self.contrato.corpo)
        self.corpo.setFont(_fonte_de_documento())
        self.corpo.setMinimumHeight(260)
        self.corpo.textChanged.connect(self._ao_editar_texto)

        recompor = botao("Recompor pelo modelo")
        recompor.setToolTip("Desfaz os ajustes à mão e monta o texto de novo.")
        recompor.clicked.connect(self._forcar_recomposicao)

        cabecalho = QHBoxLayout()
        cabecalho.addWidget(rotulo("TEXTO DO CONTRATO", "Secao"))
        cabecalho.addStretch(1)
        cabecalho.addWidget(recompor)
        self.grade.addLayout(cabecalho, 7, 0, 1, 2)
        self.grade.addWidget(self.corpo, 8, 0, 1, 2)

        self.aviso = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso, 9, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText(
            "Salvar contrato" if contrato else "Gerar contrato"
        )

        if contrato is not None:
            self._preencher(contrato)
        self._ao_trocar_tipo()

    # ------------------------------------------------------------- montagem

    def _montar_valores(self) -> None:
        self.valor = campo_dinheiro(999_999.0)
        self.valor.setValue(em_reais(self.contrato.valor))
        self.valor.valueChanged.connect(self._recompor)

        self.entrada = campo_dinheiro(999_999.0)
        self.entrada.setValue(em_reais(self.contrato.entrada))
        self.entrada.valueChanged.connect(self._recompor)

        self.parcelas = campo_inteiro(48)
        self.parcelas.setValue(self.contrato.parcelas)
        self.parcelas.valueChanged.connect(self._recompor)

        self.vencimento = campo_data(
            self.contrato.primeiro_vencimento or date.today() + timedelta(days=30)
        )
        self.vencimento.dateChanged.connect(self._recompor)

        self.adicionar("Valor", self.valor, 3, 0)
        self.adicionar("Entrada", self.entrada, 3, 1)
        self.adicionar("Parcelas", self.parcelas, 4, 0, dica="0 = à vista.")
        self.adicionar("Primeira parcela", self.vencimento, 4, 1)

    def _montar_vigencia(self) -> None:
        self.inicio = campo_data(self.contrato.inicio or date.today())
        self.inicio.dateChanged.connect(self._ao_mudar_inicio)

        self.fim = campo_data(self.contrato.fim or date.today() + timedelta(days=COBERTURA_PADRAO))
        self.fim.dateChanged.connect(self._recompor)

        self.adicionar("Cobertura começa", self.inicio, 5, 0)
        self.adicionar("Cobertura termina", self.fim, 5, 1, dica="É o que o cliente lê como prazo.")

    def _preencher(self, contrato: Contrato) -> None:
        self.cliente.setCurrentIndex(max(0, self.cliente.findData(contrato.cliente_id)))
        self._ao_trocar_cliente()
        self.aparelho.setCurrentIndex(max(0, self.aparelho.findData(contrato.aparelho_id)))
        self.ordem.setCurrentIndex(max(0, self.ordem.findData(contrato.ordem_id)))
        self.venda.setCurrentIndex(max(0, self.venda.findData(contrato.venda_id)))

    # ----------------------------------------------------------------- ações

    def _ao_trocar_tipo(self) -> None:
        """Cada tipo pede o seu: parcelamento aqui, vigência ali."""
        tipo = self.tipo.currentData()

        self.modelo.blockSignals(True)
        self.modelo.clear()
        for modelo in self.repo.listar_modelos_de_contrato(tipo):
            self.modelo.addItem(modelo.nome, modelo.id)
        if not self.modelo.count():
            self.modelo.addItem("Nenhum modelo para este tipo", None)
        self.modelo.blockSignals(False)

        for campo in (self.parcelas, self.vencimento, self.entrada):
            self._mostrar(campo, tipo.tem_parcelamento)
        for campo in (self.inicio, self.fim):
            self._mostrar(campo, tipo.tem_vigencia)

        self._recompor()

    @staticmethod
    def _mostrar(campo: QWidget, visivel: bool) -> None:
        """Esconde o campo junto do rótulo — os dois moram no mesmo invólucro."""
        pai = campo.parentWidget()
        (pai or campo).setVisible(visivel)

    def _ao_trocar_cliente(self) -> None:
        cliente_id = self.cliente.currentData()

        for caixa, vazio in (
            (self.aparelho, "Nenhum aparelho"),
            (self.ordem, "Nenhuma ordem"),
            (self.venda, "Nenhuma venda"),
        ):
            caixa.blockSignals(True)
            caixa.clear()
            caixa.addItem(vazio, None)
            caixa.setEnabled(bool(cliente_id))

        if cliente_id:
            for aparelho in self.repo.listar_aparelhos(cliente_id):
                self.aparelho.addItem(aparelho.descricao, aparelho.id)
            for ordem in self.repo.ordens_do_cliente(cliente_id):
                self.ordem.addItem(f"{ordem.identificacao} · {ordem.aparelho_descricao}", ordem.id)
            for venda in self.repo.vendas_do_cliente(cliente_id):
                self.venda.addItem(f"{venda.identificacao} · {venda.criado_em:%d/%m/%Y}", venda.id)

        for caixa in (self.aparelho, self.ordem, self.venda):
            caixa.blockSignals(False)

        self._recompor()

    def _ao_escolher_ordem(self) -> None:
        """A ordem traz o aparelho e o valor junto — é o que o contrato cobre."""
        ordem_id = self.ordem.currentData()
        if ordem_id:
            ordem = self.repo.obter_ordem(ordem_id)
            if ordem is not None:
                indice = self.aparelho.findData(ordem.aparelho_id)
                if indice >= 0:
                    self.aparelho.setCurrentIndex(indice)
                if not centavos(self.valor.value()):
                    self.valor.setValue(em_reais(ordem.total))
                if self.tipo.currentData() is TipoContrato.GARANTIA and ordem.garantia_dias:
                    definir_data(
                        self.fim,
                        (ordem.entregue_em or date.today()) + timedelta(days=ordem.garantia_dias),
                    )
        self._recompor()

    def _ao_escolher_venda(self) -> None:
        venda_id = self.venda.currentData()
        if venda_id and not centavos(self.valor.value()):
            venda = self.repo.obter_venda(venda_id)
            if venda is not None:
                self.valor.setValue(em_reais(venda.total))
        self._recompor()

    def _ao_mudar_inicio(self) -> None:
        """Mover o começo empurra o fim junto, mantendo a mesma cobertura."""
        inicio = data_do_campo(self.inicio)
        fim = data_do_campo(self.fim)
        if inicio and fim and fim <= inicio:
            definir_data(self.fim, inicio + timedelta(days=COBERTURA_PADRAO))
        self._recompor()

    def _ao_editar_texto(self) -> None:
        self._a_mao = True
        self._atualizar_aviso()

    def _forcar_recomposicao(self) -> None:
        self._a_mao = False
        self._recompor()

    def _recompor(self) -> None:
        """Monta o texto a partir do modelo, se ninguém o ajustou à mão."""
        if self._a_mao:
            self._atualizar_aviso()
            return

        modelo = (
            self.repo.obter_modelo_de_contrato(self.modelo.currentData())
            if self.modelo.currentData()
            else None
        )
        corpo = modelo.corpo if modelo else ""

        self.corpo.blockSignals(True)
        self.corpo.setPlainText(modelo_de_texto.resolver(corpo, self._dados()))
        self.corpo.blockSignals(False)
        self._atualizar_aviso()

    def _dados(self) -> dict[str, str]:
        return self.repo.dados_para_contrato(self._como_contrato(), self._dados_da_loja())

    def _dados_da_loja(self) -> dict:
        return {
            "nome": self.loja.nome,
            "documento": self.loja.documento,
            "endereco": self.loja.endereco,
            "telefone": self.loja.telefone,
            # A cidade vem do fim do endereço da loja, que é onde ela é escrita.
            "cidade": self.loja.endereco.split(",")[-1].strip() or self.loja.nome,
        }

    def _como_contrato(self) -> Contrato:
        """O que está na tela agora, como objeto — para gerar e para gravar."""
        tipo = self.tipo.currentData()
        return Contrato(
            id=self.id_salvo,
            numero=self.contrato.numero,
            tipo=tipo,
            modelo_id=self.modelo.currentData(),
            cliente_id=self.cliente.currentData(),
            aparelho_id=self.aparelho.currentData(),
            ordem_id=self.ordem.currentData(),
            venda_id=self.venda.currentData(),
            titulo=self.modelo.currentText(),
            corpo=self.corpo.toPlainText(),
            valor=centavos(self.valor.value()),
            entrada=centavos(self.entrada.value()) if tipo.tem_parcelamento else 0,
            parcelas=self.parcelas.value() if tipo.tem_parcelamento else 0,
            primeiro_vencimento=(data_do_campo(self.vencimento) if tipo.tem_parcelamento else None),
            inicio=data_do_campo(self.inicio) if tipo.tem_vigencia else None,
            fim=data_do_campo(self.fim) if tipo.tem_vigencia else None,
            observacao=self.observacao.text(),
            assinado_em=self.contrato.assinado_em,
        )

    def _atualizar_aviso(self) -> None:
        if self._a_mao:
            self.aviso.setText(
                "Texto ajustado à mão: mudar os campos acima não o reescreve. "
                "“Recompor pelo modelo” desfaz os ajustes."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
            return

        # Campo citado no modelo que ficou sem dado é buraco no papel.
        dados = self._dados()
        modelo = (
            self.repo.obter_modelo_de_contrato(self.modelo.currentData())
            if self.modelo.currentData()
            else None
        )
        vazios = [
            nome
            for nome in modelo_de_texto.campos_usados(modelo.corpo if modelo else "")
            if not dados.get(nome, "").strip()
        ]

        if vazios:
            self.aviso.setText(
                "Sem dado para " + ", ".join(f"{{{nome}}}" for nome in vazios) + " — "
                "o contrato sai com esse espaço em branco."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText("Todos os campos do modelo foram preenchidos.")
            self.aviso.setStyleSheet(f"color: {tema.OK};")

    # -------------------------------------------------------------- gravação

    def validar(self) -> bool:
        if not self.corpo.toPlainText().strip():
            return self.reclamar(
                "O contrato está sem texto.\n\n"
                "Escolha um modelo do tipo, ou escreva o documento aqui mesmo."
            )

        tipo = self.tipo.currentData()
        if tipo.tem_parcelamento:
            if self.parcelas.value() <= 0:
                return self.reclamar("Informe em quantas parcelas a venda foi combinada.")
            if centavos(self.entrada.value()) >= centavos(self.valor.value()):
                return self.reclamar(
                    "A entrada é igual ou maior que o total: não há o que parcelar."
                )

        if tipo.tem_vigencia:
            inicio = data_do_campo(self.inicio)
            fim = data_do_campo(self.fim)
            if inicio and fim and fim <= inicio:
                return self.reclamar("A cobertura tem que terminar depois de começar.")

        return True

    def salvar(self) -> None:
        contrato = self._como_contrato()
        if self.id_salvo is None:
            self.id_salvo = self.repo.criar_contrato(contrato)
        else:
            contrato.id = self.id_salvo
            self.repo.salvar_contrato(contrato)


__all__ = ["COBERTURA_PADRAO", "DialogoContrato", "DialogoModeloContrato"]
