"""Lista de ordens de serviço, com busca e filtro por etapa."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..dominio import Prioridade, Status
from ..formato import desde, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    botao,
    campo_busca,
    celula,
    celula_data,
    celula_valor,
    combo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)


class PaginaOrdens(QWidget):
    abrir_ordem = Signal(int)
    nova_ordem = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        nova = botao("Nova OS", principal=True)
        nova.clicked.connect(self.nova_ordem.emit)
        raiz.addWidget(
            CabecalhoPagina(
                "Ordens de serviço", "Todo aparelho que entra na loja vira uma OS.", [nova]
            )
        )

        # ------------------------------------------------------------ filtros
        filtros = QHBoxLayout()
        filtros.setSpacing(8)

        self.busca = campo_busca("Buscar por número, cliente, aparelho, IMEI ou defeito…")
        self.busca.textChanged.connect(self.atualizar)
        filtros.addWidget(self.busca)

        self.filtro = combo(
            [("Em aberto", "ABERTAS"), ("Todas", "TODAS")] + [(s.rotulo, s.value) for s in Status]
        )
        self.filtro.setMinimumWidth(190)
        self.filtro.currentIndexChanged.connect(self.atualizar)
        filtros.addWidget(self.filtro)

        filtros.addStretch(1)
        self.resumo = rotulo("", "Suave")
        filtros.addWidget(self.resumo)
        raiz.addLayout(filtros)

        # ------------------------------------------------------------ tabela
        self.cartao = Cartao()
        # Mais recentes primeiro: é a ordem que o balcão espera ver.
        self.grade = tabela(
            ["OS", "Cliente", "Aparelho", "Situação", "Entrada", "Previsão", "Total"],
            estica=1,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade.doubleClicked.connect(self._ao_abrir)
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia("Nenhuma ordem encontrada", "")
        self.vazio.setVisible(False)
        self.cartao.adicionar(self.vazio)

        raiz.addWidget(self.cartao, 1)

        abrir = botao("Abrir ordem selecionada", principal=True)
        abrir.clicked.connect(self._ao_abrir)
        rodape = QHBoxLayout()
        rodape.addStretch(1)
        rodape.addWidget(rotulo("Clique duas vezes na linha para abrir.", "Fraco"))
        rodape.addWidget(abrir)
        raiz.addLayout(rodape)

    # ------------------------------------------------------------- interação

    def _ao_abrir(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            return
        item = self.grade.item(linha, 0)
        if item is not None:
            self.abrir_ordem.emit(int(item.data(Qt.ItemDataRole.UserRole)))

    def focar_busca(self) -> None:
        self.busca.setFocus()
        self.busca.selectAll()

    def buscar(self, termo: str) -> None:
        """Busca vinda de outra tela — precisa mostrar tudo, não só as abertas."""
        self.filtro.setCurrentIndex(self.filtro.findData("TODAS"))
        self.busca.setText(termo)
        self.atualizar()

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        escolha = self.filtro.currentData()
        status = None
        apenas_abertas = escolha == "ABERTAS"
        if escolha not in ("ABERTAS", "TODAS"):
            status = Status(escolha)

        ordens = self.repo.listar_ordens(
            busca=self.busca.text(), status=status, apenas_abertas=apenas_abertas
        )

        with preenchendo(self.grade):
            self.grade.setRowCount(len(ordens))
            for linha, ordem in enumerate(ordens):
                urgente = ordem.prioridade is Prioridade.URGENTE and ordem.status.aberto

                self.grade.setItem(
                    linha,
                    0,
                    celula(
                        ordem.identificacao + ("  ●" if urgente else ""),
                        cor=tema.PERIGO if urgente else tema.MARCA,
                        negrito=True,
                        dado=ordem.id,
                        dica="Urgente" if urgente else "",
                        chave=ordem.numero,
                    ),
                )
                self.grade.setItem(linha, 1, celula(ordem.cliente_nome, negrito=True))
                self.grade.setItem(linha, 2, celula(ordem.aparelho_descricao, cor=tema.TINTA_SUAVE))
                self.grade.setItem(
                    linha,
                    3,
                    celula(
                        ordem.status.rotulo_curto,
                        cor=tema.CORES_STATUS[ordem.status.value][1],
                        dica=ordem.status.rotulo,
                    ),
                )
                self.grade.setItem(
                    linha,
                    4,
                    celula_data(ordem.entrada_em, desde(ordem.entrada_em), tema.TINTA_SUAVE),
                )
                self.grade.setItem(
                    linha,
                    5,
                    celula_data(
                        ordem.previsao_em,
                        cor=tema.PERIGO if ordem.atrasada else tema.TINTA_SUAVE,
                        negrito=ordem.atrasada,
                    ),
                )
                self.grade.setItem(linha, 6, celula_valor(ordem.total, negrito=True))

        self.grade.setVisible(bool(ordens))
        self.vazio.setVisible(not ordens)

        total = sum(o.total for o in ordens)
        self.resumo.setText(
            f"{len(ordens)} ordem(ns)" + (f" · {reais(total)} no total" if ordens else "")
        )

        if ordens:
            self.grade.selectRow(0)
