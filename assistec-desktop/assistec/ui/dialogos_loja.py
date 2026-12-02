"""Janelas do lado loja: recebimento, série, fornecedor, compra, conta e caixa.

Ficam separadas de :mod:`assistec.ui.dialogos` porque tratam de outro assunto —
lá é o atendimento da bancada, aqui é o balcão e o dinheiro da loja.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import ClassVar

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QWidget,
)

from ..avaliacao import Grau, explicar_imei, imei_valido
from ..dominio import (
    Compra,
    ContaAPagar,
    FormaPagamento,
    Fornecedor,
    ItemCompra,
    MovimentoCaixa,
    OrigemCompra,
    Pagamento,
    Produto,
    SerieProduto,
    StatusVenda,
    TipoMovimentoCaixa,
    Venda,
)
from ..formato import centavos, em_reais, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos import DialogoBase
from .widgets import (
    Etiqueta,
    botao,
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    campo_percentual,
    combo,
    data_do_campo,
    rotulo,
    separador,
)


class DialogoSerieDaVenda(DialogoBase):
    """Qual aparelho está saindo. Um IMEI por unidade, um por linha."""

    def __init__(self, pai: QWidget | None, series: list[SerieProduto], produto: Produto) -> None:
        super().__init__(pai, f"Escolher aparelho — {produto.nome}", 520)
        self.serie_id: int | None = None

        self.grade.addWidget(
            rotulo(
                f"{len(series)} unidade(s) em estoque. Confira o IMEI na etiqueta da caixa.",
                "Suave",
                quebra=True,
            ),
            0,
            0,
            1,
            2,
        )

        self.lista = QListWidget()
        self.lista.setMinimumHeight(200)
        for serie in series:
            texto = f"IMEI {serie.serie}"
            if serie.observacao:
                texto += f"  ·  {serie.observacao}"
            self.lista.addItem(texto)
            self.lista.item(self.lista.count() - 1).setData(Qt.ItemDataRole.UserRole, serie.id)
        self.lista.setCurrentRow(0)
        self.lista.itemDoubleClicked.connect(lambda _: self._ao_confirmar())
        self.grade.addWidget(self.lista, 1, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Usar este aparelho")
        self.lista.setFocus()

    def validar(self) -> bool:
        if self.lista.currentItem() is None:
            return self.reclamar("Escolha qual aparelho está sendo vendido.")
        return True

    def salvar(self) -> None:
        self.serie_id = int(self.lista.currentItem().data(Qt.ItemDataRole.UserRole))


class DialogoRecebimento(DialogoBase):
    """Recebe uma venda, aceitando mais de uma forma de pagamento.

    Dividir entre Pix e dinheiro, ou entre cartão e o aparelho dado na troca, é
    rotina no balcão — por isso cada forma vira uma linha e o total é conferido
    contra o valor da venda antes de fechar.
    """

    def __init__(self, pai: QWidget | None, repo: Repositorio, venda: Venda) -> None:
        super().__init__(pai, f"Receber — {venda.identificacao}", 560)
        self.repo = repo
        self.venda = venda
        self.recebidos: list[tuple[FormaPagamento, int, int]] = []

        self.grade.addWidget(
            rotulo(f"Total da venda: {reais(venda.total)}", negrito=True), 0, 0, 1, 2
        )

        self.valor = campo_dinheiro()
        self.valor.setValue(em_reais(venda.saldo))
        self.valor.valueChanged.connect(self._recalcular)

        self.formas = {f.codigo: f for f in repo.listar_formas(apenas_ativas=True)}
        self.forma = combo([(f.rotulo, f.codigo) for f in self.formas.values() if not f.a_prazo])
        self.forma.currentIndexChanged.connect(self._ao_trocar_forma)

        self.parcelas = campo_inteiro(24)
        self.parcelas.setMinimum(1)
        self.parcelas.setValue(1)
        self.parcelas.setEnabled(False)

        self.adicionar("Valor", self.valor, 1, 0)
        self.adicionar("Forma", self.forma, 1, 1)
        self.adicionar("Parcelas", self.parcelas, 2, 0, dica="Só o cartão de crédito parcela.")

        acrescentar = botao("Acrescentar forma de pagamento")
        acrescentar.clicked.connect(self._acrescentar)
        self.grade.addWidget(acrescentar, 2, 1)

        self.lista = QListWidget()
        self.lista.setMaximumHeight(110)
        self.lista.itemDoubleClicked.connect(self._remover)
        self.lista.setToolTip("Dê dois cliques em uma linha para retirá-la.")
        self.grade.addWidget(self.lista, 3, 0, 1, 2)

        linha = QHBoxLayout()
        self.etiqueta = Etiqueta("Falta receber", tema.ALERTA_FUNDO, tema.ALERTA)
        linha.addWidget(self.etiqueta)
        linha.addStretch(1)
        self.restante = rotulo("", negrito=True)
        linha.addWidget(self.restante)
        caixa = QWidget()
        caixa.setLayout(linha)
        self.grade.addWidget(caixa, 4, 0, 1, 2)

        # Fiar exige saber para quem: sem cliente identificado não há como cobrar.
        self.fiar = QCheckBox("Fiar o que faltar (fica em contas a receber)")
        self.fiar.setEnabled(venda.cliente_id is not None)
        self.fiar.setToolTip(
            "Escolha o cliente na venda para poder fiar."
            if venda.cliente_id is None
            else "A venda fecha com o saldo em aberto, e a cobrança aparece no Financeiro."
        )
        self.fiar.stateChanged.connect(self._recalcular)
        self.grade.addWidget(self.fiar, 5, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText(
            "Registrar recebimento" if venda.status is StatusVenda.CONCLUIDA else "Concluir venda"
        )
        self._recalcular()
        self.valor.setFocus()
        self.valor.selectAll()

    # ------------------------------------------------------------ auxiliares

    def _forma_escolhida(self) -> FormaPagamento:
        return self.formas.get(self.forma.currentData()) or self.repo.forma_padrao()

    def _ao_trocar_forma(self) -> None:
        """Só a forma marcada como parcelável abre o campo de parcelas."""
        forma = self._forma_escolhida()
        self.parcelas.setEnabled(forma.parcelavel)
        if not forma.parcelavel:
            self.parcelas.setValue(1)

    def _acrescentar(self) -> None:
        valor = centavos(self.valor.value())
        if valor <= 0:
            QMessageBox.warning(self, "Valor inválido", "Informe um valor maior que zero.")
            return

        forma = self._forma_escolhida()
        parcelas = self.parcelas.value() if forma.parcelavel else 1
        self.recebidos.append((forma, valor, parcelas))

        texto = f"{forma.rotulo} — {reais(valor)}"
        if parcelas > 1:
            texto += f" em {parcelas}x"
        self.lista.addItem(texto)

        self._recalcular()
        self.valor.setValue(em_reais(max(0, self._falta())))
        self.valor.setFocus()
        self.valor.selectAll()

    def _remover(self, item) -> None:
        indice = self.lista.row(item)
        self.lista.takeItem(indice)
        del self.recebidos[indice]
        self._recalcular()

    def _somado(self) -> int:
        """O que já está na lista mais o que está digitado agora."""
        return sum(v for _, v, _ in self.recebidos) + centavos(self.valor.value())

    def _falta(self) -> int:
        return self.venda.total - self.venda.pago - sum(v for _, v, _ in self.recebidos)

    def _recalcular(self) -> None:
        falta = self.venda.total - self.venda.pago - self._somado()
        troco = -falta if falta < 0 else 0

        self.restante.setText(reais(abs(falta)))
        if falta > 0 and self.fiar.isChecked():
            self.etiqueta.aplicar("Vai ficar a receber", tema.MARCA_FUNDO, tema.MARCA)
        elif falta > 0:
            self.etiqueta.aplicar("Falta receber", tema.ALERTA_FUNDO, tema.ALERTA)
        elif troco:
            self.etiqueta.aplicar("Troco", tema.MARCA_FUNDO, tema.MARCA)
        else:
            self.etiqueta.aplicar("Fecha certo", tema.OK_FUNDO, tema.OK)

    def validar(self) -> bool:
        if centavos(self.valor.value()) > 0:
            self._acrescentar()

        falta = self._falta()

        if self.fiar.isChecked():
            # Fiar tudo é possível: o cliente leva e paga depois.
            if falta <= 0:
                return self.reclamar(
                    "Não sobrou nada a fiar — desmarque a opção ou reduza o valor recebido."
                )
            return True

        if not self.recebidos:
            return self.reclamar(
                "Informe ao menos uma forma de pagamento — ou marque “fiar o que faltar”."
            )

        if falta > 0:
            return self.reclamar(
                f"Ainda faltam {reais(falta)}.\n\n"
                "Acrescente outra forma de pagamento, ajuste o valor ou marque "
                "“fiar o que faltar”."
            )
        return True

    def salvar(self) -> None:
        troco = -self._falta()
        for forma, valor, parcelas in self.recebidos:
            # O troco sai do último recebimento em dinheiro: gravar o valor
            # cheio faria o caixa do dia fechar com sobra que não existe.
            liquido = valor
            if troco > 0 and forma.em_especie:
                abatido = min(troco, valor)
                liquido -= abatido
                troco -= abatido

            if liquido <= 0:
                continue

            self.repo.registrar_pagamento(
                Pagamento(
                    venda_id=self.venda.id,
                    valor=liquido,
                    forma=forma.codigo,
                    pago_em=date.today(),
                    parcelas=parcelas,
                    observacao=f"{parcelas}x" if parcelas > 1 else "",
                )
            )


class DialogoFornecedor(DialogoBase):
    def __init__(
        self, pai: QWidget | None, repo: Repositorio, fornecedor: Fornecedor | None = None
    ) -> None:
        super().__init__(pai, "Editar fornecedor" if fornecedor else "Novo fornecedor")
        self.repo = repo
        self.fornecedor = fornecedor or Fornecedor()

        self.nome = QLineEdit(self.fornecedor.nome)
        self.documento = QLineEdit(self.fornecedor.documento)
        self.telefone = QLineEdit(self.fornecedor.telefone)
        self.email = QLineEdit(self.fornecedor.email)
        self.endereco = QLineEdit(self.fornecedor.endereco)
        self.observacoes = QPlainTextEdit(self.fornecedor.observacoes)
        self.observacoes.setPlaceholderText("Prazo de entrega, condição de pagamento…")
        self.observacoes.setFixedHeight(80)

        self.adicionar("Nome", self.nome, 0, 0, 2)
        self.adicionar("CNPJ ou CPF", self.documento, 1, 0)
        self.adicionar("Telefone", self.telefone, 1, 1)
        self.adicionar("E-mail", self.email, 2, 0)
        self.adicionar("Endereço", self.endereco, 2, 1)
        self.adicionar("Observações", self.observacoes, 3, 0, 2)

        self.nome.setFocus()

    def validar(self) -> bool:
        if not self.nome.text().strip():
            return self.reclamar("Informe o nome do fornecedor.")
        return True

    def salvar(self) -> None:
        self.fornecedor.nome = self.nome.text()
        self.fornecedor.documento = self.documento.text()
        self.fornecedor.telefone = self.telefone.text()
        self.fornecedor.email = self.email.text()
        self.fornecedor.endereco = self.endereco.text()
        self.fornecedor.observacoes = self.observacoes.toPlainText()
        self.repo.salvar_fornecedor(self.fornecedor)


class DialogoItemDeCompra(DialogoBase):
    """Uma linha da entrada de mercadoria, com os IMEIs quando for aparelho."""

    def __init__(self, pai: QWidget | None, repo: Repositorio) -> None:
        super().__init__(pai, "Item da entrada", 560)
        self.repo = repo
        self.item: ItemCompra | None = None

        produtos = repo.listar_produtos(incluir_inativos=False)
        self.produto = combo([(f"{p.codigo} · {p.descricao_curta}", p.id) for p in produtos])
        self.produto.currentIndexChanged.connect(self._ao_escolher)

        self.quantidade = campo_inteiro()
        self.quantidade.setMinimum(1)
        self.quantidade.setValue(1)
        self.quantidade.valueChanged.connect(self._avaliar_series)

        self.custo = campo_dinheiro()

        self.adicionar("Produto", self.produto, 0, 0, 2)
        self.adicionar("Quantidade", self.quantidade, 1, 0)
        self.adicionar("Custo unitário", self.custo, 1, 1)

        self.aviso_series = rotulo(
            "Um IMEI por linha — a quantidade tem que bater com o número de linhas.",
            "Suave",
            quebra=True,
        )
        self.series = QPlainTextEdit()
        self.series.setPlaceholderText("351234567890123\n351234567890124")
        self.series.setFixedHeight(90)

        self.grade.addWidget(self.aviso_series, 2, 0, 1, 2)
        self.grade.addWidget(self.series, 3, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Acrescentar")
        self._ao_escolher()

    def _produto_escolhido(self) -> Produto | None:
        escolhido = self.produto.currentData()
        return self.repo.obter_produto(escolhido) if escolhido else None

    def _ao_escolher(self) -> None:
        produto = self._produto_escolhido()
        controla = bool(produto and produto.controla_serie)

        self.aviso_series.setVisible(controla)
        self.series.setVisible(controla)
        if produto is not None and not self.custo.value():
            self.custo.setValue(em_reais(produto.custo))

    def _avaliar_series(self) -> None:
        produto = self._produto_escolhido()
        if produto is not None and produto.controla_serie:
            self.aviso_series.setText(
                f"Um IMEI por linha — são necessárias {self.quantidade.value()} linha(s)."
            )

    def _lista_de_series(self) -> list[str]:
        return [linha.strip() for linha in self.series.toPlainText().splitlines() if linha.strip()]

    def validar(self) -> bool:
        produto = self._produto_escolhido()
        if produto is None:
            return self.reclamar("Escolha o produto que está entrando.")

        if produto.controla_serie:
            numeros = self._lista_de_series()
            if len(numeros) != self.quantidade.value():
                return self.reclamar(
                    f"São {self.quantidade.value()} unidade(s) e {len(numeros)} IMEI(s).\n\n"
                    "Cada aparelho precisa do seu número."
                )
            if len(set(numeros)) != len(numeros):
                return self.reclamar("Há IMEIs repetidos na lista.")

            for numero in numeros:
                if not imei_valido(numero):
                    return self.reclamar(f"IMEI {numero}: {explicar_imei(numero)}")
                if self.repo.serie_por_numero(numero) is not None:
                    return self.reclamar(f"O IMEI {numero} já está cadastrado no sistema.")

        return True

    def salvar(self) -> None:
        produto = self._produto_escolhido()
        self.item = ItemCompra(
            produto_id=produto.id,
            descricao=produto.nome,
            quantidade=self.quantidade.value(),
            custo_unitario=centavos(self.custo.value()),
            series=self._lista_de_series() if produto.controla_serie else [],
        )


class DialogoCompra(DialogoBase):
    """Entrada de mercadoria: do fornecedor ou o usado que o cliente entregou."""

    def __init__(self, pai: QWidget | None, repo: Repositorio) -> None:
        super().__init__(pai, "Entrada de mercadoria", 700)
        self.repo = repo
        self.itens: list[ItemCompra] = []
        self.compra_id: int | None = None

        self.origem = combo([(o.rotulo, o) for o in OrigemCompra])
        self.origem.currentIndexChanged.connect(self._ao_trocar_origem)

        self.fornecedor = combo(
            [("Escolha o fornecedor", None)] + [(f.nome, f.id) for f in repo.listar_fornecedores()]
        )
        self.cliente = combo(
            [("Escolha o cliente", None)] + [(c.nome, c.id) for c in repo.listar_clientes()]
        )

        self.documento = QLineEdit()
        self.documento.setPlaceholderText("Número da nota ou do pedido")
        self.data = campo_data(date.today())
        self.frete = campo_dinheiro()

        self.adicionar("Origem", self.origem, 0, 0)
        self.adicionar("Documento", self.documento, 0, 1)
        self.adicionar("Fornecedor", self.fornecedor, 1, 0)
        self.adicionar("Cliente (usado)", self.cliente, 1, 1)
        self.adicionar("Data", self.data, 2, 0)
        self.adicionar("Frete", self.frete, 2, 1)

        self.lista = QListWidget()
        self.lista.setMinimumHeight(140)
        self.lista.itemDoubleClicked.connect(self._remover_item)
        self.lista.setToolTip("Dê dois cliques em um item para retirá-lo.")
        self.grade.addWidget(self.lista, 3, 0, 1, 2)

        acrescentar = botao("Acrescentar item")
        acrescentar.clicked.connect(self._acrescentar_item)
        self.rodape.insertWidget(0, acrescentar)

        self.gerar_conta = QCheckBox("Lançar em contas a pagar")
        self.gerar_conta.setChecked(True)
        self.gerar_conta.stateChanged.connect(self._ao_marcar_conta)
        self.vencimento = campo_data(date.today() + timedelta(days=30))

        self.adicionar("Vencimento da conta", self.vencimento, 5, 1)
        self.grade.addWidget(self.gerar_conta, 5, 0)

        self.total = rotulo("Total: R$ 0,00", negrito=True)
        self.grade.addWidget(self.total, 6, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Dar entrada")
        self._ao_trocar_origem()

    def _ao_trocar_origem(self) -> None:
        do_fornecedor = self.origem.currentData() is OrigemCompra.FORNECEDOR
        self.fornecedor.setEnabled(do_fornecedor)
        self.cliente.setEnabled(not do_fornecedor)
        # Aparelho recebido na troca já foi pago com desconto na venda: não
        # gera conta a pagar.
        self.gerar_conta.setChecked(do_fornecedor)
        self.gerar_conta.setEnabled(do_fornecedor)
        self._ao_marcar_conta()

    def _ao_marcar_conta(self) -> None:
        self.vencimento.setEnabled(self.gerar_conta.isChecked())

    def _acrescentar_item(self) -> None:
        dialogo = DialogoItemDeCompra(self, self.repo)
        if dialogo.exec() != DialogoBase.DialogCode.Accepted or dialogo.item is None:
            return

        self.itens.append(dialogo.item)
        self.lista.addItem(
            f"{dialogo.item.quantidade}x {dialogo.item.descricao} — "
            f"{reais(dialogo.item.custo_unitario)} cada"
        )
        self._recalcular()

    def _remover_item(self, item) -> None:
        indice = self.lista.row(item)
        self.lista.takeItem(indice)
        del self.itens[indice]
        self._recalcular()

    def _recalcular(self) -> None:
        soma = sum(i.subtotal for i in self.itens) + centavos(self.frete.value())
        self.total.setText(f"Total: {reais(soma)}")

    def validar(self) -> bool:
        if not self.itens:
            return self.reclamar("Acrescente ao menos um item à entrada.")

        if self.origem.currentData() is OrigemCompra.FORNECEDOR:
            if self.fornecedor.currentData() is None:
                return self.reclamar("Escolha de qual fornecedor veio a mercadoria.")
        elif self.cliente.currentData() is None:
            return self.reclamar("Escolha de qual cliente veio o aparelho usado.")

        return True

    def salvar(self) -> None:
        origem = self.origem.currentData()
        compra = Compra(
            origem=origem,
            fornecedor_id=(
                self.fornecedor.currentData() if origem is OrigemCompra.FORNECEDOR else None
            ),
            cliente_id=(self.cliente.currentData() if origem is OrigemCompra.CLIENTE else None),
            documento=self.documento.text(),
            data=data_do_campo(self.data) or date.today(),
            frete=centavos(self.frete.value()),
            itens=self.itens,
        )
        self.compra_id = self.repo.registrar_compra(compra)

        if self.gerar_conta.isChecked():
            self.repo.salvar_conta(
                ContaAPagar(
                    descricao=f"Entrada {compra.identificacao} — {self.documento.text()}".strip(
                        " —"
                    ),
                    categoria="Mercadoria",
                    fornecedor_id=compra.fornecedor_id,
                    compra_id=self.compra_id,
                    valor=compra.total,
                    vencimento=data_do_campo(self.vencimento) or date.today(),
                )
            )


class DialogoConta(DialogoBase):
    """Conta a pagar: aluguel, fornecedor, imposto, o que a loja deve."""

    CATEGORIAS: ClassVar[list[str]] = [
        "Mercadoria",
        "Aluguel",
        "Energia",
        "Água",
        "Internet e telefone",
        "Salários",
        "Impostos",
        "Marketing",
        "Manutenção",
        "Outros",
    ]

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, conta: ContaAPagar | None = None
    ) -> None:
        super().__init__(pai, "Editar conta" if conta else "Nova conta a pagar")
        self.repo = repo
        self.conta = conta or ContaAPagar()

        self.descricao = QLineEdit(self.conta.descricao)
        self.categoria = combo([(c, c) for c in self.CATEGORIAS])
        if self.conta.categoria:
            posicao = self.categoria.findData(self.conta.categoria)
            if posicao < 0:
                self.categoria.addItem(self.conta.categoria, self.conta.categoria)
                posicao = self.categoria.count() - 1
            self.categoria.setCurrentIndex(posicao)

        self.fornecedor = combo(
            [("Sem fornecedor", None)] + [(f.nome, f.id) for f in repo.listar_fornecedores()]
        )
        posicao = self.fornecedor.findData(self.conta.fornecedor_id)
        self.fornecedor.setCurrentIndex(max(0, posicao))

        self.valor = campo_dinheiro()
        self.valor.setValue(em_reais(self.conta.valor))
        self.vencimento = campo_data(self.conta.vencimento)
        self.observacao = QLineEdit(self.conta.observacao)

        self.adicionar("Descrição", self.descricao, 0, 0, 2)
        self.adicionar("Categoria", self.categoria, 1, 0)
        self.adicionar("Fornecedor", self.fornecedor, 1, 1)
        self.adicionar("Valor", self.valor, 2, 0)
        self.adicionar("Vencimento", self.vencimento, 2, 1)
        self.adicionar("Observação", self.observacao, 3, 0, 2)

        self.descricao.setFocus()

    def validar(self) -> bool:
        if not self.descricao.text().strip():
            return self.reclamar("Descreva a conta — é o que aparece na lista.")
        if centavos(self.valor.value()) <= 0:
            return self.reclamar("Informe um valor maior que zero.")
        return True

    def salvar(self) -> None:
        self.conta.descricao = self.descricao.text()
        self.conta.categoria = self.categoria.currentData()
        self.conta.fornecedor_id = self.fornecedor.currentData()
        self.conta.valor = centavos(self.valor.value())
        self.conta.vencimento = data_do_campo(self.vencimento) or date.today()
        self.conta.observacao = self.observacao.text()
        self.repo.salvar_conta(self.conta)


class DialogoAbrirCaixa(DialogoBase):
    def __init__(self, pai: QWidget | None, repo: Repositorio, operadores: list[str]) -> None:
        super().__init__(pai, "Abrir o caixa", 460)
        self.repo = repo

        self.fundo = campo_dinheiro()
        self.operador = combo([("Sem responsável", "")] + [(o, o) for o in operadores])

        self.adicionar(
            "Fundo de troco",
            self.fundo,
            0,
            0,
            2,
            "Dinheiro que já está na gaveta antes da primeira venda.",
        )
        self.adicionar("Quem está no caixa", self.operador, 1, 0, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Abrir caixa")
        self.fundo.setFocus()

    def salvar(self) -> None:
        self.repo.abrir_caixa(centavos(self.fundo.value()), self.operador.currentData() or "")


class DialogoFecharCaixa(DialogoBase):
    """Conferência do fim do dia: o que o sistema espera contra o que há na gaveta."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, resumo: dict) -> None:
        super().__init__(pai, "Fechar o caixa", 520)
        self.repo = repo
        self.resumo = resumo

        linhas = [
            ("Fundo de troco", resumo["fundo"]),
            ("Vendas em dinheiro", resumo["em_especie"]),
            ("Suprimentos", resumo["suprimentos"]),
            ("Sangrias", -resumo["sangrias"]),
        ]
        for indice, (texto, valor) in enumerate(linhas):
            self.grade.addWidget(rotulo(texto, "Suave"), indice, 0)
            direita = rotulo(reais(valor))
            direita.setAlignment(Qt.AlignmentFlag.AlignRight)
            self.grade.addWidget(direita, indice, 1)

        self.grade.addWidget(separador(), len(linhas), 0, 1, 2)
        self.grade.addWidget(rotulo("Esperado na gaveta", negrito=True), len(linhas) + 1, 0)
        esperado = rotulo(reais(resumo["esperado"]), negrito=True)
        esperado.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.grade.addWidget(esperado, len(linhas) + 1, 1)

        self.contado = campo_dinheiro()
        self.contado.setValue(em_reais(resumo["esperado"]))
        self.contado.valueChanged.connect(self._recalcular)

        self.observacao = QLineEdit()
        self.observacao.setPlaceholderText("Explique a diferença, se houver")

        self.adicionar("Contado na gaveta", self.contado, len(linhas) + 2, 0, 2)
        self.adicionar("Observação", self.observacao, len(linhas) + 3, 0, 2)

        self.diferenca = rotulo("")
        self.grade.addWidget(self.diferenca, len(linhas) + 4, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Fechar caixa")
        self._recalcular()
        self.contado.setFocus()
        self.contado.selectAll()

    def _recalcular(self) -> None:
        diferenca = centavos(self.contado.value()) - self.resumo["esperado"]
        if diferenca == 0:
            self.diferenca.setText("O caixa fecha certo.")
            self.diferenca.setStyleSheet(f"color: {tema.OK};")
        elif diferenca > 0:
            self.diferenca.setText(f"Sobra de {reais(diferenca)} na gaveta.")
            self.diferenca.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.diferenca.setText(f"Faltam {reais(-diferenca)} na gaveta.")
            self.diferenca.setStyleSheet(f"color: {tema.PERIGO};")

    def validar(self) -> bool:
        diferenca = centavos(self.contado.value()) - self.resumo["esperado"]
        if diferenca != 0 and not self.observacao.text().strip():
            return self.reclamar(
                "O caixa não fecha certo. Explique a diferença antes de fechar — "
                "é o que permite investigar depois."
            )
        return True

    def salvar(self) -> None:
        self.repo.fechar_caixa(
            self.resumo["caixa"].id,
            centavos(self.contado.value()),
            self.resumo["caixa"].aberto_por,
            self.observacao.text(),
        )


class DialogoMovimentoDeCaixa(DialogoBase):
    def __init__(
        self, pai: QWidget | None, repo: Repositorio, caixa_id: int, tipo: TipoMovimentoCaixa
    ) -> None:
        super().__init__(pai, tipo.rotulo, 460)
        self.repo = repo
        self.caixa_id = caixa_id
        self.tipo = tipo

        self.grade.addWidget(rotulo(tipo.explicacao, "Suave", quebra=True), 0, 0, 1, 2)

        self.valor = campo_dinheiro()
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("Depósito no banco, pagamento de entrega…")

        self.adicionar("Valor", self.valor, 1, 0, 2)
        self.adicionar("Motivo", self.motivo, 2, 0, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Registrar")
        self.valor.setFocus()

    def validar(self) -> bool:
        if centavos(self.valor.value()) <= 0:
            return self.reclamar("Informe um valor maior que zero.")
        if not self.motivo.text().strip():
            return self.reclamar(
                "Diga o motivo. Sem ele, a diferença no fechamento não tem explicação."
            )
        return True

    def salvar(self) -> None:
        self.repo.registrar_movimento_de_caixa(
            MovimentoCaixa(
                caixa_id=self.caixa_id,
                tipo=self.tipo,
                valor=centavos(self.valor.value()),
                motivo=self.motivo.text(),
            )
        )


class DialogoSerie(DialogoBase):
    """Cadastro avulso de um aparelho, com o estado em que ele está."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, produto: Produto) -> None:
        super().__init__(pai, f"Novo IMEI — {produto.nome}", 520)
        self.repo = repo
        self.produto = produto

        self.serie = QLineEdit()
        self.serie.setPlaceholderText("351234567890123")
        self.serie.textChanged.connect(self._conferir)

        self.custo = campo_dinheiro()
        self.custo.setValue(em_reais(produto.custo))

        self.grau = combo([("Sem classificar", "")] + [(g.rotulo, g.value) for g in Grau])
        self.saude = campo_inteiro(100)
        self.saude.setSuffix("% de saúde")
        self.saude.setValue(100)

        self.observacao = QLineEdit()
        self.observacao.setPlaceholderText("Cor, capacidade, o que veio junto…")

        self.adicionar("IMEI ou número de série", self.serie, 0, 0, 2)
        self.adicionar("Custo desta unidade", self.custo, 1, 0)
        self.adicionar("Grau", self.grau, 1, 1)
        self.adicionar("Bateria", self.saude, 2, 0, dica="Confira nos ajustes do próprio aparelho.")
        self.adicionar("Observação", self.observacao, 2, 1)

        self.aviso = rotulo("", "Fraco", quebra=True)
        self.grade.addWidget(self.aviso, 3, 0, 1, 2)

        self.serie.setFocus()

    def _conferir(self) -> None:
        """Diz na hora se o número está certo — não só ao tentar salvar."""
        numero = self.serie.text().strip()
        if not numero:
            self.aviso.setText("")
            return

        if not imei_valido(numero):
            self.aviso.setText(explicar_imei(numero))
            self.aviso.setStyleSheet(f"color: {tema.PERIGO};")
        elif self.repo.serie_por_numero(numero) is not None:
            self.aviso.setText("Este número já está cadastrado no sistema.")
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText("IMEI confere.")
            self.aviso.setStyleSheet(f"color: {tema.OK};")

    def validar(self) -> bool:
        numero = self.serie.text().strip()
        if not numero:
            return self.reclamar("Informe o IMEI ou número de série.")
        if not imei_valido(numero):
            return self.reclamar(explicar_imei(numero))
        if self.repo.serie_por_numero(numero) is not None:
            return self.reclamar("Este número já está cadastrado no sistema.")
        return True

    def salvar(self) -> None:
        self.repo.registrar_serie(
            SerieProduto(
                produto_id=self.produto.id,
                serie=self.serie.text(),
                custo=centavos(self.custo.value()),
                observacao=self.observacao.text(),
                grau=self.grau.currentData(),
                saude_bateria=self.saude.value(),
            )
        )


class DialogoForma(DialogoBase):
    """Uma forma de receber, como a loja negociou com o adquirente."""

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, forma: FormaPagamento | None = None
    ) -> None:
        super().__init__(pai, "Editar forma" if forma else "Nova forma de recebimento", 520)
        self.repo = repo
        self.forma = forma or FormaPagamento()
        self.codigo_original = self.forma.codigo

        self.nome = QLineEdit(self.forma.nome)
        self.nome.setPlaceholderText("Stone Débito, Pix Nubank, Vale-troca…")

        self.taxa = campo_percentual()
        self.taxa.setValue(self.forma.taxa)

        self.prazo = campo_inteiro(365)
        self.prazo.setValue(self.forma.prazo_dias)
        self.prazo.setSuffix(" dias")

        self.em_especie = QCheckBox("Passa pela gaveta (entra na conferência do caixa)")
        self.em_especie.setChecked(self.forma.em_especie)

        self.parcelavel = QCheckBox("Aceita parcelamento")
        self.parcelavel.setChecked(self.forma.parcelavel)

        self.a_prazo = QCheckBox("É a prazo — fica a receber, não entra como recebido")
        self.a_prazo.setChecked(self.forma.a_prazo)
        self.a_prazo.stateChanged.connect(self._ao_marcar_prazo)

        self.ativo = QCheckBox("Ativa — aparece no balcão e nos recebimentos")
        self.ativo.setChecked(self.forma.ativo)

        self.adicionar("Nome", self.nome, 0, 0, 2)
        self.adicionar("Taxa da maquininha", self.taxa, 1, 0, dica="Quanto o adquirente fica.")
        self.adicionar("Prazo para receber", self.prazo, 1, 1, dica="0 = cai na hora.")
        self.grade.addWidget(self.em_especie, 2, 0, 1, 2)
        self.grade.addWidget(self.parcelavel, 3, 0, 1, 2)
        self.grade.addWidget(self.a_prazo, 4, 0, 1, 2)
        self.grade.addWidget(self.ativo, 5, 0, 1, 2)

        if self.forma.codigo:
            self.grade.addWidget(
                rotulo(
                    f"Código {self.forma.codigo} — é o que fica gravado nos pagamentos "
                    "já feitos, então não muda ao renomear.",
                    "Fraco",
                    quebra=True,
                ),
                6,
                0,
                1,
                2,
            )

        self._ao_marcar_prazo()
        self.nome.setFocus()

    def _ao_marcar_prazo(self) -> None:
        """A prazo não passa pela gaveta nem tem taxa de maquininha."""
        a_prazo = self.a_prazo.isChecked()
        if a_prazo:
            self.em_especie.setChecked(False)
            self.taxa.setValue(0.0)
        self.em_especie.setEnabled(not a_prazo)
        self.taxa.setEnabled(not a_prazo)
        self.parcelavel.setEnabled(not a_prazo)

    def validar(self) -> bool:
        nome = self.nome.text().strip()
        if not nome:
            return self.reclamar("Informe o nome da forma.")

        repetida = [
            f
            for f in self.repo.listar_formas()
            if f.nome.strip().lower() == nome.lower() and f.codigo != self.codigo_original
        ]
        if repetida:
            return self.reclamar("Já existe outra forma com este nome.")

        if not self.ativo.isChecked() and self.codigo_original:
            return True
        return True

    def salvar(self) -> None:
        self.forma.nome = self.nome.text()
        self.forma.taxa = self.taxa.value()
        self.forma.prazo_dias = self.prazo.value()
        self.forma.em_especie = self.em_especie.isChecked()
        self.forma.parcelavel = self.parcelavel.isChecked()
        self.forma.a_prazo = self.a_prazo.isChecked()
        self.forma.ativo = self.ativo.isChecked()
        if not self.forma.posicao:
            self.forma.posicao = len(self.repo.listar_formas()) + 1
        self.repo.salvar_forma(self.forma)


class DialogoDevolucao(DialogoBase):
    """Escolhe o item e quantas unidades o cliente trouxe de volta."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, venda: Venda) -> None:
        super().__init__(pai, f"Devolver item — {venda.identificacao}", 560)
        self.repo = repo
        self.venda = venda
        self.descricao_do_item = ""

        self.grade.addWidget(
            rotulo(
                "O produto volta para o estoque e o total da venda cai. "
                "Se a venda já estava paga, o troco aparece para ser devolvido.",
                "Suave",
                quebra=True,
            ),
            0,
            0,
            1,
            2,
        )

        self.item = combo(
            [(f"{i.quantidade}x {i.descricao} — {reais(i.subtotal)}", i.id) for i in venda.itens]
        )
        self.item.currentIndexChanged.connect(self._ao_trocar_item)

        self.quantidade = campo_inteiro()
        self.quantidade.setMinimum(1)

        self.adicionar("Item devolvido", self.item, 1, 0, 2)
        self.adicionar("Quantas unidades", self.quantidade, 2, 0)

        self.valor = rotulo("", negrito=True)
        self.grade.addWidget(self.valor, 2, 1)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Devolver")
        self._ao_trocar_item()

    def _item_escolhido(self):
        escolhido = self.item.currentData()
        return next((i for i in self.venda.itens if i.id == escolhido), None)

    def _ao_trocar_item(self) -> None:
        item = self._item_escolhido()
        if item is None:
            return

        # Aparelho com IMEI é uma unidade só, por definição.
        self.quantidade.setMaximum(item.quantidade)
        self.quantidade.setValue(item.quantidade)
        self.quantidade.setEnabled(not item.serie_id and item.quantidade > 1)
        self._mostrar_valor()

    def _mostrar_valor(self) -> None:
        item = self._item_escolhido()
        if item is None:
            return
        proporcao = self.quantidade.value() / item.quantidade
        self.valor.setText(f"Abate {reais(round(item.subtotal * proporcao))}")

    def validar(self) -> bool:
        if self._item_escolhido() is None:
            return self.reclamar("Escolha o item devolvido.")
        return True

    def salvar(self) -> None:
        item = self._item_escolhido()
        self.descricao_do_item = f"{self.quantidade.value()}x {item.descricao}"
        self.repo.devolver_item_de_venda(item.id, self.quantidade.value())
