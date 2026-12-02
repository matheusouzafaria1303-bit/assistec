"""Clientes: perfil completo, aparelhos, serviços e pagamentos."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dominio import Cliente
from ..formato import data_curta, data_hora, documento, link_whatsapp, reais, telefone
from ..repositorio import Repositorio
from . import tema
from .checklists import DialogoChecklists
from .dialogos import DialogoAparelho, DialogoCliente
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Metrica,
    botao,
    campo_busca,
    celula,
    celula_data,
    celula_numero,
    celula_valor,
    mensagem_vazia,
    preenchendo,
    rotulo,
    selecionar_por_dado,
    tabela,
)


class PaginaClientes(QWidget):
    abrir_ordem = Signal(int)

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo
        self.cliente_atual: Cliente | None = None
        self.perfil: dict = {}

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        novo = botao("Novo cliente", principal=True)
        novo.clicked.connect(self._novo_cliente)
        raiz.addWidget(
            CabecalhoPagina(
                "Clientes",
                "Quem já passou pela loja, com o histórico completo de cada um.",
                [novo],
            )
        )

        colunas = QHBoxLayout()
        colunas.setSpacing(12)
        raiz.addLayout(colunas, 1)

        colunas.addWidget(self._montar_lista(), 3)
        colunas.addWidget(self._montar_perfil(), 7)

    # ----------------------------------------------------------------- lista

    def _montar_lista(self) -> QWidget:
        cartao = Cartao()

        self.busca = campo_busca("Buscar por nome, telefone, documento ou cidade…")
        self.busca.textChanged.connect(self.atualizar)
        cartao.adicionar(self.busca)

        self.grade = tabela(
            ["Cliente", "Telefone", "OS"],
            estica=0,
            ordenar_por=(0, Qt.SortOrder.AscendingOrder),
        )
        self.grade.itemSelectionChanged.connect(self._ao_selecionar)
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia("Nenhum cliente encontrado", "")
        self.vazio.setVisible(False)
        cartao.adicionar(self.vazio)

        return cartao

    def _ao_selecionar(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            self.cliente_atual = None
            self._mostrar_perfil()
            return

        item = self.grade.item(linha, 0)
        if item is None:
            return

        self.cliente_atual = self.repo.obter_cliente(int(item.data(Qt.ItemDataRole.UserRole)))
        self._mostrar_perfil()

    # ---------------------------------------------------------------- perfil

    def _montar_perfil(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        # ------------------------------------------------------ identificação
        self.editar = botao("Editar")
        self.editar.clicked.connect(self._editar_cliente)
        self.cartao_dados = Cartao("Ficha do cliente", self.editar)

        self.texto_dados = rotulo("Selecione um cliente na lista.", quebra=True)
        self.cartao_dados.adicionar(self.texto_dados)

        acoes = QHBoxLayout()
        self.botao_whatsapp = botao("WhatsApp")
        self.botao_whatsapp.clicked.connect(self._abrir_whatsapp)
        self.botao_excluir = botao("Excluir cliente", perigo=True)
        self.botao_excluir.clicked.connect(self._excluir_cliente)
        acoes.addWidget(self.botao_whatsapp)
        acoes.addStretch(1)
        acoes.addWidget(self.botao_excluir)
        self.cartao_dados.adicionar(acoes)
        camada.addWidget(self.cartao_dados)

        # ---------------------------------------------------------- números
        self.metricas = {
            "servicos": Metrica("Serviços", "0", "ordens já abertas"),
            "pago": Metrica("Já pagou", "R$ 0,00", "somando todos os serviços"),
            "aberto": Metrica("Em aberto", "R$ 0,00", "saldo a receber"),
            "ticket": Metrica("Ticket médio", "R$ 0,00", "por ordem cobrada"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        camada.addLayout(grade)

        # ------------------------------------------------------------- abas
        self.abas = QTabWidget()
        self.abas.addTab(self._aba_servicos(), "Serviços")
        self.abas.addTab(self._aba_aparelhos(), "Aparelhos")
        self.abas.addTab(self._aba_pagamentos(), "Pagamentos")
        camada.addWidget(self.abas, 1)

        return caixa

    def _aba_servicos(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(12, 12, 12, 12)
        camada.setSpacing(8)

        self.grade_ordens = tabela(
            ["OS", "Aparelho", "Defeito", "Situação", "Entrada", "Total", "Saldo"],
            estica=2,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade_ordens.doubleClicked.connect(self._abrir_ordem)
        camada.addWidget(self.grade_ordens, 1)

        self.vazio_ordens = mensagem_vazia(
            "Nenhuma ordem", "Este cliente ainda não trouxe aparelhos para reparo."
        )
        camada.addWidget(self.vazio_ordens)

        linha = QHBoxLayout()
        linha.addWidget(rotulo("Clique duas vezes para abrir a ordem.", "Fraco"))
        linha.addStretch(1)

        self.ver_conferencias = botao("Ver conferências")
        self.ver_conferencias.setToolTip(
            "Checklists de entrada e de bancada do serviço selecionado"
        )
        self.ver_conferencias.clicked.connect(self._ver_conferencias)
        linha.addWidget(self.ver_conferencias)

        self.ver_linha_do_tempo = botao("Linha do tempo")
        self.ver_linha_do_tempo.clicked.connect(self._ver_linha_do_tempo)
        linha.addWidget(self.ver_linha_do_tempo)
        camada.addLayout(linha)

        return caixa

    def _aba_aparelhos(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(12, 12, 12, 12)
        camada.setSpacing(8)

        self.grade_aparelhos = tabela(
            ["Aparelho", "Tipo", "Série / IMEI", "Cor", "Acessórios"],
            estica=4,
            ordenar_por=(0, Qt.SortOrder.AscendingOrder),
        )
        self.grade_aparelhos.doubleClicked.connect(self._editar_aparelho)
        camada.addWidget(self.grade_aparelhos, 1)

        self.vazio_aparelhos = mensagem_vazia(
            "Nenhum aparelho", "Cadastre o aparelho antes de abrir a OS."
        )
        camada.addWidget(self.vazio_aparelhos)

        linha = QHBoxLayout()
        linha.addStretch(1)
        self.novo_aparelho = botao("Adicionar")
        self.novo_aparelho.clicked.connect(self._novo_aparelho)
        self.remover_aparelho = botao("Remover", perigo=True)
        self.remover_aparelho.clicked.connect(self._remover_aparelho)
        linha.addWidget(self.novo_aparelho)
        linha.addWidget(self.remover_aparelho)
        camada.addLayout(linha)

        return caixa

    def _aba_pagamentos(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(12, 12, 12, 12)
        camada.setSpacing(8)

        self.grade_pagamentos = tabela(
            ["Data", "OS", "Forma", "Observação", "Valor"],
            estica=3,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        camada.addWidget(self.grade_pagamentos, 1)

        self.vazio_pagamentos = mensagem_vazia(
            "Nenhum pagamento", "Nada recebido deste cliente até agora."
        )
        camada.addWidget(self.vazio_pagamentos)

        self.resumo_formas = rotulo("", "Suave", quebra=True)
        camada.addWidget(self.resumo_formas)

        return caixa

    # ------------------------------------------------------------ preenchimento

    def _mostrar_perfil(self) -> None:
        cliente = self.cliente_atual
        tem_cliente = cliente is not None

        for controle in (
            self.editar,
            self.botao_whatsapp,
            self.botao_excluir,
            self.novo_aparelho,
            self.remover_aparelho,
            self.ver_conferencias,
            self.ver_linha_do_tempo,
        ):
            controle.setEnabled(tem_cliente)

        if cliente is None:
            self.perfil = {}
            self.texto_dados.setText("Selecione um cliente na lista.")
            for grade in (self.grade_ordens, self.grade_aparelhos, self.grade_pagamentos):
                grade.setRowCount(0)
                grade.setVisible(False)
            for vazio in (self.vazio_ordens, self.vazio_aparelhos, self.vazio_pagamentos):
                vazio.setVisible(False)
            for metrica in self.metricas.values():
                metrica.atualizar("—", "")
            self.resumo_formas.setText("")
            return

        self.perfil = self.repo.perfil_do_cliente(cliente.id)
        self.botao_whatsapp.setEnabled(bool(cliente.telefone))

        self._preencher_identificacao()
        self._preencher_metricas()
        self._preencher_servicos()
        self._preencher_aparelhos()
        self._preencher_pagamentos()

    def _preencher_identificacao(self) -> None:
        cliente = self.cliente_atual
        perfil = self.perfil

        titulo = cliente.nome
        if cliente.razao_social and cliente.razao_social != cliente.nome:
            titulo += f" <span style='font-weight:normal;'>({cliente.razao_social})</span>"
        linhas = [f"<b style='font-size:15px;'>{titulo}</b>"]

        # Os dois WhatsApp aparecem separados: quem atende precisa saber para
        # qual número mandar o orçamento.
        contatos = [telefone(cliente.telefone), documento(cliente.documento), cliente.email]
        if cliente.whatsapp and cliente.whatsapp != cliente.telefone:
            contatos.append(f"WhatsApp {telefone(cliente.whatsapp)}")
        if cliente.whatsapp_secundario:
            contatos.append(f"2º WhatsApp {telefone(cliente.whatsapp_secundario)}")
        if cliente.nascimento:
            contatos.append(f"nasc. {data_curta(cliente.nascimento)}")

        contato = " · ".join(filter(None, contatos))
        if contato:
            linhas.append(f"<span style='color:{tema.TINTA_SUAVE}'>{contato}</span>")

        endereco = cliente.endereco_completo
        if cliente.cep:
            endereco = f"{endereco} · CEP {cliente.cep}" if endereco else f"CEP {cliente.cep}"
        if endereco:
            linhas.append(f"<span style='color:{tema.TINTA_SUAVE}'>{endereco}</span>")

        # O que falta é dito aqui, e não na hora de emitir a nota.
        falta = cliente.falta_para_nota
        if falta:
            linhas.append(
                f"<span style='color:{tema.ALERTA}'>Para nota fiscal, falta: "
                + ", ".join(falta)
                + "</span>"
            )
        if cliente.observacoes:
            linhas.append(f"<span style='color:{tema.TINTA_FRACA}'>{cliente.observacoes}</span>")

        visitas = []
        if perfil.get("primeira_visita"):
            visitas.append(f"cliente desde {data_curta(perfil['primeira_visita'])}")
        if perfil.get("ultima_visita"):
            visitas.append(f"última visita em {data_curta(perfil['ultima_visita'])}")
        if perfil.get("abertas"):
            visitas.append(f"{perfil['abertas']} ordem(ns) em aberto")
        if visitas:
            linhas.append(
                f"<br><span style='color:{tema.TINTA_SUAVE}'>{' · '.join(visitas)}</span>"
            )

        self.texto_dados.setText("<br>".join(linhas))

    def _preencher_metricas(self) -> None:
        perfil = self.perfil
        concluidos = perfil.get("atendimentos_concluidos", 0)

        self.metricas["servicos"].atualizar(
            str(len(perfil.get("ordens", []))), f"{concluidos} concluído(s)"
        )
        self.metricas["pago"].atualizar(
            reais(perfil.get("total_pago", 0)),
            f"de {reais(perfil.get('total_servicos', 0))} em serviços",
            tema.OK,
        )
        em_aberto = perfil.get("em_aberto", 0)
        self.metricas["aberto"].atualizar(
            reais(em_aberto),
            "saldo a receber" if em_aberto else "nada a receber",
            tema.ALERTA if em_aberto else tema.OK,
        )
        self.metricas["ticket"].atualizar(reais(perfil.get("ticket_medio", 0)), "por ordem cobrada")

    def _preencher_servicos(self) -> None:
        ordens = self.perfil.get("ordens", [])

        with preenchendo(self.grade_ordens):
            self.grade_ordens.setRowCount(len(ordens))
            for linha, ordem in enumerate(ordens):
                self.grade_ordens.setItem(
                    linha,
                    0,
                    celula(
                        ordem.identificacao,
                        cor=tema.MARCA,
                        negrito=True,
                        dado=ordem.id,
                        chave=ordem.numero,
                    ),
                )
                self.grade_ordens.setItem(
                    linha, 1, celula(ordem.aparelho_descricao, cor=tema.TINTA_SUAVE)
                )
                self.grade_ordens.setItem(linha, 2, celula(ordem.defeito[:70], dica=ordem.defeito))
                self.grade_ordens.setItem(
                    linha,
                    3,
                    celula(
                        ordem.status.rotulo_curto,
                        cor=tema.CORES_STATUS[ordem.status.value][1],
                        dica=ordem.status.rotulo,
                    ),
                )
                self.grade_ordens.setItem(
                    linha, 4, celula_data(ordem.entrada_em, cor=tema.TINTA_SUAVE)
                )
                self.grade_ordens.setItem(linha, 5, celula_valor(ordem.total, negrito=True))
                self.grade_ordens.setItem(
                    linha,
                    6,
                    celula_valor(
                        ordem.saldo,
                        tema.OK if ordem.saldo == 0 else tema.ALERTA,
                        negrito=ordem.saldo > 0,
                    ),
                )

        self.grade_ordens.setVisible(bool(ordens))
        self.vazio_ordens.setVisible(not ordens)
        if ordens:
            self.grade_ordens.selectRow(0)

    def _preencher_aparelhos(self) -> None:
        aparelhos = self.perfil.get("aparelhos", [])

        with preenchendo(self.grade_aparelhos):
            self.grade_aparelhos.setRowCount(len(aparelhos))
            for linha, aparelho in enumerate(aparelhos):
                self.grade_aparelhos.setItem(
                    linha, 0, celula(aparelho.descricao, negrito=True, dado=aparelho.id)
                )
                self.grade_aparelhos.setItem(linha, 1, celula(aparelho.tipo, cor=tema.TINTA_SUAVE))
                self.grade_aparelhos.setItem(
                    linha, 2, celula(aparelho.serie or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_aparelhos.setItem(
                    linha, 3, celula(aparelho.cor or "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_aparelhos.setItem(
                    linha, 4, celula(aparelho.acessorios or "—", cor=tema.TINTA_FRACA)
                )

        self.grade_aparelhos.setVisible(bool(aparelhos))
        self.vazio_aparelhos.setVisible(not aparelhos)

    def _preencher_pagamentos(self) -> None:
        pagamentos = self.perfil.get("pagamentos", [])

        with preenchendo(self.grade_pagamentos):
            self.grade_pagamentos.setRowCount(len(pagamentos))
            for linha, pagamento in enumerate(pagamentos):
                self.grade_pagamentos.setItem(
                    linha, 0, celula_data(pagamento["pago_em"], cor=tema.TINTA_SUAVE)
                )
                # Pagamento de venda não tem número de ordem; o documento já
                # vem pronto do repositório para os dois casos.
                self.grade_pagamentos.setItem(
                    linha,
                    1,
                    celula(
                        pagamento["documento"],
                        cor=tema.MARCA if pagamento["ordem_id"] else tema.TINTA_SUAVE,
                        chave=pagamento["documento"],
                    ),
                )
                self.grade_pagamentos.setItem(linha, 2, celula(pagamento["forma"].rotulo))
                self.grade_pagamentos.setItem(
                    linha, 3, celula(pagamento["observacao"] or "—", cor=tema.TINTA_FRACA)
                )
                self.grade_pagamentos.setItem(
                    linha, 4, celula_valor(pagamento["valor"], tema.OK, negrito=True)
                )

        self.grade_pagamentos.setVisible(bool(pagamentos))
        self.vazio_pagamentos.setVisible(not pagamentos)

        formas = self.perfil.get("formas_de_pagamento", {})
        if formas:
            resumo = " · ".join(f"{nome}: {reais(valor)}" for nome, valor in formas.items())
            self.resumo_formas.setText(f"Como costuma pagar — {resumo}")
        else:
            self.resumo_formas.setText("")

    # ----------------------------------------------------------------- ações

    def _ordem_selecionada(self):
        linha = self.grade_ordens.currentRow()
        if linha < 0:
            return None
        item = self.grade_ordens.item(linha, 0)
        if item is None:
            return None
        return self.repo.obter_ordem(int(item.data(Qt.ItemDataRole.UserRole)))

    def _ver_conferencias(self) -> None:
        ordem = self._ordem_selecionada()
        if ordem is None:
            QMessageBox.information(
                self, "Escolha o serviço", "Selecione na lista a ordem que você quer conferir."
            )
            return
        DialogoChecklists(self, self.repo, ordem).exec()

    def _ver_linha_do_tempo(self) -> None:
        ordem = self._ordem_selecionada()
        if ordem is None:
            QMessageBox.information(
                self, "Escolha o serviço", "Selecione na lista a ordem que você quer ver."
            )
            return

        eventos = self.repo.historico_de_uma_ordem(ordem.id)
        if not eventos:
            QMessageBox.information(
                self, ordem.identificacao, "Esta ordem ainda não tem histórico registrado."
            )
            return

        linhas = []
        for evento in eventos:
            complemento = evento["detalhe"]
            if evento["tipo"] == "pagamento":
                complemento = reais(evento["valor"]) + (f" · {complemento}" if complemento else "")
            quem = f" ({evento['por']})" if evento["por"] else ""
            linhas.append(
                f"{data_hora(evento['em'])} — {evento['titulo']}"
                + (f": {complemento}" if complemento else "")
                + quem
            )

        QMessageBox.information(self, f"Linha do tempo da {ordem.identificacao}", "\n".join(linhas))

    def _novo_cliente(self) -> None:
        dialogo = DialogoCliente(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.atualizar(selecionar=dialogo.id_salvo)

    def _editar_cliente(self) -> None:
        if self.cliente_atual is None:
            return
        dialogo = DialogoCliente(self, self.repo, self.cliente_atual)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.atualizar(selecionar=self.cliente_atual.id)

    def _excluir_cliente(self) -> None:
        cliente = self.cliente_atual
        if cliente is None:
            return

        ordens = self.repo.cliente_tem_ordens(cliente.id)
        if ordens:
            QMessageBox.information(
                self,
                "Cliente com histórico",
                f"{cliente.nome} tem {ordens} ordem(ns) registrada(s). "
                "Clientes com histórico não são excluídos para não apagar o registro dos serviços.",
            )
            return

        resposta = QMessageBox.question(
            self, "Excluir cliente", f"Excluir {cliente.nome} e seus aparelhos?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_cliente(cliente.id)
            self.cliente_atual = None
            self.atualizar()

    def _novo_aparelho(self) -> None:
        if self.cliente_atual is None:
            return
        dialogo = DialogoAparelho(self, self.repo, self.cliente_atual.id)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._mostrar_perfil()

    def _editar_aparelho(self) -> None:
        linha = self.grade_aparelhos.currentRow()
        if linha < 0 or self.cliente_atual is None:
            return

        item = self.grade_aparelhos.item(linha, 0)
        aparelho = self.repo.obter_aparelho(int(item.data(Qt.ItemDataRole.UserRole)))
        if aparelho is None:
            return

        dialogo = DialogoAparelho(self, self.repo, self.cliente_atual.id, aparelho)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._mostrar_perfil()

    def _remover_aparelho(self) -> None:
        """Apaga um aparelho cadastrado errado. Aparelho com histórico fica,
        para que as ordens antigas continuem dizendo o que foi consertado."""
        linha = self.grade_aparelhos.currentRow()
        if linha < 0:
            QMessageBox.information(
                self, "Escolha o aparelho", "Selecione na lista o aparelho a remover."
            )
            return

        item = self.grade_aparelhos.item(linha, 0)
        aparelho = self.repo.obter_aparelho(int(item.data(Qt.ItemDataRole.UserRole)))
        if aparelho is None:
            return

        ordens = self.repo.aparelho_tem_ordens(aparelho.id)
        if ordens:
            QMessageBox.information(
                self,
                "Aparelho com histórico",
                f"{aparelho.descricao} aparece em {ordens} ordem(ns). "
                "Aparelhos com histórico não são removidos para não apagar o registro "
                "dos serviços já feitos.",
            )
            return

        resposta = QMessageBox.question(
            self, "Remover aparelho", f"Remover {aparelho.descricao} deste cliente?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_aparelho(aparelho.id)
            self._mostrar_perfil()

    def _abrir_ordem(self) -> None:
        ordem = self._ordem_selecionada()
        if ordem is not None:
            self.abrir_ordem.emit(ordem.id)

    def _abrir_whatsapp(self) -> None:
        if self.cliente_atual is None or not self.cliente_atual.telefone:
            return
        QDesktopServices.openUrl(
            QUrl(link_whatsapp(self.cliente_atual.telefone, f"Olá {self.cliente_atual.nome}!"))
        )

    # ----------------------------------------------------------- atualização

    def atualizar(self, selecionar: int | None = None) -> None:
        alvo = selecionar or (self.cliente_atual.id if self.cliente_atual else None)
        clientes = self.repo.listar_clientes(self.busca.text())
        abertas_por_cliente = self.repo.ordens_abertas_por_cliente()

        self.grade.blockSignals(True)

        with preenchendo(self.grade):
            self.grade.setRowCount(len(clientes))
            for linha, cliente in enumerate(clientes):
                abertas = abertas_por_cliente.get(cliente.id, 0)
                self.grade.setItem(linha, 0, celula(cliente.nome, negrito=True, dado=cliente.id))
                self.grade.setItem(
                    linha,
                    1,
                    celula(
                        telefone(cliente.contato),
                        cor=tema.TINTA_SUAVE,
                        dica=(
                            "Cadastro completo — pronto para nota fiscal."
                            if cliente.pronto_para_nota
                            else "Cadastro simples. Falta: " + ", ".join(cliente.falta_para_nota)
                        ),
                    ),
                )
                self.grade.setItem(
                    linha,
                    2,
                    celula_numero(
                        abertas,
                        str(abertas) if abertas else "—",
                        tema.MARCA if abertas else tema.TINTA_FRACA,
                        negrito=bool(abertas),
                    ),
                )

        self.grade.blockSignals(False)
        self.grade.setVisible(bool(clientes))
        self.vazio.setVisible(not clientes)

        if clientes:
            # A posição só é conhecida depois da ordenação, então o cliente é
            # reencontrado pelo identificador.
            if alvo is None or selecionar_por_dado(self.grade, alvo) < 0:
                self.grade.selectRow(0)
            else:
                self._ao_selecionar()
        else:
            self.cliente_atual = None
            self._mostrar_perfil()
