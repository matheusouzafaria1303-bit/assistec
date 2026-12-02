"""Orçamentos: a proposta antes do compromisso.

Cobre os três casos de uma loja que também é assistência — só produto, só
serviço, e os dois na mesma folha. O que a tela responde é o que se perde de
vista quando o orçamento é um papel na gaveta: quanto está esperando resposta,
o que venceu sem ninguém ligar de volta, e quanto do que foi proposto virou
dinheiro.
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
from ..dominio import Papel, StatusOrcamento
from ..formato import data_curta, percentual, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_orcamento import DialogoOrcamento
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Etiqueta,
    Metrica,
    botao,
    campo_busca,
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
    selecionar_por_dado,
    tabela,
)

#: Cor de cada situação. O vencido tem cor própria porque é o único que o
#: sistema descobre sozinho — e é o que precisa de um telefonema.
#: Nome do par fundo/tinta de cada situação, resolvido ao pintar a linha.
CORES = {
    "Elaboração": ("REALCE", "TINTA_SUAVE"),
    "Entregue": ("ALERTA_FUNDO", "ALERTA"),
    "Aprovado": ("OK_FUNDO", "OK"),
    "Recusado": ("REALCE", "TINTA_FRACA"),
    "Vencido": ("PERIGO_FUNDO", "PERIGO"),
}

#: O filtro da lista. "Vencidos" não é um status guardado: é uma pergunta sobre
#: a data, e por isso entra aqui como opção e não no enum do domínio.
FILTROS: list[tuple[str, object]] = [
    ("Todos os orçamentos", None),
    *[(s.rotulo, s) for s in StatusOrcamento],
    ("Vencidos sem resposta", "VENCIDOS"),
]


class PaginaOrcamentos(QWidget):
    #: Pedidos de navegação: o orçamento aprovado leva para o documento gerado.
    abrir_ordem = Signal(int)
    abrir_venda = Signal(int)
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

        mes = botao("Mês atual")
        mes.clicked.connect(self._periodo_mes)
        tudo = botao("Tudo")
        tudo.clicked.connect(self._periodo_tudo)

        novo = botao("Novo orçamento", principal=True)
        novo.clicked.connect(self._novo)

        raiz.addWidget(
            CabecalhoPagina(
                "Orçamentos",
                "Propostas de produto, de serviço e mistas — e o que cada uma virou.",
                [
                    campo_com_rotulo("De", self.de),
                    campo_com_rotulo("Até", self.ate),
                    mes,
                    tudo,
                    novo,
                ],
            )
        )

        self.metricas = {
            "esperando": Metrica("Esperando resposta", "R$ 0,00", "0 orçamento(s)"),
            "vencidos": Metrica("Vencidos sem resposta", "R$ 0,00", "0 orçamento(s)"),
            "aprovados": Metrica("Aprovados", "R$ 0,00", "0 orçamento(s)"),
            "conversao": Metrica("Conversão", "0%", "dos respondidos"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas.values():
            linha.addWidget(metrica)
        raiz.addLayout(linha)

        self.busca = campo_busca("Número, cliente, aparelho ou observação")
        self.busca.textChanged.connect(self.atualizar)

        self.filtro = combo(FILTROS)
        self.filtro.currentIndexChanged.connect(self.atualizar)

        filtros = QHBoxLayout()
        filtros.addWidget(self.busca)
        filtros.addWidget(self.filtro)
        filtros.addStretch(1)

        self.cartao = Cartao("Propostas")
        self.cartao.adicionar(filtros)

        self.grade = tabela(
            [
                "Orçamento",
                "Criado",
                "Cliente",
                "Contém",
                "Vale até",
                "Situação",
                "Total",
            ],
            estica=2,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemDoubleClicked.connect(lambda _: self._editar())
        self.grade.itemSelectionChanged.connect(self._ao_escolher)
        self.grade.setToolTip("Dê dois cliques para abrir a proposta.")
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhum orçamento no período",
            "Faça uma proposta em “Novo orçamento” ou amplie o intervalo.",
        )
        self.cartao.adicionar(self.vazio)
        self.cartao.adicionar(self._acoes())
        raiz.addWidget(self.cartao, 1)

        self.detalhe = Cartao("O que está proposto")
        self.grade_itens = tabela(
            ["Tipo", "Descrição", "Qtd.", "Unitário", "Subtotal"], estica=1, ordenavel=False
        )
        self.detalhe.adicionar(self.grade_itens)
        self.texto_detalhe = rotulo("", "Suave", quebra=True)
        self.detalhe.adicionar(self.texto_detalhe)
        self.detalhe.setVisible(False)
        raiz.addWidget(self.detalhe)

        self.atualizar()

    def _acoes(self) -> QHBoxLayout:
        acoes = QHBoxLayout()
        acoes.addStretch(1)

        editar = botao("Abrir")
        editar.clicked.connect(self._editar)
        acoes.addWidget(editar)

        imprimir = botao("Imprimir")
        imprimir.clicked.connect(self._imprimir)
        acoes.addWidget(imprimir)

        self.entregar = botao("Entreguei ao cliente")
        self.entregar.clicked.connect(self._entregar)
        acoes.addWidget(self.entregar)

        self.aprovar = botao("Cliente aprovou", principal=True)
        self.aprovar.clicked.connect(self._aprovar)
        acoes.addWidget(self.aprovar)

        self.recusar = botao("Cliente recusou")
        self.recusar.clicked.connect(self._recusar)
        acoes.addWidget(self.recusar)

        self.ir_para_documento = botao("Abrir o que virou")
        self.ir_para_documento.clicked.connect(self._abrir_documento)
        self.ir_para_documento.setVisible(False)
        acoes.addWidget(self.ir_para_documento)

        duplicar = botao("Duplicar")
        duplicar.setToolTip("Cria uma cópia — o caminho da revisão de preço.")
        duplicar.clicked.connect(self._duplicar)
        acoes.addWidget(duplicar)

        excluir = botao("Excluir", perigo=True)
        excluir.clicked.connect(self._excluir)
        acoes.addWidget(excluir)
        return acoes

    # ------------------------------------------------------------- períodos

    def _periodo_mes(self) -> None:
        hoje = date.today()
        self.de.blockSignals(True)
        definir_data(self.de, hoje.replace(day=1))
        self.de.blockSignals(False)
        definir_data(self.ate, hoje)
        self.atualizar()

    def _periodo_tudo(self) -> None:
        self.de.blockSignals(True)
        definir_data(self.de, date(2000, 1, 1))
        self.de.blockSignals(False)
        definir_data(self.ate, date.today())
        self.atualizar()

    # ---------------------------------------------------------------- ações

    def _escolhido(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return self.repo.obter_orcamento(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _exigir(self, acao: str):
        orcamento = self._escolhido()
        if orcamento is None:
            QMessageBox.information(
                self, "Nenhum orçamento escolhido", f"Selecione o orçamento que quer {acao}."
            )
        return orcamento

    def _novo(self) -> None:
        dialogo = DialogoOrcamento(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=dialogo.orcamento_id)

    def _editar(self) -> None:
        orcamento = self._exigir("abrir")
        if orcamento is None:
            return

        if orcamento.status is StatusOrcamento.APROVADO:
            QMessageBox.information(
                self,
                "Orçamento aprovado",
                f"{orcamento.identificacao} já virou {orcamento.virou} e não muda mais.\n\n"
                "Para propor outro preço, use Duplicar: a proposta nova nasce "
                "com as mesmas linhas e o histórico da anterior fica.",
            )
            return

        dialogo = DialogoOrcamento(self, self.repo, orcamento)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=orcamento.id)

    def _entregar(self) -> None:
        orcamento = self._exigir("marcar como entregue")
        if orcamento is None:
            return

        self.repo.mudar_status_do_orcamento(orcamento.id, StatusOrcamento.ENVIADO)
        self.atualizar(selecionar=orcamento.id)

    def _recusar(self) -> None:
        orcamento = self._exigir("marcar como recusado")
        if orcamento is None:
            return

        resposta = QMessageBox.question(
            self,
            "Cliente recusou",
            f"Registrar que {orcamento.cliente_nome or 'o cliente'} não aprovou "
            f"{orcamento.identificacao}?\n\n"
            "A proposta fica guardada: é ela que mostra quanto a loja está "
            "perdendo por preço.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.mudar_status_do_orcamento(orcamento.id, StatusOrcamento.RECUSADO)
            self.atualizar(selecionar=orcamento.id)

    def _aprovar(self) -> None:
        orcamento = self._exigir("aprovar")
        if orcamento is None:
            return

        if orcamento.status is StatusOrcamento.APROVADO:
            QMessageBox.information(
                self,
                "Já aprovado",
                f"{orcamento.identificacao} já virou {orcamento.virou}.",
            )
            return

        if orcamento.expirado:
            resposta = QMessageBox.question(
                self,
                "Orçamento vencido",
                f"{orcamento.identificacao} valia até "
                f"{data_curta(orcamento.validade_ate)}.\n\n"
                "Aprovar assim mesmo, com os preços daquele dia?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        destinos = self.repo.destinos_do_orcamento(orcamento)
        destino, tecnico = self._perguntar_destino(orcamento, destinos)
        if destino is None:
            return

        try:
            gerado = self.repo.aprovar_orcamento(orcamento.id, destino, tecnico)
        except ValueError as erro:
            QMessageBox.warning(self, "Não deu para aprovar", str(erro))
            return

        self.dados_alterados.emit()
        self.atualizar(selecionar=orcamento.id)

        if gerado["destino"] == "ORDEM":
            aviso = QMessageBox.question(
                self,
                "Ordem de serviço aberta",
                f"{orcamento.identificacao} virou uma ordem de serviço com a mão "
                "de obra e as peças da proposta.\n\nAbrir a ordem agora?",
            )
            if aviso == QMessageBox.StandardButton.Yes:
                self.abrir_ordem.emit(gerado["id"])
        else:
            aviso = QMessageBox.question(
                self,
                "Venda aberta no balcão",
                f"{orcamento.identificacao} virou uma venda em atendimento — "
                "falta receber.\n\nIr para o Balcão agora?",
            )
            if aviso == QMessageBox.StandardButton.Yes:
                self.abrir_venda.emit(gerado["id"])

    def _perguntar_destino(self, orcamento, destinos: list[str]) -> tuple[str | None, str]:
        """Só pergunta quando há mesmo escolha; com um destino só, segue."""
        if "ORDEM" not in destinos:
            return "VENDA", ""

        motivo = (
            "tem serviço no meio"
            if orcamento.tem_servico
            else f"é para o {orcamento.aparelho_descricao}"
        )
        caixa = QMessageBox(self)
        caixa.setWindowTitle("O que este orçamento vira")
        caixa.setText(
            f"{orcamento.identificacao} {motivo}.\n\n"
            "Vai para a bancada como ordem de serviço, ou sai agora pelo "
            "balcão como venda?"
        )
        ordem = caixa.addButton("Ordem de serviço", QMessageBox.ButtonRole.AcceptRole)
        venda = caixa.addButton("Venda no balcão", QMessageBox.ButtonRole.AcceptRole)
        caixa.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        caixa.exec()

        if caixa.clickedButton() is ordem:
            return "ORDEM", self._escolher_tecnico()
        if caixa.clickedButton() is venda:
            return "VENDA", ""
        return None, ""

    def _escolher_tecnico(self) -> str:
        """Quem vai receber a ordem. Sem ninguém escolhido, ela nasce sem dono."""
        tecnicos = self.repo.nomes_por_papel(Papel.TECNICO)
        if not tecnicos:
            return ""

        from PySide6.QtWidgets import QInputDialog

        nome, confirmou = QInputDialog.getItem(
            self,
            "Técnico da ordem",
            "Quem vai fazer o serviço?",
            ["Definir depois", *tecnicos],
            0,
            False,
        )
        return "" if not confirmou or nome == "Definir depois" else nome

    def _abrir_documento(self) -> None:
        orcamento = self._exigir("abrir")
        if orcamento is None:
            return
        if orcamento.ordem_id:
            self.abrir_ordem.emit(orcamento.ordem_id)
        elif orcamento.venda_id:
            self.abrir_venda.emit(orcamento.venda_id)

    def _duplicar(self) -> None:
        orcamento = self._exigir("duplicar")
        if orcamento is None:
            return

        novo = self.repo.duplicar_orcamento(orcamento.id)
        self.dados_alterados.emit()
        self.atualizar(selecionar=novo)
        QMessageBox.information(
            self,
            "Cópia criada",
            f"O {orcamento.identificacao} foi copiado. Ajuste os preços e "
            "entregue a proposta nova.",
        )

    def _excluir(self) -> None:
        orcamento = self._exigir("excluir")
        if orcamento is None:
            return

        resposta = QMessageBox.question(
            self, "Excluir orçamento", f"Apagar {orcamento.identificacao} de vez?"
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        try:
            self.repo.remover_orcamento(orcamento.id)
        except ValueError as erro:
            QMessageBox.warning(self, "Não deu para excluir", str(erro))
            return

        self.dados_alterados.emit()
        self.atualizar()

    def _imprimir(self) -> None:
        orcamento = self._exigir("imprimir")
        if orcamento is None:
            return

        from .impressao import imprimir_orcamento

        imprimir_orcamento(self, self.repo, orcamento, self.loja)

    # ----------------------------------------------------------- atualização

    def atualizar(self, selecionar: int | None = None) -> None:
        escolha = self.filtro.currentData()
        de = data_do_campo(self.de)
        ate = data_do_campo(self.ate)

        orcamentos = self.repo.listar_orcamentos(
            busca=self.busca.text(),
            status=escolha if isinstance(escolha, StatusOrcamento) else None,
            apenas_vencidos=escolha == "VENCIDOS",
            de=de,
            ate=ate,
        )

        with preenchendo(self.grade):
            self.grade.setRowCount(len(orcamentos))
            for linha, orcamento in enumerate(orcamentos):
                self.grade.setItem(
                    linha,
                    0,
                    celula(orcamento.identificacao, negrito=True, dado=orcamento.id),
                )
                self.grade.setItem(linha, 1, celula_data(orcamento.criado_em.date()))
                self.grade.setItem(linha, 2, celula(orcamento.cliente_nome or "Consumidor"))
                self.grade.setItem(
                    linha,
                    3,
                    celula(orcamento.composicao, dica=orcamento.aparelho_descricao),
                )
                self.grade.setItem(
                    linha,
                    4,
                    celula_data(
                        orcamento.validade_ate,
                        cor=tema.PERIGO if orcamento.expirado else None,
                    ),
                )

                fundo, tinta = tema.cores(
                    *CORES.get(orcamento.situacao_curta, ("REALCE", "TINTA_SUAVE"))
                )
                selo = Etiqueta(orcamento.situacao_curta, fundo, tinta)
                selo.setToolTip(orcamento.situacao)
                # O item mede a coluna; sem ele a etiqueta sai cortada.
                self.grade.setItem(linha, 5, celula(orcamento.situacao_curta))
                self.grade.setCellWidget(linha, 5, selo)
                self.grade.setItem(linha, 6, celula_valor(orcamento.total, negrito=True))

        self.grade.setVisible(bool(orcamentos))
        self.vazio.setVisible(not orcamentos)

        # Sem linha escolhida a ficha some e metade dos botões fica cinza; a
        # primeira da lista serve de ponto de partida.
        if orcamentos and (selecionar is None or selecionar_por_dado(self.grade, selecionar) < 0):
            self.grade.selectRow(0)

        self._preencher_metricas(de, ate)
        self._ao_escolher()

    def _preencher_metricas(self, de: date | None, ate: date | None) -> None:
        resumo = self.repo.resumo_de_orcamentos(de, ate)

        self.metricas["esperando"].atualizar(
            reais(resumo["valor_esperando"]),
            f"{resumo['esperando']} orçamento(s)",
            tema.ALERTA if resumo["esperando"] else None,
        )
        self.metricas["vencidos"].atualizar(
            reais(resumo["valor_vencido"]),
            f"{resumo['vencidos']} sem resposta",
            tema.PERIGO if resumo["vencidos"] else None,
        )
        self.metricas["aprovados"].atualizar(
            reais(resumo["valor_aprovado"]),
            f"{resumo['aprovados']} orçamento(s)",
            tema.OK if resumo["aprovados"] else None,
        )
        self.metricas["conversao"].atualizar(
            percentual(resumo["conversao"], casas=0),
            f"{resumo['aprovados']} de {resumo['aprovados'] + resumo['recusados']} respondidos",
        )

    def _ao_escolher(self) -> None:
        orcamento = self._escolhido()

        self.detalhe.setVisible(orcamento is not None)
        self.ir_para_documento.setVisible(
            orcamento is not None and bool(orcamento.ordem_id or orcamento.venda_id)
        )
        respondivel = orcamento is not None and orcamento.status is not StatusOrcamento.APROVADO
        for acao in (self.entregar, self.aprovar, self.recusar):
            acao.setEnabled(respondivel)

        if orcamento is None:
            return

        with preenchendo(self.grade_itens):
            self.grade_itens.setRowCount(len(orcamento.itens))
            for linha, item in enumerate(orcamento.itens):
                self.grade_itens.setItem(linha, 0, celula(item.tipo.rotulo))
                self.grade_itens.setItem(linha, 1, celula(item.descricao, negrito=True))
                self.grade_itens.setItem(linha, 2, celula(str(item.quantidade)))
                self.grade_itens.setItem(linha, 3, celula_valor(item.valor_unitario))
                self.grade_itens.setItem(linha, 4, celula_valor(item.subtotal))

        self._ajustar_altura()
        self.texto_detalhe.setText(self._resumo(orcamento))

    def _ajustar_altura(self) -> None:
        """A tabela cresce com o que tem dentro, até um teto.

        Altura fixa deixava cem pixels de nada embaixo de um orçamento de duas
        linhas — e roubava da lista, que é o que a tela existe para mostrar.
        """
        linhas = sum(self.grade_itens.rowHeight(i) for i in range(self.grade_itens.rowCount()))
        cabecalho = self.grade_itens.horizontalHeader().height()
        self.grade_itens.setFixedHeight(max(80, min(cabecalho + linhas + 6, 210)))

    def _resumo(self, orcamento) -> str:
        partes = [f"<b>{orcamento.identificacao}</b> · {orcamento.composicao}"]
        if orcamento.total_produtos:
            partes.append(f"produtos {reais(orcamento.total_produtos)}")
        if orcamento.total_servicos:
            partes.append(f"serviços {reais(orcamento.total_servicos)}")
        if orcamento.desconto:
            partes.append(f"desconto {reais(orcamento.desconto)}")
        partes.append(f"<b>total {reais(orcamento.total)}</b>")

        linhas = [" · ".join(partes)]

        if orcamento.validade_ate and orcamento.status.esperando:
            dias = orcamento.dias_para_vencer
            if orcamento.expirado:
                linhas.append(
                    f"<span style='color:{tema.PERIGO}'>Venceu em "
                    f"{data_curta(orcamento.validade_ate)} — "
                    f"{abs(dias)} dia(s) atrás. Vale um telefonema.</span>"
                )
            else:
                linhas.append(f"Vale até {data_curta(orcamento.validade_ate)} — {dias} dia(s).")

        if orcamento.prazo_entrega:
            linhas.append(f"Prazo de entrega: {orcamento.prazo_entrega}")
        if orcamento.observacao:
            linhas.append(orcamento.observacao)
        if orcamento.virou:
            linhas.append(
                f"<span style='color:{tema.OK}'>Aprovado — virou {orcamento.virou}.</span>"
            )

        return "<br>".join(linhas)


__all__ = ["CORES", "FILTROS", "PaginaOrcamentos"]
