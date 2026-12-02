"""Ferramentas do balcão de celular.

São as contas que hoje se fazem de cabeça e mudam de resposta conforme quem
atende: quanto vale o usado do cliente, quanto ele paga para trocar de aparelho,
quanto sobra depois da maquininha. Aqui viram regra escrita — e o resultado da
avaliação segue junto com o aparelho quando ele entra no estoque.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import avaliacao as regras
from ..avaliacao import Avaliacao, Criterio, Estado, Taxa, explicar_imei, imei_valido
from ..configuracao import ConfigLoja
from ..dominio import (
    Compra,
    ItemCompra,
    OrigemCompra,
    SituacaoSerie,
    TipoProduto,
)
from ..formato import centavos, em_reais, percentual, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    Etiqueta,
    Metrica,
    alinhar_pela_base,
    botao,
    campo_busca,
    campo_com_rotulo,
    campo_dinheiro,
    campo_inteiro,
    campo_percentual,
    celula,
    celula_valor,
    combo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    separador,
    tabela,
)

CORES_GRAU = {
    regras.Grau.A: ("OK_FUNDO", "OK"),
    regras.Grau.B: ("MARCA_FUNDO", "MARCA"),
    regras.Grau.C: ("ALERTA_FUNDO", "ALERTA"),
    regras.Grau.D: ("PERIGO_FUNDO", "PERIGO"),
}


class TelaDeFerramenta(QWidget):
    """Uma ferramenta ocupando a tela inteira, com o cabeçalho da página.

    Cinco ferramentas espremidas em abas dentro de uma tela só disputavam
    espaço com o próprio cabeçalho. Cada uma no menu abre direto no que faz.
    """

    def __init__(self, titulo: str, descricao: str, conteudo: QWidget, ao_atualizar) -> None:
        super().__init__()
        self._ao_atualizar = ao_atualizar

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)
        raiz.addWidget(CabecalhoPagina(titulo, descricao))
        raiz.addWidget(conteudo, 1)

    def atualizar(self) -> None:
        self._ao_atualizar()


class PaginaFerramentas(QWidget):
    """Monta as cinco ferramentas e as entrega como telas do menu.

    Continua sendo uma peça só porque as ferramentas compartilham o mesmo
    repositório e algumas se conversam — a avaliação do usado abre a compra,
    que mexe no estoque que as etiquetas listam.
    """

    dados_alterados = Signal()
    ir_para = Signal(str)

    #: Cada ferramenta: a chave no menu, o nome e o que ela responde.
    FERRAMENTAS: tuple[tuple[str, str, str], ...] = (
        (
            "ferramenta_avaliacao",
            "Quanto vale o usado",
            "O preço de compra do aparelho do cliente, com o mesmo critério para toda a equipe.",
        ),
        (
            "ferramenta_troca",
            "Simulador de troca",
            "Quanto o cliente ainda paga levando o aparelho novo e deixando o dele.",
        ),
        (
            "ferramenta_taxa",
            "Taxa de cartão",
            "Quanto cobrar para receber o valor cheio depois da taxa da maquininha.",
        ),
        (
            "ferramenta_imei",
            "Conferir IMEI",
            "Se o número confere, e o que a loja já tem cadastrado com ele.",
        ),
        (
            "ferramenta_etiquetas",
            "Etiquetas e catálogo",
            "Folha de etiquetas com código de barras e o catálogo para o cliente.",
        ),
    )

    def __init__(self, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__()
        self.repo = repo
        self.loja = loja

        conteudos = {
            "ferramenta_avaliacao": (self._aba_avaliacao(), self._recalcular_avaliacao),
            "ferramenta_troca": (self._aba_troca(), self._atualizar_troca),
            # Estas duas recomeçam do zero ao serem abertas: o aviso da taxa e o
            # selo do IMEI são pintados em código, e só voltam à cor do tema
            # em uso quando a conferência é refeita.
            "ferramenta_taxa": (self._aba_taxa(), self._recarregar_formas_da_taxa),
            "ferramenta_imei": (self._aba_imei(), self._atualizar_imei),
            "ferramenta_etiquetas": (self._aba_etiquetas(), self._preencher_etiquetas),
        }

        #: As telas prontas para entrar no menu, na ordem em que aparecem.
        self.telas: dict[str, TelaDeFerramenta] = {
            chave: TelaDeFerramenta(titulo, descricao, *conteudos[chave])
            for chave, titulo, descricao in self.FERRAMENTAS
        }

    def _atualizar_troca(self) -> None:
        """A lista de aparelhos do cliente muda fora daqui; recarrega antes."""
        self._recarregar_aparelhos()
        self._recalcular_troca()

    # ------------------------------------------------- quanto vale o usado

    def _aba_avaliacao(self) -> QWidget:
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)
        camada = QVBoxLayout(conteudo)
        camada.setContentsMargins(0, 12, 6, 0)
        camada.setSpacing(12)

        # As duas colunas são montadas primeiro e reunidas no fim: em monitor
        # estreito elas passam a ficar uma sobre a outra.
        colunas: list[QWidget] = []

        # ------------------------------------------------------- o aparelho
        cartao = Cartao("O aparelho do cliente")

        self.modelo = campo_busca("Modelo — iPhone 13 128GB, Galaxy S22…")
        self.imei_avaliado = campo_busca("IMEI (15 dígitos, veja em *#06#)")
        self.imei_avaliado.textChanged.connect(self._conferir_imei_da_avaliacao)

        self.preco_do_novo = campo_dinheiro()
        self.preco_do_novo.valueChanged.connect(self._recalcular_avaliacao)

        self.saude = campo_inteiro(100)
        self.saude.setValue(100)
        self.saude.setSuffix("%")
        self.saude.valueChanged.connect(self._recalcular_avaliacao)

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)
        grade.addWidget(campo_com_rotulo("Modelo", self.modelo), 0, 0, 1, 2)
        grade.addWidget(campo_com_rotulo("IMEI", self.imei_avaliado), 1, 0, 1, 2)
        grade.addWidget(
            campo_com_rotulo(
                "Preço deste modelo novo",
                self.preco_do_novo,
                "Base da conta: o usado vale um percentual do novo.",
            ),
            2,
            0,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Saúde da bateria",
                self.saude,
                f"Abaixo de {regras.SAUDE_MINIMA}% entra o custo da troca.",
            ),
            2,
            1,
        )
        cartao.adicionar(grade)

        self.aviso_imei = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.aviso_imei)
        cartao.adicionar(separador())

        cartao.adicionar(rotulo("CONFERÊNCIA", "Secao"))
        self.criterios: dict[Criterio, object] = {}
        for criterio in Criterio:
            escolha = combo([(e.rotulo, e) for e in Estado])
            escolha.setToolTip(criterio.pergunta)
            escolha.currentIndexChanged.connect(self._recalcular_avaliacao)
            self.criterios[criterio] = escolha
            cartao.adicionar(campo_com_rotulo(criterio.rotulo, escolha, criterio.pergunta))

        cartao.adicionar(separador())
        cartao.adicionar(rotulo("O QUE ACOMPANHA", "Secao"))

        self.tem_caixa = QCheckBox("Caixa original")
        self.tem_nota = QCheckBox("Nota fiscal")
        self.tem_acessorios = QCheckBox("Carregador e acessórios")
        for caixa_de_marcar in (self.tem_caixa, self.tem_nota, self.tem_acessorios):
            caixa_de_marcar.stateChanged.connect(self._recalcular_avaliacao)
            cartao.adicionar(caixa_de_marcar)

        self.custo_de_reparo = campo_dinheiro()
        self.custo_de_reparo.valueChanged.connect(self._recalcular_avaliacao)
        cartao.adicionar(
            campo_com_rotulo(
                "Reparo antes de revender",
                self.custo_de_reparo,
                "Tela, tampa, o que for preciso além da bateria.",
            )
        )

        colunas.append(cartao)

        # -------------------------------------------------------- resultado
        resultado = QWidget()
        coluna = QVBoxLayout(resultado)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(12)

        self.cartao_resultado = Cartao("Resultado")

        self.selo_grau = Etiqueta("Grau A", tema.OK_FUNDO, tema.OK)
        linha_grau = QHBoxLayout()
        linha_grau.addWidget(self.selo_grau)
        linha_grau.addStretch(1)
        self.percentual = rotulo("", "Suave")
        linha_grau.addWidget(self.percentual)
        self.cartao_resultado.adicionar(linha_grau)

        self.descricao_grau = rotulo("", "Suave", quebra=True)
        self.cartao_resultado.adicionar(self.descricao_grau)
        self.cartao_resultado.adicionar(separador())

        self.oferta = rotulo("R$ 0,00", "ValorMetrica")
        self.oferta.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.cartao_resultado.adicionar(rotulo("OFERECER AO CLIENTE", "Secao"))
        self.cartao_resultado.adicionar(self.oferta)

        self.margem_desejada = campo_inteiro(80)
        self.margem_desejada.setValue(25)
        self.margem_desejada.setSuffix("% de margem")
        self.margem_desejada.valueChanged.connect(self._recalcular_avaliacao)
        self.cartao_resultado.adicionar(
            campo_com_rotulo(
                "Margem que a loja quer",
                self.margem_desejada,
                "Quanto sobra depois de recondicionar e revender.",
            )
        )
        self.cartao_resultado.adicionar(separador())

        self.linha_revenda = rotulo("", "Suave")
        self.linha_custo = rotulo("", "Suave")
        self.cartao_resultado.adicionar(self.linha_revenda)
        self.cartao_resultado.adicionar(self.linha_custo)
        self.cartao_resultado.adicionar(separador())

        self.laudo = QPlainTextEdit()
        self.laudo.setReadOnly(True)
        self.laudo.setFixedHeight(110)
        self.cartao_resultado.adicionar(rotulo("PARA EXPLICAR AO CLIENTE", "Secao"))
        self.cartao_resultado.adicionar(self.laudo)

        self.botao_comprar = botao("Comprar este aparelho", principal=True)
        self.botao_comprar.clicked.connect(self._comprar_avaliado)
        self.cartao_resultado.adicionar(self.botao_comprar)

        coluna.addWidget(self.cartao_resultado)
        coluna.addStretch(1)
        colunas.append(resultado)
        camada.addWidget(Colunas(colunas, pesos=[3, 2]), 1)

        self._recalcular_avaliacao()
        return rolagem

    def _avaliacao_atual(self) -> Avaliacao:
        return Avaliacao(
            modelo=self.modelo.text().strip(),
            imei=self.imei_avaliado.text().strip(),
            preco_do_novo=centavos(self.preco_do_novo.value()),
            saude_bateria=self.saude.value(),
            respostas={c: escolha.currentData() for c, escolha in self.criterios.items()},
            tem_caixa=self.tem_caixa.isChecked(),
            tem_nota=self.tem_nota.isChecked(),
            tem_acessorios=self.tem_acessorios.isChecked(),
            custo_de_reparo=centavos(self.custo_de_reparo.value()),
        )

    def _conferir_imei_da_avaliacao(self) -> None:
        numero = self.imei_avaliado.text().strip()
        if not numero:
            self.aviso_imei.setText("")
            return

        if imei_valido(numero):
            existente = self.repo.serie_por_numero(numero)
            if existente is not None:
                self.aviso_imei.setText(
                    f"Atenção: este IMEI já está no sistema como {existente.produto_nome} "
                    f"({existente.situacao.rotulo.lower()})."
                )
                self.aviso_imei.setStyleSheet(f"color: {tema.ALERTA};")
            else:
                self.aviso_imei.setText("IMEI confere.")
                self.aviso_imei.setStyleSheet(f"color: {tema.OK};")
        else:
            self.aviso_imei.setText(explicar_imei(numero))
            self.aviso_imei.setStyleSheet(f"color: {tema.PERIGO};")

    def _recalcular_avaliacao(self) -> None:
        atual = self._avaliacao_atual()
        grau = atual.grau

        fundo, cor = tema.cores(*CORES_GRAU[grau])
        self.selo_grau.aplicar(grau.rotulo, fundo, cor)
        self.descricao_grau.setText(grau.descricao)
        self.percentual.setText(f"{str(atual.percentual).replace('.', ',')}% do valor de um novo")

        oferta = atual.valor_de_compra(self.margem_desejada.value())
        self.oferta.setText(reais(oferta))

        self.linha_revenda.setText(f"Revende por cerca de {reais(atual.valor_de_revenda)}")
        custo = atual.custo_para_revender
        self.linha_custo.setText(
            f"Ainda gasta {reais(custo)} para deixar pronto" if custo else "Pronto para a vitrine"
        )

        self.laudo.setPlainText("\n".join(atual.resumo()))
        self.botao_comprar.setEnabled(bool(atual.preco_do_novo and atual.modelo))

    def _comprar_avaliado(self) -> None:
        """Fecha a avaliação virando entrada de estoque, com o laudo junto."""
        atual = self._avaliacao_atual()
        oferta = atual.valor_de_compra(self.margem_desejada.value())

        if not imei_valido(atual.imei):
            QMessageBox.warning(self, "IMEI inválido", explicar_imei(atual.imei))
            return

        if self.repo.serie_por_numero(atual.imei) is not None:
            QMessageBox.warning(
                self,
                "IMEI já cadastrado",
                "Este aparelho já está no sistema. Confira em Produtos → Aparelhos por IMEI.",
            )
            return

        dialogo = DialogoCompraDoUsado(self, self.repo, atual, oferta)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        QMessageBox.information(
            self,
            "Aparelho no estoque",
            f"{atual.modelo} entrou como {atual.grau.rotulo}, "
            f"por {reais(oferta)}.\n\nVeja em Produtos → Aparelhos por IMEI.",
        )
        self.dados_alterados.emit()
        self._limpar_avaliacao()

    def _limpar_avaliacao(self) -> None:
        self.modelo.clear()
        self.imei_avaliado.clear()
        self.preco_do_novo.setValue(0)
        self.saude.setValue(100)
        self.custo_de_reparo.setValue(0)
        for escolha in self.criterios.values():
            escolha.setCurrentIndex(0)
        for caixa in (self.tem_caixa, self.tem_nota, self.tem_acessorios):
            caixa.setChecked(False)
        self._recalcular_avaliacao()

    # ---------------------------------------------------- simulador de troca

    def _aba_troca(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Proposta de troca")
        cartao.adicionar(
            rotulo(
                "O cliente entrega o aparelho dele e leva um da vitrine. "
                "A conta mostra o que ele paga e quanto a loja ganha nas duas pontas.",
                "Suave",
                quebra=True,
            )
        )

        self.aparelho_da_loja = combo([("Escolha o aparelho da vitrine", None)])
        self.aparelho_da_loja.currentIndexChanged.connect(self._recalcular_troca)

        self.valor_do_usado = campo_dinheiro()
        self.valor_do_usado.valueChanged.connect(self._recalcular_troca)

        self.desconto_da_troca = campo_dinheiro()
        self.desconto_da_troca.valueChanged.connect(self._recalcular_troca)

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)
        grade.addWidget(
            campo_com_rotulo("Aparelho que ele leva", self.aparelho_da_loja), 0, 0, 1, 2
        )
        grade.addWidget(
            campo_com_rotulo(
                "Valor do aparelho dele",
                self.valor_do_usado,
                "Use a aba “Quanto vale o usado” para chegar neste número.",
            ),
            1,
            0,
        )
        grade.addWidget(campo_com_rotulo("Desconto adicional", self.desconto_da_troca), 1, 1)
        cartao.adicionar(grade)
        camada.addWidget(cartao)

        self.metricas_troca = {
            "leva": Metrica("Aparelho da vitrine", "R$ 0,00", "preço de tabela"),
            "abate": Metrica("Abatimento", "R$ 0,00", "o usado mais o desconto"),
            "paga": Metrica("O cliente paga", "R$ 0,00", "diferença a receber"),
            "ganho": Metrica("Ganho da loja", "R$ 0,00", "na venda e na revenda do usado"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas_troca.values():
            linha.addWidget(metrica)
        camada.addLayout(linha)

        self.explicacao_troca = rotulo("", "Suave", quebra=True)
        camada.addWidget(self.explicacao_troca)
        camada.addStretch(1)

        self._recarregar_aparelhos()
        return caixa

    def _recarregar_aparelhos(self) -> None:
        escolhido = self.aparelho_da_loja.currentData()
        self.aparelho_da_loja.blockSignals(True)
        self.aparelho_da_loja.clear()
        self.aparelho_da_loja.addItem("Escolha o aparelho da vitrine", None)

        for produto in self.repo.listar_produtos(tipo=TipoProduto.APARELHO):
            if produto.quantidade > 0:
                self.aparelho_da_loja.addItem(
                    f"{produto.descricao_curta} — {reais(produto.preco)}", produto.id
                )

        posicao = self.aparelho_da_loja.findData(escolhido)
        self.aparelho_da_loja.setCurrentIndex(max(0, posicao))
        self.aparelho_da_loja.blockSignals(False)

    def _recalcular_troca(self) -> None:
        produto = (
            self.repo.obter_produto(self.aparelho_da_loja.currentData())
            if self.aparelho_da_loja.currentData()
            else None
        )
        preco = produto.preco if produto else 0
        usado = centavos(self.valor_do_usado.value())
        desconto = centavos(self.desconto_da_troca.value())

        abate = usado + desconto
        paga = max(0, preco - abate)

        # A loja ganha duas vezes: na margem do aparelho vendido e no que vai
        # sobrar quando revender o usado que entrou.
        margem_da_venda = (preco - produto.custo) if produto else 0
        ganho = margem_da_venda - desconto

        self.metricas_troca["leva"].atualizar(reais(preco), "preço de tabela")
        self.metricas_troca["abate"].atualizar(
            reais(abate), "o usado mais o desconto", tema.ALERTA if abate else tema.TINTA
        )
        self.metricas_troca["paga"].atualizar(reais(paga), "diferença a receber", tema.OK)
        self.metricas_troca["ganho"].atualizar(
            reais(ganho),
            "margem da venda menos o desconto",
            tema.OK if ganho >= 0 else tema.PERIGO,
        )

        if produto is None:
            self.explicacao_troca.setText("")
            return

        sobra = "" if ganho >= 0 else " — a troca está saindo no prejuízo."
        self.explicacao_troca.setText(
            f"O cliente leva {produto.descricao_curta} por {reais(preco)}, entrega o aparelho "
            f"dele avaliado em {reais(usado)} e paga {reais(paga)}. "
            f"O usado ainda será revendido, o que soma ao ganho{sobra}"
        )

    # ------------------------------------------------------- taxa de cartão

    def _aba_taxa(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Quanto sobra da maquininha")
        cartao.adicionar(
            rotulo(
                "A taxa incide sobre o total cobrado, não sobre o preço de tabela — "
                "por isso somar o percentual em cima do preço sempre erra para menos.",
                "Suave",
                quebra=True,
            )
        )

        self.valor_da_venda = campo_dinheiro()
        self.valor_da_venda.setValue(100.0)
        self.valor_da_venda.valueChanged.connect(self._recalcular_taxa)

        # As formas da própria loja, com a taxa que ela cadastrou. A tabela de
        # fábrica só aparece enquanto ninguém cadastrou nada.
        self.forma_da_taxa = combo([])
        self.forma_da_taxa.currentIndexChanged.connect(self._ao_trocar_forma_da_taxa)

        self.percentual_da_taxa = campo_percentual()
        self.percentual_da_taxa.valueChanged.connect(self._recalcular_taxa)

        self.fixo_da_taxa = campo_dinheiro(99.0)
        self.fixo_da_taxa.valueChanged.connect(self._recalcular_taxa)

        self.guardar_taxa = botao("Salvar nesta forma", principal=True)
        self.guardar_taxa.setToolTip(
            "Grava o percentual na forma de recebimento, para o sistema inteiro usar."
        )
        self.guardar_taxa.clicked.connect(self._guardar_taxa)

        self.abrir_formas = botao("Cadastrar formas")
        self.abrir_formas.clicked.connect(lambda: self.ir_para.emit("config"))

        self.aviso_taxa = rotulo("", "Suave", quebra=True)

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)
        grade.setVerticalSpacing(10)
        grade.addWidget(campo_com_rotulo("Valor da venda", self.valor_da_venda), 0, 0)
        grade.addWidget(campo_com_rotulo("Forma", self.forma_da_taxa), 0, 1)
        grade.addWidget(
            campo_com_rotulo(
                "Taxa da maquininha",
                self.percentual_da_taxa,
                "A que o seu adquirente cobra nesta forma.",
            ),
            1,
            0,
        )
        grade.addWidget(
            campo_com_rotulo(
                "Fixo por transação",
                self.fixo_da_taxa,
                "Só desta conta: o sistema guarda o percentual, não o fixo.",
            ),
            1,
            1,
        )
        cartao.adicionar(grade)

        acoes = QHBoxLayout()
        acoes.addWidget(self.aviso_taxa, 1)
        acoes.addWidget(self.abrir_formas)
        acoes.addWidget(self.guardar_taxa)
        cartao.adicionar(alinhar_pela_base(acoes))

        camada.addWidget(cartao)

        self.metricas_taxa = {
            "custo": Metrica("Custo da taxa", "R$ 0,00", "o que a maquininha fica"),
            "liquido": Metrica("Você recebe", "R$ 0,00", "líquido na conta"),
            "repassar": Metrica("Para receber o cheio", "R$ 0,00", "cobrando a taxa do cliente"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas_taxa.values():
            linha.addWidget(metrica)
        camada.addLayout(linha)

        cartao_tabela = Cartao("Comparando as formas da loja")
        self.grade_taxas = tabela(
            ["Forma", "Taxa", "Custo", "Você recebe"], estica=0, ordenavel=False
        )
        cartao_tabela.adicionar(self.grade_taxas)
        camada.addWidget(cartao_tabela, 1)

        self._recarregar_formas_da_taxa()
        return caixa

    def _formas_com_taxa(self) -> list:
        """As formas que a loja cobra por maquininha — as que têm taxa."""
        return [
            forma for forma in self.repo.listar_formas(apenas_ativas=True) if not forma.em_especie
        ]

    def _recarregar_formas_da_taxa(self) -> None:
        """Enche o combo com as formas da loja, guardando a escolha atual."""
        escolhido = self.forma_da_taxa.currentData()

        self.forma_da_taxa.blockSignals(True)
        self.forma_da_taxa.clear()

        formas = self._formas_com_taxa()
        for forma in formas:
            self.forma_da_taxa.addItem(
                f"{forma.rotulo} — {percentual(forma.taxa, casas=2)}", forma.codigo
            )

        if not formas:
            # Loja recém-instalada: a tabela de fábrica serve de ponto de
            # partida, mas nada aqui é gravado até existir uma forma.
            for nome, valor in regras.TAXAS_PADRAO.items():
                self.forma_da_taxa.addItem(
                    f"{nome} — {percentual(valor, casas=2)}", f"padrao:{valor}"
                )

        indice = self.forma_da_taxa.findData(escolhido)
        self.forma_da_taxa.setCurrentIndex(max(0, indice))
        self.forma_da_taxa.blockSignals(False)

        self._ao_trocar_forma_da_taxa()

    def _forma_escolhida_da_taxa(self):
        """A forma de recebimento escolhida, ou None se for a tabela de fábrica."""
        codigo = self.forma_da_taxa.currentData()
        if not codigo or str(codigo).startswith("padrao:"):
            return None
        return self.repo.obter_forma(codigo)

    def _guardar_taxa(self) -> None:
        """Grava o percentual na forma — é aqui que a loja configura a taxa."""
        forma = self._forma_escolhida_da_taxa()
        if forma is None:
            QMessageBox.information(
                self,
                "Nenhuma forma para gravar",
                "Esta é uma taxa de exemplo, não uma forma da loja.\n\n"
                "Cadastre as formas de recebimento em Configurações e a taxa "
                "passa a valer no balcão, no caixa e no financeiro.",
            )
            return

        nova = self.percentual_da_taxa.value()
        if nova == forma.taxa:
            QMessageBox.information(
                self, "Nada a mudar", f"“{forma.rotulo}” já está com {percentual(nova, casas=2)}."
            )
            return

        resposta = QMessageBox.question(
            self,
            "Salvar a taxa",
            f"Gravar {percentual(nova, casas=2)} em “{forma.rotulo}”?\n\n"
            f"Hoje está {percentual(forma.taxa, casas=2)}. A mudança vale para as próximas "
            "vendas — o que já foi recebido não é recalculado.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        forma.taxa = nova
        self.repo.salvar_forma(forma)
        self._recarregar_formas_da_taxa()
        self.dados_alterados.emit()

    def _ao_trocar_forma_da_taxa(self) -> None:
        """Traz a taxa que a loja cadastrou nesta forma."""
        codigo = self.forma_da_taxa.currentData()
        forma = self._forma_escolhida_da_taxa()

        if forma is not None:
            self.percentual_da_taxa.setValue(forma.taxa)
            self.guardar_taxa.setEnabled(True)
            self.aviso_taxa.setText(
                f"“{forma.rotulo}” está cadastrada com {percentual(forma.taxa, casas=2)}. "
                "Mudando aqui e salvando, vale no balcão e no financeiro."
            )
            self.aviso_taxa.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
        else:
            # Tabela de fábrica: dá para simular, mas não há onde gravar.
            padrao = float(str(codigo).removeprefix("padrao:") or 0)
            self.percentual_da_taxa.setValue(padrao)
            self.guardar_taxa.setEnabled(False)
            self.aviso_taxa.setText(
                "Taxa de exemplo — a loja ainda não cadastrou formas de recebimento. "
                "Cadastre-as para a taxa valer no sistema inteiro."
            )
            self.aviso_taxa.setStyleSheet(f"color: {tema.ALERTA};")

        self._recalcular_taxa()

    def _recalcular_taxa(self) -> None:
        valor = centavos(self.valor_da_venda.value())
        percentual = self.percentual_da_taxa.value()
        taxa = Taxa(valor=valor, percentual=percentual, fixo=centavos(self.fixo_da_taxa.value()))

        self.metricas_taxa["custo"].atualizar(
            reais(taxa.custo),
            f"{str(percentual).replace('.', ',')}% da venda",
            tema.PERIGO if taxa.custo else tema.TINTA,
        )
        self.metricas_taxa["liquido"].atualizar(reais(taxa.liquido), "líquido na conta", tema.OK)
        self.metricas_taxa["repassar"].atualizar(
            reais(taxa.preco_para_receber(valor)), "cobrando a taxa do cliente"
        )

        formas = self._formas_com_taxa()
        linhas = (
            [(forma.rotulo, forma.taxa) for forma in formas]
            if formas
            else list(regras.TAXAS_PADRAO.items())
        )
        with preenchendo(self.grade_taxas):
            self.grade_taxas.setRowCount(len(linhas))
            for indice, (nome, taxa_padrao) in enumerate(linhas):
                comparada = Taxa(valor=valor, percentual=taxa_padrao)
                self.grade_taxas.setItem(indice, 0, celula(nome, negrito=True))
                self.grade_taxas.setItem(
                    indice,
                    1,
                    celula(
                        f"{str(taxa_padrao).replace('.', ',')}%",
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                        tema.TINTA_SUAVE,
                    ),
                )
                self.grade_taxas.setItem(indice, 2, celula_valor(comparada.custo, tema.PERIGO))
                self.grade_taxas.setItem(
                    indice, 3, celula_valor(comparada.liquido, tema.OK, negrito=True)
                )

    # ----------------------------------------------------------- IMEI

    def _aba_imei(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Conferir IMEI")
        cartao.adicionar(
            rotulo(
                "Confere o dígito verificador do número e diz se ele já passou pela loja. "
                "Não consulta bloqueio na operadora — isso depende de internet e de acesso "
                "à base da Anatel.",
                "Suave",
                quebra=True,
            )
        )

        self.imei_conferido = campo_busca("Digite ou bipe o IMEI — veja em *#06# no aparelho")
        self.imei_conferido.textChanged.connect(self._conferir_imei)
        cartao.adicionar(self.imei_conferido)

        self.selo_imei = Etiqueta("Aguardando", tema.REALCE, tema.TINTA_SUAVE)
        linha = QHBoxLayout()
        linha.addWidget(self.selo_imei)
        linha.addStretch(1)
        cartao.adicionar(linha)

        self.resultado_imei = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.resultado_imei)
        camada.addWidget(cartao)

        historico = Cartao("Aparelhos já cadastrados")
        self.grade_imei = tabela(
            ["IMEI", "Modelo", "Situação", "Estado", "Custo"], estica=1, ordenavel=False
        )
        historico.adicionar(self.grade_imei)
        self.vazio_imei = mensagem_vazia(
            "Nenhum aparelho por IMEI",
            "Dê entrada em Compras ou avalie um usado nesta mesma tela.",
        )
        historico.adicionar(self.vazio_imei)
        camada.addWidget(historico, 1)

        return caixa

    def _conferir_imei(self) -> None:
        numero = self.imei_conferido.text().strip()

        if not numero:
            self.selo_imei.aplicar("Aguardando", tema.REALCE, tema.TINTA_SUAVE)
            self.resultado_imei.setText("")
            return

        if not imei_valido(numero):
            self.selo_imei.aplicar("Número inválido", tema.PERIGO_FUNDO, tema.PERIGO)
            self.resultado_imei.setText(explicar_imei(numero))
            return

        existente = self.repo.serie_por_numero(numero)
        if existente is None:
            self.selo_imei.aplicar("Número válido", tema.OK_FUNDO, tema.OK)
            self.resultado_imei.setText("Este IMEI ainda não passou pela loja.")
            return

        self.selo_imei.aplicar("Já cadastrado", tema.ALERTA_FUNDO, tema.ALERTA)
        detalhe = existente.descricao_do_estado
        self.resultado_imei.setText(
            f"{existente.produto_nome} — {existente.situacao.rotulo.lower()}, "
            f"entrou em {existente.entrada_em:%d/%m/%Y}." + (f" {detalhe}." if detalhe else "")
        )

    # -------------------------------------------------- etiquetas e catálogo

    def _aba_etiquetas(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Etiquetas de prateleira")
        cartao.adicionar(
            rotulo(
                "Gera uma folha A4 com nome, preço e código de barras — o mesmo código que "
                "o leitor do balcão lê na hora da venda.",
                "Suave",
                quebra=True,
            )
        )

        filtros = QHBoxLayout()
        self.busca_etiqueta = campo_busca("Filtrar produtos por nome, código ou categoria")
        self.busca_etiqueta.textChanged.connect(self._preencher_etiquetas)
        filtros.addWidget(self.busca_etiqueta)

        self.copias = campo_inteiro(50)
        self.copias.setMinimum(1)
        self.copias.setValue(1)
        self.copias.setSuffix(" por produto")
        filtros.addWidget(self.copias)
        alinhar_pela_base(filtros)
        filtros.addStretch(1)
        cartao.adicionar(filtros)

        self.grade_etiquetas = tabela(
            ["Produto", "Código de barras", "Preço"], estica=0, ordenavel=False
        )
        self.grade_etiquetas.setSelectionMode(self.grade_etiquetas.SelectionMode.ExtendedSelection)
        self.grade_etiquetas.setToolTip("Segure Ctrl para escolher mais de um produto.")
        cartao.adicionar(self.grade_etiquetas)

        self.vazio_etiquetas = mensagem_vazia(
            "Nenhum produto com código",
            "Cadastre o código de barras do produto para poder etiquetá-lo.",
        )
        cartao.adicionar(self.vazio_etiquetas)

        acoes = QHBoxLayout()
        self.aviso_etiquetas = rotulo("", "Fraco")
        acoes.addWidget(self.aviso_etiquetas)
        acoes.addStretch(1)

        imprimir = botao("Imprimir etiquetas", principal=True)
        imprimir.clicked.connect(self._imprimir_etiquetas)
        acoes.addWidget(imprimir)

        catalogo = botao("Imprimir catálogo de preços")
        catalogo.clicked.connect(self._imprimir_catalogo)
        acoes.addWidget(catalogo)

        cartao.adicionar(acoes)
        camada.addWidget(cartao, 1)
        return caixa

    def _produtos_etiquetaveis(self) -> list:
        return [
            p
            for p in self.repo.listar_produtos(self.busca_etiqueta.text(), incluir_inativos=False)
            if p.tipo.controla_estoque and (p.codigo_barras or p.codigo)
        ]

    def _preencher_etiquetas(self) -> None:
        produtos = self._produtos_etiquetaveis()

        with preenchendo(self.grade_etiquetas):
            self.grade_etiquetas.setRowCount(len(produtos))
            for linha, produto in enumerate(produtos):
                self.grade_etiquetas.setItem(
                    linha, 0, celula(produto.descricao_curta, negrito=True, dado=produto.id)
                )
                self.grade_etiquetas.setItem(
                    linha,
                    1,
                    celula(
                        produto.codigo_barras or f"{produto.codigo} (código interno)",
                        cor=tema.TINTA_SUAVE,
                    ),
                )
                self.grade_etiquetas.setItem(linha, 2, celula_valor(produto.preco))

        self.grade_etiquetas.setVisible(bool(produtos))
        self.vazio_etiquetas.setVisible(not produtos)
        self.aviso_etiquetas.setText("Nada escolhido imprime a lista inteira." if produtos else "")

    def _escolhidos_para_etiqueta(self) -> list:
        selecionadas = {item.row() for item in self.grade_etiquetas.selectedItems()}
        produtos = self._produtos_etiquetaveis()
        if not selecionadas:
            return produtos
        return [produtos[linha] for linha in sorted(selecionadas) if linha < len(produtos)]

    def _imprimir_etiquetas(self) -> None:
        from .impressao import imprimir_imagem

        escolhidos = self._escolhidos_para_etiqueta()
        if not escolhidos:
            QMessageBox.information(
                self,
                "Nenhum produto",
                "Cadastre ao menos um produto com código de barras para etiquetar.",
            )
            return

        from .etiquetas import folha_de_etiquetas

        folha = folha_de_etiquetas(escolhidos, self.copias.value())
        imprimir_imagem(self, folha, "Etiquetas")

    def _imprimir_catalogo(self) -> None:
        from .etiquetas import html_catalogo
        from .impressao import imprimir_html

        produtos = [
            p
            for p in self.repo.listar_produtos(incluir_inativos=False)
            if p.preco > 0 and (p.quantidade > 0 or not p.tipo.controla_estoque)
        ]
        if not produtos:
            QMessageBox.information(
                self, "Catálogo vazio", "Não há produtos com preço e saldo para listar."
            )
            return

        imprimir_html(
            self,
            html_catalogo(produtos, self.loja.nome, self.loja.telefone),
            "Catálogo de preços",
        )

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        """Atualiza as cinco de uma vez — usado quando algo muda em outra tela."""
        self._recarregar_formas_da_taxa()
        self._atualizar_troca()
        self._recalcular_avaliacao()
        self._preencher_etiquetas()
        self._preencher_imeis()

    def _atualizar_imei(self) -> None:
        """A conferência e o histórico — a conferência repinta o selo."""
        self._conferir_imei()
        self._preencher_imeis()

    def _preencher_imeis(self) -> None:
        series = self.repo.listar_series()

        with preenchendo(self.grade_imei):
            self.grade_imei.setRowCount(len(series))
            for linha, serie in enumerate(series):
                self.grade_imei.setItem(linha, 0, celula(serie.serie, negrito=True))
                self.grade_imei.setItem(linha, 1, celula(serie.produto_nome))
                self.grade_imei.setItem(
                    linha, 2, celula(serie.situacao.rotulo, cor=tema.TINTA_SUAVE)
                )
                self.grade_imei.setItem(
                    linha, 3, celula(serie.descricao_do_estado or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_imei.setItem(linha, 4, celula_valor(serie.custo))

        self.grade_imei.setVisible(bool(series))
        self.vazio_imei.setVisible(not series)


class DialogoCompraDoUsado(QDialog):
    """Fecha a avaliação: o aparelho entra no estoque com o laudo junto.

    O modelo vira um produto do catálogo — reaproveitado se já existir —, e a
    unidade entra pelo IMEI com o grau, a saúde da bateria e o resumo.
    """

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, avaliado: Avaliacao, oferta: int
    ) -> None:
        super().__init__(pai)
        self.repo = repo
        self.avaliado = avaliado
        self.oferta = oferta

        self.setWindowTitle("Comprar o aparelho do cliente")
        self.setModal(True)
        self.setMinimumWidth(520)

        camada = QVBoxLayout(self)
        camada.setContentsMargins(18, 16, 18, 16)
        camada.setSpacing(12)

        camada.addWidget(
            rotulo(
                f"{avaliado.modelo} — {avaliado.grau.rotulo}, IMEI {avaliado.imei}",
                negrito=True,
            )
        )
        camada.addWidget(
            rotulo(
                "O aparelho entra no estoque com o laudo desta avaliação. "
                "Se o cliente está trocando, escolha-o abaixo.",
                "Suave",
                quebra=True,
            )
        )

        self.cliente = combo(
            [("Sem cliente vinculado", None)] + [(c.nome, c.id) for c in repo.listar_clientes()]
        )
        camada.addWidget(campo_com_rotulo("De quem veio", self.cliente))

        self.valor = campo_dinheiro()
        self.valor.setValue(em_reais(oferta))
        camada.addWidget(
            campo_com_rotulo("Valor pago ao cliente", self.valor, "A sugestão veio da avaliação.")
        )

        self.preco_de_venda = campo_dinheiro()
        self.preco_de_venda.setValue(em_reais(avaliado.valor_de_revenda))
        camada.addWidget(
            campo_com_rotulo("Preço na vitrine", self.preco_de_venda, "Pode ser ajustado depois.")
        )

        from PySide6.QtWidgets import QDialogButtonBox

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.button(QDialogButtonBox.StandardButton.Save).setText("Dar entrada")
        botoes.button(QDialogButtonBox.StandardButton.Save).setObjectName("Principal")
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._confirmar)
        botoes.rejected.connect(self.reject)
        camada.addWidget(botoes)

    def _confirmar(self) -> None:
        from ..dominio import Produto

        pago = centavos(self.valor.value())
        codigo = f"USADO-{self.avaliado.imei[-6:]}"

        produto = next(
            (
                p
                for p in self.repo.listar_produtos(tipo=TipoProduto.APARELHO)
                if p.controla_serie and p.nome.lower() == self.avaliado.modelo.lower()
            ),
            None,
        )
        if produto is None:
            produto_id = self.repo.salvar_produto(
                Produto(
                    codigo=codigo,
                    nome=self.avaliado.modelo,
                    tipo=TipoProduto.APARELHO,
                    categoria="Seminovos",
                    controla_serie=True,
                    custo=pago,
                    preco=centavos(self.preco_de_venda.value()),
                    garantia_dias=90,
                )
            )
        else:
            produto_id = produto.id

        compra = Compra(
            origem=OrigemCompra.CLIENTE,
            cliente_id=self.cliente.currentData(),
            documento=f"Avaliação {self.avaliado.grau.value}",
            observacao="\n".join(self.avaliado.resumo()),
            itens=[
                ItemCompra(
                    produto_id=produto_id,
                    descricao=self.avaliado.modelo,
                    quantidade=1,
                    custo_unitario=pago,
                    series=[self.avaliado.imei],
                )
            ],
        )
        self.repo.registrar_compra(compra)

        # A entrada criou a unidade; o laudo é gravado nela em seguida.
        serie = self.repo.serie_por_numero(self.avaliado.imei)
        if serie is not None:
            with self.repo.conexao:
                self.repo.conexao.execute(
                    "UPDATE series SET grau=?, saude_bateria=?, avaliacao=? WHERE id=?",
                    (
                        self.avaliado.grau.value,
                        self.avaliado.saude_bateria,
                        "\n".join(self.avaliado.resumo()),
                        serie.id,
                    ),
                )

        self.accept()


__all__ = ["DialogoCompraDoUsado", "PaginaFerramentas", "SituacaoSerie"]
