"""Equipe: quem trabalha na loja, o que cada um fez e quanto tem a receber.

A tela responde três perguntas que hoje se respondem de cabeça: quem está na
equipe, o que essa pessoa produziu, e quanto de comissão ela tem a receber.
O extrato mostra linha a linha de onde saiu cada centavo — ninguém precisa
aceitar o total sem conferir.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dominio import Papel
from ..formato import data_curta, percentual, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_equipe import DialogoPagamentoDeComissao, DialogoPessoa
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
    celula_numero,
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


class PaginaEquipe(QWidget):
    abrir_ordem = Signal(int)
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo
        self.pessoa_atual = None

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        nova = botao("Nova pessoa", principal=True)
        nova.clicked.connect(self._nova_pessoa)

        raiz.addWidget(
            CabecalhoPagina(
                "Equipe",
                "Quem atende, quanto cada um produziu e quanto tem de comissão a receber.",
                [nova],
            )
        )

        divisor = QSplitter(Qt.Orientation.Horizontal)
        lista = self._montar_lista()
        # Sem largura mínima, "Técnico e Vendedor" espremia o nome até virar
        # reticências — e nome cortado não serve para escolher ninguém.
        lista.setMinimumWidth(330)
        divisor.addWidget(lista)
        divisor.addWidget(self._montar_ficha())
        divisor.setStretchFactor(0, 0)
        divisor.setStretchFactor(1, 1)
        divisor.setChildrenCollapsible(False)
        divisor.setSizes([340, 900])
        raiz.addWidget(divisor, 1)

    # ---------------------------------------------------------------- lista

    def _montar_lista(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(10)

        self.busca = campo_busca("Nome, apelido, telefone ou documento")
        self.busca.textChanged.connect(self.atualizar)
        camada.addWidget(self.busca)

        self.filtro = combo([("Toda a equipe", None)] + [(p.rotulo, p) for p in Papel])
        self.filtro.currentIndexChanged.connect(self.atualizar)
        camada.addWidget(self.filtro)

        cartao = Cartao("Pessoas")
        self.grade = tabela(["Nome", "Função", "A receber"], estica=0, ordenavel=False)
        self.grade.itemSelectionChanged.connect(self._ao_escolher)
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Ninguém cadastrado", "Cadastre os técnicos e vendedores da loja."
        )
        cartao.adicionar(self.vazio)
        camada.addWidget(cartao, 1)

        return caixa

    # ---------------------------------------------------------------- ficha

    def _montar_ficha(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        # ------------------------------------------------------ identificação
        acoes = QWidget()
        linha_acoes = QHBoxLayout(acoes)
        linha_acoes.setContentsMargins(0, 0, 0, 0)
        linha_acoes.setSpacing(6)

        editar = botao("Editar cadastro")
        editar.clicked.connect(self._editar_pessoa)
        linha_acoes.addWidget(editar)

        pagar = botao("Pagar comissão", principal=True)
        pagar.clicked.connect(self._pagar_comissao)
        linha_acoes.addWidget(pagar)

        # Desligar e readmitir são acontecimentos, não campos de ficha: quem
        # sai da loja sai por aqui, e é por aqui que volta.
        self.desligar = botao("Desligar")
        self.desligar.clicked.connect(self._desligar_pessoa)
        linha_acoes.addWidget(self.desligar)

        self.readmitir = botao("Retornar à equipe")
        self.readmitir.clicked.connect(self._readmitir_pessoa)
        self.readmitir.setVisible(False)
        linha_acoes.addWidget(self.readmitir)

        excluir = botao("Excluir", perigo=True)
        excluir.clicked.connect(self._excluir_pessoa)
        linha_acoes.addWidget(excluir)

        self.cartao_pessoa = Cartao("Ficha", acoes)
        self.texto_pessoa = rotulo("Selecione alguém na lista.", quebra=True)
        self.cartao_pessoa.adicionar(self.texto_pessoa)
        camada.addWidget(self.cartao_pessoa)

        # ------------------------------------------------------- indicadores
        self.metricas = {
            "acumulada": Metrica("Comissão acumulada", "R$ 0,00", "desde a admissão"),
            "paga": Metrica("Já paga", "R$ 0,00", "adiantamentos e acertos"),
            "saldo": Metrica("A receber", "R$ 0,00", "acumulada menos paga"),
            "producao": Metrica("Produção", "0", "ordens e vendas"),
        }
        grade = QGridLayout()
        grade.setSpacing(10)
        for indice, metrica in enumerate(self.metricas.values()):
            grade.addWidget(metrica, 0, indice)
        camada.addLayout(grade)

        # -------------------------------------------------------------- abas
        self.abas = QTabWidget()
        self.abas.addTab(self._aba_extrato(), "Extrato de comissão")
        self.abas.addTab(self._aba_bancada(), "Histórico de bancada")
        self.abas.addTab(self._aba_vendas(), "Vendas")
        self.abas.addTab(self._aba_pagamentos(), "Comissões pagas")
        camada.addWidget(self.abas, 1)

        return caixa

    def _aba_extrato(self) -> QWidget:
        cartao = Cartao("De onde vem a comissão")

        periodo = QHBoxLayout()
        hoje = date.today()
        self.de = campo_data(hoje.replace(day=1))
        self.ate = campo_data(hoje)
        self.de.dateChanged.connect(self._preencher_extrato)
        self.ate.dateChanged.connect(self._preencher_extrato)

        periodo.addWidget(campo_com_rotulo("De", self.de))
        periodo.addWidget(campo_com_rotulo("Até", self.ate))

        mes = botao("Mês atual")
        mes.clicked.connect(self._periodo_mes)
        periodo.addWidget(mes)

        tudo = botao("Desde o início")
        tudo.clicked.connect(self._periodo_tudo)
        periodo.addWidget(tudo)
        periodo.addStretch(1)

        self.total_extrato = rotulo("", negrito=True)
        periodo.addWidget(self.total_extrato)
        cartao.adicionar(alinhar_pela_base(periodo))

        self.grade_extrato = tabela(
            ["Data", "Documento", "Origem", "Base", "%", "Comissão"],
            estica=2,
            ordenavel=False,
        )
        self.grade_extrato.itemDoubleClicked.connect(self._abrir_documento)
        self.grade_extrato.setToolTip("Dê dois cliques para abrir a ordem de serviço.")
        cartao.adicionar(self.grade_extrato)

        self.vazio_extrato = mensagem_vazia(
            "Nada no período",
            "Sem ordem entregue nem venda concluída, não há comissão a apurar.",
        )
        cartao.adicionar(self.vazio_extrato)
        return cartao

    def _aba_bancada(self) -> QWidget:
        cartao = Cartao("O que passou pela bancada")

        self.resumo_bancada = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.resumo_bancada)

        self.grade_bancada = tabela(
            ["OS", "Entrada", "Aparelho", "Cliente", "Situação", "Mão de obra"],
            estica=2,
            ordenavel=False,
        )
        self.grade_bancada.itemDoubleClicked.connect(self._abrir_ordem_da_bancada)
        self.grade_bancada.setToolTip("Dê dois cliques para abrir a ordem.")
        cartao.adicionar(self.grade_bancada)

        self.vazio_bancada = mensagem_vazia(
            "Nenhuma ordem", "Esta pessoa ainda não aparece como técnica de nenhuma OS."
        )
        cartao.adicionar(self.vazio_bancada)
        return cartao

    def _aba_vendas(self) -> QWidget:
        cartao = Cartao("O que fechou no balcão")

        self.resumo_vendas = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.resumo_vendas)

        self.grade_vendas = tabela(
            ["Venda", "Data", "Cliente", "Itens", "Total", "Lucro"], estica=2, ordenavel=False
        )
        cartao.adicionar(self.grade_vendas)

        self.vazio_vendas = mensagem_vazia(
            "Nenhuma venda", "Esta pessoa ainda não fechou venda no balcão."
        )
        cartao.adicionar(self.vazio_vendas)
        return cartao

    def _aba_pagamentos(self) -> QWidget:
        cartao = Cartao("Comissões já pagas")

        self.grade_pagamentos = tabela(
            ["Data", "Forma", "Observação", "Valor"], estica=2, ordenavel=False
        )
        cartao.adicionar(self.grade_pagamentos)

        self.vazio_pagamentos = mensagem_vazia(
            "Nenhum pagamento", "A comissão desta pessoa ainda não foi acertada."
        )
        cartao.adicionar(self.vazio_pagamentos)

        acoes = QHBoxLayout()
        acoes.addStretch(1)
        estornar = botao("Estornar pagamento", perigo=True)
        estornar.clicked.connect(self._estornar_pagamento)
        acoes.addWidget(estornar)
        cartao.adicionar(acoes)
        return cartao

    # ---------------------------------------------------------------- ações

    def _nova_pessoa(self) -> None:
        dialogo = DialogoPessoa(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=dialogo.id_salvo)

    def _editar_pessoa(self) -> None:
        if self.pessoa_atual is None:
            QMessageBox.information(
                self, "Ninguém escolhido", "Selecione a pessoa que quer editar."
            )
            return

        dialogo = DialogoPessoa(self, self.repo, self.pessoa_atual)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=self.pessoa_atual.id)

    def _desligar_pessoa(self) -> None:
        if self.pessoa_atual is None:
            QMessageBox.information(self, "Ninguém escolhido", "Selecione quem saiu da loja.")
            return

        resposta = QMessageBox.question(
            self,
            "Desligar da equipe",
            f"Registrar a saída de {self.pessoa_atual.nome} hoje?\n\n"
            "Ela some das listas de escolha da OS e do balcão, e todo o "
            "histórico — ordens, vendas e comissão — continua no lugar.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.pessoa_atual.desligado_em = date.today()
            self.repo.salvar_pessoa(self.pessoa_atual)
            self.dados_alterados.emit()
            self.atualizar(selecionar=self.pessoa_atual.id)

    def _readmitir_pessoa(self) -> None:
        if self.pessoa_atual is None:
            return

        resposta = QMessageBox.question(
            self,
            "Retornar à equipe",
            f"{self.pessoa_atual.nome} volta a aparecer nas listas de escolha?",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.pessoa_atual.desligado_em = None
            self.repo.salvar_pessoa(self.pessoa_atual)
            self.dados_alterados.emit()
            self.atualizar(selecionar=self.pessoa_atual.id)

    def _excluir_pessoa(self) -> None:
        if self.pessoa_atual is None:
            QMessageBox.information(
                self, "Ninguém escolhido", "Selecione a pessoa que quer excluir."
            )
            return

        movimento = self.repo.pessoa_tem_movimento(self.pessoa_atual.id)
        if movimento:
            resposta = QMessageBox.question(
                self,
                "Pessoa com histórico",
                f"{self.pessoa_atual.nome} aparece em {movimento} ordem(ns) e venda(s).\n\n"
                "Excluir apagaria o cadastro, mas o nome continuaria nesses documentos. "
                "O caminho certo para quem saiu da loja é registrar a data de "
                "desligamento — a pessoa some das listas e o histórico fica.\n\n"
                "Registrar o desligamento hoje?",
            )
            if resposta == QMessageBox.StandardButton.Yes:
                self.pessoa_atual.desligado_em = date.today()
                self.repo.salvar_pessoa(self.pessoa_atual)
                self.dados_alterados.emit()
                self.atualizar()
            return

        resposta = QMessageBox.question(
            self, "Excluir pessoa", f"Excluir {self.pessoa_atual.nome} do cadastro?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_pessoa(self.pessoa_atual.id)
            self.pessoa_atual = None
            self.dados_alterados.emit()
            self.atualizar()

    def _pagar_comissao(self) -> None:
        if self.pessoa_atual is None:
            QMessageBox.information(
                self, "Ninguém escolhido", "Selecione quem vai receber a comissão."
            )
            return

        saldo = self.repo.saldo_de_comissao(self.pessoa_atual.id)
        if saldo["saldo"] <= 0:
            QMessageBox.information(
                self,
                "Nada a pagar",
                f"{self.pessoa_atual.nome} não tem comissão em aberto.\n\n"
                f"Acumulada {reais(saldo['acumulado'])}, já paga {reais(saldo['pago'])}.",
            )
            return

        dialogo = DialogoPagamentoDeComissao(self, self.repo, self.pessoa_atual, saldo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=self.pessoa_atual.id)

    def _estornar_pagamento(self) -> None:
        linha = self.grade_pagamentos.currentRow()
        if linha < 0:
            QMessageBox.information(
                self, "Nenhum pagamento escolhido", "Selecione o lançamento a estornar."
            )
            return

        item = self.grade_pagamentos.item(linha, 0)
        pagamento_id = int(item.data(Qt.ItemDataRole.UserRole))

        resposta = QMessageBox.question(
            self,
            "Estornar pagamento",
            "Desfazer este pagamento de comissão? O valor volta para o saldo a receber.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_pagamento_de_comissao(pagamento_id)
            self.dados_alterados.emit()
            self.atualizar(selecionar=self.pessoa_atual.id if self.pessoa_atual else None)

    def _abrir_documento(self, item) -> None:
        dado = self.grade_extrato.item(item.row(), 1).data(Qt.ItemDataRole.UserRole)
        if dado:
            self.abrir_ordem.emit(int(dado))

    def _abrir_ordem_da_bancada(self, item) -> None:
        dado = self.grade_bancada.item(item.row(), 0).data(Qt.ItemDataRole.UserRole)
        if dado:
            self.abrir_ordem.emit(int(dado))

    # -------------------------------------------------------------- períodos

    def _periodo_mes(self) -> None:
        hoje = date.today()
        self.de.blockSignals(True)
        definir_data(self.de, hoje.replace(day=1))
        self.de.blockSignals(False)
        definir_data(self.ate, hoje)
        self._preencher_extrato()

    def _periodo_tudo(self) -> None:
        self.de.blockSignals(True)
        definir_data(self.de, date(2000, 1, 1))
        self.de.blockSignals(False)
        definir_data(self.ate, date.today())
        self._preencher_extrato()

    # ----------------------------------------------------------- atualização

    def _ao_escolher(self) -> None:
        linha = self.grade.currentRow()
        if linha < 0:
            return
        item = self.grade.item(linha, 0)
        if item is None:
            return

        self.pessoa_atual = self.repo.obter_pessoa(int(item.data(Qt.ItemDataRole.UserRole)))
        self._preencher_ficha()

    def atualizar(self, selecionar: int | None = None) -> None:
        alvo = selecionar or (self.pessoa_atual.id if self.pessoa_atual else None)

        pessoas = self.repo.listar_pessoas(busca=self.busca.text(), papel=self.filtro.currentData())

        self.grade.blockSignals(True)
        with preenchendo(self.grade):
            self.grade.setRowCount(len(pessoas))
            for linha, pessoa in enumerate(pessoas):
                nome = celula(
                    pessoa.tratamento,
                    negrito=True,
                    dado=pessoa.id,
                    cor=None if pessoa.ativo else tema.TINTA_FRACA,
                    dica=pessoa.nome if pessoa.apelido else "",
                )
                self.grade.setItem(linha, 0, nome)
                # "Téc." e "Vend." cabem na coluna; o papel por extenso fica
                # na dica, para o nome não perder espaço.
                curto = "+".join(
                    {"Técnico": "Téc.", "Vendedor": "Vend."}[p.rotulo] for p in pessoa.papeis
                )
                self.grade.setItem(
                    linha,
                    1,
                    celula(
                        curto if pessoa.ativo else f"{curto} · saiu",
                        cor=tema.TINTA_SUAVE if pessoa.ativo else tema.TINTA_FRACA,
                        dica=pessoa.descricao_dos_papeis,
                    ),
                )

                saldo = self.repo.saldo_de_comissao(pessoa.id)["saldo"]
                self.grade.setItem(
                    linha,
                    2,
                    celula_valor(
                        saldo,
                        tema.ALERTA if saldo > 0 else tema.TINTA_FRACA,
                        negrito=saldo > 0,
                    ),
                )
        self.grade.blockSignals(False)

        self.grade.setVisible(bool(pessoas))
        self.vazio.setVisible(not pessoas)

        if pessoas:
            if alvo is None or selecionar_por_dado(self.grade, alvo) < 0:
                self.grade.selectRow(0)
            self._ao_escolher()
        else:
            self.pessoa_atual = None
            self._preencher_ficha()

    def _preencher_ficha(self) -> None:
        pessoa = self.pessoa_atual
        self.desligar.setVisible(pessoa is not None and pessoa.ativo)
        self.readmitir.setVisible(pessoa is not None and not pessoa.ativo)

        if pessoa is None:
            self.texto_pessoa.setText("Selecione alguém na lista.")
            for metrica in self.metricas.values():
                metrica.atualizar("—", "")
            for grade in (self.grade_extrato, self.grade_bancada, self.grade_vendas):
                grade.setRowCount(0)
            return

        self._preencher_identificacao()
        self._preencher_extrato()
        self._preencher_bancada()
        self._preencher_vendas()
        self._preencher_pagamentos()

        saldo = self.repo.saldo_de_comissao(pessoa.id)
        self.metricas["acumulada"].atualizar(reais(saldo["acumulado"]), "desde a admissão")
        self.metricas["paga"].atualizar(reais(saldo["pago"]), "adiantamentos e acertos", tema.OK)
        self.metricas["saldo"].atualizar(
            reais(saldo["saldo"]),
            "acumulada menos paga",
            tema.ALERTA if saldo["saldo"] > 0 else tema.OK,
        )

        bancada = self.repo.historico_de_bancada(pessoa.id) if pessoa.tecnico else {}
        vendas = self.repo.historico_de_vendas(pessoa.id) if pessoa.vendedor else {}
        producao = bancada.get("entregues", 0) + vendas.get("quantidade", 0)
        self.metricas["producao"].atualizar(
            str(producao),
            f"{bancada.get('entregues', 0)} OS · {vendas.get('quantidade', 0)} venda(s)",
        )

        self.abas.setTabVisible(1, pessoa.tecnico)
        self.abas.setTabVisible(2, pessoa.vendedor)

    def _preencher_identificacao(self) -> None:
        pessoa = self.pessoa_atual
        linhas = [f"<b style='font-size:15px;'>{pessoa.nome}</b>"]

        situacao = pessoa.descricao_dos_papeis
        if not pessoa.ativo:
            situacao += f" · desligado em {data_curta(pessoa.desligado_em)}"
        elif pessoa.admitido_em:
            situacao += f" · na equipe desde {data_curta(pessoa.admitido_em)}"
        linhas.append(f"<span style='color:{tema.TINTA_SUAVE}'>{situacao}</span>")

        contatos = [pessoa.telefone, pessoa.email, pessoa.cidade]
        if pessoa.whatsapp and pessoa.whatsapp != pessoa.telefone:
            contatos.insert(1, f"WhatsApp {pessoa.whatsapp}")
        if pessoa.nascimento:
            contatos.append(f"nasc. {data_curta(pessoa.nascimento)}")
        contato = " · ".join(filter(None, contatos))
        if contato:
            linhas.append(f"<span style='color:{tema.TINTA_SUAVE}'>{contato}</span>")

        # As regras de comissão, escritas por extenso: é o que a pessoa cobra.
        regras = []
        if pessoa.tecnico and pessoa.comissao_servico:
            regras.append(f"{percentual(pessoa.comissao_servico)} da mão de obra")
        for regra in self.repo.listar_comissoes_por_tipo(pessoa.id):
            regras.append(f"{percentual(regra.percentual)} em {regra.tipo_aparelho.lower()}")
        if pessoa.vendedor and pessoa.comissao_venda:
            regras.append(f"{percentual(pessoa.comissao_venda)} das vendas")
        if regras:
            linhas.append(
                f"<span style='color:{tema.MARCA}'>Comissão: " + " · ".join(regras) + "</span>"
            )

        if pessoa.meta_mensal:
            linhas.append(
                f"<span style='color:{tema.TINTA_FRACA}'>Meta mensal: "
                f"{reais(pessoa.meta_mensal)}</span>"
            )
        if pessoa.observacoes:
            linhas.append(f"<span style='color:{tema.TINTA_FRACA}'>{pessoa.observacoes}</span>")

        self.texto_pessoa.setText("<br>".join(linhas))

    def _preencher_extrato(self) -> None:
        if self.pessoa_atual is None:
            return

        de = data_do_campo(self.de) or date.today()
        ate = data_do_campo(self.ate) or date.today()
        if de > ate:
            de, ate = ate, de

        linhas = self.repo.extrato_de_comissao(self.pessoa_atual.id, de, ate)

        with preenchendo(self.grade_extrato):
            self.grade_extrato.setRowCount(len(linhas))
            for indice, dados in enumerate(linhas):
                self.grade_extrato.setItem(indice, 0, celula_data(dados["em"]))

                documento = celula(
                    dados["documento"],
                    cor=tema.MARCA if dados["ordem_id"] else tema.TINTA_SUAVE,
                    negrito=True,
                    dado=dados["ordem_id"],
                )
                self.grade_extrato.setItem(indice, 1, documento)
                self.grade_extrato.setItem(
                    indice,
                    2,
                    celula(f"{dados['descricao']} · {dados['detalhe']}"),
                )
                self.grade_extrato.setItem(indice, 3, celula_valor(dados["base"]))
                self.grade_extrato.setItem(
                    indice,
                    4,
                    celula_numero(
                        round(dados["percentual"] * 10),
                        percentual(dados["percentual"]),
                        tema.TINTA_SUAVE,
                    ),
                )
                self.grade_extrato.setItem(
                    indice, 5, celula_valor(dados["valor"], tema.OK, negrito=True)
                )

        self.grade_extrato.setVisible(bool(linhas))
        self.vazio_extrato.setVisible(not linhas)

        total = sum(dados["valor"] for dados in linhas)
        self.total_extrato.setText(
            f"{len(linhas)} lançamento(s) · {reais(total)}" if linhas else ""
        )

    def _preencher_bancada(self) -> None:
        if self.pessoa_atual is None or not self.pessoa_atual.tecnico:
            self.grade_bancada.setRowCount(0)
            self.resumo_bancada.setText("")
            return

        historico = self.repo.historico_de_bancada(self.pessoa_atual.id)
        ordens = historico.get("ordens", [])

        partes = [
            f"{historico['entregues']} entregue(s)",
            f"{historico['abertas']} na bancada agora",
            f"prazo médio de {historico['dias_medios']} dia(s)".replace(".", ","),
            f"{reais(historico['mao_de_obra'])} de mão de obra",
        ]
        if historico.get("atrasadas"):
            partes.append(f"{historico['atrasadas']} atrasada(s)")
        if historico.get("por_tipo"):
            tipos = ", ".join(f"{n} {t.lower()}" for t, n in historico["por_tipo"].items())
            partes.append(f"por aparelho: {tipos}")
        self.resumo_bancada.setText(" · ".join(partes))

        with preenchendo(self.grade_bancada):
            self.grade_bancada.setRowCount(len(ordens))
            for linha, ordem in enumerate(ordens):
                self.grade_bancada.setItem(
                    linha,
                    0,
                    celula(ordem.identificacao, cor=tema.MARCA, negrito=True, dado=ordem.id),
                )
                self.grade_bancada.setItem(linha, 1, celula_data(ordem.entrada_em))
                self.grade_bancada.setItem(linha, 2, celula(ordem.aparelho_descricao))
                self.grade_bancada.setItem(
                    linha, 3, celula(ordem.cliente_nome, cor=tema.TINTA_SUAVE)
                )
                self.grade_bancada.setItem(
                    linha,
                    4,
                    celula(
                        ordem.status.rotulo_curto,
                        cor=tema.ALERTA if ordem.atrasada else tema.TINTA_SUAVE,
                    ),
                )
                self.grade_bancada.setItem(linha, 5, celula_valor(ordem.valor_servico))

        self.grade_bancada.setVisible(bool(ordens))
        self.vazio_bancada.setVisible(not ordens)

    def _preencher_vendas(self) -> None:
        if self.pessoa_atual is None or not self.pessoa_atual.vendedor:
            self.grade_vendas.setRowCount(0)
            self.resumo_vendas.setText("")
            return

        historico = self.repo.historico_de_vendas(self.pessoa_atual.id)
        vendas = historico.get("vendas", [])

        self.resumo_vendas.setText(
            f"{historico['quantidade']} venda(s) · {reais(historico['faturado'])} faturado · "
            f"ticket médio de {reais(historico['ticket_medio'])} · "
            f"{reais(historico['lucro'])} de lucro"
            if vendas
            else ""
        )

        with preenchendo(self.grade_vendas):
            self.grade_vendas.setRowCount(len(vendas))
            for linha, venda in enumerate(vendas):
                self.grade_vendas.setItem(
                    linha, 0, celula(venda.identificacao, cor=tema.MARCA, negrito=True)
                )
                quando = venda.concluida_em or venda.criado_em
                self.grade_vendas.setItem(linha, 1, celula_data(quando.date()))
                self.grade_vendas.setItem(linha, 2, celula(venda.cliente_nome))
                self.grade_vendas.setItem(linha, 3, celula_numero(venda.quantidade_de_itens))
                self.grade_vendas.setItem(linha, 4, celula_valor(venda.total, negrito=True))
                self.grade_vendas.setItem(
                    linha,
                    5,
                    celula_valor(venda.lucro, tema.OK if venda.lucro >= 0 else tema.PERIGO),
                )

        self.grade_vendas.setVisible(bool(vendas))
        self.vazio_vendas.setVisible(not vendas)

    def _preencher_pagamentos(self) -> None:
        if self.pessoa_atual is None:
            return

        pagamentos = self.repo.listar_pagamentos_de_comissao(self.pessoa_atual.id)

        with preenchendo(self.grade_pagamentos):
            self.grade_pagamentos.setRowCount(len(pagamentos))
            for linha, pagamento in enumerate(pagamentos):
                self.grade_pagamentos.setItem(
                    linha, 0, celula_data(pagamento.pago_em, dado=pagamento.id)
                )
                forma = self.repo.obter_forma(pagamento.forma) if pagamento.forma else None
                self.grade_pagamentos.setItem(
                    linha, 1, celula(forma.rotulo if forma else "—", cor=tema.TINTA_SUAVE)
                )
                self.grade_pagamentos.setItem(
                    linha, 2, celula(pagamento.observacao or "—", cor=tema.TINTA_FRACA)
                )
                self.grade_pagamentos.setItem(
                    linha, 3, celula_valor(pagamento.valor, tema.OK, negrito=True)
                )

        self.grade_pagamentos.setVisible(bool(pagamentos))
        self.vazio_pagamentos.setVisible(not pagamentos)


__all__ = ["Etiqueta", "PaginaEquipe"]
