"""A visão geral do negócio: quem paga, quem vence e o que precisa de ação."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from assistec.formato import reais
from assistec.ui import tema
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    Metrica,
    botao,
    celula,
    celula_data,
    celula_valor,
    mensagem_vazia,
    preenchendo,
    tabela,
)

from .. import faturamento
from ..dominio import AVISO_DE_VENCIMENTO, SituacaoCliente
from ..repositorio import Repositorio


class PaginaPainel(QWidget):
    ir_para = Signal(str)

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        gerar = botao("Gerar cobranças do mês", principal=True)
        gerar.clicked.connect(lambda: self.ir_para.emit("cobrancas"))

        raiz.addWidget(
            CabecalhoPagina(
                "Painel",
                "As lojas, o que entra por mês e o que precisa de atenção hoje.",
                [gerar],
            )
        )

        self.metricas = {
            "lojas": Metrica("Lojas ativas", "0", "com o sistema em uso"),
            "recorrente": Metrica("Receita recorrente", "R$ 0,00", "por mês", matiz="ok"),
            "a_receber": Metrica("A receber", "R$ 0,00", "competência atual", matiz="ok"),
            "vencido": Metrica("Vencido", "R$ 0,00", "em cobranças", matiz="perigo"),
            "vencendo": Metrica(
                "Licenças vencendo",
                "0",
                f"nos próximos {AVISO_DE_VENCIMENTO} dias",
                matiz="alerta",
            ),
            "sem_licenca": Metrica("Sem licença", "0", "lojas ativas", matiz="alerta"),
            "certificados": Metrica("Certificados vencendo", "0", "na Focus", matiz="alerta"),
            "instalacoes": Metrica("Instalações", "0", "máquinas conhecidas"),
        }

        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, indice // 4, indice % 4)
        raiz.addLayout(grade)

        raiz.addWidget(Colunas([self._montar_vencendo(), self._montar_atrasos()]), 1)

        self.atualizar()

    def _montar_vencendo(self) -> QWidget:
        cartao = Cartao("Licenças que vencem em breve")
        self.grade_licencas = tabela(
            ["Loja", "Vale até", "Faltam", "Situação"],
            estica=0,
            ordenar_por=(1, Qt.SortOrder.AscendingOrder),
        )
        cartao.adicionar(self.grade_licencas)

        self.vazio_licencas = mensagem_vazia(
            "Nenhuma licença vencendo",
            f"Nada nos próximos {AVISO_DE_VENCIMENTO} dias.",
        )
        cartao.adicionar(self.vazio_licencas)

        linha = QHBoxLayout()
        linha.addStretch(1)
        abrir = botao("Ver licenças")
        abrir.clicked.connect(lambda: self.ir_para.emit("licencas"))
        linha.addWidget(abrir)
        cartao.adicionar(linha)
        return cartao

    def _montar_atrasos(self) -> QWidget:
        cartao = Cartao("Cobranças em atraso")
        self.grade_atrasos = tabela(
            ["Loja", "Competência", "Venceu", "Valor"],
            estica=0,
            ordenar_por=(2, Qt.SortOrder.AscendingOrder),
        )
        cartao.adicionar(self.grade_atrasos)

        self.vazio_atrasos = mensagem_vazia("Nada em atraso", "Todas as parcelas em dia.")
        cartao.adicionar(self.vazio_atrasos)

        linha = QHBoxLayout()
        linha.addStretch(1)
        abrir = botao("Ver cobranças")
        abrir.clicked.connect(lambda: self.ir_para.emit("cobrancas"))
        linha.addWidget(abrir)
        cartao.adicionar(linha)
        return cartao

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        hoje = date.today()
        quadro = faturamento.resumo(self.repo, hoje)
        clientes = self.repo.listar_clientes()
        nomes = {c.id: c.rotulo for c in clientes}

        self.metricas["lojas"].atualizar(
            str(quadro.clientes_ativos), f"de {len(clientes)} cadastrada(s)"
        )
        self.metricas["recorrente"].atualizar(
            reais(quadro.recorrente),
            "somando os contratos ativos",
            tema.OK if quadro.recorrente else None,
        )
        self.metricas["a_receber"].atualizar(
            reais(quadro.a_receber), f"competência {faturamento.competencia_de(hoje)}"
        )
        self.metricas["vencido"].atualizar(
            reais(quadro.vencido),
            f"{quadro.parcelas_vencidas} parcela(s)",
            tema.PERIGO if quadro.vencido else None,
        )

        vencendo = self._licencas_vencendo(clientes, hoje)
        self.metricas["vencendo"].atualizar(
            str(len(vencendo)),
            f"nos próximos {AVISO_DE_VENCIMENTO} dias",
            tema.ALERTA if vencendo else None,
        )

        sem_licenca = [
            cliente
            for cliente in clientes
            if cliente.situacao is SituacaoCliente.ATIVO
            and self.repo.licenca_vigente(cliente.id or 0) is None
        ]
        self.metricas["sem_licenca"].atualizar(
            str(len(sem_licenca)),
            "lojas ativas sem licença",
            tema.ALERTA if sem_licenca else None,
        )

        certificados = [
            empresa
            for empresa in self.repo.listar_empresas_focus()
            if empresa.certificado_vencendo or empresa.certificado_vencido
        ]
        self.metricas["certificados"].atualizar(
            str(len(certificados)),
            "vencendo ou vencidos",
            tema.ALERTA if certificados else None,
        )

        self.metricas["instalacoes"].atualizar(
            str(len(self.repo.listar_instalacoes())), "máquinas conhecidas"
        )

        self._preencher_vencendo(vencendo, hoje)
        self._preencher_atrasos(nomes, hoje)

    def _licencas_vencendo(self, clientes, hoje: date) -> list:
        limite = hoje + timedelta(days=AVISO_DE_VENCIMENTO)
        achadas = []
        for cliente in clientes:
            if cliente.situacao is SituacaoCliente.CANCELADO:
                continue
            vigente = self.repo.licenca_vigente(cliente.id or 0)
            if vigente is None:
                continue
            if vigente.vale_ate <= limite:
                achadas.append((cliente, vigente))
        return achadas

    def _preencher_vencendo(self, vencendo: list, hoje: date) -> None:
        with preenchendo(self.grade_licencas) as grade:
            grade.setRowCount(len(vencendo))
            for linha, (cliente, emitida) in enumerate(vencendo):
                faltam = (emitida.vale_ate - hoje).days
                atrasada = faltam < 0

                grade.setItem(linha, 0, celula(cliente.rotulo))
                grade.setItem(
                    linha,
                    1,
                    celula_data(emitida.vale_ate, cor=tema.PERIGO if atrasada else None),
                )
                grade.setItem(
                    linha,
                    2,
                    celula(
                        f"{faltam} dia(s)" if faltam >= 0 else f"há {-faltam} dia(s)",
                        cor=tema.PERIGO if atrasada else tema.ALERTA,
                    ),
                )
                grade.setItem(linha, 3, celula(emitida.situacao_em(hoje)))

        self.grade_licencas.setVisible(bool(vencendo))
        self.vazio_licencas.setVisible(not vencendo)

    def _preencher_atrasos(self, nomes: dict, hoje: date) -> None:
        atrasadas = [c for c in self.repo.listar_cobrancas() if c.vencida(hoje)]

        with preenchendo(self.grade_atrasos) as grade:
            grade.setRowCount(len(atrasadas))
            for linha, cobranca in enumerate(atrasadas):
                grade.setItem(linha, 0, celula(nomes.get(cobranca.cliente_id, "—")))
                grade.setItem(linha, 1, celula(cobranca.competencia))
                grade.setItem(
                    linha,
                    2,
                    celula_data(
                        cobranca.vencimento,
                        texto=f"há {cobranca.dias_de_atraso(hoje)} dia(s)",
                        cor=tema.PERIGO,
                    ),
                )
                grade.setItem(linha, 3, celula_valor(cobranca.valor, negrito=True))

        self.grade_atrasos.setVisible(bool(atrasadas))
        self.vazio_atrasos.setVisible(not atrasadas)


__all__ = ["PaginaPainel"]
