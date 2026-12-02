"""Produtos da loja: peças, acessórios, aparelhos e serviços.

Um cadastro só para tudo que entra em uma venda ou em uma ordem. Aparelho tem
uma aba própria porque ele não é contado por saldo, e sim unidade a unidade,
pelo IMEI.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import configuracao, fiscal
from ..dominio import SituacaoSerie, TipoProduto
from ..formato import data_hora, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos import DialogoMovimento, DialogoProduto
from .dialogos_loja import DialogoSerie
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    alinhar_pela_base,
    botao,
    campo_busca,
    celula,
    celula_data,
    celula_numero,
    celula_valor,
    combo,
    mensagem_vazia,
    preenchendo,
    selecionar_por_dado,
    tabela,
)

#: Nome da cor de cada tipo e de cada situação; o valor sai do tema em uso.
CORES_TIPO = {
    TipoProduto.PECA: "TINTA_SUAVE",
    TipoProduto.ACESSORIO: "MARCA",
    TipoProduto.APARELHO: "OK",
    TipoProduto.SERVICO: "ALERTA",
}

CORES_SITUACAO = {
    SituacaoSerie.ESTOQUE: "OK",
    SituacaoSerie.VENDIDO: "TINTA_SUAVE",
    SituacaoSerie.DEFEITO: "PERIGO",
    SituacaoSerie.DEVOLVIDO: "ALERTA",
}


class PaginaEstoque(QWidget):
    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        novo = botao("Novo produto", principal=True)
        novo.clicked.connect(self._novo_produto)
        raiz.addWidget(
            CabecalhoPagina(
                "Produtos",
                "Peças, acessórios, aparelhos e serviços. O que sai numa venda ou numa OS "
                "dá baixa aqui sozinho.",
                [novo],
            )
        )

        # ------------------------------------------------------- indicadores
        self.metricas = {
            "itens": Metrica("Itens cadastrados", "0"),
            "repor": Metrica("No mínimo ou zerados", "0", "precisam de reposição"),
            "custo": Metrica("Valor em custo", "R$ 0,00", "dinheiro parado no estoque"),
            "margem": Metrica("Lucro potencial", "R$ 0,00", "se tudo for vendido"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        raiz.addLayout(grade)

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_catalogo(), "Catálogo")
        self.abas.addTab(self._aba_aparelhos(), "Aparelhos por IMEI")
        raiz.addWidget(self.abas, 1)

    # -------------------------------------------------------------- catálogo

    def _aba_catalogo(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(10)

        filtros = QHBoxLayout()
        self.busca = campo_busca("Nome, código, código de barras, marca ou categoria…")
        self.busca.textChanged.connect(self.atualizar)
        filtros.addWidget(self.busca)

        self.filtro_tipo = combo([("Todos os tipos", None)] + [(t.rotulo, t) for t in TipoProduto])
        self.filtro_tipo.currentIndexChanged.connect(self.atualizar)
        filtros.addWidget(self.filtro_tipo)

        self.so_repor = QCheckBox("Mostrar apenas o que precisa repor")
        self.so_repor.stateChanged.connect(self.atualizar)
        filtros.addWidget(self.so_repor)

        # Descobrir que falta o NCM de uma peça com o cliente esperando a nota
        # é o pior momento possível. Aqui a lista sai pronta.
        self.so_sem_fiscal = QCheckBox("Só os que ainda não podem ir para uma nota")
        self.so_sem_fiscal.stateChanged.connect(self.atualizar)
        filtros.addWidget(self.so_sem_fiscal)

        filtros.addStretch(1)
        camada.addLayout(alinhar_pela_base(filtros))

        colunas = QHBoxLayout()
        colunas.setSpacing(12)
        camada.addLayout(colunas, 1)

        acoes = QWidget()
        camada_acoes = QHBoxLayout(acoes)
        camada_acoes.setContentsMargins(0, 0, 0, 0)
        camada_acoes.setSpacing(6)

        movimentar = botao("Movimentar")
        movimentar.clicked.connect(self._movimentar)
        editar = botao("Editar")
        editar.clicked.connect(self._editar_produto)
        excluir = botao("Excluir", perigo=True)
        excluir.clicked.connect(self._excluir_produto)
        for controle in (movimentar, editar, excluir):
            camada_acoes.addWidget(controle)

        self.cartao_produtos = Cartao("Catálogo", acoes)
        self.grade = tabela(
            ["Produto", "Tipo", "Categoria", "Estoque", "Custo", "Venda", "Margem", "Nota"],
            estica=0,
            ordenar_por=(0, Qt.SortOrder.AscendingOrder),
        )
        self.grade.doubleClicked.connect(self._editar_produto)
        self.cartao_produtos.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nada cadastrado",
            "Cadastre as peças do reparo e os acessórios que a loja vende.",
        )
        self.vazio.setVisible(False)
        self.cartao_produtos.adicionar(self.vazio)

        self.cartao_movimentos = Cartao("Últimas movimentações")
        # Já vem do banco em ordem cronológica inversa.
        self.grade_movimentos = tabela(
            ["Quando", "Produto", "Motivo", "Qtd."], estica=2, ordenavel=False
        )
        self.cartao_movimentos.adicionar(self.grade_movimentos)

        colunas.addWidget(self.cartao_produtos, 3)
        colunas.addWidget(self.cartao_movimentos, 2)
        return caixa

    # -------------------------------------------------------- IMEI e séries

    def _aba_aparelhos(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 12, 0, 0)
        camada.setSpacing(10)

        filtros = QHBoxLayout()
        self.busca_serie = campo_busca("IMEI, número de série ou modelo…")
        self.busca_serie.textChanged.connect(self._preencher_series)
        filtros.addWidget(self.busca_serie)

        self.filtro_situacao = combo(
            [("Todas as situações", None)] + [(s.rotulo, s) for s in SituacaoSerie]
        )
        self.filtro_situacao.setCurrentIndex(1)  # em estoque é o que se procura
        self.filtro_situacao.currentIndexChanged.connect(self._preencher_series)
        filtros.addWidget(self.filtro_situacao)
        filtros.addStretch(1)
        camada.addLayout(filtros)

        acoes = QWidget()
        camada_acoes = QHBoxLayout(acoes)
        camada_acoes.setContentsMargins(0, 0, 0, 0)
        camada_acoes.setSpacing(6)

        novo = botao("Cadastrar IMEI")
        novo.clicked.connect(self._novo_imei)
        camada_acoes.addWidget(novo)

        defeito = botao("Marcar com defeito")
        defeito.clicked.connect(self._marcar_defeito)
        camada_acoes.addWidget(defeito)

        voltar = botao("Devolver ao estoque")
        voltar.clicked.connect(self._voltar_ao_estoque)
        camada_acoes.addWidget(voltar)

        remover = botao("Excluir", perigo=True)
        remover.clicked.connect(self._remover_serie)
        camada_acoes.addWidget(remover)

        cartao = Cartao("Aparelhos identificados", acoes)
        self.grade_series = tabela(
            ["IMEI / série", "Modelo", "Situação", "Custo", "Entrada", "Observação"],
            estica=1,
            ordenar_por=(4, Qt.SortOrder.DescendingOrder),
        )
        cartao.adicionar(self.grade_series)

        self.vazio_series = mensagem_vazia(
            "Nenhum aparelho identificado",
            "Marque um produto como “Aparelho” com controle por IMEI e dê entrada em Compras.",
        )
        cartao.adicionar(self.vazio_series)

        camada.addWidget(cartao, 1)
        return caixa

    # ----------------------------------------------------------------- ações

    def _produto_selecionado(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        if item is None:
            return None
        return self.repo.obter_produto(int(item.data(Qt.ItemDataRole.UserRole)))

    def _novo_produto(self) -> None:
        if DialogoProduto(self, self.repo).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _editar_produto(self) -> None:
        produto = self._produto_selecionado()
        if produto is None:
            return
        if DialogoProduto(self, self.repo, produto).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _movimentar(self) -> None:
        produto = self._produto_selecionado()
        if produto is None:
            QMessageBox.information(self, "Escolha o produto", "Selecione o produto na lista.")
            return

        if produto.controla_serie:
            QMessageBox.information(
                self,
                "Aparelho controlado por IMEI",
                "O saldo deste produto vem das unidades cadastradas.\n\n"
                "Use a aba “Aparelhos por IMEI” para acrescentar ou baixar uma unidade.",
            )
            return

        if not produto.tipo.controla_estoque:
            QMessageBox.information(
                self,
                "Serviço não tem estoque",
                f"{produto.nome} é um serviço: pode ser vendido quantas vezes for preciso.",
            )
            return

        if DialogoMovimento(self, self.repo, produto).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _excluir_produto(self) -> None:
        produto = self._produto_selecionado()
        if produto is None:
            return

        usada = self.repo.conexao.execute(
            "SELECT COUNT(*) FROM itens_os WHERE produto_id=?", (produto.id,)
        ).fetchone()[0]
        vendida = self.repo.produto_foi_vendido(produto.id)

        if usada or vendida:
            QMessageBox.information(
                self,
                "Produto com histórico",
                f"{produto.nome} aparece em {usada} ordem(ns) e {vendida} venda(s).\n\n"
                "Nada já lançado é excluído, para preservar o histórico. Se o produto saiu "
                "de linha, desmarque “Ativo” na edição: ele some das buscas do balcão.",
            )
            return

        resposta = QMessageBox.question(
            self, "Excluir produto", f"Excluir {produto.nome} do cadastro?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_produto(produto.id)
            self.atualizar()

    # ------------------------------------------------------------ ações IMEI

    def _serie_selecionada(self):
        linha = self.grade_series.currentRow()
        if linha < 0:
            return None
        item = self.grade_series.item(linha, 0)
        return self.repo.obter_serie(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _novo_imei(self) -> None:
        aparelhos = [p for p in self.repo.listar_produtos() if p.controla_serie]
        if not aparelhos:
            QMessageBox.information(
                self,
                "Nenhum produto por IMEI",
                "Cadastre um produto do tipo “Aparelho” marcando “Controlar por IMEI”.",
            )
            return

        produto = self._produto_selecionado()
        if produto is None or not produto.controla_serie:
            produto = aparelhos[0]

        if DialogoSerie(self, self.repo, produto).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _marcar_defeito(self) -> None:
        serie = self._serie_selecionada()
        if serie is None:
            QMessageBox.information(
                self, "Nenhum aparelho escolhido", "Selecione o aparelho na lista."
            )
            return

        resposta = QMessageBox.question(
            self,
            "Marcar com defeito",
            f"Tirar o IMEI {serie.serie} do estoque vendável?\n\n"
            "Ele deixa de aparecer no balcão e some do saldo do modelo.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.mudar_situacao_da_serie(serie.id, SituacaoSerie.DEFEITO)
            self.atualizar()

    def _voltar_ao_estoque(self) -> None:
        serie = self._serie_selecionada()
        if serie is None:
            QMessageBox.information(
                self, "Nenhum aparelho escolhido", "Selecione o aparelho na lista."
            )
            return

        if serie.situacao is SituacaoSerie.ESTOQUE:
            QMessageBox.information(
                self, "Já está em estoque", f"O IMEI {serie.serie} já está disponível."
            )
            return

        self.repo.mudar_situacao_da_serie(serie.id, SituacaoSerie.ESTOQUE)
        self.atualizar()

    def _remover_serie(self) -> None:
        serie = self._serie_selecionada()
        if serie is None:
            QMessageBox.information(
                self, "Nenhum aparelho escolhido", "Selecione o aparelho na lista."
            )
            return

        if serie.situacao is SituacaoSerie.VENDIDO:
            QMessageBox.information(
                self,
                "Aparelho vendido",
                "Este aparelho já saiu em uma venda. Excluir o IMEI apagaria a prova de "
                "qual unidade o cliente levou.",
            )
            return

        resposta = QMessageBox.question(
            self, "Excluir IMEI", f"Excluir o IMEI {serie.serie} do cadastro?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_serie(serie.id)
            self.atualizar()

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        todos = self.repo.listar_produtos()
        repor = [p for p in todos if p.precisa_repor]
        valores = self.repo.valor_do_estoque()

        self.metricas["itens"].atualizar(
            str(len(todos)), f"{valores['unidades']} unidade(s) na prateleira"
        )
        self.metricas["repor"].atualizar(
            str(len(repor)),
            "precisam de reposição",
            tema.ALERTA if repor else tema.OK,
        )
        self.metricas["custo"].atualizar(reais(valores["custo"]), "dinheiro parado no estoque")
        self.metricas["margem"].atualizar(
            reais(valores["lucro_potencial"]), "se tudo for vendido", tema.OK
        )

        escolhido = None
        if self.grade.currentRow() >= 0:
            item = self.grade.item(self.grade.currentRow(), 0)
            escolhido = item.data(Qt.ItemDataRole.UserRole) if item else None

        produtos = self.repo.listar_produtos(
            self.busca.text(),
            self.so_repor.isChecked(),
            tipo=self.filtro_tipo.currentData(),
        )

        regime = configuracao.carregar(self.repo).regime
        if self.so_sem_fiscal.isChecked():
            produtos = [p for p in produtos if fiscal.pendencias_do_produto(p, regime)]

        with preenchendo(self.grade):
            self.grade.setRowCount(len(produtos))
            for linha, produto in enumerate(produtos):
                nome = celula(
                    produto.descricao_curta,
                    negrito=True,
                    dado=produto.id,
                    cor=None if produto.ativo else tema.TINTA_FRACA,
                )
                partes = [produto.codigo]
                if produto.codigo_barras:
                    partes.append(f"barras {produto.codigo_barras}")
                if produto.fornecedor:
                    partes.append(produto.fornecedor)
                if not produto.ativo:
                    partes.append("fora de linha")
                nome.setToolTip(" · ".join(partes))
                self.grade.setItem(linha, 0, nome)

                self.grade.setItem(
                    linha,
                    1,
                    celula(produto.tipo.rotulo, cor=tema.cor(CORES_TIPO[produto.tipo])),
                )
                self.grade.setItem(linha, 2, celula(produto.categoria or "—", cor=tema.TINTA_SUAVE))

                if not produto.tipo.controla_estoque:
                    cor, texto = tema.TINTA_FRACA, "—"
                elif produto.precisa_repor:
                    cor = tema.PERIGO if produto.quantidade == 0 else tema.ALERTA
                    texto = f"{produto.quantidade}  (mín. {produto.estoque_minimo})"
                else:
                    cor = tema.TINTA
                    texto = f"{produto.quantidade}"

                self.grade.setItem(linha, 3, celula_numero(produto.quantidade, texto, cor, True))
                faltas = fiscal.pendencias_do_produto(produto, regime)
                self.grade.setItem(
                    linha,
                    7,
                    celula(
                        "falta dado" if faltas else "pronta",
                        cor=tema.ALERTA if faltas else tema.OK,
                        dica=(
                            "Para emitir nota falta:\n· " + "\n· ".join(faltas)
                            if faltas
                            else "Todos os campos que a nota exige estão preenchidos."
                        ),
                    ),
                )

                self.grade.setItem(linha, 4, celula_valor(produto.custo, tema.TINTA_SUAVE))
                self.grade.setItem(linha, 5, celula_valor(produto.preco, negrito=True))
                self.grade.setItem(
                    linha,
                    6,
                    celula_numero(
                        round(produto.margem_percentual * 10),
                        f"{produto.margem_percentual}%".replace(".", ","),
                        tema.OK if produto.margem > 0 else tema.PERIGO,
                    ),
                )

        self.grade.setVisible(bool(produtos))
        self.vazio.setVisible(not produtos)

        # Mantém a linha escolhida quando ela sobrevive ao filtro; senão, a
        # primeira, para que os botões de ação sempre tenham um alvo.
        if produtos:
            perdida = escolhido is None or selecionar_por_dado(self.grade, escolhido) < 0
            if perdida:
                self.grade.selectRow(0)

        self._preencher_movimentos()
        self._preencher_series()

    def _preencher_movimentos(self) -> None:
        movimentos = self.repo.listar_movimentos(limite=25)

        with preenchendo(self.grade_movimentos):
            self.grade_movimentos.setRowCount(len(movimentos))
            for linha, movimento in enumerate(movimentos):
                self.grade_movimentos.setItem(
                    linha,
                    0,
                    celula_data(movimento["em"], data_hora(movimento["em"]), tema.TINTA_SUAVE),
                )
                self.grade_movimentos.setItem(
                    linha, 1, celula(movimento["produto_nome"], negrito=True)
                )
                self.grade_movimentos.setItem(
                    linha, 2, celula(movimento["motivo"], cor=tema.TINTA_SUAVE)
                )

                tipo = movimento["tipo"].value
                sinal = {"ENTRADA": "+", "SAIDA": "−", "AJUSTE": "="}[tipo]
                cor = {"ENTRADA": tema.OK, "SAIDA": tema.ALERTA, "AJUSTE": tema.TINTA_SUAVE}[tipo]
                self.grade_movimentos.setItem(
                    linha,
                    3,
                    celula_numero(
                        movimento["quantidade"],
                        f"{sinal} {movimento['quantidade']}",
                        cor,
                        negrito=True,
                    ),
                )

    def _preencher_series(self) -> None:
        series = self.repo.listar_series(
            situacao=self.filtro_situacao.currentData(), busca=self.busca_serie.text()
        )

        with preenchendo(self.grade_series):
            self.grade_series.setRowCount(len(series))
            for linha, serie in enumerate(series):
                numero = celula(serie.serie, negrito=True, dado=serie.id)
                self.grade_series.setItem(linha, 0, numero)
                self.grade_series.setItem(linha, 1, celula(serie.produto_nome))
                self.grade_series.setItem(
                    linha,
                    2,
                    celula(
                        serie.situacao.rotulo,
                        cor=tema.cor(CORES_SITUACAO[serie.situacao]),
                    ),
                )
                self.grade_series.setItem(linha, 3, celula_valor(serie.custo, tema.TINTA_SUAVE))
                self.grade_series.setItem(
                    linha,
                    4,
                    celula_data(serie.entrada_em, data_hora(serie.entrada_em), tema.TINTA_SUAVE),
                )
                self.grade_series.setItem(
                    linha, 5, celula(serie.observacao or "—", cor=tema.TINTA_SUAVE)
                )

        self.grade_series.setVisible(bool(series))
        self.vazio_series.setVisible(not series)
