"""Montagem do orçamento: a linha e a proposta inteira.

O orçamento é editado em memória e gravado de uma vez. Cancelar no meio não
deixa rastro — diferente do balcão, onde cada item já sai do estoque na hora.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QWidget,
)

from ..dominio import ItemOrcamento, Orcamento, Papel, TipoItemOrcamento
from ..formato import centavos, em_reais, reais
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
    rotulo,
)

#: Quanto tempo o preço vale, quando ninguém diz outra coisa. Uma semana é o
#: bastante para o cliente pensar e curto o bastante para o dólar da peça não
#: mudar por baixo do orçamento.
VALIDADE_PADRAO = 7


class DialogoItemDeOrcamento(DialogoBase):
    """Uma linha da proposta: mercadoria do catálogo, item avulso ou serviço."""

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, item: ItemOrcamento | None = None
    ) -> None:
        super().__init__(pai, "Linha do orçamento", 580)
        self.repo = repo
        self.item = item

        self.tipo = combo([(t.rotulo, t) for t in TipoItemOrcamento])
        self.tipo.currentIndexChanged.connect(self._ao_trocar_tipo)

        # "Item avulso" existe porque metade dos orçamentos de assistência cita
        # peça que a loja ainda não tem — não dá para exigir cadastro antes de
        # saber se o cliente vai aprovar.
        produtos = repo.listar_produtos(incluir_inativos=False)
        self.produto = combo(
            [("Item avulso — descrevo abaixo", None)]
            + [(f"{p.codigo} · {p.descricao_curta}", p.id) for p in produtos]
        )
        self.produto.currentIndexChanged.connect(self._ao_escolher_produto)

        self.descricao = QLineEdit()
        self.descricao.setPlaceholderText("O que o cliente vai ler nesta linha")

        self.quantidade = campo_inteiro()
        self.quantidade.setMinimum(1)
        self.quantidade.setValue(1)

        self.valor = campo_dinheiro()
        self.desconto = campo_dinheiro()

        self.adicionar("Tipo", self.tipo, 0, 0)
        self.adicionar("Produto do catálogo", self.produto, 0, 1)
        self.adicionar("Descrição", self.descricao, 1, 0, 2)
        self.adicionar("Quantidade", self.quantidade, 2, 0)
        self.adicionar("Valor unitário", self.valor, 2, 1)
        self.adicionar("Desconto na linha", self.desconto, 3, 0, dica="Abatido só desta linha.")

        self.aviso = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso, 4, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText(
            "Salvar linha" if item else "Acrescentar"
        )

        if item is not None:
            self._preencher(item)
        self._ao_trocar_tipo()
        self.descricao.setFocus()

    def _preencher(self, item: ItemOrcamento) -> None:
        self.tipo.setCurrentIndex(self.tipo.findData(item.tipo))
        if item.produto_id:
            indice = self.produto.findData(item.produto_id)
            if indice >= 0:
                self.produto.setCurrentIndex(indice)
        self.descricao.setText(item.descricao)
        self.quantidade.setValue(max(1, item.quantidade))
        self.valor.setValue(em_reais(item.valor_unitario))
        self.desconto.setValue(em_reais(item.desconto))

    # ----------------------------------------------------------------- ações

    def _e_produto(self) -> bool:
        return self.tipo.currentData() is TipoItemOrcamento.PRODUTO

    def _ao_trocar_tipo(self) -> None:
        """Serviço não sai do catálogo: é trabalho, e trabalho não tem código."""
        self.produto.setVisible(self._e_produto())
        self.produto.parentWidget().setVisible(self._e_produto())
        if not self._e_produto():
            self.produto.setCurrentIndex(0)
        self._atualizar_aviso()

    def _ao_escolher_produto(self) -> None:
        produto_id = self.produto.currentData()
        if not produto_id:
            self._atualizar_aviso()
            return

        produto = self.repo.obter_produto(produto_id)
        if produto is None:
            return

        # O preço e a descrição do catálogo entram como sugestão: o orçamento
        # pode cobrar diferente, e é o valor daqui que vale depois.
        self.descricao.setText(produto.nome)
        if not self.valor.value():
            self.valor.setValue(em_reais(produto.preco))
        self._atualizar_aviso()

    def _atualizar_aviso(self) -> None:
        produto_id = self.produto.currentData() if self._e_produto() else None
        if not produto_id:
            self.aviso.setText(
                "Item avulso não mexe no estoque — nem agora, nem quando o orçamento for aprovado."
                if self._e_produto()
                else "Serviço é mão de obra: entra na comissão do técnico quando "
                "vira ordem de serviço."
            )
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
            return

        produto = self.repo.obter_produto(produto_id)
        if produto is None:
            return

        if produto.quantidade >= self.quantidade.value():
            self.aviso.setText(f"Em estoque: {produto.quantidade} unidade(s).")
            self.aviso.setStyleSheet(f"color: {tema.OK};")
        else:
            self.aviso.setText(
                f"Só há {produto.quantidade} em estoque. O orçamento pode ser "
                "feito assim mesmo — a falta aparece na hora de aprovar."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")

    # -------------------------------------------------------------- gravação

    def validar(self) -> bool:
        if not self.descricao.text().strip():
            return self.reclamar("Escreva o que esta linha oferece ao cliente.")
        if centavos(self.valor.value()) <= 0:
            return self.reclamar(
                "Informe o valor desta linha.\n\n"
                "Linha sem preço deixa o orçamento com um total que não fecha "
                "com o que está escrito."
            )
        if centavos(self.desconto.value()) > centavos(self.valor.value()) * self.quantidade.value():
            return self.reclamar("O desconto desta linha passa do valor dela.")
        return True

    def salvar(self) -> None:
        produto_id = self.produto.currentData() if self._e_produto() else None
        produto = self.repo.obter_produto(produto_id) if produto_id else None

        self.item = ItemOrcamento(
            id=self.item.id if self.item else None,
            orcamento_id=self.item.orcamento_id if self.item else 0,
            tipo=self.tipo.currentData(),
            produto_id=produto_id,
            descricao=self.descricao.text(),
            quantidade=self.quantidade.value(),
            valor_unitario=centavos(self.valor.value()),
            desconto=centavos(self.desconto.value()),
            custo_unitario=produto.custo if produto else 0,
            posicao=self.item.posicao if self.item else 0,
        )


class DialogoOrcamento(DialogoBase):
    """A proposta inteira: para quem, o que entra e até quando vale."""

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, orcamento: Orcamento | None = None
    ) -> None:
        super().__init__(
            pai,
            f"Orçamento {orcamento.identificacao}" if orcamento else "Novo orçamento",
            760,
        )
        self.repo = repo
        self.original = orcamento
        self.itens: list[ItemOrcamento] = list(orcamento.itens) if orcamento else []
        self.orcamento_id: int | None = orcamento.id if orcamento else None

        clientes = repo.listar_clientes()
        self.cliente = combo(
            [("Consumidor — sem cadastro", None)] + [(c.nome, c.id) for c in clientes]
        )
        self.cliente.currentIndexChanged.connect(self._ao_trocar_cliente)

        self.aparelho = combo([("Nenhum aparelho", None)])
        self.aparelho.setToolTip(
            "Sem aparelho o orçamento não vira ordem de serviço: a bancada não teria o que receber."
        )

        vendedores = repo.nomes_por_papel(Papel.VENDEDOR)
        self.vendedor = combo([("Sem vendedor", "")] + [(v, v) for v in vendedores])

        self.validade = campo_data(date.today() + timedelta(days=VALIDADE_PADRAO))
        self.prazo = QLineEdit()
        self.prazo.setPlaceholderText("3 dias úteis após a aprovação")

        self.observacao = QPlainTextEdit()
        self.observacao.setPlaceholderText("O defeito relatado, o que está incluso, o que não está")
        self.observacao.setFixedHeight(60)

        self.adicionar("Cliente", self.cliente, 0, 0)
        self.adicionar("Aparelho", self.aparelho, 0, 1)
        self.adicionar("Vendedor", self.vendedor, 1, 0)
        self.adicionar("Vale até", self.validade, 1, 1, dica="Depois disso o preço deixa de valer.")
        self.adicionar("Prazo de entrega", self.prazo, 2, 0, 2)
        self.adicionar("Observações", self.observacao, 3, 0, 2)

        self.lista = QListWidget()
        self.lista.setMinimumHeight(160)
        self.lista.itemDoubleClicked.connect(self._editar_item)
        self.lista.setToolTip("Dê dois cliques em uma linha para alterá-la.")
        self.grade.addWidget(self.lista, 4, 0, 1, 2)

        acoes = QHBoxLayout()
        acrescentar = botao("Acrescentar linha", principal=True)
        acrescentar.clicked.connect(self._acrescentar_item)
        acoes.addWidget(acrescentar)

        remover = botao("Retirar linha", perigo=True)
        remover.clicked.connect(self._remover_item)
        acoes.addWidget(remover)
        acoes.addStretch(1)

        self.desconto = campo_dinheiro()
        self.desconto.valueChanged.connect(self._recalcular)
        acoes.addWidget(rotulo("Desconto no total"))
        acoes.addWidget(self.desconto)
        self.grade.addLayout(acoes, 5, 0, 1, 2)

        self.resumo = rotulo("", quebra=True)
        self.grade.addWidget(self.resumo, 6, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText(
            "Salvar orçamento" if orcamento else "Criar orçamento"
        )

        if orcamento is not None:
            self._preencher(orcamento)
        self._ao_trocar_cliente()
        if orcamento is not None:
            self.aparelho.setCurrentIndex(max(0, self.aparelho.findData(orcamento.aparelho_id)))

        self._redesenhar()

    def _preencher(self, orcamento: Orcamento) -> None:
        self.cliente.setCurrentIndex(max(0, self.cliente.findData(orcamento.cliente_id)))
        self.vendedor.setCurrentIndex(max(0, self.vendedor.findData(orcamento.vendedor)))
        if orcamento.validade_ate:
            from .widgets import definir_data

            definir_data(self.validade, orcamento.validade_ate)
        self.prazo.setText(orcamento.prazo_entrega)
        self.observacao.setPlainText(orcamento.observacao)
        self.desconto.setValue(em_reais(orcamento.desconto))

    # ----------------------------------------------------------------- ações

    def _ao_trocar_cliente(self) -> None:
        """Os aparelhos oferecidos são os do cliente escolhido, e só."""
        cliente_id = self.cliente.currentData()
        atual = self.aparelho.currentData()

        self.aparelho.blockSignals(True)
        self.aparelho.clear()
        self.aparelho.addItem("Nenhum aparelho", None)
        if cliente_id:
            for aparelho in self.repo.listar_aparelhos(cliente_id):
                self.aparelho.addItem(aparelho.descricao, aparelho.id)
        indice = self.aparelho.findData(atual)
        self.aparelho.setCurrentIndex(max(0, indice))
        self.aparelho.blockSignals(False)

        self.aparelho.setEnabled(bool(cliente_id))

    def _acrescentar_item(self) -> None:
        dialogo = DialogoItemDeOrcamento(self, self.repo)
        if dialogo.exec() != DialogoBase.DialogCode.Accepted or dialogo.item is None:
            return
        self.itens.append(dialogo.item)
        self._redesenhar()

    def _editar_item(self) -> None:
        linha = self.lista.currentRow()
        if linha < 0:
            return

        dialogo = DialogoItemDeOrcamento(self, self.repo, self.itens[linha])
        if dialogo.exec() != DialogoBase.DialogCode.Accepted or dialogo.item is None:
            return
        self.itens[linha] = dialogo.item
        self._redesenhar()

    def _remover_item(self) -> None:
        linha = self.lista.currentRow()
        if linha < 0:
            self.reclamar("Selecione a linha que quer retirar.")
            return
        del self.itens[linha]
        self._redesenhar()

    def _redesenhar(self) -> None:
        escolhida = self.lista.currentRow()
        self.lista.clear()
        for item in self.itens:
            marca = "🔧" if item.tipo is TipoItemOrcamento.SERVICO else "📦"
            self.lista.addItem(
                f"{marca}  {item.quantidade}x {item.descricao} — "
                f"{reais(item.valor_unitario)} cada · {reais(item.subtotal)}"
            )
        if 0 <= escolhida < self.lista.count():
            self.lista.setCurrentRow(escolhida)
        self._recalcular()

    def _recalcular(self) -> None:
        produtos = sum(i.subtotal for i in self.itens if i.tipo is TipoItemOrcamento.PRODUTO)
        servicos = sum(i.subtotal for i in self.itens if i.tipo is TipoItemOrcamento.SERVICO)
        total = max(0, produtos + servicos - centavos(self.desconto.value()))

        partes = []
        if produtos:
            partes.append(f"produtos {reais(produtos)}")
        if servicos:
            partes.append(f"serviços {reais(servicos)}")
        if centavos(self.desconto.value()):
            partes.append(f"desconto {reais(centavos(self.desconto.value()))}")

        detalhe = " · ".join(partes)
        self.resumo.setText(
            f"<b style='font-size:15px;'>Total {reais(total)}</b>"
            + (f"<br><span style='color:{tema.TINTA_SUAVE}'>{detalhe}</span>" if detalhe else "")
        )

    # -------------------------------------------------------------- gravação

    def validar(self) -> bool:
        if not self.itens:
            return self.reclamar(
                "Acrescente ao menos uma linha.\n\nUm orçamento sem linhas não diz preço de nada."
            )

        bruto = sum(i.subtotal for i in self.itens)
        if centavos(self.desconto.value()) > bruto:
            return self.reclamar("O desconto passa do total do orçamento.")

        validade = data_do_campo(self.validade)
        if validade and validade < date.today():
            return self.reclamar(
                "A validade já passou.\n\n"
                "Um orçamento que nasce vencido não pode ser aprovado no balcão."
            )
        return True

    def salvar(self) -> None:
        orcamento = Orcamento(
            id=self.orcamento_id,
            cliente_id=self.cliente.currentData(),
            aparelho_id=self.aparelho.currentData(),
            vendedor=self.vendedor.currentData() or "",
            desconto=centavos(self.desconto.value()),
            validade_ate=data_do_campo(self.validade),
            prazo_entrega=self.prazo.text(),
            observacao=self.observacao.toPlainText(),
        )

        if self.orcamento_id is None:
            orcamento.itens = self.itens
            self.orcamento_id = self.repo.criar_orcamento(orcamento)
            return

        # Numa revisão as linhas são reescritas por inteiro. Sem estoque nem
        # dinheiro envolvidos, trocar tudo é mais seguro do que casar uma a uma.
        self.repo.salvar_orcamento(orcamento)
        for antigo in self.repo.listar_itens_de_orcamento(self.orcamento_id):
            self.repo.remover_item_de_orcamento(antigo.id)
        for posicao, item in enumerate(self.itens, start=1):
            item.id = None
            item.orcamento_id = self.orcamento_id
            item.posicao = posicao
            self.repo.adicionar_item_de_orcamento(item)


__all__ = ["VALIDADE_PADRAO", "DialogoItemDeOrcamento", "DialogoOrcamento"]
