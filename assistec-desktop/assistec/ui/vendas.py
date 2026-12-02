"""Histórico das vendas do balcão.

Responde às perguntas que aparecem depois: "quanto vendemos ontem?", "o que
essa cliente levou?", "essa venda foi devolvida?".
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..configuracao import ConfigLoja
from ..dominio import StatusVenda
from ..formato import data_hora, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_loja import DialogoDevolucao
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    botao,
    campo_busca,
    campo_com_rotulo,
    campo_data,
    celula,
    celula_numero,
    celula_valor,
    combo,
    data_do_campo,
    definir_data,
    mensagem_vazia,
    preenchendo,
    rotulo,
    selecionar_por_dado,
    tabela,
)

#: Nome do par fundo/tinta de cada situação da venda, resolvido ao pintar.
ETIQUETA_STATUS = {
    StatusVenda.ABERTA: ("ALERTA_FUNDO", "ALERTA"),
    StatusVenda.CONCLUIDA: ("OK_FUNDO", "OK"),
    StatusVenda.CANCELADA: ("PERIGO_FUNDO", "PERIGO"),
}


class PaginaVendas(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__()
        self.repo = repo
        self.loja = loja

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        hoje = date.today()
        self.de = campo_data(hoje.replace(day=1))
        self.ate = campo_data(hoje)
        self.de.dateChanged.connect(self.atualizar)
        self.ate.dateChanged.connect(self.atualizar)

        self.busca = campo_busca("Número da venda, cliente ou vendedor")
        self.busca.textChanged.connect(self.atualizar)

        self.filtro = combo([("Todas as vendas", None)] + [(s.rotulo, s) for s in StatusVenda])
        self.filtro.currentIndexChanged.connect(self.atualizar)

        hoje_botao = botao("Hoje")
        hoje_botao.clicked.connect(self._periodo_hoje)
        mes = botao("Mês atual")
        mes.clicked.connect(self._periodo_mes)

        raiz.addWidget(
            CabecalhoPagina(
                "Vendas",
                "Tudo que passou pelo balcão, com o que foi levado e como foi pago.",
                [
                    campo_com_rotulo("De", self.de),
                    campo_com_rotulo("Até", self.ate),
                    hoje_botao,
                    mes,
                ],
            )
        )

        self.metricas = {
            "vendas": Metrica("Vendas no período", "0", "concluídas"),
            "faturado": Metrica("Faturado", "R$ 0,00", "somando as vendas"),
            "lucro": Metrica("Lucro", "R$ 0,00", "descontando o custo"),
            "ticket": Metrica("Ticket médio", "R$ 0,00", "por venda"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas.values():
            linha.addWidget(metrica)
        raiz.addLayout(linha)

        filtros = QHBoxLayout()
        filtros.addWidget(self.busca)
        filtros.addWidget(self.filtro)
        filtros.addStretch(1)

        self.cartao = Cartao("Lista")
        self.cartao.adicionar(filtros)

        self.grade = tabela(
            [
                "Venda",
                "Data e hora",
                "Cliente",
                "Vendedor",
                "Itens",
                "Total",
                "Lucro",
                "Situação",
            ],
            estica=2,
            ordenar_por=(1, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemDoubleClicked.connect(lambda _: self._ver_detalhe())
        self.grade.setToolTip("Dê dois cliques em uma venda para ver o que foi levado.")
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhuma venda no período",
            "Escolha outro intervalo ou faça uma venda no Balcão.",
        )
        self.cartao.adicionar(self.vazio)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        detalhe = botao("Ver o que foi levado")
        detalhe.clicked.connect(self._ver_detalhe)
        acoes.addWidget(detalhe)

        cupom = botao("Imprimir cupom")
        cupom.clicked.connect(self._imprimir)
        acoes.addWidget(cupom)

        devolver_item = botao("Devolver um item")
        devolver_item.clicked.connect(self._devolver_item)
        acoes.addWidget(devolver_item)

        devolver = botao("Devolver venda inteira", perigo=True)
        devolver.clicked.connect(self._devolver)
        acoes.addWidget(devolver)

        self.cartao.adicionar(acoes)
        raiz.addWidget(self.cartao, 1)

        self.detalhes = Cartao("Itens da venda")
        self.grade_itens = tabela(
            ["Produto", "Qtd.", "Unitário", "Subtotal", "Lucro"], estica=0, ordenavel=False
        )
        self.grade_itens.setMaximumHeight(190)
        self.detalhes.adicionar(self.grade_itens)
        self.resumo_pagamentos = rotulo("", "Suave", quebra=True)
        self.detalhes.adicionar(self.resumo_pagamentos)
        self.detalhes.setVisible(False)
        raiz.addWidget(self.detalhes)

        self.atualizar()

    # ------------------------------------------------------------- períodos

    def _periodo_hoje(self) -> None:
        hoje = date.today()
        self.de.blockSignals(True)
        definir_data(self.de, hoje)
        self.de.blockSignals(False)
        definir_data(self.ate, hoje)
        self.atualizar()

    def _periodo_mes(self) -> None:
        hoje = date.today()
        self.de.blockSignals(True)
        definir_data(self.de, hoje.replace(day=1))
        self.de.blockSignals(False)
        definir_data(self.ate, hoje)
        self.atualizar()

    # ---------------------------------------------------------------- ações

    def _venda_selecionada(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return self.repo.obter_venda(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _ver_detalhe(self) -> None:
        venda = self._venda_selecionada()
        if venda is None:
            QMessageBox.information(
                self, "Nenhuma venda escolhida", "Selecione uma venda para ver os itens."
            )
            return

        self.detalhes.setVisible(True)
        with preenchendo(self.grade_itens):
            self.grade_itens.setRowCount(len(venda.itens))
            for linha, item in enumerate(venda.itens):
                self.grade_itens.setItem(linha, 0, celula(item.descricao, negrito=True))
                self.grade_itens.setItem(linha, 1, celula_numero(item.quantidade))
                self.grade_itens.setItem(linha, 2, celula_valor(item.valor_unitario))
                self.grade_itens.setItem(linha, 3, celula_valor(item.subtotal))
                self.grade_itens.setItem(
                    linha,
                    4,
                    celula_valor(item.lucro, tema.OK if item.lucro >= 0 else tema.PERIGO),
                )

        pagamentos = self.repo.listar_pagamentos(venda_id=venda.id)
        if pagamentos:
            partes = [
                f"{p['forma'].rotulo} {reais(p['valor'])}"
                + (f" em {p['parcelas']}x" if p["parcelas"] > 1 else "")
                for p in pagamentos
            ]
            self.resumo_pagamentos.setText(f"{venda.identificacao} · " + " · ".join(partes))
        else:
            self.resumo_pagamentos.setText(f"{venda.identificacao} · sem pagamento registrado.")

    def _imprimir(self) -> None:
        venda = self._venda_selecionada()
        if venda is None:
            QMessageBox.information(
                self, "Nenhuma venda escolhida", "Selecione a venda que quer imprimir."
            )
            return

        from .impressao import imprimir_cupom

        imprimir_cupom(self, self.repo, venda.id, self.loja)

    def _devolver_item(self) -> None:
        """O cliente levou três e trouxe uma de volta."""
        venda = self._venda_selecionada()
        if venda is None:
            QMessageBox.information(
                self, "Nenhuma venda escolhida", "Selecione a venda do item devolvido."
            )
            return

        if venda.status is StatusVenda.CANCELADA:
            QMessageBox.information(
                self, "Venda devolvida", f"A {venda.identificacao} já foi devolvida por inteiro."
            )
            return

        if not venda.itens:
            QMessageBox.information(self, "Venda sem itens", "Não há nada a devolver nesta venda.")
            return

        dialogo = DialogoDevolucao(self, self.repo, venda)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        depois = self.repo.obter_venda(venda.id)
        troco = depois.pago - depois.total
        aviso = f"{dialogo.descricao_do_item} voltou para o estoque."
        if troco > 0:
            aviso += f"\n\nDevolva {reais(troco)} ao cliente."

        # Sem item nenhum, a venda deixou de existir na prática.
        if not depois.itens:
            self.repo.cancelar_venda(venda.id, "todos os itens devolvidos")
            aviso += "\n\nComo não sobrou item, a venda foi cancelada."

        QMessageBox.information(self, "Item devolvido", aviso)
        self.dados_alterados.emit()
        self.atualizar()

    def _devolver(self) -> None:
        venda = self._venda_selecionada()
        if venda is None:
            QMessageBox.information(
                self, "Nenhuma venda escolhida", "Selecione a venda que o cliente devolveu."
            )
            return

        if venda.status is StatusVenda.CANCELADA:
            QMessageBox.information(
                self, "Já devolvida", f"A {venda.identificacao} já foi devolvida."
            )
            return

        resposta = QMessageBox.question(
            self,
            "Devolver venda",
            f"Devolver a {venda.identificacao} de {reais(venda.total)}?\n\n"
            "Os produtos voltam para o estoque e os recebimentos são estornados — "
            "o dinheiro precisa sair da gaveta na mão.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.repo.cancelar_venda(venda.id, "devolvida pelo cliente")
        self.dados_alterados.emit()
        self.atualizar()

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        de = data_do_campo(self.de) or date.today()
        ate = data_do_campo(self.ate) or date.today()
        if de > ate:
            de, ate = ate, de

        escolhida = None
        if self.grade.currentRow() >= 0:
            item = self.grade.item(self.grade.currentRow(), 0)
            escolhida = item.data(Qt.ItemDataRole.UserRole) if item else None

        vendas = self.repo.listar_vendas(
            busca=self.busca.text(), de=de, ate=ate, status=self.filtro.currentData()
        )

        resumo = self.repo.resumo_de_vendas(de, ate)
        self.metricas["vendas"].atualizar(
            str(resumo["vendas"]), f"{resumo['itens']} unidade(s) vendida(s)"
        )
        self.metricas["faturado"].atualizar(reais(resumo["faturado"]), "somando as vendas", tema.OK)
        self.metricas["lucro"].atualizar(
            reais(resumo["lucro"]),
            "descontando o custo dos produtos",
            tema.OK if resumo["lucro"] >= 0 else tema.PERIGO,
        )
        self.metricas["ticket"].atualizar(reais(resumo["ticket_medio"]), "por venda")

        with preenchendo(self.grade):
            self.grade.setRowCount(len(vendas))
            for linha, venda in enumerate(vendas):
                identificacao = celula(venda.identificacao, negrito=True, chave=venda.numero)
                identificacao.setData(Qt.ItemDataRole.UserRole, venda.id)
                self.grade.setItem(linha, 0, identificacao)

                quando = venda.concluida_em or venda.criado_em
                self.grade.setItem(linha, 1, celula(data_hora(quando), chave=quando.isoformat()))
                self.grade.setItem(linha, 2, celula(venda.cliente_nome))
                self.grade.setItem(linha, 3, celula(venda.vendedor or "—", cor=tema.TINTA_SUAVE))
                self.grade.setItem(linha, 4, celula_numero(venda.quantidade_de_itens))
                self.grade.setItem(linha, 5, celula_valor(venda.total, negrito=True))
                self.grade.setItem(
                    linha,
                    6,
                    celula_valor(venda.lucro, tema.OK if venda.lucro >= 0 else tema.PERIGO),
                )
                _, cor = tema.cores(*ETIQUETA_STATUS[venda.status])
                self.grade.setItem(linha, 7, celula(venda.status.rotulo, cor=cor))

        self.grade.setVisible(bool(vendas))
        self.vazio.setVisible(not vendas)

        if escolhida is not None:
            selecionar_por_dado(self.grade, escolhida)
        self.detalhes.setVisible(False)
