"""As lojas que usam o AssisTec.

É a tela central do sistema de administração: daqui saem a licença, a cobrança
e o cadastro na Focus. Tudo o que se faz por uma loja começa em selecioná-la.
"""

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
    Etiqueta,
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

from ..dominio import SituacaoCliente
from ..repositorio import Repositorio
from .dialogos import DialogoCliente

#: Nome da cor de cada situação; o valor sai do tema em uso.
CORES: dict[SituacaoCliente, tuple[str, str]] = {
    SituacaoCliente.PROSPECTO: ("REALCE", "TINTA_SUAVE"),
    SituacaoCliente.ATIVO: ("OK_FUNDO", "OK"),
    SituacaoCliente.SUSPENSO: ("ALERTA_FUNDO", "ALERTA"),
    SituacaoCliente.CANCELADO: ("PERIGO_FUNDO", "PERIGO"),
}

FILTROS: list[tuple[str, object]] = [
    ("Todas as lojas", None),
    *[(s.rotulo, s) for s in SituacaoCliente],
]


class PaginaClientes(QWidget):
    dados_alterados = Signal()
    #: Pedido de navegação levando a loja escolhida junto.
    abrir_licencas = Signal(int)
    abrir_focus = Signal(int)

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        nova = botao("Nova loja", principal=True)
        nova.clicked.connect(self.nova_loja)

        raiz.addWidget(
            CabecalhoPagina(
                "Lojas",
                "Quem usa o AssisTec, o que cada uma contratou e até quando está paga.",
                [nova],
            )
        )

        filtro = QHBoxLayout()
        filtro.setSpacing(10)

        self.busca = campo_busca("Buscar por nome, cidade, documento ou código")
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
            ["Loja", "Cidade", "Plano", "Mensal", "Licença até", "Situação"],
            estica=0,
        )
        self.grade.doubleClicked.connect(self.abrir_selecionada)
        self.grade.itemSelectionChanged.connect(self._acertar_botoes)
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhuma loja cadastrada",
            "Cadastre a primeira em “Nova loja”. O código dela é gerado sozinho.",
        )
        cartao.adicionar(self.vazio)
        raiz.addWidget(cartao, 1)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        self.botao_focus = botao("Nota fiscal…")
        self.botao_focus.clicked.connect(self._ir_para_focus)
        acoes.addWidget(self.botao_focus)

        self.botao_licencas = botao("Licenças…")
        self.botao_licencas.clicked.connect(self._ir_para_licencas)
        acoes.addWidget(self.botao_licencas)

        self.botao_apagar = botao("Apagar", perigo=True)
        self.botao_apagar.clicked.connect(self.apagar_selecionada)
        acoes.addWidget(self.botao_apagar)

        self.botao_abrir = botao("Abrir cadastro", principal=True)
        self.botao_abrir.clicked.connect(self.abrir_selecionada)
        acoes.addWidget(self.botao_abrir)

        raiz.addLayout(alinhar_pela_base(acoes))

        self.atualizar()

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        escolhido = self.cliente_escolhido()
        clientes = self.repo.listar_clientes(self.busca.text(), self.situacao.currentData())

        hoje = date.today()
        with preenchendo(self.grade) as grade:
            grade.setRowCount(len(clientes))
            for linha, cliente in enumerate(clientes):
                assinatura = self.repo.assinatura_do_cliente(cliente.id or 0)
                vigente = self.repo.licenca_vigente(cliente.id or 0)

                grade.setItem(
                    linha,
                    0,
                    celula(cliente.rotulo, dado=cliente.id, dica=f"Código {cliente.codigo}"),
                )
                grade.setItem(linha, 1, celula(cliente.onde or "—"))
                grade.setItem(linha, 2, celula(assinatura.plano.rotulo if assinatura else "—"))
                grade.setItem(
                    linha,
                    3,
                    celula_valor(assinatura.valor_mensal if assinatura else 0),
                )

                if vigente is None:
                    grade.setItem(linha, 4, celula("sem licença", cor=tema.TINTA_FRACA))
                else:
                    vencida = vigente.vale_ate < hoje
                    item = celula_data(
                        vigente.vale_ate,
                        cor=tema.PERIGO if vencida else None,
                    )
                    item.setToolTip(vigente.situacao_em(hoje))
                    grade.setItem(linha, 4, item)

                # O item vai junto com a etiqueta, e não no lugar dela: a
                # coluna se dimensiona pelo texto do item, e sem ele a etiqueta
                # sai cortada. De quebra, a coluna passa a ordenar.
                fundo, tinta = tema.cores(*CORES[cliente.situacao])
                grade.setItem(linha, 5, celula(cliente.situacao.rotulo))
                grade.setCellWidget(linha, 5, Etiqueta(cliente.situacao.rotulo, fundo, tinta))

        self.grade.setVisible(bool(clientes))
        self.vazio.setVisible(not clientes)

        ativas = sum(1 for c in clientes if c.situacao is SituacaoCliente.ATIVO)

        recorrente = 0
        for cliente in clientes:
            if cliente.situacao is not SituacaoCliente.ATIVO:
                continue
            assinatura = self.repo.assinatura_do_cliente(cliente.id or 0)
            if assinatura and assinatura.ativa:
                recorrente += assinatura.valor_mensal

        self.resumo.setText(
            f"{len(clientes)} loja(s) · {ativas} ativa(s) · {reais(recorrente)} por mês"
        )

        if escolhido is not None:
            selecionar_por_dado(self.grade, escolhido)
        elif clientes:
            self.grade.selectRow(0)

        self._acertar_botoes()

    def cliente_escolhido(self) -> int | None:
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _acertar_botoes(self) -> None:
        tem = self.cliente_escolhido() is not None
        for controle in (
            self.botao_abrir,
            self.botao_apagar,
            self.botao_licencas,
            self.botao_focus,
        ):
            controle.setEnabled(tem)

    # --------------------------------------------------------------- ações

    def nova_loja(self) -> None:
        dialogo = DialogoCliente(self, self.repo)
        if dialogo.exec() == DialogoCliente.DialogCode.Accepted:
            self.atualizar()
            selecionar_por_dado(self.grade, dialogo.cliente.id)
            self.dados_alterados.emit()

    def abrir_selecionada(self) -> None:
        cliente_id = self.cliente_escolhido()
        if cliente_id is None:
            return
        cliente = self.repo.obter_cliente(cliente_id)
        if cliente is None:
            return

        dialogo = DialogoCliente(self, self.repo, cliente)
        if dialogo.exec() == DialogoCliente.DialogCode.Accepted:
            self.atualizar()
            self.dados_alterados.emit()

    def apagar_selecionada(self) -> None:
        cliente_id = self.cliente_escolhido()
        if cliente_id is None:
            return
        cliente = self.repo.obter_cliente(cliente_id)
        if cliente is None:
            return

        licencas = self.repo.listar_licencas(cliente_id)
        aviso = (
            f"Apagar “{cliente.rotulo}” leva junto a assinatura, as cobranças, "
            f"as licenças ({len(licencas)}) e o cadastro na Focus.\n\n"
            "As licenças já entregues continuam valendo até vencerem: assinatura "
            "é conferida no computador da loja, e apagar daqui não a alcança. "
            "Para tirar o acesso agora, revogue a licença e emita outra.\n\n"
            "Apagar mesmo assim?"
        )
        if QMessageBox.question(self, "Apagar loja", aviso) != QMessageBox.StandardButton.Yes:
            return

        self.repo.apagar_cliente(cliente_id)
        self.atualizar()
        self.dados_alterados.emit()

    def _ir_para_licencas(self) -> None:
        cliente_id = self.cliente_escolhido()
        if cliente_id is not None:
            self.abrir_licencas.emit(cliente_id)

    def _ir_para_focus(self) -> None:
        cliente_id = self.cliente_escolhido()
        if cliente_id is not None:
            self.abrir_focus.emit(cliente_id)


__all__ = ["CORES", "FILTROS", "PaginaClientes"]
