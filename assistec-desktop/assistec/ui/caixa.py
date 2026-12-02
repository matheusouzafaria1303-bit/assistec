"""Caixa do dia: abertura, sangria, suprimento e conferência do fechamento.

O objetivo é uma pergunta só: no fim do turno, o que está na gaveta bate com o
que o sistema registrou? Tudo que entra ou sai fora de uma venda precisa passar
por aqui, senão a diferença aparece sem explicação.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from ..configuracao import ConfigLoja
from ..dominio import TipoMovimentoCaixa
from ..formato import data_hora, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_loja import DialogoAbrirCaixa, DialogoFecharCaixa, DialogoMovimentoDeCaixa
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Etiqueta,
    Metrica,
    botao,
    celula,
    celula_valor,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)


class PaginaCaixa(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__()
        self.repo = repo
        self.loja = loja

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        self.botao_abrir = botao("Abrir caixa", principal=True)
        self.botao_abrir.clicked.connect(self._abrir)

        self.botao_suprimento = botao("Suprimento")
        self.botao_suprimento.clicked.connect(
            lambda: self._movimentar(TipoMovimentoCaixa.SUPRIMENTO)
        )

        self.botao_sangria = botao("Sangria")
        self.botao_sangria.clicked.connect(lambda: self._movimentar(TipoMovimentoCaixa.SANGRIA))

        self.botao_fechar = botao("Fechar caixa", perigo=True)
        self.botao_fechar.clicked.connect(self._fechar)

        raiz.addWidget(
            CabecalhoPagina(
                "Caixa",
                "O dinheiro da gaveta, do fundo de troco até a conferência do fechamento.",
                [
                    self.botao_abrir,
                    self.botao_suprimento,
                    self.botao_sangria,
                    self.botao_fechar,
                ],
            )
        )

        self.situacao = Etiqueta("Caixa fechado", tema.REALCE, tema.TINTA_SUAVE)
        linha_situacao = QHBoxLayout()
        linha_situacao.addWidget(self.situacao)
        self.detalhe_sessao = rotulo("", "Suave")
        linha_situacao.addWidget(self.detalhe_sessao)
        linha_situacao.addStretch(1)
        raiz.addLayout(linha_situacao)

        self.metricas = {
            "esperado": Metrica("Esperado na gaveta", "R$ 0,00", "fundo + dinheiro − sangrias"),
            "especie": Metrica("Vendas em dinheiro", "R$ 0,00", "o que passou pela gaveta"),
            "recebido": Metrica("Recebido no turno", "R$ 0,00", "todas as formas"),
            "vendas": Metrica("Vendas", "0", "concluídas neste caixa"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        raiz.addLayout(grade)

        corpo = QHBoxLayout()
        corpo.setSpacing(12)
        raiz.addLayout(corpo, 1)

        # ------------------------------------------------- formas recebidas
        self.cartao_formas = Cartao("Recebido por forma")
        self.grade_formas = tabela(["Forma", "Valor"], estica=0, ordenavel=False)
        self.cartao_formas.adicionar(self.grade_formas)
        self.vazio_formas = mensagem_vazia(
            "Nada recebido ainda", "As vendas e os pagamentos do dia aparecem aqui."
        )
        self.cartao_formas.adicionar(self.vazio_formas)
        corpo.addWidget(self.cartao_formas, 2)

        # ------------------------------------------- entradas e saídas avulsas
        self.cartao_movimentos = Cartao("Sangrias e suprimentos")
        self.grade_movimentos = tabela(
            ["Hora", "Tipo", "Motivo", "Valor"], estica=2, ordenavel=False
        )
        self.cartao_movimentos.adicionar(self.grade_movimentos)
        self.vazio_movimentos = mensagem_vazia(
            "Nenhuma movimentação",
            "Registre aqui todo dinheiro que entra ou sai fora de uma venda.",
        )
        self.cartao_movimentos.adicionar(self.vazio_movimentos)
        corpo.addWidget(self.cartao_movimentos, 3)

        # ------------------------------------------------------ fechamentos
        self.cartao_historico = Cartao("Fechamentos anteriores")
        self.grade_historico = tabela(
            ["Abertura", "Fechamento", "Responsável", "Esperado", "Contado", "Diferença"],
            estica=2,
            ordenavel=False,
        )
        self.grade_historico.setMaximumHeight(200)
        self.cartao_historico.adicionar(self.grade_historico)
        raiz.addWidget(self.cartao_historico)

        self.atualizar()

    # ---------------------------------------------------------------- ações

    def _abrir(self) -> None:
        if self.repo.caixa_aberto() is not None:
            QMessageBox.information(
                self,
                "Caixa já aberto",
                "Existe um caixa aberto. Feche-o antes de abrir outro — dois caixas ao "
                "mesmo tempo dividiriam o movimento do dia.",
            )
            return

        dialogo = DialogoAbrirCaixa(self, self.repo, self.loja.vendedores)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar()

    def _movimentar(self, tipo: TipoMovimentoCaixa) -> None:
        caixa = self.repo.caixa_aberto()
        if caixa is None:
            QMessageBox.information(
                self, "Caixa fechado", "Abra o caixa antes de registrar entrada ou saída."
            )
            return

        if tipo is TipoMovimentoCaixa.SANGRIA:
            resumo = self.repo.resumo_do_caixa(caixa.id)
            if resumo["esperado"] <= 0:
                QMessageBox.information(
                    self, "Gaveta vazia", "Não há dinheiro em espécie registrado para retirar."
                )
                return

        dialogo = DialogoMovimentoDeCaixa(self, self.repo, caixa.id, tipo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar()

    def _fechar(self) -> None:
        caixa = self.repo.caixa_aberto()
        if caixa is None:
            QMessageBox.information(self, "Caixa fechado", "Não há caixa aberto para fechar.")
            return

        dialogo = DialogoFecharCaixa(self, self.repo, self.repo.resumo_do_caixa(caixa.id))
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar()

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        caixa = self.repo.caixa_aberto()
        aberto = caixa is not None

        self.botao_abrir.setEnabled(not aberto)
        for controle in (self.botao_suprimento, self.botao_sangria, self.botao_fechar):
            controle.setEnabled(aberto)

        if aberto:
            self.situacao.aplicar("Caixa aberto", tema.OK_FUNDO, tema.OK)
            responsavel = f" por {caixa.aberto_por}" if caixa.aberto_por else ""
            self.detalhe_sessao.setText(
                f"Aberto em {data_hora(caixa.aberto_em)}{responsavel} · "
                f"fundo de {reais(caixa.fundo)}"
            )
        else:
            self.situacao.aplicar("Caixa fechado", tema.REALCE, tema.TINTA_SUAVE)
            self.detalhe_sessao.setText(
                "Abra o caixa no início do expediente para conferir a gaveta no fim."
            )

        resumo = self.repo.resumo_do_caixa(caixa.id) if aberto else {}

        self.metricas["esperado"].atualizar(
            reais(resumo.get("esperado", 0)), "fundo + dinheiro − sangrias"
        )
        self.metricas["especie"].atualizar(
            reais(resumo.get("em_especie", 0)), "o que passou pela gaveta"
        )
        self.metricas["recebido"].atualizar(
            reais(resumo.get("recebido", 0)), "todas as formas", tema.OK
        )
        self.metricas["vendas"].atualizar(str(resumo.get("vendas", 0)), "concluídas neste caixa")

        self._preencher_formas(resumo.get("por_forma", {}))
        self._preencher_movimentos(caixa)
        self._preencher_historico()

    def _preencher_formas(self, por_forma: dict) -> None:
        formas = sorted(por_forma.items(), key=lambda par: -par[1])

        with preenchendo(self.grade_formas):
            self.grade_formas.setRowCount(len(formas))
            for linha, (forma, valor) in enumerate(formas):
                self.grade_formas.setItem(
                    linha,
                    0,
                    celula(
                        forma.rotulo,
                        negrito=forma.em_especie,
                        dica="Passa pela gaveta." if forma.em_especie else "Não entra na gaveta.",
                    ),
                )
                self.grade_formas.setItem(linha, 1, celula_valor(valor))

        self.grade_formas.setVisible(bool(formas))
        self.vazio_formas.setVisible(not formas)

    def _preencher_movimentos(self, caixa) -> None:
        movimentos = self.repo.listar_movimentos_de_caixa(caixa.id) if caixa else []

        with preenchendo(self.grade_movimentos):
            self.grade_movimentos.setRowCount(len(movimentos))
            for linha, movimento in enumerate(movimentos):
                entrada = movimento.tipo is TipoMovimentoCaixa.SUPRIMENTO
                self.grade_movimentos.setItem(
                    linha, 0, celula(movimento.criado_em.strftime("%H:%M"))
                )
                self.grade_movimentos.setItem(
                    linha,
                    1,
                    celula(movimento.tipo.rotulo, cor=tema.OK if entrada else tema.ALERTA),
                )
                self.grade_movimentos.setItem(linha, 2, celula(movimento.motivo))
                self.grade_movimentos.setItem(
                    linha,
                    3,
                    celula_valor(movimento.efeito, tema.OK if entrada else tema.ALERTA),
                )

        self.grade_movimentos.setVisible(bool(movimentos))
        self.vazio_movimentos.setVisible(not movimentos)

    def _preencher_historico(self) -> None:
        # Só os últimos turnos: cada linha pede o resumo daquele caixa, e a
        # lista inteira faria dezenas de consultas para nada.
        fechados = [c for c in self.repo.listar_caixas(limite=10) if not c.aberto]

        with preenchendo(self.grade_historico):
            self.grade_historico.setRowCount(len(fechados))
            for linha, caixa in enumerate(fechados):
                resumo = self.repo.resumo_do_caixa(caixa.id)
                diferenca = resumo["diferenca"]

                self.grade_historico.setItem(linha, 0, celula(data_hora(caixa.aberto_em)))
                self.grade_historico.setItem(linha, 1, celula(data_hora(caixa.fechado_em)))
                self.grade_historico.setItem(
                    linha, 2, celula(caixa.fechado_por or caixa.aberto_por or "—")
                )
                self.grade_historico.setItem(linha, 3, celula_valor(resumo["esperado"]))
                self.grade_historico.setItem(linha, 4, celula_valor(caixa.contado))
                self.grade_historico.setItem(
                    linha,
                    5,
                    celula(
                        "certo" if diferenca == 0 else reais(diferenca),
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                        tema.OK if diferenca == 0 else tema.PERIGO,
                        negrito=diferenca != 0,
                        dica=caixa.observacao,
                    ),
                )

        # Sem turno fechado ainda, o cartão inteiro sai da tela: uma moldura
        # vazia só ocuparia espaço sem dizer nada.
        self.grade_historico.setVisible(bool(fechados))
        self.cartao_historico.setVisible(bool(fechados))
