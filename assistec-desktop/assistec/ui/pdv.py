"""Balcão de vendas.

A tela é feita para uma mão só e para o leitor de código de barras: o cursor
nasce no campo de busca, cada bipe põe o item no carrinho e o cursor volta para
lá. Nada exige o mouse até a hora de receber.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..configuracao import ConfigLoja
from ..dominio import (
    FormaPagamento,
    ItemVenda,
    Produto,
    SituacaoSerie,
    StatusVenda,
    TipoProduto,
    Venda,
)
from ..formato import reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_loja import DialogoRecebimento, DialogoSerieDaVenda
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Etiqueta,
    botao,
    campo_busca,
    campo_com_rotulo,
    celula,
    celula_numero,
    celula_valor,
    combo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    separador,
    tabela,
)

#: Quantos produtos a busca rápida mostra enquanto o operador digita.
SUGESTOES = 8


class PaginaPDV(QWidget):
    """Venda no balcão: bipa, soma, recebe e imprime."""

    dados_alterados = Signal()

    def __init__(self, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__()
        self.repo = repo
        self.loja = loja
        self.venda: Venda | None = None

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        self.vendedor = combo([("Sem vendedor", "")])
        self.vendedor.currentIndexChanged.connect(self._guardar_vendedor)

        # Botão em vez de lista suspensa: na centésima linha uma lista deixa
        # de servir, e o balcão precisa achar pelo telefone.
        self.cliente_id: int | None = None
        self.cliente = botao("Consumidor")
        self.cliente.setMinimumWidth(180)
        self.cliente.setToolTip("Escolher o cliente da venda (F3)")
        self.cliente.clicked.connect(self._escolher_cliente)

        cancelar = botao("Cancelar venda", perigo=True)
        cancelar.clicked.connect(self._cancelar)
        self.botao_cancelar = cancelar

        raiz.addWidget(
            CabecalhoPagina(
                "Balcão",
                "Bipe o código de barras ou digite o nome. F2 recebe, Esc limpa a busca.",
                [
                    campo_com_rotulo("Vendedor", self.vendedor),
                    campo_com_rotulo("Cliente  (F3)", self.cliente),
                    cancelar,
                ],
            )
        )

        corpo = QHBoxLayout()
        corpo.setSpacing(12)
        raiz.addLayout(corpo, 1)

        corpo.addWidget(self._montar_carrinho(), 3)
        corpo.addWidget(self._montar_totais(), 2)

        self._montar_atalhos()
        self.atualizar()

    # ------------------------------------------------------------- carrinho

    def _montar_carrinho(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(10)

        self.busca = campo_busca("Código de barras, código interno ou nome do produto")
        self.busca.textChanged.connect(self._sugerir)
        self.busca.returnPressed.connect(self._bipar)
        camada.addWidget(self.busca)

        # A lista de sugestões só existe enquanto há o que sugerir: parada na
        # tela o tempo todo, roubaria a altura do carrinho.
        self.sugestoes = QListWidget()
        self.sugestoes.setMaximumHeight(190)
        self.sugestoes.itemActivated.connect(self._escolher_sugestao)
        self.sugestoes.itemDoubleClicked.connect(self._escolher_sugestao)
        self.sugestoes.hide()
        camada.addWidget(self.sugestoes)

        self.cartao = Cartao("Carrinho")
        self.grade = tabela(["Produto", "Qtd.", "Unitário", "Subtotal"], estica=0, ordenavel=False)
        self.grade.itemDoubleClicked.connect(self._remover_linha)
        self.grade.setToolTip("Dê dois cliques em um item para tirá-lo do carrinho.")
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Carrinho vazio",
            "Passe o produto no leitor ou digite o nome e aperte Enter.",
        )
        self.cartao.adicionar(self.vazio)

        remover = botao("Tirar item do carrinho", perigo=True)
        remover.clicked.connect(self._remover_selecionado)
        linha = QHBoxLayout()
        linha.addStretch(1)
        linha.addWidget(remover)
        self.cartao.adicionar(linha)

        camada.addWidget(self.cartao, 1)
        return caixa

    def _montar_totais(self) -> QWidget:
        # O cartão fica no alto: sem a folga embaixo, o layout distribuiria a
        # altura sobrando entre as linhas e o total nadaria no meio do vazio.
        caixa = QWidget()
        coluna = QVBoxLayout(caixa)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(0)

        cartao = Cartao("Total")

        self.total = rotulo("R$ 0,00", "ValorMetrica")
        self.total.setAlignment(Qt.AlignmentFlag.AlignRight)
        cartao.adicionar(self.total)

        self.detalhe = rotulo("Nenhum item", "Suave")
        self.detalhe.setAlignment(Qt.AlignmentFlag.AlignRight)
        cartao.adicionar(self.detalhe)
        cartao.adicionar(separador())

        self.desconto = combo(
            [("Sem desconto", 0)] + [(f"{p}% de desconto", p) for p in (5, 10, 15, 20)]
        )
        self.desconto.currentIndexChanged.connect(self._aplicar_desconto)
        cartao.adicionar(campo_com_rotulo("Desconto", self.desconto))

        self.linha_desconto = rotulo("", "Suave")
        self.linha_desconto.setAlignment(Qt.AlignmentFlag.AlignRight)
        cartao.adicionar(self.linha_desconto)
        cartao.adicionar(separador())

        self.receber = botao("Receber  (F2)", principal=True)
        self.receber.setMinimumHeight(46)
        self.receber.clicked.connect(self._receber)
        cartao.adicionar(self.receber)

        self.aviso_caixa = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.aviso_caixa)

        cartao.adicionar(separador())
        cartao.adicionar(rotulo("ÚLTIMA VENDA", "Secao"))
        self.ultima = rotulo("Nenhuma venda hoje.", "Suave", quebra=True)
        cartao.adicionar(self.ultima)

        self.reimprimir = botao("Imprimir cupom da última venda")
        self.reimprimir.clicked.connect(self._reimprimir)
        cartao.adicionar(self.reimprimir)

        coluna.addWidget(cartao)
        coluna.addStretch(1)
        return caixa

    def _montar_atalhos(self) -> None:
        QShortcut(QKeySequence("F2"), self, self._receber)
        QShortcut(QKeySequence("F3"), self, self._escolher_cliente)
        QShortcut(QKeySequence("Esc"), self, self._limpar_busca)

    # ------------------------------------------------------------- sugestões

    def _sugerir(self, texto: str) -> None:
        termo = texto.strip()
        self.sugestoes.clear()

        if len(termo) < 2:
            self.sugestoes.hide()
            return

        encontrados = [
            p
            for p in self.repo.listar_produtos(busca=termo, incluir_inativos=False)
            if p.tipo is TipoProduto.SERVICO or p.quantidade > 0
        ][:SUGESTOES]

        if not encontrados:
            self.sugestoes.hide()
            return

        for produto in encontrados:
            item = QListWidgetItem(self._descricao_da_sugestao(produto))
            item.setData(Qt.ItemDataRole.UserRole, produto.id)
            self.sugestoes.addItem(item)

        self.sugestoes.setCurrentRow(0)
        self.sugestoes.show()

    @staticmethod
    def _descricao_da_sugestao(produto: Produto) -> str:
        saldo = (
            "serviço" if produto.tipo is TipoProduto.SERVICO else f"{produto.quantidade} em estoque"
        )
        return f"{produto.descricao_curta}   ·   {reais(produto.preco)}   ·   {saldo}"

    def _escolher_sugestao(self, item: QListWidgetItem) -> None:
        self._acrescentar(int(item.data(Qt.ItemDataRole.UserRole)))
        self._limpar_busca()

    def _limpar_busca(self) -> None:
        self.busca.clear()
        self.sugestoes.hide()
        self.busca.setFocus()

    # ---------------------------------------------------------------- venda

    def _venda_em_curso(self) -> Venda:
        """Abre o rascunho só quando o primeiro item chega.

        Assim entrar na tela e sair não deixa venda vazia no histórico.
        """
        if self.venda is None:
            venda_id = self.repo.abrir_venda(
                vendedor=self.vendedor.currentData() or "", cliente_id=self.cliente_id
            )
            self.venda = self.repo.obter_venda(venda_id)
        return self.venda

    def retomar(self, venda_id: int) -> bool:
        """Traz para o balcão uma venda já aberta — o orçamento aprovado.

        Devolve ``False`` quando há carrinho em curso e o operador não quis
        largá-lo: trocar sem perguntar deixaria uma venda aberta com estoque já
        baixado e ninguém para fechá-la.
        """
        venda = self.repo.obter_venda(venda_id)
        if venda is None or venda.status is not StatusVenda.ABERTA:
            return False

        if self.venda is not None and self.venda.id != venda_id and self.venda.itens:
            resposta = QMessageBox.question(
                self,
                "Há um carrinho em curso",
                f"O balcão está com {self.venda.identificacao} em atendimento.\n\n"
                f"Guardar esse carrinho como está e abrir a {venda.identificacao}? "
                "Nada é perdido: a venda guardada continua aberta na lista de vendas.",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return False

        self.venda = venda
        self.cliente_id = venda.cliente_id
        self.atualizar()
        return True

    def _bipar(self) -> None:
        """Enter no campo de busca: código exato entra direto; senão, sugestão."""
        termo = self.busca.text().strip()
        if not termo:
            return

        produto = self.repo.produto_por_codigo(termo)
        if produto is not None:
            self._acrescentar(produto.id)
            self._limpar_busca()
            return

        if self.sugestoes.isVisible() and self.sugestoes.currentItem() is not None:
            self._escolher_sugestao(self.sugestoes.currentItem())
            return

        QMessageBox.information(
            self,
            "Produto não encontrado",
            f"Nada no cadastro corresponde a “{termo}”.\n\n"
            "Confira o código ou cadastre o produto em Produtos.",
        )

    def _acrescentar(self, produto_id: int) -> None:
        produto = self.repo.obter_produto(produto_id)
        if produto is None:
            return

        if produto.tipo.controla_estoque and produto.quantidade <= 0:
            QMessageBox.warning(
                self,
                "Sem estoque",
                f"{produto.nome} está com saldo zero.\n\nDê entrada em Compras antes de vender.",
            )
            return

        item = ItemVenda(venda_id=0, produto_id=produto.id, quantidade=1)

        if produto.controla_serie:
            # Aparelho sai por IMEI: é preciso dizer qual unidade está saindo.
            disponiveis = self.repo.listar_series(produto.id, SituacaoSerie.ESTOQUE)
            if not disponiveis:
                QMessageBox.warning(
                    self,
                    "Sem aparelho em estoque",
                    f"Não há nenhuma unidade de {produto.nome} disponível.",
                )
                return

            escolha = DialogoSerieDaVenda(self, disponiveis, produto)
            if escolha.exec() != QDialog.DialogCode.Accepted:
                return
            item.serie_id = escolha.serie_id

        venda = self._venda_em_curso()
        item.venda_id = venda.id

        # O mesmo produto bipado de novo vira quantidade, não linha repetida.
        if not produto.controla_serie:
            existente = next(
                (i for i in venda.itens if i.produto_id == produto.id and not i.serie_id), None
            )
            if existente is not None:
                self.repo.remover_item_de_venda(existente.id)
                item.quantidade = existente.quantidade + 1
                item.valor_unitario = existente.valor_unitario

                atual = self.repo.obter_produto(produto.id)
                if atual.tipo.controla_estoque and atual.quantidade < item.quantidade:
                    # A remoção devolveu o saldo; repõe a linha como estava.
                    self.repo.adicionar_item_de_venda(
                        ItemVenda(
                            venda_id=venda.id,
                            produto_id=produto.id,
                            quantidade=existente.quantidade,
                            valor_unitario=existente.valor_unitario,
                        )
                    )
                    QMessageBox.warning(
                        self,
                        "Sem estoque",
                        f"Só há {atual.quantidade + existente.quantidade} unidade(s) de "
                        f"{produto.nome} em estoque.",
                    )
                    self.atualizar()
                    return

        try:
            self.repo.adicionar_item_de_venda(item)
        except ValueError as erro:
            QMessageBox.warning(self, "Item não incluído", str(erro))

        self.atualizar()

    def _remover_linha(self, item) -> None:
        dado = self.grade.item(item.row(), 0).data(Qt.ItemDataRole.UserRole)
        if dado is not None:
            self.repo.remover_item_de_venda(int(dado))
            self.atualizar()

    def _remover_selecionado(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            QMessageBox.information(
                self, "Nenhum item escolhido", "Selecione a linha que quer tirar do carrinho."
            )
            return
        self._remover_linha(self.grade.item(linha, 0))

    def _aplicar_desconto(self) -> None:
        if self.venda is None:
            return
        percentual = int(self.desconto.currentData() or 0)
        self.venda.desconto = round(self.venda.total_bruto * percentual / 100)
        self.repo.salvar_venda(self.venda)
        self.atualizar()

    def _guardar_vendedor(self) -> None:
        if self.venda is not None:
            self.venda.vendedor = self.vendedor.currentData() or ""
            self.repo.salvar_venda(self.venda)

    def _escolher_cliente(self) -> None:
        """Busca por nome, telefone ou documento, com cadastro rápido junto."""
        from .dialogos_importacao import DialogoBuscaDeCliente

        dialogo = DialogoBuscaDeCliente(self, self.repo)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        self.cliente_id = dialogo.cliente_id
        self._guardar_cliente()
        self._oferecer_ligar_a_ordem()
        self.atualizar()

    def _oferecer_ligar_a_ordem(self) -> None:
        """Se o cliente tem uma OS pronta, pergunta se a venda é do mesmo atendimento.

        Ligar as duas faz a ordem mostrar o que ele levou junto — e o histórico
        do cliente parar de contar duas visitas onde houve uma.
        """
        if self.cliente_id is None or self.venda is None:
            return

        abertas = [o for o in self.repo.ordens_do_cliente(self.cliente_id) if o.status.aberto]
        if not abertas:
            return

        ordem = abertas[0]
        resposta = QMessageBox.question(
            self,
            "Junto com o serviço?",
            f"{ordem.cliente_nome} tem a {ordem.identificacao} em aberto "
            f"({ordem.status.rotulo.lower()}).\n\n"
            "Ligar esta venda a ela? A ordem passa a mostrar o que ele levou junto.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.ligar_venda_a_ordem(self.venda.id, ordem.id)

    def _guardar_cliente(self) -> None:
        if self.venda is not None:
            self.venda.cliente_id = self.cliente_id
            self.repo.salvar_venda(self.venda)

    def _cancelar(self) -> None:
        if self.venda is None or not self.venda.itens:
            self._limpar_busca()
            return

        resposta = QMessageBox.question(
            self,
            "Cancelar venda",
            "Descartar o carrinho? Os produtos voltam para o estoque.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.repo.cancelar_venda(self.venda.id, "descartada no balcão")
        self.venda = None
        self.dados_alterados.emit()
        self.atualizar()

    def _receber(self) -> None:
        if self.venda is None or not self.venda.itens:
            QMessageBox.information(
                self, "Carrinho vazio", "Inclua ao menos um produto antes de receber."
            )
            return

        if self.repo.caixa_aberto() is None:
            resposta = QMessageBox.question(
                self,
                "Caixa fechado",
                "O caixa do dia não está aberto — a venda não entraria na conferência "
                "da gaveta.\n\nAbrir o caixa agora, sem fundo de troco?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return
            self.repo.abrir_caixa(por=self.vendedor.currentData() or "")

        dialogo = DialogoRecebimento(self, self.repo, self.venda)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            self.atualizar()
            return

        self.repo.concluir_venda(self.venda.id)
        concluida = self.venda.id
        self.venda = None

        # O próximo atendimento é de outra pessoa.
        self.cliente_id = None

        self.dados_alterados.emit()
        self.atualizar()
        self._imprimir(concluida)

    # ------------------------------------------------------------- impressão

    def _imprimir(self, venda_id: int) -> None:
        from .impressao import imprimir_cupom

        imprimir_cupom(self, self.repo, venda_id, self.loja)

    def _reimprimir(self) -> None:
        ultima = self._ultima_venda()
        if ultima is None:
            QMessageBox.information(
                self, "Nada para imprimir", "Nenhuma venda foi concluída ainda."
            )
            return
        self._imprimir(ultima.id)

    def _ultima_venda(self) -> Venda | None:
        concluidas = self.repo.listar_vendas(status=StatusVenda.CONCLUIDA)
        return concluidas[0] if concluidas else None

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        self._recarregar_pessoas()

        if self.venda is not None:
            self.venda = self.repo.obter_venda(self.venda.id)
            if self.venda is not None and self.venda.status is not StatusVenda.ABERTA:
                self.venda = None

        itens = self.venda.itens if self.venda else []

        with preenchendo(self.grade):
            self.grade.setRowCount(len(itens))
            for linha, item in enumerate(itens):
                primeira = celula(item.descricao, negrito=True)
                primeira.setData(Qt.ItemDataRole.UserRole, item.id)
                self.grade.setItem(linha, 0, primeira)
                self.grade.setItem(linha, 1, celula_numero(item.quantidade))
                self.grade.setItem(linha, 2, celula_valor(item.valor_unitario))
                self.grade.setItem(linha, 3, celula_valor(item.subtotal, negrito=True))

        self.grade.setVisible(bool(itens))
        self.vazio.setVisible(not itens)

        total = self.venda.total if self.venda else 0
        self.total.setText(reais(total))
        unidades = sum(i.quantidade for i in itens)
        self.detalhe.setText(
            f"{len(itens)} produto(s) · {unidades} unidade(s)" if itens else "Nenhum item"
        )

        desconto = self.venda.desconto if self.venda else 0
        self.linha_desconto.setText(f"− {reais(desconto)} de desconto" if desconto else "")
        self.linha_desconto.setVisible(bool(desconto))

        self.receber.setEnabled(bool(itens))
        self.botao_cancelar.setEnabled(bool(itens))

        caixa = self.repo.caixa_aberto()
        self.aviso_caixa.setText(
            "" if caixa else "O caixa está fechado. Ao receber, o sistema oferece abrir."
        )

        ultima = self._ultima_venda()
        self.ultima.setText(
            f"{ultima.identificacao} · {reais(ultima.total)} · {ultima.cliente_nome}"
            if ultima
            else "Nenhuma venda concluída ainda."
        )
        self.reimprimir.setEnabled(ultima is not None)

        self.busca.setFocus()

    def _recarregar_pessoas(self) -> None:
        """Os vendedores mudam em Configurações; o balcão acompanha."""
        escolhido = self.vendedor.currentData()
        self.vendedor.blockSignals(True)
        self.vendedor.clear()
        self.vendedor.addItem("Sem vendedor", "")
        for nome in self.loja.vendedores:
            self.vendedor.addItem(nome, nome)
        posicao = self.vendedor.findData(escolhido)
        self.vendedor.setCurrentIndex(max(0, posicao))
        self.vendedor.blockSignals(False)

        # O botão do cliente mostra quem está na venda.
        cliente = self.repo.obter_cliente(self.cliente_id) if self.cliente_id else None
        if cliente is None:
            self.cliente_id = None
            self.cliente.setText("Consumidor")
        else:
            self.cliente.setText(cliente.nome)


class ResumoDoRecebimento(QWidget):
    """Linha que mostra quanto falta receber enquanto as formas são somadas."""

    def __init__(self) -> None:
        super().__init__()
        camada = QHBoxLayout(self)
        camada.setContentsMargins(0, 0, 0, 0)

        self.etiqueta = Etiqueta("Falta receber", tema.ALERTA_FUNDO, tema.ALERTA)
        camada.addWidget(self.etiqueta)
        camada.addStretch(1)

        self.valor = rotulo("R$ 0,00", negrito=True)
        camada.addWidget(self.valor)

    def atualizar(self, falta: int, troco: int) -> None:
        self.valor.setText(reais(falta if falta else troco))
        if falta > 0:
            self.etiqueta.aplicar("Falta receber", tema.ALERTA_FUNDO, tema.ALERTA)
        elif troco > 0:
            self.etiqueta.aplicar("Troco", tema.MARCA_FUNDO, tema.MARCA)
        else:
            self.etiqueta.aplicar("Recebido por completo", tema.OK_FUNDO, tema.OK)


__all__ = ["FormaPagamento", "PaginaPDV", "ResumoDoRecebimento"]
