"""Notas fiscais: o que foi emitido, o que está em processamento e o que caiu.

A emissão é assíncrona — a nota nasce em processamento e só depois é
autorizada ou recusada. Por isso esta tela existe: sem um lugar que mostre o
estado de cada uma, a loja só descobriria a recusa quando o cliente cobrasse a
nota.

Ao abrir, a tela consulta sozinha tudo que ainda estava processando. Quem
emitiu e fechou o sistema encontra o resultado esperando.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .. import configuracao, focusnfe
from ..configuracao import ConfigLoja
from ..dominio import StatusVenda, TipoNota
from ..emissao import Emissor, endereco_do_arquivo
from ..formato import data_hora, reais
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Etiqueta,
    Metrica,
    alinhar_pela_base,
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

#: A cor de cada estado. Recusada e processando pedem alguém; autorizada, não.
#: Nome do par fundo/tinta de cada situação da nota, resolvido ao pintar.
CORES = {
    focusnfe.AUTORIZADO: ("OK_FUNDO", "OK"),
    focusnfe.PROCESSANDO: ("ALERTA_FUNDO", "ALERTA"),
    focusnfe.ERRO: ("PERIGO_FUNDO", "PERIGO"),
    focusnfe.CANCELADO: ("REALCE", "TINTA_FRACA"),
}


class PaginaNotas(QWidget):
    abrir_ordem = Signal(int)
    ir_para = Signal(str)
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

        emitir = botao("Emitir nota", principal=True)
        emitir.clicked.connect(self._emitir)

        raiz.addWidget(
            CabecalhoPagina(
                "Notas fiscais",
                "O que foi emitido pela Focus NFe, com o XML e o DANFE de cada uma.",
                [
                    campo_com_rotulo("De", self.de),
                    campo_com_rotulo("Até", self.ate),
                    mes,
                    tudo,
                    emitir,
                ],
            )
        )

        self.aviso = rotulo("", "Fraco", quebra=True)
        raiz.addWidget(self.aviso)

        self.metricas = {
            "autorizadas": Metrica("Autorizadas", "0", "no período"),
            "valor": Metrica("Valor faturado", "R$ 0,00", "somando as autorizadas"),
            "processando": Metrica("Processando", "0", "aguardando a SEFAZ"),
            "recusadas": Metrica("Recusadas", "0", "precisam de conserto"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas.values():
            linha.addWidget(metrica)
        raiz.addLayout(linha)

        self.busca = campo_busca("Número, chave, cliente ou mensagem da SEFAZ")
        self.busca.textChanged.connect(self.atualizar)

        self.filtro = combo(
            [
                ("Todas as notas", None),
                *[(t.rotulo, t) for t in TipoNota],
                ("Só as autorizadas", focusnfe.AUTORIZADO),
                ("Só as recusadas", focusnfe.ERRO),
                ("Só as que estão processando", focusnfe.PROCESSANDO),
            ]
        )
        self.filtro.currentIndexChanged.connect(self.atualizar)

        filtros = QHBoxLayout()
        filtros.addWidget(self.busca)
        filtros.addWidget(self.filtro)
        filtros.addStretch(1)

        self.cartao = Cartao("Emitidas")
        self.cartao.adicionar(alinhar_pela_base(filtros))

        self.grade = tabela(
            ["Nota", "Enviada", "Tipo", "Origem", "Cliente", "Situação", "Valor"],
            estica=4,
            ordenar_por=(1, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemSelectionChanged.connect(self._ao_escolher)
        self.grade.itemDoubleClicked.connect(lambda _: self._abrir_danfe())
        self.grade.setToolTip("Dê dois cliques para abrir o DANFE.")
        self.cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhuma nota no período",
            "Use “Emitir nota” para faturar uma venda concluída ou uma ordem entregue.",
        )
        self.cartao.adicionar(self.vazio)
        self.cartao.adicionar(self._acoes())

        self.detalhe = rotulo("", "Suave", quebra=True)
        self.cartao.adicionar(self.detalhe)
        raiz.addWidget(self.cartao, 1)

        self.atualizar()

    def _acoes(self) -> QHBoxLayout:
        acoes = QHBoxLayout()
        acoes.addStretch(1)

        self.consultar = botao("Consultar de novo")
        self.consultar.setToolTip("Pergunta à Focus em que pé está esta nota.")
        self.consultar.clicked.connect(self._consultar)
        acoes.addWidget(self.consultar)

        self.abrir_pdf = botao("Abrir DANFE")
        self.abrir_pdf.clicked.connect(self._abrir_danfe)
        acoes.addWidget(self.abrir_pdf)

        self.abrir_xml = botao("Abrir XML")
        self.abrir_xml.clicked.connect(self._abrir_xml)
        acoes.addWidget(self.abrir_xml)

        self.reenviar = botao("Enviar de novo")
        self.reenviar.setToolTip("Para a nota recusada, depois de corrigir o cadastro.")
        self.reenviar.clicked.connect(self._reenviar)
        acoes.addWidget(self.reenviar)

        self.cancelar = botao("Cancelar na SEFAZ", perigo=True)
        self.cancelar.clicked.connect(self._cancelar)
        acoes.addWidget(self.cancelar)

        return acoes

    # ------------------------------------------------------------ emissor

    def _emissor(self) -> Emissor:
        """Montado a cada uso: o token e o ambiente podem ter mudado."""
        self.loja = configuracao.carregar(self.repo)
        return Emissor(self.repo, self.loja, configuracao.carregar_focus(self.repo))

    # ------------------------------------------------------------- ações

    def _escolhida(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return self.repo.obter_nota(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _exigir(self, acao: str):
        nota = self._escolhida()
        if nota is None:
            QMessageBox.information(
                self, "Nenhuma nota escolhida", f"Selecione a nota que quer {acao}."
            )
        return nota

    def _emitir(self) -> None:
        """Pergunta o que faturar e emite — depois de conferir o que falta."""
        emissor = self._emissor()
        if not emissor.configurado:
            QMessageBox.warning(
                self,
                "Falta o token da Focus",
                "Sem o token da conta, o sistema não tem como emitir.\n\n"
                "Ele fica em Configurações → Nota fiscal.",
            )
            self.ir_para.emit("config")
            return

        escolha = self._escolher_documento()
        if escolha is None:
            return

        tipo, alvo = escolha
        faltas = (
            emissor.pendencias_da_venda(alvo)
            if tipo is TipoNota.NFE
            else emissor.pendencias_da_ordem(alvo)
        )
        if faltas and not self._confirmar_apesar_das_faltas(faltas):
            return

        if not self._confirmar_ambiente(emissor):
            return

        try:
            nota = (
                emissor.emitir_venda(alvo) if tipo is TipoNota.NFE else emissor.emitir_ordem(alvo)
            )
        except focusnfe.ErroDaFocus as erro:
            QMessageBox.warning(self, "A nota não saiu", str(erro))
            self.atualizar()
            return

        self.dados_alterados.emit()
        self.atualizar(selecionar=nota.id)
        QMessageBox.information(
            self,
            "Nota enviada",
            "A nota foi aceita e está sendo processada pela SEFAZ.\n\n"
            "Esta tela consulta sozinha ao abrir; use “Consultar de novo” "
            "para ver o resultado agora.",
        )

    def _escolher_documento(self):
        """O que faturar: uma venda concluída ou uma ordem entregue."""
        vendas = [
            v
            for v in self.repo.listar_vendas(status=StatusVenda.CONCLUIDA)
            if self.repo.nota_da_venda(v.id) is None
        ]
        ordens = [
            o
            for o in self.repo.listar_ordens()
            if o.entregue_em and o.valor_servico and self.repo.nota_da_ordem(o.id) is None
        ]

        opcoes = [
            f"Venda {v.identificacao} · {v.cliente_nome or 'Consumidor'} · {reais(v.total)}"
            for v in vendas
        ] + [
            f"Serviço {o.identificacao} · {o.cliente_nome} · {reais(o.valor_servico)}"
            for o in ordens
        ]

        if not opcoes:
            QMessageBox.information(
                self,
                "Nada a faturar",
                "Não há venda concluída nem ordem entregue sem nota.\n\n"
                "A nota de produto sai de uma venda; a de serviço, de uma ordem "
                "entregue com mão de obra.",
            )
            return None

        escolhido, confirmou = QInputDialog.getItem(
            self, "Emitir nota", "O que vai ser faturado?", opcoes, 0, False
        )
        if not confirmou:
            return None

        indice = opcoes.index(escolhido)
        if indice < len(vendas):
            return TipoNota.NFE, self.repo.obter_venda(vendas[indice].id)
        return TipoNota.NFSE, self.repo.obter_ordem(ordens[indice - len(vendas)].id)

    def _confirmar_apesar_das_faltas(self, faltas: list[str]) -> bool:
        resposta = QMessageBox.question(
            self,
            "Faltam dados para a nota",
            "A SEFAZ provavelmente vai recusar:\n\n· "
            + "\n· ".join(faltas[:8])
            + ("\n· …" if len(faltas) > 8 else "")
            + "\n\nEnviar assim mesmo?",
        )
        return resposta == QMessageBox.StandardButton.Yes

    def _confirmar_ambiente(self, emissor: Emissor) -> bool:
        """Em produção a nota vale de verdade — e isso é dito antes, não depois."""
        if emissor.ambiente != "producao":
            return True

        resposta = QMessageBox.question(
            self,
            "Emitir em produção",
            "Esta nota é um documento fiscal de verdade, em nome da loja, e só "
            "pode ser cancelada em até 24 horas.\n\nEmitir?",
        )
        return resposta == QMessageBox.StandardButton.Yes

    def _consultar(self) -> None:
        nota = self._exigir("consultar")
        if nota is None:
            return

        try:
            atualizada = self._emissor().atualizar(nota)
        except focusnfe.ErroDaFocus as erro:
            QMessageBox.warning(self, "Não deu para consultar", str(erro))
            return

        self.atualizar(selecionar=atualizada.id)

    def _reenviar(self) -> None:
        nota = self._exigir("enviar de novo")
        if nota is None:
            return

        if nota.autorizada:
            QMessageBox.information(
                self,
                "Nota já autorizada",
                f"A {nota.identificacao} já está autorizada. Reenviar não muda nada.",
            )
            return

        emissor = self._emissor()
        try:
            if nota.venda_id:
                atualizada = emissor.emitir_venda(self.repo.obter_venda(nota.venda_id))
            else:
                atualizada = emissor.emitir_ordem(self.repo.obter_ordem(nota.ordem_id))
        except focusnfe.ErroDaFocus as erro:
            QMessageBox.warning(self, "A nota não saiu", str(erro))
            return

        self.atualizar(selecionar=atualizada.id)

    def _cancelar(self) -> None:
        nota = self._exigir("cancelar")
        if nota is None:
            return

        if not nota.autorizada:
            QMessageBox.information(
                self,
                "Nada a cancelar",
                "Só nota autorizada se cancela. Esta está como "
                f"“{focusnfe.ROTULO_DO_ESTADO.get(nota.status, nota.status)}”.",
            )
            return

        justificativa, confirmou = QInputDialog.getText(
            self,
            "Cancelar na SEFAZ",
            "Por que esta nota está sendo cancelada?\n"
            "A SEFAZ exige de 15 a 255 letras, e o texto fica gravado na nota.",
        )
        if not confirmou:
            return

        try:
            atualizada = self._emissor().cancelar(nota, justificativa)
        except focusnfe.ErroDaFocus as erro:
            QMessageBox.warning(self, "Não deu para cancelar", str(erro))
            return

        self.dados_alterados.emit()
        self.atualizar(selecionar=atualizada.id)

    def _abrir_danfe(self) -> None:
        self._abrir(lambda nota: nota.caminho_pdf, "DANFE")

    def _abrir_xml(self) -> None:
        self._abrir(lambda nota: nota.caminho_xml, "XML")

    def _abrir(self, escolher, nome: str) -> None:
        nota = self._exigir(f"abrir o {nome} de")
        if nota is None:
            return

        caminho = escolher(nota)
        if not caminho:
            QMessageBox.information(
                self,
                f"Sem {nome}",
                f"Esta nota ainda não tem {nome} — ele aparece depois de autorizada.",
            )
            return

        endereco = endereco_do_arquivo(caminho, configuracao.carregar_focus(self.repo))
        QDesktopServices.openUrl(QUrl(endereco))

    # ----------------------------------------------------------- períodos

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

    # --------------------------------------------------------- atualização

    def atualizar(self, selecionar: int | None = None) -> None:
        emissor = self._emissor()
        self._mostrar_ambiente(emissor)

        # Quem emitiu e fechou o sistema encontra o resultado pronto.
        if emissor.configurado:
            emissor.atualizar_pendentes()

        escolha = self.filtro.currentData()
        notas = self.repo.listar_notas(
            busca=self.busca.text(),
            tipo=escolha if isinstance(escolha, TipoNota) else None,
            status=escolha if isinstance(escolha, str) else "",
            de=data_do_campo(self.de),
            ate=data_do_campo(self.ate),
        )

        with preenchendo(self.grade):
            self.grade.setRowCount(len(notas))
            for linha, nota in enumerate(notas):
                self.grade.setItem(linha, 0, celula(nota.identificacao, negrito=True, dado=nota.id))
                self.grade.setItem(linha, 1, celula_data(nota.enviada_em.date()))
                self.grade.setItem(linha, 2, celula(nota.tipo.sigla))
                self.grade.setItem(linha, 3, celula(nota.documento_origem or "—"))
                self.grade.setItem(linha, 4, celula(nota.cliente_nome or "Consumidor"))

                situacao = focusnfe.ROTULO_DO_ESTADO.get(nota.status, nota.status or "—")
                fundo, tinta = tema.cores(*CORES.get(nota.status, ("REALCE", "TINTA_SUAVE")))
                selo = Etiqueta(situacao, fundo, tinta)
                selo.setToolTip(nota.mensagem or situacao)
                self.grade.setCellWidget(linha, 5, selo)

                self.grade.setItem(linha, 6, celula_valor(nota.valor, negrito=True))

        self.grade.setVisible(bool(notas))
        self.vazio.setVisible(not notas)

        if notas and (selecionar is None or selecionar_por_dado(self.grade, selecionar) < 0):
            self.grade.selectRow(0)

        self._preencher_metricas(notas)
        self._ao_escolher()

    def _mostrar_ambiente(self, emissor: Emissor) -> None:
        if not emissor.configurado:
            self.aviso.setText(
                "Falta o token da Focus NFe — sem ele o sistema não emite. "
                "Configurações → Nota fiscal."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
            return

        if emissor.ambiente == "producao":
            self.aviso.setText(
                "Emitindo em PRODUÇÃO: as notas desta tela são documentos fiscais de verdade."
            )
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        else:
            self.aviso.setText(
                "Emitindo em homologação: as notas servem para testar e não têm valor fiscal."
            )
            self.aviso.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

    def _preencher_metricas(self, notas) -> None:
        autorizadas = [n for n in notas if n.autorizada]
        processando = [n for n in notas if n.processando]
        recusadas = [n for n in notas if n.recusada]

        self.metricas["autorizadas"].atualizar(
            str(len(autorizadas)), "no período", tema.OK if autorizadas else None
        )
        self.metricas["valor"].atualizar(
            reais(sum(n.valor for n in autorizadas)), "somando as autorizadas"
        )
        self.metricas["processando"].atualizar(
            str(len(processando)),
            "aguardando a SEFAZ",
            tema.ALERTA if processando else None,
        )
        self.metricas["recusadas"].atualizar(
            str(len(recusadas)),
            "precisam de conserto",
            tema.PERIGO if recusadas else None,
        )

    def _ao_escolher(self) -> None:
        nota = self._escolhida()

        self.abrir_pdf.setEnabled(bool(nota and nota.caminho_pdf))
        self.abrir_xml.setEnabled(bool(nota and nota.caminho_xml))
        self.cancelar.setEnabled(bool(nota and nota.autorizada))
        self.reenviar.setEnabled(bool(nota and not nota.autorizada))
        self.consultar.setEnabled(nota is not None)

        if nota is None:
            self.detalhe.setText("")
            return

        partes = [
            f"<b>{nota.identificacao}</b>",
            focusnfe.ROTULO_DO_ESTADO.get(nota.status, nota.status),
            f"enviada em {data_hora(nota.enviada_em)}",
        ]
        linhas = [" · ".join(partes)]

        if nota.chave:
            linhas.append(f"Chave: {nota.chave}")
        if nota.mensagem:
            cor = tema.PERIGO if nota.recusada else tema.TINTA_SUAVE
            linhas.append(f"<span style='color:{cor}'>{nota.mensagem}</span>")
        if not nota.de_verdade:
            linhas.append(
                f"<span style='color:{tema.ALERTA}'>Emitida em homologação: "
                "não tem valor fiscal.</span>"
            )

        self.detalhe.setText("<br>".join(linhas))


__all__ = ["CORES", "PaginaNotas"]
