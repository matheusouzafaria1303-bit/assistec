"""Contratos: o papel que o cliente assina, e os modelos que o geram.

Contrato de serviço, termo de garantia, garantia estendida e venda parcelada
são o mesmo documento com dados diferentes: um texto da loja com os campos do
atendimento preenchidos. Por isso os quatro moram numa tela só, e o que muda
entre eles é o modelo escolhido.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..configuracao import ConfigLoja
from ..dominio import TipoContrato
from ..formato import data_curta, reais
from ..repositorio import Repositorio
from . import tema
from .dialogos_contrato import DialogoContrato, DialogoModeloContrato
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Etiqueta,
    Metrica,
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

#: A cor diz o que precisa de ação: sem assinatura e vencido pedem alguém.
#: Nome do par fundo/tinta de cada situação, resolvido ao pintar a linha.
CORES = {
    "A assinar": ("ALERTA_FUNDO", "ALERTA"),
    "Assinado": ("OK_FUNDO", "OK"),
    "Em vigor": ("OK_FUNDO", "OK"),
    "Vencido": ("REALCE", "TINTA_FRACA"),
}

#: Quantos dias antes do fim a cobertura já conta como "vencendo".
AVISO_DE_VENCIMENTO = 30


class PaginaContratos(QWidget):
    abrir_ordem = Signal(int)
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio, loja: ConfigLoja) -> None:
        super().__init__()
        self.repo = repo
        self.loja = loja

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(12)

        novo = botao("Novo contrato", principal=True)
        novo.clicked.connect(self._novo)

        raiz.addWidget(
            CabecalhoPagina(
                "Contratos",
                "Serviço, garantia, garantia estendida e venda parcelada — "
                "com o texto da própria loja.",
                [novo],
            )
        )

        self.metricas = {
            "assinar": Metrica("Esperando assinatura", "0", "contratos gerados"),
            "vigor": Metrica("Coberturas em vigor", "0", "garantias válidas"),
            "vencendo": Metrica("Vencendo", "0", f"nos próximos {AVISO_DE_VENCIMENTO} dias"),
            "parcelado": Metrica("Parcelado no papel", "R$ 0,00", "em contratos assinados"),
        }
        linha = QHBoxLayout()
        linha.setSpacing(10)
        for metrica in self.metricas.values():
            linha.addWidget(metrica)
        raiz.addLayout(linha)

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_contratos(), "Contratos")
        self.abas.addTab(self._aba_modelos(), "Modelos de texto")
        raiz.addWidget(self.abas, 1)

        self.atualizar()

    # ------------------------------------------------------------ contratos

    def _aba_contratos(self) -> QWidget:
        cartao = Cartao("Documentos")

        self.busca = campo_busca("Número, cliente, aparelho ou título")
        self.busca.textChanged.connect(self.atualizar)

        self.filtro = combo(
            [
                ("Todos os contratos", None),
                *[(t.rotulo, t) for t in TipoContrato],
                ("Sem assinatura", "SEM_ASSINATURA"),
                ("Coberturas em vigor", "VIGENTES"),
            ]
        )
        self.filtro.currentIndexChanged.connect(self.atualizar)

        filtros = QHBoxLayout()
        filtros.addWidget(self.busca)
        filtros.addWidget(self.filtro)
        filtros.addStretch(1)
        cartao.adicionar(filtros)

        self.grade = tabela(
            ["Contrato", "Data", "Tipo", "Cliente", "Referência", "Situação", "Valor"],
            estica=3,
            ordenar_por=(0, Qt.SortOrder.DescendingOrder),
        )
        self.grade.itemDoubleClicked.connect(lambda _: self._abrir())
        self.grade.itemSelectionChanged.connect(self._ao_escolher)
        self.grade.setToolTip("Dê dois cliques para abrir o documento.")
        cartao.adicionar(self.grade)

        self.vazio = mensagem_vazia(
            "Nenhum contrato",
            "Gere o primeiro em “Novo contrato” — os modelos de texto já vêm prontos.",
        )
        cartao.adicionar(self.vazio)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        abrir = botao("Abrir")
        abrir.clicked.connect(self._abrir)
        acoes.addWidget(abrir)

        imprimir = botao("Imprimir", principal=True)
        imprimir.clicked.connect(self._imprimir)
        acoes.addWidget(imprimir)

        self.assinar = botao("Marcar assinado")
        self.assinar.clicked.connect(self._assinar)
        acoes.addWidget(self.assinar)

        excluir = botao("Excluir", perigo=True)
        excluir.clicked.connect(self._excluir)
        acoes.addWidget(excluir)
        cartao.adicionar(acoes)

        self.resumo = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.resumo)
        return cartao

    # -------------------------------------------------------------- modelos

    def _aba_modelos(self) -> QWidget:
        cartao = Cartao("O texto que a loja usa")

        cartao.adicionar(
            rotulo(
                "Cada tipo de contrato tem um texto, com campos entre chaves que o "
                "sistema preenche. Os modelos que vêm prontos são um ponto de "
                "partida: ajuste as cláusulas ao que a sua loja pratica e peça a "
                "um advogado para revisar.",
                "Suave",
                quebra=True,
            )
        )

        self.grade_modelos = tabela(
            ["Modelo", "Tipo", "Padrão", "Campos"], estica=0, ordenavel=False
        )
        self.grade_modelos.itemDoubleClicked.connect(lambda _: self._editar_modelo())
        self.grade_modelos.setToolTip("Dê dois cliques para editar o texto.")
        cartao.adicionar(self.grade_modelos)

        self.vazio_modelos = mensagem_vazia(
            "Nenhum modelo", "Sem modelo, o contrato precisa ser escrito à mão a cada vez."
        )
        cartao.adicionar(self.vazio_modelos)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        novo = botao("Novo modelo", principal=True)
        novo.clicked.connect(self._novo_modelo)
        acoes.addWidget(novo)

        editar = botao("Editar texto")
        editar.clicked.connect(self._editar_modelo)
        acoes.addWidget(editar)

        duplicar = botao("Duplicar")
        duplicar.setToolTip("Uma cópia para experimentar sem perder o texto atual.")
        duplicar.clicked.connect(self._duplicar_modelo)
        acoes.addWidget(duplicar)

        apagar = botao("Excluir", perigo=True)
        apagar.clicked.connect(self._excluir_modelo)
        acoes.addWidget(apagar)
        cartao.adicionar(acoes)
        return cartao

    # ---------------------------------------------------------------- ações

    def _escolhido(self):
        linha = self.grade.currentRow()
        if linha < 0:
            return None
        item = self.grade.item(linha, 0)
        return self.repo.obter_contrato(int(item.data(Qt.ItemDataRole.UserRole))) if item else None

    def _exigir(self, acao: str):
        contrato = self._escolhido()
        if contrato is None:
            QMessageBox.information(
                self, "Nenhum contrato escolhido", f"Selecione o contrato que quer {acao}."
            )
        return contrato

    def _novo(self) -> None:
        dialogo = DialogoContrato(self, self.repo, self.loja)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=dialogo.id_salvo)

    def _abrir(self) -> None:
        contrato = self._exigir("abrir")
        if contrato is None:
            return

        if contrato.assinado:
            resposta = QMessageBox.question(
                self,
                "Contrato assinado",
                f"{contrato.identificacao} já foi assinado em "
                f"{data_curta(contrato.assinado_em)}.\n\n"
                "Mudar o texto agora deixaria o sistema diferente do papel que "
                "está com o cliente. Abrir mesmo assim?",
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        dialogo = DialogoContrato(self, self.repo, self.loja, contrato)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.dados_alterados.emit()
            self.atualizar(selecionar=contrato.id)

    def _assinar(self) -> None:
        contrato = self._exigir("marcar como assinado")
        if contrato is None:
            return

        if contrato.assinado:
            resposta = QMessageBox.question(
                self,
                "Tirar a assinatura",
                f"{contrato.identificacao} está marcado como assinado em "
                f"{data_curta(contrato.assinado_em)}.\n\nTirar a marca?",
            )
            if resposta == QMessageBox.StandardButton.Yes:
                self.repo.assinar_contrato(contrato.id, None)
                self.atualizar(selecionar=contrato.id)
            return

        self.repo.assinar_contrato(contrato.id, date.today())
        self.dados_alterados.emit()
        self.atualizar(selecionar=contrato.id)

    def _excluir(self) -> None:
        contrato = self._exigir("excluir")
        if contrato is None:
            return

        resposta = QMessageBox.question(
            self, "Excluir contrato", f"Apagar {contrato.identificacao} de vez?"
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        try:
            self.repo.remover_contrato(contrato.id)
        except ValueError as erro:
            QMessageBox.warning(self, "Não deu para excluir", str(erro))
            return

        self.dados_alterados.emit()
        self.atualizar()

    def _imprimir(self) -> None:
        contrato = self._exigir("imprimir")
        if contrato is None:
            return

        from .impressao import imprimir_contrato

        imprimir_contrato(self, self.repo, contrato, self.loja)

    # --------------------------------------------------------- ações: modelos

    def _modelo_escolhido(self):
        linha = self.grade_modelos.currentRow()
        if linha < 0:
            return None
        item = self.grade_modelos.item(linha, 0)
        return (
            self.repo.obter_modelo_de_contrato(int(item.data(Qt.ItemDataRole.UserRole)))
            if item
            else None
        )

    def _novo_modelo(self) -> None:
        dialogo = DialogoModeloContrato(self, self.repo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _editar_modelo(self) -> None:
        modelo = self._modelo_escolhido()
        if modelo is None:
            QMessageBox.information(
                self, "Nenhum modelo escolhido", "Selecione o modelo que quer editar."
            )
            return

        dialogo = DialogoModeloContrato(self, self.repo, modelo)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.atualizar()

    def _duplicar_modelo(self) -> None:
        modelo = self._modelo_escolhido()
        if modelo is None:
            QMessageBox.information(
                self, "Nenhum modelo escolhido", "Selecione o modelo que quer copiar."
            )
            return

        modelo.id = None
        modelo.nome = f"{modelo.nome} (cópia)"
        modelo.padrao = False
        self.repo.salvar_modelo_de_contrato(modelo)
        self.atualizar()

    def _excluir_modelo(self) -> None:
        modelo = self._modelo_escolhido()
        if modelo is None:
            QMessageBox.information(
                self, "Nenhum modelo escolhido", "Selecione o modelo que quer apagar."
            )
            return

        resposta = QMessageBox.question(
            self,
            "Excluir modelo",
            f"Apagar o modelo “{modelo.nome}”?\n\n"
            "Os contratos já gerados não mudam: o texto deles é deles.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.repo.remover_modelo_de_contrato(modelo.id)
            self.atualizar()

    # ----------------------------------------------------------- atualização

    def atualizar(self, selecionar: int | None = None) -> None:
        escolha = self.filtro.currentData()
        contratos = self.repo.listar_contratos(
            busca=self.busca.text(),
            tipo=escolha if isinstance(escolha, TipoContrato) else None,
            apenas_sem_assinatura=escolha == "SEM_ASSINATURA",
            apenas_vigentes=escolha == "VIGENTES",
        )

        with preenchendo(self.grade):
            self.grade.setRowCount(len(contratos))
            for linha, contrato in enumerate(contratos):
                self.grade.setItem(
                    linha, 0, celula(contrato.identificacao, negrito=True, dado=contrato.id)
                )
                self.grade.setItem(linha, 1, celula_data(contrato.criado_em.date()))
                self.grade.setItem(
                    linha,
                    2,
                    celula(contrato.tipo.rotulo_curto, dica=contrato.tipo.rotulo),
                )
                self.grade.setItem(linha, 3, celula(contrato.cliente_nome or "—"))
                self.grade.setItem(linha, 4, celula(self._referencia(contrato)))

                fundo, tinta = tema.cores(
                    *CORES.get(contrato.situacao_curta, ("REALCE", "TINTA_SUAVE"))
                )
                selo = Etiqueta(contrato.situacao_curta, fundo, tinta)
                selo.setToolTip(contrato.situacao)
                # O item mede a coluna; sem ele a etiqueta sai cortada.
                self.grade.setItem(linha, 5, celula(contrato.situacao_curta))
                self.grade.setCellWidget(linha, 5, selo)
                self.grade.setItem(linha, 6, celula_valor(contrato.valor, negrito=True))

        self.grade.setVisible(bool(contratos))
        self.vazio.setVisible(not contratos)

        if contratos and (selecionar is None or selecionar_por_dado(self.grade, selecionar) < 0):
            self.grade.selectRow(0)

        self._preencher_modelos()
        self._preencher_metricas()
        self._ao_escolher()

    @staticmethod
    def _referencia(contrato) -> str:
        """A que o contrato se prende: o aparelho, a cobertura ou o parcelamento."""
        if contrato.tipo.tem_parcelamento and contrato.parcelas:
            return f"{contrato.parcelas}x de {reais(contrato.valor_da_parcela)}"
        if contrato.tipo.tem_vigencia and contrato.fim:
            return f"até {data_curta(contrato.fim)}"
        return contrato.aparelho_descricao or contrato.titulo

    def _preencher_modelos(self) -> None:
        from .. import contratos as modelo_de_texto

        modelos = self.repo.listar_modelos_de_contrato()

        with preenchendo(self.grade_modelos):
            self.grade_modelos.setRowCount(len(modelos))
            for linha, modelo in enumerate(modelos):
                self.grade_modelos.setItem(
                    linha, 0, celula(modelo.nome, negrito=True, dado=modelo.id)
                )
                self.grade_modelos.setItem(linha, 1, celula(modelo.tipo.rotulo))
                self.grade_modelos.setItem(
                    linha,
                    2,
                    celula(
                        "Sim" if modelo.padrao else "",
                        cor=tema.OK if modelo.padrao else None,
                    ),
                )

                usados = modelo_de_texto.campos_usados(modelo.corpo)
                desconhecidos = modelo_de_texto.campos_desconhecidos(modelo.corpo)
                self.grade_modelos.setItem(
                    linha,
                    3,
                    celula(
                        f"{len(usados)} campo(s)"
                        + (f" · {len(desconhecidos)} desconhecido(s)" if desconhecidos else ""),
                        cor=tema.ALERTA if desconhecidos else tema.TINTA_SUAVE,
                        dica=", ".join(usados),
                    ),
                )

        self.grade_modelos.setVisible(bool(modelos))
        self.vazio_modelos.setVisible(not modelos)

    def _preencher_metricas(self) -> None:
        todos = self.repo.listar_contratos()

        sem_assinatura = [c for c in todos if not c.assinado]
        em_vigor = [c for c in todos if c.assinado and c.tipo.tem_vigencia and c.vigente]
        vencendo = [
            c
            for c in em_vigor
            if c.dias_para_vencer is not None and c.dias_para_vencer <= AVISO_DE_VENCIMENTO
        ]
        parcelado = sum(
            max(0, c.valor - c.entrada) for c in todos if c.assinado and c.tipo.tem_parcelamento
        )

        self.metricas["assinar"].atualizar(
            str(len(sem_assinatura)),
            "contratos gerados",
            tema.ALERTA if sem_assinatura else None,
        )
        self.metricas["vigor"].atualizar(str(len(em_vigor)), "garantias válidas", tema.OK)
        self.metricas["vencendo"].atualizar(
            str(len(vencendo)),
            f"nos próximos {AVISO_DE_VENCIMENTO} dias",
            tema.ALERTA if vencendo else None,
        )
        self.metricas["parcelado"].atualizar(reais(parcelado), "em contratos assinados")

    def _ao_escolher(self) -> None:
        contrato = self._escolhido()

        self.assinar.setText(
            "Tirar assinatura" if contrato and contrato.assinado else "Marcar assinado"
        )

        if contrato is None:
            self.resumo.setText("")
            return

        partes = [f"<b>{contrato.identificacao}</b> · {contrato.tipo.rotulo}"]
        if contrato.titulo:
            partes.append(contrato.titulo)
        if contrato.assinado:
            partes.append(f"assinado em {data_curta(contrato.assinado_em)}")
        else:
            partes.append("<b>ainda sem assinatura</b>")

        linhas = [" · ".join(partes)]

        if contrato.tipo.tem_vigencia and contrato.fim:
            dias = contrato.dias_para_vencer
            if not contrato.vigente:
                linhas.append(
                    f"<span style='color:{tema.TINTA_FRACA}'>Cobertura encerrada em "
                    f"{data_curta(contrato.fim)}.</span>"
                )
            elif dias is not None and dias <= AVISO_DE_VENCIMENTO:
                linhas.append(
                    f"<span style='color:{tema.ALERTA}'>Cobertura acaba em "
                    f"{data_curta(contrato.fim)} — {dias} dia(s). Vale oferecer a "
                    "renovação.</span>"
                )
            else:
                linhas.append(
                    f"Cobertura de {data_curta(contrato.inicio)} a {data_curta(contrato.fim)}."
                )

        if contrato.tipo.tem_parcelamento and contrato.parcelas:
            linhas.append(
                f"Entrada {reais(contrato.entrada)} · {contrato.parcelas}x de "
                f"{reais(contrato.valor_da_parcela)} · primeira em "
                f"{data_curta(contrato.primeiro_vencimento)}"
            )
            linhas.append(
                f"<span style='color:{tema.TINTA_FRACA}'>O contrato registra o "
                "combinado; a cobrança das parcelas fica no crediário da venda, "
                "em Financeiro.</span>"
            )

        if contrato.observacao:
            linhas.append(f"<span style='color:{tema.TINTA_FRACA}'>{contrato.observacao}</span>")

        self.resumo.setText("<br>".join(linhas))


__all__ = ["AVISO_DE_VENCIMENTO", "CORES", "PaginaContratos"]
