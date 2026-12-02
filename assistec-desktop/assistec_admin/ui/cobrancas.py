"""As mensalidades: gerar o mês, marcar quem pagou, ver quem atrasou."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from assistec.formato import reais
from assistec.ui import tema
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    alinhar_pela_base,
    botao,
    campo_busca,
    celula,
    celula_data,
    celula_valor,
    combo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    selecionar_por_dado,
    tabela,
)

from .. import faturamento
from ..dominio import SituacaoCobranca
from ..repositorio import Repositorio
from .dialogos import DialogoCobranca

FILTROS: list[tuple[str, object]] = [
    ("Todas", None),
    ("Em aberto", SituacaoCobranca.ABERTA),
    ("Pagas", SituacaoCobranca.PAGA),
    ("Canceladas", SituacaoCobranca.CANCELADA),
]


class PaginaCobrancas(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        gerar = botao("Gerar cobranças do mês", principal=True)
        gerar.clicked.connect(self.gerar_do_mes)

        avulsa = botao("Cobrança avulsa")
        avulsa.clicked.connect(self.nova_avulsa)

        raiz.addWidget(
            CabecalhoPagina(
                "Cobranças",
                "As mensalidades das lojas: o que entra, o que atrasou e o que já foi pago.",
                [avulsa, gerar],
            )
        )

        self.metricas = {
            "recorrente": Metrica("Receita recorrente", "R$ 0,00", "por mês, contratos ativos"),
            "a_receber": Metrica("A receber no mês", "R$ 0,00", "competência atual", matiz="ok"),
            "recebido": Metrica("Recebido no mês", "R$ 0,00", "competência atual", matiz="ok"),
            "vencido": Metrica("Vencido", "R$ 0,00", "de todas as competências", matiz="perigo"),
        }
        linha_metricas = QHBoxLayout()
        linha_metricas.setSpacing(10)
        for metrica in self.metricas.values():
            linha_metricas.addWidget(metrica)
        raiz.addLayout(linha_metricas)

        filtro = QHBoxLayout()
        filtro.setSpacing(10)

        self.busca = campo_busca("Buscar pela loja")
        self.busca.textChanged.connect(self.atualizar)
        filtro.addWidget(self.busca, 1)

        self.situacao = combo(FILTROS)
        self.situacao.currentIndexChanged.connect(self.atualizar)
        filtro.addWidget(self.situacao)

        self.resumo = rotulo("", "Suave")
        filtro.addWidget(self.resumo)
        raiz.addLayout(alinhar_pela_base(filtro))

        cartao = Cartao()
        self.grade = tabela(
            ["Loja", "Competência", "Vencimento", "Valor", "Situação"],
            estica=0,
            ordenar_por=(2, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemSelectionChanged.connect(self._acertar_botoes)
        self.grade.doubleClicked.connect(self.abrir_selecionada)
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhuma cobrança",
            "Use “Gerar cobranças do mês”: ele cria uma parcela por loja ativa.",
        )
        cartao.adicionar(self.vazio)
        raiz.addWidget(cartao, 1)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        self.botao_apagar = botao("Apagar", perigo=True)
        self.botao_apagar.clicked.connect(self.apagar_selecionada)
        acoes.addWidget(self.botao_apagar)

        self.botao_reabrir = botao("Reabrir")
        self.botao_reabrir.clicked.connect(self.reabrir_selecionada)
        acoes.addWidget(self.botao_reabrir)

        self.botao_abrir = botao("Editar")
        self.botao_abrir.clicked.connect(self.abrir_selecionada)
        acoes.addWidget(self.botao_abrir)

        self.botao_pagar = botao("Marcar como paga", principal=True)
        self.botao_pagar.clicked.connect(self.marcar_paga)
        acoes.addWidget(self.botao_pagar)

        raiz.addLayout(alinhar_pela_base(acoes))

        self.atualizar()

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        escolhida = self.cobranca_escolhida_id()
        hoje = date.today()

        quadro = faturamento.resumo(self.repo, hoje)
        self.metricas["recorrente"].atualizar(
            reais(quadro.recorrente), f"{quadro.clientes_ativos} loja(s) ativa(s)"
        )
        self.metricas["a_receber"].atualizar(
            reais(quadro.a_receber), f"competência {faturamento.competencia_de(hoje)}"
        )
        self.metricas["recebido"].atualizar(
            reais(quadro.recebido), "competência atual", tema.OK if quadro.recebido else None
        )
        self.metricas["vencido"].atualizar(
            reais(quadro.vencido),
            f"{quadro.parcelas_vencidas} parcela(s)",
            tema.PERIGO if quadro.vencido else None,
        )

        cobrancas = self.repo.listar_cobrancas(situacao=self.situacao.currentData())
        busca = self.busca.text().strip().lower()

        nomes = {c.id: c.rotulo for c in self.repo.listar_clientes()}
        if busca:
            cobrancas = [c for c in cobrancas if busca in nomes.get(c.cliente_id, "").lower()]

        with preenchendo(self.grade) as grade:
            grade.setRowCount(len(cobrancas))
            for linha, cobranca in enumerate(cobrancas):
                grade.setItem(
                    linha,
                    0,
                    celula(nomes.get(cobranca.cliente_id, "—"), dado=cobranca.id),
                )
                grade.setItem(linha, 1, celula(cobranca.competencia))

                atrasada = cobranca.vencida(hoje)
                grade.setItem(
                    linha,
                    2,
                    celula_data(cobranca.vencimento, cor=tema.PERIGO if atrasada else None),
                )
                grade.setItem(linha, 3, celula_valor(cobranca.valor, negrito=True))

                if cobranca.paga:
                    texto, cor = "Paga", tema.OK
                elif atrasada:
                    texto = f"Vencida há {cobranca.dias_de_atraso(hoje)} dia(s)"
                    cor = tema.PERIGO
                elif cobranca.situacao is SituacaoCobranca.CANCELADA:
                    texto, cor = "Cancelada", tema.TINTA_FRACA
                else:
                    texto, cor = "Em aberto", tema.TINTA_SUAVE
                grade.setItem(linha, 4, celula(texto, cor=cor))

        self.grade.setVisible(bool(cobrancas))
        self.vazio.setVisible(not cobrancas)

        total = sum(c.valor for c in cobrancas)
        self.resumo.setText(f"{len(cobrancas)} parcela(s) · {reais(total)}")

        if escolhida is not None:
            selecionar_por_dado(self.grade, escolhida)
        elif cobrancas:
            self.grade.selectRow(0)
        self._acertar_botoes()

    def cobranca_escolhida_id(self) -> int | None:
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def cobranca_escolhida(self):
        alvo = self.cobranca_escolhida_id()
        if alvo is None:
            return None
        for cobranca in self.repo.listar_cobrancas():
            if cobranca.id == alvo:
                return cobranca
        return None

    def _acertar_botoes(self) -> None:
        cobranca = self.cobranca_escolhida()
        tem = cobranca is not None
        self.botao_abrir.setEnabled(tem)
        self.botao_apagar.setEnabled(tem)
        self.botao_pagar.setEnabled(tem and not cobranca.paga)
        self.botao_reabrir.setEnabled(tem and cobranca.paga)

    # --------------------------------------------------------------- ações

    def gerar_do_mes(self) -> None:
        hoje = date.today()
        competencia = faturamento.competencia_de(hoje)

        criadas = faturamento.gerar_do_mes(self.repo, hoje)
        self.atualizar()
        self.dados_alterados.emit()

        if not criadas:
            QMessageBox.information(
                self,
                "Nada a gerar",
                f"Nenhuma parcela nova em {competencia}.\n\n"
                "Ou as lojas ativas já têm a parcela deste mês, ou os contratos "
                "são de período mais longo e este não é mês de cobrança.",
            )
            return

        total = sum(c.valor for c in criadas)
        QMessageBox.information(
            self,
            "Cobranças geradas",
            f"{len(criadas)} parcela(s) em {competencia}, somando {reais(total)}.",
        )

    def nova_avulsa(self) -> None:
        clientes = self.repo.listar_clientes()
        if not clientes:
            QMessageBox.information(self, "Nenhuma loja", "Cadastre uma loja primeiro.")
            return

        # A loja da linha escolhida, quando há uma; senão a primeira da lista.
        cobranca = self.cobranca_escolhida()
        alvo = None
        if cobranca is not None:
            alvo = self.repo.obter_cliente(cobranca.cliente_id)
        cliente = alvo or clientes[0]

        dialogo = DialogoCobranca(self, self.repo, cliente)
        if dialogo.exec() == DialogoCobranca.DialogCode.Accepted:
            self.atualizar()
            self.dados_alterados.emit()

    def abrir_selecionada(self) -> None:
        cobranca = self.cobranca_escolhida()
        if cobranca is None:
            return
        cliente = self.repo.obter_cliente(cobranca.cliente_id)
        if cliente is None:
            return

        dialogo = DialogoCobranca(self, self.repo, cliente, cobranca)
        if dialogo.exec() == DialogoCobranca.DialogCode.Accepted:
            self.atualizar()
            self.dados_alterados.emit()

    def marcar_paga(self) -> None:
        cobranca = self.cobranca_escolhida()
        if cobranca is None or cobranca.paga:
            return
        faturamento.marcar_paga(self.repo, cobranca)
        self.atualizar()
        self.dados_alterados.emit()

    def reabrir_selecionada(self) -> None:
        cobranca = self.cobranca_escolhida()
        if cobranca is None or not cobranca.paga:
            return
        faturamento.reabrir(self.repo, cobranca)
        self.atualizar()
        self.dados_alterados.emit()

    def apagar_selecionada(self) -> None:
        cobranca = self.cobranca_escolhida()
        if cobranca is None:
            return
        resposta = QMessageBox.question(
            self,
            "Apagar cobrança",
            f"Apagar a parcela de {cobranca.competencia}, no valor de {reais(cobranca.valor)}?",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return
        self.repo.apagar_cobranca(cobranca.id or 0)
        self.atualizar()
        self.dados_alterados.emit()


__all__ = ["FILTROS", "PaginaCobrancas"]
