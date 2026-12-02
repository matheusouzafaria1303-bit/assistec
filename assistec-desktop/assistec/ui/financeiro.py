"""Financeiro: entradas de caixa, saldos em aberto e resultado do período."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dominio import ContaAPagar, FormaPagamento
from ..formato import periodo_extenso, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    botao,
    campo_com_rotulo,
    campo_data,
    celula,
    celula_data,
    celula_valor,
    combo,
    data_do_campo,
    definir_data,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)


class DialogoBaixaDaConta(QDialog):
    """Como e quando a conta foi paga — sem isso o fluxo de caixa mente."""

    def __init__(
        self, pai: QWidget | None, conta: ContaAPagar, formas: list[FormaPagamento]
    ) -> None:
        super().__init__(pai)
        self.setWindowTitle("Dar baixa na conta")
        self.setModal(True)
        self.setMinimumWidth(420)

        camada = QVBoxLayout(self)
        camada.setContentsMargins(18, 16, 18, 16)
        camada.setSpacing(12)

        camada.addWidget(rotulo(f"{conta.descricao} — {reais(conta.valor)}", negrito=True))

        self.forma = combo([(f.rotulo, f.codigo) for f in formas if not f.a_prazo])
        self.data = campo_data(date.today())
        camada.addWidget(campo_com_rotulo("Forma de pagamento", self.forma))
        camada.addWidget(campo_com_rotulo("Data do pagamento", self.data))

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.button(QDialogButtonBox.StandardButton.Save).setText("Dar baixa")
        botoes.button(QDialogButtonBox.StandardButton.Save).setObjectName("Principal")
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        camada.addWidget(botoes)

    @property
    def forma_escolhida(self) -> str:
        """O código da forma — é o que fica gravado na conta."""
        return self.forma.currentData() or ""

    @property
    def data_escolhida(self) -> date:
        return data_do_campo(self.data) or date.today()


class PaginaFinanceiro(QWidget):
    abrir_ordem = Signal(int)

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        hoje = date.today()
        self.de = campo_data(hoje.replace(day=1))
        self.ate = campo_data(hoje)
        self.de.dateChanged.connect(self.atualizar)
        self.ate.dateChanged.connect(self.atualizar)

        mes = botao("Mês atual")
        mes.clicked.connect(self._periodo_mes)
        ano = botao("Ano")
        ano.clicked.connect(self._periodo_ano)

        raiz.addWidget(
            CabecalhoPagina(
                "Financeiro",
                "Entradas de caixa, saldos em aberto e resultado do período.",
                [
                    campo_com_rotulo("De", self.de),
                    campo_com_rotulo("Até", self.ate),
                    mes,
                    ano,
                ],
            )
        )

        # ------------------------------------------------------- indicadores
        self.metricas = {
            "recebido": Metrica("Recebido no período", "R$ 0,00"),
            "servicos": Metrica("Serviços entregues", "R$ 0,00"),
            "vendas": Metrica("Vendas no balcão", "R$ 0,00"),
            "lucro": Metrica("Lucro estimado", "R$ 0,00"),
            "receber": Metrica("A receber", "R$ 0,00", "saldo de todas as ordens"),
            "pagar": Metrica("A pagar", "R$ 0,00", "contas em aberto"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        raiz.addLayout(grade)

        # ------------------------------------------------------------ blocos
        colunas = QHBoxLayout()
        colunas.setSpacing(12)
        raiz.addLayout(colunas, 1)

        self.cartao_formas = Cartao("Recebimentos por forma")
        self.area_formas = QVBoxLayout()
        self.area_formas.setSpacing(8)
        self.cartao_formas.adicionar(self.area_formas)
        self.vazio_formas = mensagem_vazia(
            "Nenhum recebimento", "Não há pagamentos registrados neste período."
        )
        self.cartao_formas.adicionar(self.vazio_formas)

        self.cartao_saldos = Cartao("Ordens com saldo em aberto")
        # Maiores dívidas no topo.
        self.grade_saldos = tabela(
            ["OS", "Cliente", "Total", "Pago", "Saldo"],
            estica=1,
            ordenar_por=(4, Qt.SortOrder.DescendingOrder),
        )
        self.grade_saldos.doubleClicked.connect(self._abrir_ordem)
        self.cartao_saldos.adicionar(self.grade_saldos)
        self.vazio_saldos = mensagem_vazia("Nada a receber", "Todas as ordens estão quitadas.")
        self.cartao_saldos.adicionar(self.vazio_saldos)

        colunas.addWidget(self.cartao_formas, 1)
        colunas.addWidget(self.cartao_saldos, 2)

        # ------------------------------------------------------- pagamentos
        self.cartao_pagamentos = Cartao("Entradas do período")
        self.grade_pagamentos = tabela(
            ["Data", "Documento", "Cliente", "Forma", "Observação", "Valor"],
            estica=2,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade_pagamentos.doubleClicked.connect(self._abrir_pagamento)
        self.grade_pagamentos.setMinimumHeight(150)
        self.cartao_pagamentos.adicionar(self.grade_pagamentos)
        self.vazio_pagamentos = mensagem_vazia(
            "Nenhuma entrada",
            "Escolha outro período, receba uma OS ou faça uma venda no Balcão.",
        )
        self.cartao_pagamentos.adicionar(self.vazio_pagamentos)

        # ---------------------------------------------------- contas a pagar
        self.cartao_contas = Cartao("Contas a pagar")

        filtros = QHBoxLayout()
        self.so_abertas = QCheckBox("Mostrar apenas as que ainda não foram pagas")
        self.so_abertas.setChecked(True)
        self.so_abertas.stateChanged.connect(self._preencher_contas)
        filtros.addWidget(self.so_abertas)
        filtros.addStretch(1)

        nova_conta = botao("Nova conta", principal=True)
        nova_conta.clicked.connect(self._nova_conta)
        filtros.addWidget(nova_conta)
        self.cartao_contas.adicionar(filtros)

        self.grade_contas = tabela(
            ["Vencimento", "Descrição", "Categoria", "Fornecedor", "Valor", "Situação"],
            estica=1,
            ordenar_por=(0, Qt.SortOrder.AscendingOrder),
        )
        self.grade_contas.doubleClicked.connect(self._editar_conta)
        self.grade_contas.setMinimumHeight(150)
        self.grade_contas.setToolTip("Dê dois cliques para editar a conta.")
        self.cartao_contas.adicionar(self.grade_contas)

        self.vazio_contas = mensagem_vazia(
            "Nenhuma conta em aberto",
            "Lance aluguel, energia e o que a loja deve aos fornecedores.",
        )
        self.cartao_contas.adicionar(self.vazio_contas)

        acoes_contas = QHBoxLayout()
        self.resumo_contas = rotulo("", "Suave")
        acoes_contas.addWidget(self.resumo_contas)
        acoes_contas.addStretch(1)

        quitar = botao("Dar baixa")
        quitar.clicked.connect(self._quitar_conta)
        acoes_contas.addWidget(quitar)

        reabrir = botao("Desfazer baixa")
        reabrir.clicked.connect(self._reabrir_conta)
        acoes_contas.addWidget(reabrir)

        excluir_conta = botao("Excluir", perigo=True)
        excluir_conta.clicked.connect(self._excluir_conta)
        acoes_contas.addWidget(excluir_conta)
        self.cartao_contas.adicionar(acoes_contas)

        # ------------------------------------------------ vendas fiadas
        self.cartao_fiado = Cartao("Vendas a receber")
        self.cartao_fiado.adicionar(
            rotulo(
                "Vendas concluídas que o cliente ainda não pagou por inteiro — o crediário "
                "do balcão. Receba aqui quando ele voltar.",
                "Suave",
                quebra=True,
            )
        )

        self.grade_fiado = tabela(
            ["Venda", "Data", "Cliente", "Vendedor", "Total", "Pago", "Falta"],
            estica=2,
            ordenar_por=(6, Qt.SortOrder.DescendingOrder),
        )
        self.grade_fiado.doubleClicked.connect(self._receber_venda)
        self.grade_fiado.setToolTip("Dê dois cliques para registrar o recebimento.")
        self.grade_fiado.setMinimumHeight(150)
        self.cartao_fiado.adicionar(self.grade_fiado)

        self.vazio_fiado = mensagem_vazia(
            "Nada fiado", "Todas as vendas do balcão foram recebidas por inteiro."
        )
        self.cartao_fiado.adicionar(self.vazio_fiado)

        acoes_fiado = QHBoxLayout()
        self.resumo_fiado = rotulo("", "Suave")
        acoes_fiado.addWidget(self.resumo_fiado)
        acoes_fiado.addStretch(1)

        receber = botao("Registrar recebimento", principal=True)
        receber.clicked.connect(self._receber_venda)
        acoes_fiado.addWidget(receber)
        self.cartao_fiado.adicionar(acoes_fiado)

        self.abas = QTabWidget()
        self.abas.addTab(self.cartao_pagamentos, "Entradas")
        self.abas.addTab(self.cartao_fiado, "Vendas a receber")
        self.abas.addTab(self.cartao_contas, "Contas a pagar")
        raiz.addWidget(self.abas, 1)

        raiz.addWidget(
            rotulo(
                "O lucro do serviço considera o custo das peças do catálogo usadas nas ordens "
                "entregues; o das vendas, o custo gravado em cada item vendido. As despesas "
                "fixas da loja aparecem em Contas a pagar e não entram nesse lucro.",
                "Fraco",
                quebra=True,
            )
        )

    # -------------------------------------------------------------- período

    def _definir_periodo(self, inicio: date, fim: date) -> None:
        # Só o segundo campo dispara a atualização, para não consultar duas vezes.
        self.de.blockSignals(True)
        definir_data(self.de, inicio)
        self.de.blockSignals(False)
        definir_data(self.ate, fim)

    def _periodo_mes(self) -> None:
        hoje = date.today()
        self._definir_periodo(hoje.replace(day=1), hoje)

    def _periodo_ano(self) -> None:
        hoje = date.today()
        self._definir_periodo(date(hoje.year, 1, 1), hoje)

    # --------------------------------------------------------------- ações

    def _abrir_ordem(self) -> None:
        linha = self.grade_saldos.currentRow()
        if linha < 0:
            return
        item = self.grade_saldos.item(linha, 0)
        if item is not None:
            self.abrir_ordem.emit(int(item.data(Qt.ItemDataRole.UserRole)))

    def _abrir_pagamento(self) -> None:
        linha = self.grade_pagamentos.currentRow()
        if linha < 0:
            return
        item = self.grade_pagamentos.item(linha, 1)
        ordem_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if ordem_id:
            self.abrir_ordem.emit(int(ordem_id))

    # ------------------------------------------------------ vendas a receber

    def _venda_selecionada(self):
        linha = self.grade_fiado.currentRow()
        if linha < 0:
            return None
        item = self.grade_fiado.item(linha, 0)
        return self.repo.obter_venda(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _receber_venda(self) -> None:
        """Recebe o que faltava de uma venda fiada, na forma que o cliente usou."""
        venda = self._venda_selecionada()
        if venda is None:
            QMessageBox.information(
                self, "Nenhuma venda escolhida", "Selecione a venda que o cliente veio pagar."
            )
            return

        from .dialogos_loja import DialogoRecebimento

        dialogo = DialogoRecebimento(self, self.repo, venda)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _preencher_fiado(self) -> None:
        vendas = self.repo.vendas_com_saldo()

        with preenchendo(self.grade_fiado):
            self.grade_fiado.setRowCount(len(vendas))
            for linha, venda in enumerate(vendas):
                self.grade_fiado.setItem(
                    linha,
                    0,
                    celula(
                        venda.identificacao,
                        cor=tema.MARCA,
                        negrito=True,
                        dado=venda.id,
                        chave=venda.numero,
                    ),
                )
                quando = venda.concluida_em or venda.criado_em
                self.grade_fiado.setItem(linha, 1, celula_data(quando.date(), cor=tema.TINTA_SUAVE))
                self.grade_fiado.setItem(linha, 2, celula(venda.cliente_nome))
                self.grade_fiado.setItem(
                    linha, 3, celula(venda.vendedor or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_fiado.setItem(linha, 4, celula_valor(venda.total))
                self.grade_fiado.setItem(linha, 5, celula_valor(venda.pago, tema.OK))
                self.grade_fiado.setItem(
                    linha, 6, celula_valor(venda.saldo, tema.ALERTA, negrito=True)
                )

        self.grade_fiado.setVisible(bool(vendas))
        self.vazio_fiado.setVisible(not vendas)

        total = sum(v.saldo for v in vendas)
        self.resumo_fiado.setText(
            f"{len(vendas)} venda(s) em aberto · {reais(total)}" if vendas else "Nada fiado."
        )

    # -------------------------------------------------------- contas a pagar

    def _conta_selecionada(self):
        linha = self.grade_contas.currentRow()
        if linha < 0:
            return None
        item = self.grade_contas.item(linha, 1)
        return self.repo.obter_conta(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _nova_conta(self) -> None:
        from .dialogos_loja import DialogoConta

        if DialogoConta(self, self.repo).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _editar_conta(self) -> None:
        from .dialogos_loja import DialogoConta

        conta = self._conta_selecionada()
        if conta is None:
            return
        if DialogoConta(self, self.repo, conta).exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _quitar_conta(self) -> None:
        conta = self._conta_selecionada()
        if conta is None:
            QMessageBox.information(
                self, "Nenhuma conta escolhida", "Selecione a conta que foi paga."
            )
            return

        if conta.paga:
            QMessageBox.information(
                self, "Conta já paga", f"“{conta.descricao}” foi paga em {conta.pago_em:%d/%m/%Y}."
            )
            return

        escolha = DialogoBaixaDaConta(self, conta, self.repo.listar_formas(apenas_ativas=True))
        if escolha.exec() != QDialog.DialogCode.Accepted:
            return

        self.repo.quitar_conta(conta.id, escolha.forma_escolhida, escolha.data_escolhida)
        self.atualizar()

    def _reabrir_conta(self) -> None:
        conta = self._conta_selecionada()
        if conta is None:
            QMessageBox.information(
                self, "Nenhuma conta escolhida", "Selecione a conta que quer reabrir."
            )
            return

        if not conta.paga:
            QMessageBox.information(
                self, "Conta em aberto", f"“{conta.descricao}” ainda não foi paga."
            )
            return

        self.repo.reabrir_conta(conta.id)
        self.atualizar()

    def _excluir_conta(self) -> None:
        conta = self._conta_selecionada()
        if conta is None:
            QMessageBox.information(
                self, "Nenhuma conta escolhida", "Selecione a conta que quer excluir."
            )
            return

        resposta = QMessageBox.question(
            self, "Excluir conta", f"Excluir “{conta.descricao}” de {reais(conta.valor)}?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_conta(conta.id)
            self.atualizar()

    def _preencher_contas(self) -> None:
        contas = self.repo.listar_contas(apenas_abertas=self.so_abertas.isChecked())

        with preenchendo(self.grade_contas):
            self.grade_contas.setRowCount(len(contas))
            for linha, conta in enumerate(contas):
                self.grade_contas.setItem(
                    linha,
                    0,
                    celula_data(
                        conta.vencimento,
                        cor=tema.PERIGO if conta.vencida else tema.TINTA_SUAVE,
                        negrito=conta.vencida,
                    ),
                )
                self.grade_contas.setItem(
                    linha, 1, celula(conta.descricao, negrito=True, dado=conta.id)
                )
                self.grade_contas.setItem(
                    linha, 2, celula(conta.categoria or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_contas.setItem(
                    linha, 3, celula(conta.fornecedor_nome or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_contas.setItem(linha, 4, celula_valor(conta.valor, negrito=True))

                if conta.paga:
                    texto, cor = f"Paga em {conta.pago_em:%d/%m}", tema.OK
                elif conta.vencida:
                    texto, cor = f"Vencida há {-conta.dias_para_vencer} dia(s)", tema.PERIGO
                elif conta.dias_para_vencer == 0:
                    texto, cor = "Vence hoje", tema.ALERTA
                else:
                    texto, cor = f"Vence em {conta.dias_para_vencer} dia(s)", tema.TINTA_SUAVE

                self.grade_contas.setItem(linha, 5, celula(texto, cor=cor))

        self.grade_contas.setVisible(bool(contas))
        self.vazio_contas.setVisible(not contas)

        abertas = [c for c in contas if not c.paga]
        self.resumo_contas.setText(
            f"{len(abertas)} conta(s) em aberto · {reais(sum(c.valor for c in abertas))}"
            if abertas
            else "Nada em aberto."
        )

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        de = data_do_campo(self.de) or date.today()
        ate = data_do_campo(self.ate) or date.today()
        if de > ate:
            de, ate = ate, de

        resumo = self.repo.resumo_periodo(de, ate)
        loja = self.repo.resumo_de_vendas(de, ate)
        em_aberto = self.repo.ordens_com_saldo()
        fiadas = self.repo.vendas_com_saldo()
        a_receber = sum(o.saldo for o in em_aberto) + sum(v.saldo for v in fiadas)

        contas_abertas = self.repo.listar_contas(apenas_abertas=True)
        a_pagar = sum(c.valor for c in contas_abertas)
        vencidas = [c for c in contas_abertas if c.vencida]

        lucro = resumo["lucro"] + loja["lucro"]

        self.metricas["recebido"].atualizar(
            reais(resumo["recebido"]), periodo_extenso(de, ate), tema.OK
        )
        self.metricas["servicos"].atualizar(
            reais(resumo["faturado"]), f"{resumo['ordens_entregues']} OS concluída(s)"
        )
        self.metricas["vendas"].atualizar(
            reais(loja["faturado"]), f"{loja['vendas']} venda(s) no período"
        )
        self.metricas["lucro"].atualizar(
            reais(lucro),
            f"serviço {reais(resumo['lucro'])} · balcão {reais(loja['lucro'])}",
            tema.OK if lucro >= 0 else tema.PERIGO,
        )
        self.metricas["receber"].atualizar(
            reais(a_receber),
            f"{len(em_aberto)} ordem(ns) e {len(fiadas)} venda(s)",
            tema.ALERTA if a_receber else tema.OK,
        )
        self.metricas["pagar"].atualizar(
            reais(a_pagar),
            f"{len(vencidas)} vencida(s)" if vencidas else f"{len(contas_abertas)} em aberto",
            tema.PERIGO if vencidas else tema.TINTA,
        )

        self._preencher_formas(de, ate)
        self._preencher_saldos(em_aberto)
        self._preencher_pagamentos(de, ate)
        self._preencher_fiado()
        self._preencher_contas()

    def _preencher_formas(self, de: date, ate: date) -> None:
        while self.area_formas.count():
            item = self.area_formas.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        formas = self.repo.recebimentos_por_forma(de, ate)
        total = sum(valor for _, valor in formas)

        for forma, valor in formas:
            caixa = QWidget()
            camada = QVBoxLayout(caixa)
            camada.setContentsMargins(0, 0, 0, 0)
            camada.setSpacing(3)

            linha = QHBoxLayout()
            linha.addWidget(rotulo(forma.rotulo))
            linha.addStretch(1)
            linha.addWidget(rotulo(reais(valor), negrito=True))
            camada.addLayout(linha)

            barra = QProgressBar()
            barra.setTextVisible(False)
            barra.setMaximum(max(1, total))
            barra.setValue(valor)
            barra.setFixedHeight(6)
            camada.addWidget(barra)

            self.area_formas.addWidget(caixa)

        self.vazio_formas.setVisible(not formas)

    def _preencher_saldos(self, ordens: list) -> None:
        with preenchendo(self.grade_saldos):
            self.grade_saldos.setRowCount(len(ordens))
            for linha, ordem in enumerate(ordens):
                self.grade_saldos.setItem(
                    linha,
                    0,
                    celula(
                        ordem.identificacao,
                        cor=tema.MARCA,
                        negrito=True,
                        dado=ordem.id,
                        chave=ordem.numero,
                    ),
                )
                self.grade_saldos.setItem(linha, 1, celula(ordem.cliente_nome))
                self.grade_saldos.setItem(linha, 2, celula_valor(ordem.total))
                self.grade_saldos.setItem(linha, 3, celula_valor(ordem.pago, tema.OK))
                self.grade_saldos.setItem(
                    linha, 4, celula_valor(ordem.saldo, tema.ALERTA, negrito=True)
                )

        self.grade_saldos.setVisible(bool(ordens))
        self.vazio_saldos.setVisible(not ordens)

    def _preencher_pagamentos(self, de: date, ate: date) -> None:
        pagamentos = self.repo.listar_pagamentos(de=de, ate=ate)

        with preenchendo(self.grade_pagamentos):
            self.grade_pagamentos.setRowCount(len(pagamentos))
            for linha, pagamento in enumerate(pagamentos):
                self.grade_pagamentos.setItem(
                    linha, 0, celula_data(pagamento["pago_em"], cor=tema.TINTA_SUAVE)
                )
                # Venda e ordem convivem na lista; só a ordem abre com dois cliques.
                self.grade_pagamentos.setItem(
                    linha,
                    1,
                    celula(
                        pagamento["documento"],
                        cor=tema.MARCA if pagamento["ordem_id"] else tema.TINTA_SUAVE,
                        negrito=True,
                        dado=pagamento["ordem_id"],
                        chave=pagamento["documento"],
                        dica=(
                            "Dois cliques abrem a ordem."
                            if pagamento["ordem_id"]
                            else "Venda de balcão — veja em Vendas."
                        ),
                    ),
                )
                self.grade_pagamentos.setItem(linha, 2, celula(pagamento["cliente_nome"]))
                self.grade_pagamentos.setItem(
                    linha, 3, celula(pagamento["forma"].rotulo, cor=tema.TINTA_SUAVE)
                )
                self.grade_pagamentos.setItem(
                    linha, 4, celula(pagamento["observacao"] or "—", cor=tema.TINTA_FRACA)
                )
                self.grade_pagamentos.setItem(
                    linha, 5, celula_valor(pagamento["valor"], tema.OK, negrito=True)
                )

        self.grade_pagamentos.setVisible(bool(pagamentos))
        self.vazio_pagamentos.setVisible(not pagamentos)
