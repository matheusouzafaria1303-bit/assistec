"""Relatórios da oficina — hoje, o desempenho de cada técnico."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..formato import periodo_extenso, reais
from ..repositorio import SEM_TECNICO, SEM_VENDEDOR, Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    botao,
    campo_com_rotulo,
    campo_data,
    celula,
    celula_numero,
    celula_valor,
    data_do_campo,
    definir_data,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)


class PaginaRelatorios(QWidget):
    #: Nome do técnico cuja fila o usuário quer ver de perto.
    ver_ordens_do_tecnico = Signal(str)
    #: O mesmo do lado do balcão: as vendas daquele vendedor.
    ver_vendas_do_vendedor = Signal(str)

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
                "Relatórios",
                "Bancada e balcão lado a lado: entrega, faturamento, comissão e giro.",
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
            "entregues": Metrica("Entregues no período", "0", "ordens concluídas"),
            "faturado": Metrica("Faturado", "R$ 0,00", "somando as entregas"),
            "lucro": Metrica("Lucro estimado", "R$ 0,00", "descontando as peças"),
            "prazo": Metrica("Prazo médio", "0 dias", "da entrada até a entrega"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        raiz.addLayout(grade)

        # ---------------------------------------------------- por técnico
        self.cartao = Cartao("Por técnico")
        self.grade = tabela(
            [
                "Técnico",
                "Entregues",
                "Faturado",
                "Peças",
                "Lucro",
                "Ticket médio",
                "Prazo",
                "Em aberto",
                "Atrasadas",
                "A conferir",
            ],
            estica=0,
            ordenar_por=(2, Qt.SortOrder.DescendingOrder),
        )
        # Um número no relatório sempre puxa a pergunta "quais ordens são essas?".
        self.grade.itemDoubleClicked.connect(self._abrir_fila_do_tecnico)
        self.grade.setToolTip("Dê dois cliques em um técnico para ver as ordens dele.")
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nada entregue neste período",
            "Escolha outro intervalo ou conclua uma ordem para ver os números.",
        )
        self.cartao.adicionar(self.vazio)

        self.abas = QTabWidget()
        self.abas.addTab(self.cartao, "Por técnico")
        self.abas.addTab(self._aba_vendedores(), "Por vendedor")
        self.abas.addTab(self._aba_produtos(), "Produtos vendidos")
        raiz.addWidget(self.abas, 1)

        rodape = QHBoxLayout()
        rodape.addWidget(
            rotulo(
                "As colunas de entrega olham o período escolhido; “em aberto”, “atrasadas” e "
                "“a conferir” mostram a situação de agora, independentemente das datas.",
                "Fraco",
                quebra=True,
            )
        )
        raiz.addLayout(rodape)

    def _abrir_fila_do_tecnico(self, item) -> None:
        nome = self.grade.item(item.row(), 0).text()
        # A linha sem dono não é um nome pesquisável.
        if nome != SEM_TECNICO:
            self.ver_ordens_do_tecnico.emit(nome)

    # --------------------------------------------------------- abas da loja

    def _aba_vendedores(self) -> QWidget:
        cartao = Cartao("Vendas por vendedor")

        self.grade_vendedores = tabela(
            [
                "Vendedor",
                "Vendas",
                "Itens",
                "Faturado",
                "Custo",
                "Lucro",
                "Ticket médio",
                "%",
                "Comissão",
            ],
            estica=0,
            ordenar_por=(3, Qt.SortOrder.DescendingOrder),
        )
        self.grade_vendedores.itemDoubleClicked.connect(self._abrir_vendas_do_vendedor)
        self.grade_vendedores.setToolTip("Dê dois cliques em um vendedor para ver as vendas dele.")
        cartao.adicionar(self.grade_vendedores)

        self.vazio_vendedores = mensagem_vazia(
            "Nada vendido neste período",
            "Escolha outro intervalo ou conclua uma venda no Balcão.",
        )
        cartao.adicionar(self.vazio_vendedores)

        self.aviso_comissao = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.aviso_comissao)
        return cartao

    def _aba_produtos(self) -> QWidget:
        cartao = Cartao("O que mais saiu")

        self.grade_produtos = tabela(
            ["Produto", "Tipo", "Categoria", "Unidades", "Faturado", "Custo", "Lucro", "Margem"],
            estica=0,
            ordenar_por=(4, Qt.SortOrder.DescendingOrder),
        )
        cartao.adicionar(self.grade_produtos)

        self.vazio_produtos = mensagem_vazia(
            "Nenhum produto vendido",
            "As vendas concluídas no período alimentam esta lista.",
        )
        cartao.adicionar(self.vazio_produtos)

        self.resumo_produtos = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.resumo_produtos)
        return cartao

    def _abrir_vendas_do_vendedor(self, item) -> None:
        nome = self.grade_vendedores.item(item.row(), 0).text()
        if nome != SEM_VENDEDOR:
            self.ver_vendas_do_vendedor.emit(nome)

    # -------------------------------------------------------------- período

    def _definir_periodo(self, inicio: date, fim: date) -> None:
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

    # ----------------------------------------------------------- atualização

    def atualizar(self) -> None:
        de = data_do_campo(self.de) or date.today()
        ate = data_do_campo(self.ate) or date.today()
        if de > ate:
            de, ate = ate, de

        linhas = self.repo.desempenho_por_tecnico(de, ate)

        entregues = sum(t["entregues"] for t in linhas)
        faturado = sum(t["faturado"] for t in linhas)
        lucro = sum(t["lucro"] for t in linhas)
        prazos = [t["dias_medios"] for t in linhas if t["entregues"]]

        self.metricas["entregues"].atualizar(str(entregues), periodo_extenso(de, ate))
        self.metricas["faturado"].atualizar(reais(faturado), "somando as entregas", tema.OK)
        self.metricas["lucro"].atualizar(
            reais(lucro),
            "descontando o custo das peças",
            tema.OK if lucro >= 0 else tema.PERIGO,
        )
        media = round(sum(prazos) / len(prazos), 1) if prazos else 0
        self.metricas["prazo"].atualizar(
            f"{media} dias".replace(".", ","), "da entrada até a entrega"
        )

        # Sem entregas e sem ordens abertas não há o que mostrar.
        com_movimento = [t for t in linhas if t["entregues"] or t["abertas"]]

        with preenchendo(self.grade):
            self.grade.setRowCount(len(com_movimento))
            for linha, dados in enumerate(com_movimento):
                entregou = bool(dados["entregues"])

                self.grade.setItem(linha, 0, celula(dados["tecnico"], negrito=True))
                self.grade.setItem(
                    linha,
                    1,
                    celula_numero(
                        dados["entregues"],
                        str(dados["entregues"]) if entregou else "—",
                        None if entregou else tema.TINTA_FRACA,
                    ),
                )

                # Quem não entregou nada no período não tem faturamento a
                # mostrar: um “R$ 0,00” em verde leria como resultado.
                if entregou:
                    self.grade.setItem(linha, 2, celula_valor(dados["faturado"], negrito=True))
                    self.grade.setItem(
                        linha, 3, celula_valor(dados["custo_produtos"], tema.TINTA_SUAVE)
                    )
                    self.grade.setItem(
                        linha,
                        4,
                        celula_valor(
                            dados["lucro"], tema.OK if dados["lucro"] >= 0 else tema.PERIGO
                        ),
                    )
                    self.grade.setItem(linha, 5, celula_valor(dados["ticket_medio"]))
                    self.grade.setItem(
                        linha,
                        6,
                        celula_numero(
                            int(dados["dias_medios"] * 10),
                            f"{dados['dias_medios']} dias".replace(".", ","),
                            tema.TINTA_SUAVE,
                        ),
                    )
                else:
                    for coluna in (2, 3, 4, 5, 6):
                        self.grade.setItem(linha, coluna, celula_numero(0, "—", tema.TINTA_FRACA))
                self.grade.setItem(linha, 7, celula_numero(dados["abertas"]))
                self.grade.setItem(
                    linha,
                    8,
                    celula_numero(
                        dados["atrasadas"],
                        str(dados["atrasadas"]) if dados["atrasadas"] else "—",
                        tema.PERIGO if dados["atrasadas"] else tema.TINTA_FRACA,
                        negrito=bool(dados["atrasadas"]),
                    ),
                )
                self.grade.setItem(
                    linha,
                    9,
                    celula_numero(
                        dados["conferencias_pendentes"],
                        str(dados["conferencias_pendentes"])
                        if dados["conferencias_pendentes"]
                        else "—",
                        tema.ALERTA if dados["conferencias_pendentes"] else tema.TINTA_FRACA,
                    ),
                )

        self.grade.setVisible(bool(com_movimento))
        self.vazio.setVisible(not com_movimento)

        self._preencher_vendedores(de, ate)
        self._preencher_produtos(de, ate)

    def _preencher_vendedores(self, de: date, ate: date) -> None:
        linhas = [
            linha
            for linha in self.repo.desempenho_por_vendedor(de, ate)
            if linha["vendas"] or linha["percentual"]
        ]

        with preenchendo(self.grade_vendedores):
            self.grade_vendedores.setRowCount(len(linhas))
            for indice, dados in enumerate(linhas):
                vendeu = bool(dados["vendas"])

                self.grade_vendedores.setItem(indice, 0, celula(dados["vendedor"], negrito=True))
                self.grade_vendedores.setItem(
                    indice,
                    1,
                    celula_numero(
                        dados["vendas"],
                        str(dados["vendas"]) if vendeu else "—",
                        None if vendeu else tema.TINTA_FRACA,
                    ),
                )
                self.grade_vendedores.setItem(
                    indice,
                    2,
                    celula_numero(
                        dados["itens"],
                        str(dados["itens"]) if vendeu else "—",
                        None if vendeu else tema.TINTA_FRACA,
                    ),
                )

                if vendeu:
                    self.grade_vendedores.setItem(
                        indice, 3, celula_valor(dados["faturado"], negrito=True)
                    )
                    self.grade_vendedores.setItem(
                        indice, 4, celula_valor(dados["custo"], tema.TINTA_SUAVE)
                    )
                    self.grade_vendedores.setItem(
                        indice,
                        5,
                        celula_valor(
                            dados["lucro"], tema.OK if dados["lucro"] >= 0 else tema.PERIGO
                        ),
                    )
                    self.grade_vendedores.setItem(indice, 6, celula_valor(dados["ticket_medio"]))
                else:
                    for coluna in (3, 4, 5, 6):
                        self.grade_vendedores.setItem(
                            indice, coluna, celula_numero(0, "—", tema.TINTA_FRACA)
                        )

                percentual = dados["percentual"]
                self.grade_vendedores.setItem(
                    indice,
                    7,
                    celula_numero(
                        round(percentual * 10),
                        f"{percentual}%".replace(".", ",") if percentual else "—",
                        tema.TINTA_SUAVE if percentual else tema.TINTA_FRACA,
                    ),
                )
                self.grade_vendedores.setItem(
                    indice,
                    8,
                    celula_valor(dados["comissao"], tema.MARCA, negrito=bool(dados["comissao"]))
                    if dados["comissao"]
                    else celula_numero(0, "—", tema.TINTA_FRACA),
                )

        self.grade_vendedores.setVisible(bool(linhas))
        self.vazio_vendedores.setVisible(not linhas)

        total = sum(dados["comissao"] for dados in linhas)
        self.aviso_comissao.setText(
            f"Comissão do período: {reais(total)}. "
            "O percentual de cada vendedor é definido em Configurações."
            if total
            else "Nenhum vendedor tem percentual de comissão definido em Configurações."
        )

    def _preencher_produtos(self, de: date, ate: date) -> None:
        linhas = self.repo.produtos_mais_vendidos(de, ate)

        with preenchendo(self.grade_produtos):
            self.grade_produtos.setRowCount(len(linhas))
            for indice, dados in enumerate(linhas):
                self.grade_produtos.setItem(indice, 0, celula(dados["nome"], negrito=True))
                self.grade_produtos.setItem(
                    indice, 1, celula(dados["tipo"].rotulo, cor=tema.TINTA_SUAVE)
                )
                self.grade_produtos.setItem(
                    indice, 2, celula(dados["categoria"], cor=tema.TINTA_SUAVE)
                )
                self.grade_produtos.setItem(indice, 3, celula_numero(dados["unidades"]))
                self.grade_produtos.setItem(
                    indice, 4, celula_valor(dados["faturado"], negrito=True)
                )
                self.grade_produtos.setItem(
                    indice, 5, celula_valor(dados["custo"], tema.TINTA_SUAVE)
                )
                self.grade_produtos.setItem(
                    indice,
                    6,
                    celula_valor(dados["lucro"], tema.OK if dados["lucro"] >= 0 else tema.PERIGO),
                )

                percentual = (
                    round(dados["lucro"] * 100 / dados["faturado"], 1) if dados["faturado"] else 0.0
                )
                self.grade_produtos.setItem(
                    indice,
                    7,
                    celula_numero(
                        round(percentual * 10),
                        f"{percentual}%".replace(".", ","),
                        tema.OK if percentual >= 0 else tema.PERIGO,
                    ),
                )

        self.grade_produtos.setVisible(bool(linhas))
        self.vazio_produtos.setVisible(not linhas)

        unidades = sum(dados["unidades"] for dados in linhas)
        faturado = sum(dados["faturado"] for dados in linhas)
        self.resumo_produtos.setText(
            f"{len(linhas)} produto(s) diferentes · {unidades} unidade(s) · {reais(faturado)}"
            if linhas
            else ""
        )
