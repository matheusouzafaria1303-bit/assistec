"""Tela da ordem de serviço: acompanhar, lançar peças, receber e entregar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import banco, checklist
from ..configuracao import ConfigLoja
from ..dominio import (
    PROXIMOS_PASSOS,
    OrdemServico,
    Papel,
    Prioridade,
    Status,
    TipoChecklist,
)
from ..formato import (
    centavos,
    data_curta,
    data_hora,
    em_reais,
    link_whatsapp,
    reais,
)
from ..formato import (
    telefone as formatar_telefone,
)
from ..repositorio import Repositorio
from . import impressao, tema
from .checklists import PainelChecklist
from .dialogos import DialogoItem, DialogoPagamento
from .fotos import PainelFotos
from .widgets import (
    Cartao,
    Etiqueta,
    botao,
    campo_com_rotulo,
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    celula,
    celula_numero,
    celula_valor,
    combo,
    data_do_campo,
    definir_data,
    etiqueta_status,
    mensagem_vazia,
    preenchendo,
    rotulo,
    separador,
    tabela,
)


class EditorOS(QDialog):
    """Janela de uma ordem. Os campos são editáveis direto na tela."""

    def __init__(
        self,
        pai: QWidget | None,
        repo: Repositorio,
        ordem_id: int,
        loja: ConfigLoja,
        caminho_banco: Path | None = None,
    ) -> None:
        super().__init__(pai)
        self.repo = repo
        self.loja = loja
        self.ordem_id = ordem_id
        self.ordem: OrdemServico | None = None
        # As fotos ficam em disco, ao lado do banco.
        self.caminho_banco = Path(caminho_banco) if caminho_banco else banco.caminho_padrao()

        self.setModal(True)
        self.resize(1120, 760)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 16, 18, 14)
        raiz.setSpacing(12)

        self._garantir_checklists()
        self._montar_topo(raiz)
        self._montar_fluxo(raiz)

        corpo = QHBoxLayout()
        corpo.setSpacing(12)
        raiz.addLayout(corpo, 1)

        corpo.addWidget(self._montar_coluna_esquerda(), 3)
        corpo.addWidget(self._montar_coluna_direita(), 2)

        self._montar_rodape(raiz)
        self.recarregar()

    def _garantir_checklists(self) -> None:
        """Ordens abertas antes desta versão ainda não têm checklist."""
        checklist.criar_para_ordem(self.repo, self.ordem_id)

    # ------------------------------------------------------------------ topo

    def _montar_topo(self, raiz: QVBoxLayout) -> None:
        topo = QHBoxLayout()

        textos = QVBoxLayout()
        textos.setSpacing(1)
        self.titulo = rotulo("", "TituloPagina")
        self.subtitulo = rotulo("", "DescricaoPagina")
        textos.addWidget(self.titulo)
        textos.addWidget(self.subtitulo)
        topo.addLayout(textos)
        topo.addStretch(1)

        self.botao_whatsapp = botao("WhatsApp")
        self.botao_whatsapp.clicked.connect(self._abrir_whatsapp)
        topo.addWidget(self.botao_whatsapp)

        imprimir = botao("Imprimir ficha")
        imprimir.clicked.connect(self._imprimir)
        topo.addWidget(imprimir)

        raiz.addLayout(topo)

    # ----------------------------------------------------------------- fluxo

    def _montar_fluxo(self, raiz: QVBoxLayout) -> None:
        self.cartao_fluxo = Cartao()
        self.cartao_fluxo.corpo.setContentsMargins(14, 10, 14, 10)

        self.linha_fluxo = QHBoxLayout()
        self.linha_fluxo.setSpacing(8)
        self.cartao_fluxo.adicionar(self.linha_fluxo)

        raiz.addWidget(self.cartao_fluxo)

    def _refazer_fluxo(self) -> None:
        """Os botões mudam conforme a etapa, então a barra é remontada."""
        while self.linha_fluxo.count():
            item = self.linha_fluxo.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        assert self.ordem is not None

        self.linha_fluxo.addWidget(rotulo("SITUAÇÃO", "Secao"))
        self.linha_fluxo.addWidget(etiqueta_status(self.ordem.status))

        if self.ordem.prioridade is Prioridade.URGENTE and self.ordem.status.aberto:
            self.linha_fluxo.addWidget(Etiqueta("Urgente", tema.PERIGO_FUNDO, tema.PERIGO))

        if self.ordem.atrasada:
            self.linha_fluxo.addWidget(Etiqueta("Atrasada", tema.ALERTA_FUNDO, tema.ALERTA))

        # Serviço anterior ainda coberto: o balcão precisa ver isso antes de cobrar.
        anterior = self.repo.garantia_vigente(self.ordem.aparelho_id, self.ordem_id)
        if anterior is not None:
            selo = Etiqueta(f"Garantia da {anterior.identificacao}", tema.ALERTA_FUNDO, tema.ALERTA)
            selo.setToolTip(
                f"Entregue em {data_curta(anterior.entregue_em)}, "
                f"garantia até {data_curta(anterior.garantia_ate)} "
                f"({anterior.dias_de_garantia_restantes} dias restantes)."
            )
            self.linha_fluxo.addWidget(selo)

        if self.ordem.em_garantia:
            selo = Etiqueta("Em garantia", tema.OK_FUNDO, tema.OK)
            selo.setToolTip(f"Esta ordem tem garantia até {data_curta(self.ordem.garantia_ate)}.")
            self.linha_fluxo.addWidget(selo)

        self.linha_fluxo.addStretch(1)

        for indice, (destino, texto) in enumerate(PROXIMOS_PASSOS[self.ordem.status]):
            acao = botao(texto, principal=(indice == 0))
            acao.clicked.connect(lambda _=False, d=destino: self._mudar_status(d))
            self.linha_fluxo.addWidget(acao)

        outras = combo(
            [("Outra situação…", None)]
            + [(s.rotulo, s) for s in Status if s is not self.ordem.status]
        )
        outras.currentIndexChanged.connect(lambda: self._mudar_status(outras.currentData()))
        self.linha_fluxo.addWidget(outras)

    def _mudar_status(self, destino: Status | None) -> None:
        if destino is None or self.ordem is None:
            return
        self.repo.mudar_status(self.ordem_id, destino, self.ordem.tecnico)
        self.recarregar()

    # ------------------------------------------------------- coluna esquerda

    def _montar_coluna_esquerda(self) -> QWidget:
        """As abas separam o que o balcão preenche do que o técnico preenche."""
        self.abas = QTabWidget()
        self.abas.addTab(self._aba_servico(), "Serviço")

        self.painel_entrada = PainelChecklist(self.repo, self.ordem_id, TipoChecklist.ENTRADA)
        self.painel_entrada.alterado.connect(self._atualizar_titulos_das_abas)
        self.abas.addTab(self._com_margem(self.painel_entrada), "Entrada")

        self.painel_bancada = PainelChecklist(self.repo, self.ordem_id, TipoChecklist.BANCADA)
        self.painel_bancada.alterado.connect(self._atualizar_titulos_das_abas)
        self.abas.addTab(self._com_margem(self.painel_bancada), "Bancada")

        self.painel_fotos = PainelFotos(self.repo, self.caminho_banco, self.ordem_id)
        self.painel_fotos.alterado.connect(self._atualizar_titulos_das_abas)
        self.abas.addTab(self._com_margem(self.painel_fotos), "Fotos")

        self.abas.addTab(self._aba_historico(), "Histórico")
        return self.abas

    @staticmethod
    def _com_margem(interno: QWidget) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(12, 12, 12, 12)
        camada.addWidget(interno)
        return caixa

    def _atualizar_titulos_das_abas(self) -> None:
        """O título mostra o que falta conferir, sem precisar abrir a aba."""
        fotos = self.repo.contar_fotos(self.ordem_id)["total"]
        self.abas.setTabText(3, f"Fotos {fotos}" if fotos else "Fotos")

        for indice, tipo in ((1, TipoChecklist.ENTRADA), (2, TipoChecklist.BANCADA)):
            resumo = self.repo.resumo_checklist(self.ordem_id, tipo)
            nome = "Entrada" if tipo is TipoChecklist.ENTRADA else "Bancada"

            if resumo["total"] == 0:
                self.abas.setTabText(indice, nome)
                continue

            faltam = resumo["total"] - resumo["respondidos"]
            marca = "!" if resumo["problemas"] else ("" if not faltam else f" {faltam}")
            self.abas.setTabText(indice, f"{nome}{marca}")
            self.abas.setTabToolTip(
                indice,
                f"{resumo['respondidos']} de {resumo['total']} conferidos"
                + (f", {resumo['problemas']} com problema" if resumo["problemas"] else ""),
            )

    def _aba_servico(self) -> QWidget:
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QVBoxLayout(conteudo)
        camada.setContentsMargins(12, 12, 12, 12)
        camada.setSpacing(12)

        # --------------------------------------------------------- serviço
        cartao = Cartao("Serviço")

        self.defeito = QPlainTextEdit()
        self.defeito.setFixedHeight(62)
        self.laudo = QPlainTextEdit()
        self.laudo.setFixedHeight(62)
        self.laudo.setPlaceholderText("O que foi encontrado na bancada.")
        self.solucao = QPlainTextEdit()
        self.solucao.setFixedHeight(62)
        self.solucao.setPlaceholderText("O que foi feito para resolver.")
        self.observacoes = QPlainTextEdit()
        self.observacoes.setFixedHeight(52)
        self.observacoes.setPlaceholderText("Combinações com o cliente, riscos, avarias…")

        cartao.adicionar(campo_com_rotulo("Defeito relatado", self.defeito))
        cartao.adicionar(campo_com_rotulo("Laudo técnico", self.laudo))
        cartao.adicionar(campo_com_rotulo("Solução aplicada", self.solucao))
        cartao.adicionar(campo_com_rotulo("Observações internas", self.observacoes))
        cartao.adicionar(separador())

        grade = QGridLayout()
        grade.setHorizontalSpacing(12)

        # Os técnicos vêm do cadastro da equipe, não de uma lista de texto.
        self.tecnico = combo(
            [("A definir", "")]
            + [
                (p.tratamento, p.nome)
                for p in self.repo.listar_pessoas(papel=Papel.TECNICO, apenas_ativas=True)
            ]
        )
        self.prioridade = combo([("Normal", Prioridade.NORMAL), ("Urgente", Prioridade.URGENTE)])
        self.previsao = campo_data(permitir_vazio=True)
        self.garantia = campo_inteiro(3650)

        grade.addWidget(campo_com_rotulo("Técnico", self.tecnico), 0, 0)
        grade.addWidget(campo_com_rotulo("Prioridade", self.prioridade), 0, 1)
        grade.addWidget(campo_com_rotulo("Previsão", self.previsao), 0, 2)
        grade.addWidget(campo_com_rotulo("Garantia (dias)", self.garantia), 0, 3)
        cartao.adicionar(grade)

        self.datas = rotulo("", "Fraco")
        cartao.adicionar(self.datas)
        camada.addWidget(cartao)

        # ----------------------------------------------------------- peças
        adicionar = botao("Adicionar peça")
        adicionar.clicked.connect(self._adicionar_item)
        self.cartao_produtos = Cartao("Peças e materiais", adicionar)

        # Peças, histórico e pagamentos ficam na ordem em que aconteceram.
        self.grade_produtos = tabela(
            ["Peça", "Qtd.", "Unitário", "Subtotal"], estica=0, ordenavel=False
        )
        self.grade_produtos.setMinimumHeight(140)
        self.cartao_produtos.adicionar(self.grade_produtos)

        self.vazio_produtos = mensagem_vazia(
            "Nenhuma peça lançada",
            "Peças do estoque dão baixa automática ao serem adicionadas.",
        )
        self.cartao_produtos.adicionar(self.vazio_produtos)

        remover = botao("Remover peça selecionada", perigo=True)
        remover.clicked.connect(self._remover_item)
        linha = QHBoxLayout()
        linha.addStretch(1)
        linha.addWidget(remover)
        self.cartao_produtos.adicionar(linha)

        camada.addWidget(self.cartao_produtos)

        camada.addStretch(1)
        return rolagem

    def _aba_historico(self) -> QWidget:
        """Tudo que aconteceu na ordem: etapas, pagamentos e conferências."""
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(12, 12, 12, 12)

        self.grade_historico = tabela(
            ["Quando", "O que aconteceu", "Detalhe", "Por"], estica=2, ordenavel=False
        )
        camada.addWidget(self.grade_historico)
        return caixa

    # -------------------------------------------------------- coluna direita

    def _montar_coluna_direita(self) -> QWidget:
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QVBoxLayout(conteudo)
        camada.setContentsMargins(0, 0, 6, 0)
        camada.setSpacing(12)

        # --------------------------------------------------------- valores
        cartao = Cartao("Valores")

        self.valor_servico = campo_dinheiro()
        self.desconto = campo_dinheiro()
        self.valor_servico.valueChanged.connect(self._recalcular)
        self.desconto.valueChanged.connect(self._recalcular)

        linha_valores = QHBoxLayout()
        linha_valores.addWidget(campo_com_rotulo("Mão de obra", self.valor_servico))
        linha_valores.addWidget(campo_com_rotulo("Desconto", self.desconto))
        cartao.adicionar(linha_valores)
        cartao.adicionar(separador())

        self.linha_produtos = self._linha_valor("Peças")
        self.linha_total = self._linha_valor("Total", destaque=True)
        self.linha_pago = self._linha_valor("Já pago", cor=tema.OK)
        self.linha_saldo = self._linha_valor("Saldo a receber", destaque=True, cor=tema.ALERTA)

        for linha in (self.linha_produtos, self.linha_total, self.linha_pago, self.linha_saldo):
            cartao.adicionar(linha["caixa"])

        receber = botao("Registrar pagamento", principal=True)
        receber.clicked.connect(self._registrar_pagamento)
        cartao.adicionar(receber)
        camada.addWidget(cartao)

        # ------------------------------------------------------ pagamentos
        self.cartao_pagamentos = Cartao("Pagamentos")
        self.grade_pagamentos = tabela(["Data", "Forma", "Valor"], estica=1, ordenavel=False)
        self.grade_pagamentos.setMinimumHeight(120)
        self.cartao_pagamentos.adicionar(self.grade_pagamentos)

        self.vazio_pagamentos = mensagem_vazia(
            "Nenhum pagamento", "Registre entradas, sinais e a quitação final."
        )
        self.cartao_pagamentos.adicionar(self.vazio_pagamentos)

        estornar = botao("Estornar pagamento selecionado", perigo=True)
        estornar.clicked.connect(self._estornar_pagamento)
        linha = QHBoxLayout()
        linha.addStretch(1)
        linha.addWidget(estornar)
        self.cartao_pagamentos.adicionar(linha)
        camada.addWidget(self.cartao_pagamentos)

        # ------------------------------------------ vendas do mesmo atendimento
        # Acontece toda hora: o cliente busca o aparelho e leva uma capa. São
        # dois documentos, e a ordem precisa mostrar o segundo.
        self.cartao_vendas = Cartao("Levou junto do balcão")
        self.grade_vendas = tabela(
            ["Venda", "Itens", "Total", "Situação"], estica=0, ordenavel=False
        )
        self.grade_vendas.setMaximumHeight(120)
        self.cartao_vendas.adicionar(self.grade_vendas)
        self.cartao_vendas.setVisible(False)
        camada.addWidget(self.cartao_vendas)

        # ------------------------------------------------ cliente e aparelho
        self.cartao_partes = Cartao("Cliente e aparelho")
        self.texto_cliente = rotulo("")
        self.texto_cliente.setWordWrap(True)
        self.texto_aparelho = rotulo("")
        self.texto_aparelho.setWordWrap(True)
        self.cartao_partes.adicionar(self.texto_cliente)
        self.cartao_partes.adicionar(separador())
        self.cartao_partes.adicionar(self.texto_aparelho)
        camada.addWidget(self.cartao_partes)

        camada.addStretch(1)
        return rolagem

    @staticmethod
    def _linha_valor(texto: str, destaque: bool = False, cor: str = tema.TINTA) -> dict:
        caixa = QWidget()
        camada = QHBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)

        titulo = rotulo(texto, "Suave" if not destaque else "", negrito=destaque)
        valor = rotulo("R$ 0,00", negrito=True)
        valor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        valor.setStyleSheet(f"color: {cor}; font-size: {'15px' if destaque else '13px'};")

        camada.addWidget(titulo)
        camada.addStretch(1)
        camada.addWidget(valor)

        return {"caixa": caixa, "titulo": titulo, "valor": valor}

    # ---------------------------------------------------------------- rodapé

    def _montar_rodape(self, raiz: QVBoxLayout) -> None:
        rodape = QHBoxLayout()

        excluir = botao("Excluir ordem", perigo=True)
        excluir.clicked.connect(self._excluir_ordem)
        rodape.addWidget(excluir)

        self.aviso = rotulo("", "Fraco")
        rodape.addWidget(self.aviso)
        rodape.addStretch(1)

        fechar = botao("Fechar")
        fechar.clicked.connect(self.accept)

        salvar = botao("Salvar alterações", principal=True)
        salvar.clicked.connect(self._salvar)

        rodape.addWidget(fechar)
        rodape.addWidget(salvar)
        raiz.addLayout(rodape)

    # ------------------------------------------------------------- ações

    def _salvar(self) -> None:
        if self.ordem is None:
            return

        self.ordem.defeito = self.defeito.toPlainText()
        self.ordem.laudo = self.laudo.toPlainText()
        self.ordem.solucao = self.solucao.toPlainText()
        self.ordem.observacoes = self.observacoes.toPlainText()
        self.ordem.tecnico = self.tecnico.currentData() or ""
        self.ordem.prioridade = self.prioridade.currentData()
        self.ordem.previsao_em = data_do_campo(self.previsao)
        self.ordem.garantia_dias = self.garantia.value()
        self.ordem.valor_servico = centavos(self.valor_servico.value())
        self.ordem.desconto = centavos(self.desconto.value())

        self.repo.salvar_ordem(self.ordem)
        self.aviso.setText("Alterações salvas.")
        self.recarregar()

    def _adicionar_item(self) -> None:
        if DialogoItem(self, self.repo, self.ordem_id).exec() == QDialog.DialogCode.Accepted:
            self.recarregar()

    def _remover_item(self) -> None:
        linha = self.grade_produtos.currentRow()
        if linha < 0 or self.ordem is None:
            return

        item = self.grade_produtos.item(linha, 0)
        item_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if item_id is None:
            return

        resposta = QMessageBox.question(
            self,
            "Remover peça",
            "Remover esta peça da ordem? Se ela veio do estoque, volta para o saldo.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_item(int(item_id))
            self.recarregar()

    def _registrar_pagamento(self) -> None:
        if self.ordem is None:
            return
        if DialogoPagamento(self, self.repo, self.ordem).exec() == QDialog.DialogCode.Accepted:
            self.recarregar()

    def _estornar_pagamento(self) -> None:
        linha = self.grade_pagamentos.currentRow()
        if linha < 0:
            return

        item = self.grade_pagamentos.item(linha, 0)
        pagamento_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if pagamento_id is None:
            return

        resposta = QMessageBox.question(
            self, "Estornar pagamento", "Apagar este pagamento do histórico da ordem?"
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_pagamento(int(pagamento_id))
            self.recarregar()

    def _excluir_ordem(self) -> None:
        """Desfaz uma abertura errada. Ordem com dinheiro registrado não passa
        por aqui: nesse caso o certo é cancelar, preservando o histórico."""
        if self.ordem is None:
            return

        if self.repo.ordem_tem_pagamentos(self.ordem_id):
            QMessageBox.information(
                self,
                "Ordem com pagamento",
                "Esta ordem já tem pagamento registrado.\n\n"
                "Estorne o pagamento antes de excluir, ou use “Outra situação → "
                "Cancelado” para encerrá-la mantendo o registro do atendimento.",
            )
            return

        resposta = QMessageBox.question(
            self,
            "Excluir ordem",
            f"Excluir a {self.ordem.identificacao} definitivamente?\n\n"
            "As peças lançadas voltam para o estoque. Se o aparelho chegou a entrar "
            "na loja, prefira cancelar a ordem para preservar o histórico.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_ordem(self.ordem_id)
            self.accept()

    def _imprimir(self) -> None:
        if self.ordem is not None:
            impressao.imprimir_ordem(self, self.repo, self.ordem, self.loja)

    def _abrir_whatsapp(self) -> None:
        if self.ordem is None:
            return

        cliente = self.repo.obter_cliente(self.ordem.cliente_id)
        if cliente is None or not cliente.telefone:
            QMessageBox.information(
                self, "Sem telefone", "Este cliente não tem telefone cadastrado."
            )
            return

        QDesktopServices.openUrl(
            QUrl(link_whatsapp(cliente.telefone, self._mensagem_whatsapp(cliente.nome)))
        )

    def _mensagem_whatsapp(self, nome: str) -> str:
        assert self.ordem is not None
        ordem = self.ordem
        aparelho = ordem.aparelho_descricao or "seu aparelho"
        inicio = f"Olá {nome}, aqui é da {self.loja.nome}."

        if ordem.status is Status.PRONTO:
            fim = f" — saldo a pagar: {reais(ordem.saldo)}" if ordem.saldo else " — já quitado"
            return (
                f"{inicio} A {ordem.identificacao} ({aparelho}) está pronta para retirada. "
                f"Valor total: {reais(ordem.total)}{fim}."
            )
        if ordem.status is Status.AGUARDANDO_APROVACAO:
            return (
                f"{inicio} O orçamento da {ordem.identificacao} ({aparelho}) ficou em "
                f"{reais(ordem.total)}. Podemos seguir com o serviço?"
            )
        return (
            f"{inicio} Passando uma atualização da {ordem.identificacao} ({aparelho}): "
            f"{ordem.status.rotulo.lower()}."
        )

    # -------------------------------------------------------------- recarga

    def _preencher_vendas(self) -> None:
        """As vendas de balcão ligadas a esta ordem."""
        vendas = self.repo.vendas_da_ordem(self.ordem_id)

        with preenchendo(self.grade_vendas):
            self.grade_vendas.setRowCount(len(vendas))
            for linha, venda in enumerate(vendas):
                self.grade_vendas.setItem(
                    linha, 0, celula(venda.identificacao, negrito=True, cor=tema.MARCA)
                )
                self.grade_vendas.setItem(linha, 1, celula_numero(venda.quantidade_de_itens))
                self.grade_vendas.setItem(linha, 2, celula_valor(venda.total, negrito=True))
                self.grade_vendas.setItem(
                    linha,
                    3,
                    celula(
                        venda.status.rotulo,
                        cor=tema.OK if venda.saldo == 0 else tema.ALERTA,
                    ),
                )

        self.cartao_vendas.setVisible(bool(vendas))

    def recarregar(self) -> None:
        ordem = self.repo.obter_ordem(self.ordem_id)
        if ordem is None:
            self.reject()
            return

        self.ordem = ordem
        cliente = self.repo.obter_cliente(ordem.cliente_id)
        aparelho = self.repo.obter_aparelho(ordem.aparelho_id)

        self.setWindowTitle(f"{ordem.identificacao} — {ordem.cliente_nome}")
        self.titulo.setText(f"{ordem.identificacao} · {ordem.aparelho_descricao}")
        self.subtitulo.setText(
            f"{ordem.cliente_nome} · aberta em {data_curta(ordem.entrada_em)}"
            + (f" · técnico {ordem.tecnico}" if ordem.tecnico else "")
        )

        self._refazer_fluxo()
        self._preencher_vendas()

        # Campos editáveis
        self.defeito.setPlainText(ordem.defeito)
        self.laudo.setPlainText(ordem.laudo)
        self.solucao.setPlainText(ordem.solucao)
        self.observacoes.setPlainText(ordem.observacoes)
        self.garantia.setValue(ordem.garantia_dias)
        definir_data(self.previsao, ordem.previsao_em)

        self.tecnico.setCurrentIndex(max(0, self.tecnico.findData(ordem.tecnico)))
        self.prioridade.setCurrentIndex(max(0, self.prioridade.findData(ordem.prioridade)))

        self.valor_servico.blockSignals(True)
        self.desconto.blockSignals(True)
        self.valor_servico.setValue(em_reais(ordem.valor_servico))
        self.desconto.setValue(em_reais(ordem.desconto))
        self.valor_servico.blockSignals(False)
        self.desconto.blockSignals(False)

        garantia = (
            f"  ·  Garantia até {data_curta(ordem.garantia_ate)}"
            if ordem.garantia_ate
            else f"  ·  Garantia de {ordem.garantia_dias} dias após a entrega"
        )
        self.datas.setText(
            f"Entrada {data_curta(ordem.entrada_em)}  ·  Previsão {data_curta(ordem.previsao_em)}"
            f"  ·  Entrega {data_curta(ordem.entregue_em)}{garantia}"
        )

        # Quem confere e quem fotografa é o técnico da ordem.
        for painel in (self.painel_entrada, self.painel_bancada, self.painel_fotos):
            painel.autor = ordem.tecnico

        self._preencher_produtos()
        self._preencher_historico()
        self._atualizar_titulos_das_abas()
        self._preencher_pagamentos()
        self._recalcular()

        self.botao_whatsapp.setEnabled(bool(cliente and cliente.telefone))

        if cliente:
            self.texto_cliente.setText(
                f"<b>{cliente.nome}</b><br>"
                f"<span style='color:{tema.TINTA_SUAVE}'>{formatar_telefone(cliente.telefone)}"
                + (f" · {cliente.cidade}" if cliente.cidade else "")
                + "</span>"
            )
        if aparelho:
            detalhes = " · ".join(filter(None, [aparelho.tipo, aparelho.cor]))
            extras = []
            if aparelho.serie:
                extras.append(f"Série/IMEI: {aparelho.serie}")
            if aparelho.acessorios:
                extras.append(f"Acessórios: {aparelho.acessorios}")
            if aparelho.senha:
                extras.append(f"Senha: {aparelho.senha}")

            self.texto_aparelho.setText(
                f"<b>{aparelho.descricao}</b><br>"
                f"<span style='color:{tema.TINTA_SUAVE}'>{detalhes}</span>"
                + (
                    f"<br><span style='color:{tema.TINTA_FRACA}'>" + "<br>".join(extras) + "</span>"
                    if extras
                    else ""
                )
            )

    def _preencher_produtos(self) -> None:
        assert self.ordem is not None
        itens = self.ordem.itens

        self.grade_produtos.setRowCount(len(itens))
        for linha, item in enumerate(itens):
            nome = item.descricao + ("" if item.produto_id else "  (avulsa)")
            self.grade_produtos.setItem(linha, 0, celula(nome, negrito=True, dado=item.id))
            self.grade_produtos.setItem(
                linha,
                1,
                celula(
                    str(item.quantidade),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
            )
            self.grade_produtos.setItem(linha, 2, celula_valor(item.valor_unitario))
            self.grade_produtos.setItem(linha, 3, celula_valor(item.subtotal, negrito=True))

        self.grade_produtos.setVisible(bool(itens))
        self.vazio_produtos.setVisible(not itens)

    def _preencher_historico(self) -> None:
        """Mostra a linha do tempo inteira, do mais recente para o mais antigo."""
        eventos = list(reversed(self.repo.historico_de_uma_ordem(self.ordem_id)))

        cores = {
            "etapa": tema.MARCA,
            "pagamento": tema.OK,
            "checklist": tema.TINTA_SUAVE,
        }

        self.grade_historico.setRowCount(len(eventos))
        for linha, evento in enumerate(eventos):
            detalhe = evento["detalhe"]
            if evento["tipo"] == "pagamento":
                detalhe = reais(evento["valor"]) + (f" · {detalhe}" if detalhe else "")

            self.grade_historico.setItem(
                linha, 0, celula(data_hora(evento["em"]), cor=tema.TINTA_SUAVE)
            )
            self.grade_historico.setItem(
                linha,
                1,
                celula(evento["titulo"], cor=cores.get(evento["tipo"], tema.TINTA), negrito=True),
            )
            self.grade_historico.setItem(linha, 2, celula(detalhe, cor=tema.TINTA_FRACA))
            self.grade_historico.setItem(
                linha, 3, celula(evento["por"] or "—", cor=tema.TINTA_SUAVE)
            )

    def _preencher_pagamentos(self) -> None:
        pagamentos = self.repo.listar_pagamentos(ordem_id=self.ordem_id)

        self.grade_pagamentos.setRowCount(len(pagamentos))
        for linha, pagamento in enumerate(pagamentos):
            self.grade_pagamentos.setItem(
                linha,
                0,
                celula(data_curta(pagamento["pago_em"]), dado=pagamento["id"]),
            )
            self.grade_pagamentos.setItem(
                linha,
                1,
                celula(
                    pagamento["forma"].rotulo
                    + (f" · {pagamento['observacao']}" if pagamento["observacao"] else ""),
                    cor=tema.TINTA_SUAVE,
                ),
            )
            self.grade_pagamentos.setItem(
                linha, 2, celula_valor(pagamento["valor"], tema.OK, negrito=True)
            )

        self.grade_pagamentos.setVisible(bool(pagamentos))
        self.vazio_pagamentos.setVisible(not pagamentos)

    def _recalcular(self) -> None:
        """Mostra o efeito da edição de valores antes mesmo de salvar."""
        if self.ordem is None:
            return

        produtos = self.ordem.total_itens
        servico = centavos(self.valor_servico.value())
        desconto = centavos(self.desconto.value())
        total = max(0, servico + produtos - desconto)
        saldo = max(0, total - self.ordem.pago)

        self.linha_produtos["valor"].setText(reais(produtos))
        self.linha_total["valor"].setText(reais(total))
        self.linha_pago["valor"].setText(reais(self.ordem.pago))
        self.linha_saldo["valor"].setText(reais(saldo))

        quitada = saldo == 0
        self.linha_saldo["titulo"].setText("Quitado" if quitada else "Saldo a receber")
        cor = tema.OK if quitada else tema.ALERTA
        self.linha_saldo["valor"].setStyleSheet(f"color: {cor}; font-size: 15px;")

        nao_salvo = servico != self.ordem.valor_servico or desconto != self.ordem.desconto
        self.aviso.setText("Há alterações não salvas." if nao_salvo else "")
