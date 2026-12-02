"""Emissão e histórico das licenças.

A tela existe para uma sequência curta: escolher a loja, emitir, copiar o texto
e mandar. Tudo o mais — a data sugerida, a tolerância, o plano — vem do que já
está no contrato, para que emitir não vire um formulário.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from assistec.ui import tema
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    alinhar_pela_base,
    botao,
    celula,
    celula_data,
    combo,
    mensagem_vazia,
    preenchendo,
    rotulo,
    selecionar_por_dado,
    tabela,
)

from .. import chaves
from ..dominio import Assinatura, SituacaoCliente
from ..emissor import emitir_avaliacao, emitir_para, proximo_vencimento
from ..repositorio import Repositorio
from .dialogos import DialogoEmitirLicenca

#: Nome da cor de cada situação da licença, resolvido ao pintar a linha.
CORES: dict[str, tuple[str, str]] = {
    "Vigente": ("OK_FUNDO", "OK"),
    "Na tolerância": ("ALERTA_FUNDO", "ALERTA"),
    "Vencida": ("PERIGO_FUNDO", "PERIGO"),
    "Revogada": ("REALCE", "TINTA_FRACA"),
}


class PaginaLicencas(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        emitir = botao("Emitir licença", principal=True)
        emitir.clicked.connect(self.emitir)

        raiz.addWidget(
            CabecalhoPagina(
                "Licenças",
                "O documento assinado que libera o sistema na loja. Vale sem internet.",
                [emitir],
            )
        )

        filtro = QHBoxLayout()
        filtro.setSpacing(10)

        self.loja = combo([])
        self.loja.currentIndexChanged.connect(self.atualizar)
        filtro.addWidget(self.loja, 1)

        self.avaliacao = botao("Emitir avaliação de 30 dias")
        self.avaliacao.clicked.connect(self.emitir_avaliacao)
        filtro.addWidget(self.avaliacao)

        self.aviso = rotulo("", "Suave")
        filtro.addWidget(self.aviso)
        raiz.addLayout(alinhar_pela_base(filtro))

        cartao = Cartao("Histórico")
        self.grade = tabela(
            ["Emitida", "Vale até", "Plano", "Tolerância", "Máquinas", "Situação"],
            estica=1,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemSelectionChanged.connect(self._mostrar_texto)
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Esta loja ainda não tem licença",
            "Emita a primeira. Enquanto isso, o sistema dela roda em avaliação.",
        )
        cartao.adicionar(self.vazio)
        raiz.addWidget(cartao, 1)

        entrega = Cartao("O que entregar para a loja")
        self.texto = QPlainTextEdit()
        self.texto.setReadOnly(True)
        self.texto.setFixedHeight(90)
        self.texto.setPlaceholderText(
            "Escolha uma licença acima para ver o texto que a loja precisa colar."
        )
        entrega.adicionar(self.texto)

        acoes = QHBoxLayout()
        self.instrucao = rotulo("Na loja: Configurações → Licença → Informar licença.", "Fraco")
        acoes.addWidget(self.instrucao, 1)

        self.botao_revogar = botao("Revogar", perigo=True)
        self.botao_revogar.clicked.connect(self.revogar)
        acoes.addWidget(self.botao_revogar)

        self.botao_arquivo = botao("Salvar arquivo…")
        self.botao_arquivo.clicked.connect(self.salvar_arquivo)
        acoes.addWidget(self.botao_arquivo)

        self.botao_copiar = botao("Copiar licença", principal=True)
        self.botao_copiar.clicked.connect(self.copiar)
        acoes.addWidget(self.botao_copiar)

        entrega.adicionar(alinhar_pela_base(acoes))
        raiz.addWidget(entrega)

        self.atualizar()

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        self._recarregar_lojas()

        cliente = self.cliente_atual()
        licencas = self.repo.listar_licencas(cliente.id) if cliente else []
        hoje = date.today()

        with preenchendo(self.grade) as grade:
            grade.setRowCount(len(licencas))
            for linha, emitida in enumerate(licencas):
                situacao = emitida.situacao_em(hoje)

                grade.setItem(linha, 0, celula_data(emitida.emitida_em))
                grade.item(linha, 0).setData(Qt.ItemDataRole.UserRole, emitida.id)
                grade.setItem(linha, 1, celula_data(emitida.vale_ate))
                grade.setItem(linha, 2, celula(emitida.plano.rotulo))
                grade.setItem(linha, 3, celula(f"{emitida.tolerancia} dia(s)"))
                grade.setItem(
                    linha,
                    4,
                    celula(
                        f"{len(emitida.maquinas)} presa(s)" if emitida.maquinas else "livre",
                        cor=tema.TINTA_FRACA if not emitida.maquinas else None,
                    ),
                )
                _, tinta = CORES.get(situacao, ("REALCE", "TINTA_SUAVE"))
                grade.setItem(linha, 5, celula(situacao, cor=tema.cor(tinta)))

        self.grade.setVisible(bool(licencas))
        self.vazio.setVisible(not licencas and cliente is not None)

        self._acertar_aviso(cliente)
        if licencas:
            self.grade.selectRow(0)
        self._mostrar_texto()

    def _recarregar_lojas(self) -> None:
        escolhida = self.loja.currentData()

        self.loja.blockSignals(True)
        self.loja.clear()
        for cliente in self.repo.listar_clientes():
            inativa = cliente.situacao is not SituacaoCliente.ATIVO
            marca = f" ({cliente.situacao.rotulo.lower()})" if inativa else ""
            self.loja.addItem(f"{cliente.rotulo}{marca}", cliente.id)
        indice = self.loja.findData(escolhida)
        self.loja.setCurrentIndex(max(0, indice))
        self.loja.blockSignals(False)

    def cliente_atual(self):
        cliente_id = self.loja.currentData()
        return self.repo.obter_cliente(cliente_id) if cliente_id else None

    def _assinatura(self, cliente) -> Assinatura:
        """A assinatura da loja, ou uma padrão quando ainda não há contrato.

        Emitir para quem ainda não fechou contrato é caso comum: a licença de
        avaliação sai antes de existir mensalidade.
        """
        return self.repo.assinatura_do_cliente(cliente.id or 0) or Assinatura(
            cliente_id=cliente.id or 0
        )

    def _acertar_aviso(self, cliente) -> None:
        tem = cliente is not None
        self.avaliacao.setEnabled(tem)

        if not tem:
            self.aviso.setText("Cadastre uma loja em Lojas para emitir licenças.")
            return

        vigente = self.repo.licenca_vigente(cliente.id or 0)
        if vigente is None:
            self.aviso.setText("Sem licença emitida.")
            return

        situacao = vigente.situacao_em()
        self.aviso.setText(f"{situacao} até {vigente.vale_ate.strftime('%d/%m/%Y')}.")

    def licenca_escolhida(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        if item is None:
            return None
        alvo = item.data(Qt.ItemDataRole.UserRole)
        for emitida in self.repo.listar_licencas(self.loja.currentData()):
            if emitida.id == alvo:
                return emitida
        return None

    def _mostrar_texto(self) -> None:
        emitida = self.licenca_escolhida()
        self.texto.setPlainText(emitida.texto if emitida else "")

        tem = emitida is not None
        self.botao_copiar.setEnabled(tem)
        self.botao_arquivo.setEnabled(tem)
        self.botao_revogar.setEnabled(tem and not emitida.revogada)

    # --------------------------------------------------------------- ações

    def emitir(self) -> None:
        cliente = self.cliente_atual()
        if cliente is None:
            QMessageBox.information(
                self, "Nenhuma loja", "Cadastre a loja antes de emitir a licença."
            )
            return

        assinatura = self._assinatura(cliente)
        sugerido = proximo_vencimento(self.repo, cliente, assinatura)

        dialogo = DialogoEmitirLicenca(self, cliente, assinatura, sugerido)
        if dialogo.exec() != DialogoEmitirLicenca.DialogCode.Accepted:
            return

        vale_ate, tolerancia, maquinas, observacao = dialogo.escolha
        assinatura.tolerancia_dias = tolerancia

        emitida = emitir_para(
            self.repo,
            cliente,
            assinatura,
            chaves.carregar(),
            vale_ate=vale_ate,
            maquinas=maquinas,
            observacao=observacao,
        )
        self.atualizar()
        selecionar_por_dado(self.grade, emitida.id)
        self.dados_alterados.emit()
        self._avisar_emitida(cliente, emitida)

    def emitir_avaliacao(self) -> None:
        cliente = self.cliente_atual()
        if cliente is None:
            return

        resposta = QMessageBox.question(
            self,
            "Licença de avaliação",
            f"Emitir 30 dias de avaliação para “{cliente.rotulo}”?\n\n"
            "O prazo conta de hoje, e o plano é o do contrato.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        emitida = emitir_avaliacao(self.repo, cliente, self._assinatura(cliente), chaves.carregar())
        self.atualizar()
        selecionar_por_dado(self.grade, emitida.id)
        self.dados_alterados.emit()
        self._avisar_emitida(cliente, emitida)

    def _avisar_emitida(self, cliente, emitida) -> None:
        QMessageBox.information(
            self,
            "Licença emitida",
            f"Licença de “{cliente.rotulo}” válida até "
            f"{emitida.vale_ate.strftime('%d/%m/%Y')}.\n\n"
            "O texto está abaixo, pronto para copiar. Na loja: "
            "Configurações → Licença → Informar licença.",
        )

    def copiar(self) -> None:
        emitida = self.licenca_escolhida()
        if emitida is None:
            return
        QApplication.clipboard().setText(emitida.texto)
        self.instrucao.setText("Licença copiada. Cole no WhatsApp ou no e-mail da loja.")

    def salvar_arquivo(self) -> None:
        emitida = self.licenca_escolhida()
        cliente = self.cliente_atual()
        if emitida is None or cliente is None:
            return

        sugestao = f"{cliente.codigo}-{emitida.vale_ate.isoformat()}.licenca"
        destino, _ = QFileDialog.getSaveFileName(
            self, "Salvar licença", sugestao, "Licença do AssisTec (*.licenca)"
        )
        if not destino:
            return

        try:
            with open(destino, "w", encoding="utf-8") as arquivo:
                arquivo.write(emitida.texto + "\n")
        except OSError as erro:
            QMessageBox.warning(self, "Não deu para gravar", str(erro))
            return

        self.instrucao.setText(f"Licença salva em {destino}.")

    def revogar(self) -> None:
        emitida = self.licenca_escolhida()
        if emitida is None:
            return

        resposta = QMessageBox.question(
            self,
            "Revogar licença",
            "Revogar marca a licença como sem valor **aqui**, no seu controle.\n\n"
            "O sistema da loja continua aceitando o texto até a data de "
            "vencimento: a conferência é feita no computador dela, sem internet. "
            "Para tirar o acesso de fato, emita outra licença com prazo curto e "
            "peça para substituírem.\n\nRevogar assim mesmo?",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.repo.revogar_licenca(emitida.id or 0)
        self.atualizar()
        self.dados_alterados.emit()

    def ir_para_cliente(self, cliente_id: int) -> None:
        """Chamado quando a tela de Lojas manda abrir uma loja específica."""
        self._recarregar_lojas()
        indice = self.loja.findData(cliente_id)
        if indice >= 0:
            self.loja.setCurrentIndex(indice)
        self.atualizar()


__all__ = ["CORES", "PaginaLicencas"]
