"""Cadastro da equipe e acerto de comissão."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from ..dominio import PagamentoComissao, Pessoa
from ..formato import centavos, em_reais, percentual, reais
from ..repositorio import Repositorio
from . import tema

#: TIPOS_APARELHO: os mesmos tipos oferecidos na abertura da OS.
from .dialogos import TIPOS_APARELHO, DialogoBase
from .widgets import (
    botao,
    campo_data,
    campo_dinheiro,
    campo_percentual,
    combo,
    data_do_campo,
    preenchendo,
    rotulo,
    tabela,
)

#: A função é uma escolha só, com três respostas possíveis. Duas marcações
#: soltas deixavam "nenhuma função" ao alcance de um clique distraído, e quem
#: faz as duas coisas não é caso especial numa loja pequena: é o comum.
#: A chave é texto, e não uma tupla de marcações: o Qt embrulha a tupla ao
#: guardá-la, e ``findData`` deixa de reencontrá-la ao reabrir uma ficha.
FUNCOES: tuple[tuple[str, str], ...] = (
    ("Técnico e vendedor — atende a bancada e o balcão", "AMBOS"),
    ("Técnico — atende ordens de serviço", "TECNICO"),
    ("Vendedor — atende no balcão", "VENDEDOR"),
)


def funcao_de(pessoa: Pessoa) -> str:
    """A chave que descreve o que a pessoa faz hoje."""
    if pessoa.tecnico and pessoa.vendedor:
        return "AMBOS"
    return "TECNICO" if pessoa.tecnico else "VENDEDOR"


class DialogoPessoa(DialogoBase):
    """Cadastro de quem trabalha na loja, com as regras de comissão.

    Técnico e vendedor não são cadastros separados: quem faz as duas coisas
    tem um registro só, com as duas comissões.

    O desligamento não está aqui de propósito. Sair da loja é um
    acontecimento, não um campo de ficha — quem sai é desligado pela tela da
    equipe, e volta por ela.
    """

    def __init__(
        self, pai: QWidget | None, repo: Repositorio, pessoa: Pessoa | None = None
    ) -> None:
        super().__init__(pai, "Editar pessoa" if pessoa else "Nova pessoa", 660)
        self.repo = repo
        self.pessoa = pessoa or Pessoa()
        self.id_salvo: int | None = None

        # ---------------------------------------------------------- quem é
        self.nome = QLineEdit(self.pessoa.nome)
        self.apelido = QLineEdit(self.pessoa.apelido)
        self.apelido.setPlaceholderText("Como a equipe chama")

        self.funcao = combo(list(FUNCOES))
        if self.pessoa.papeis:
            self.funcao.setCurrentIndex(self.funcao.findData(funcao_de(self.pessoa)))
        self.funcao.currentIndexChanged.connect(self._ao_trocar_papel)

        self.documento = QLineEdit(self.pessoa.documento)
        self.telefone = QLineEdit(self.pessoa.telefone)
        self.whatsapp = QLineEdit(self.pessoa.whatsapp)
        self.whatsapp.setPlaceholderText("Se diferente do telefone")
        self.email = QLineEdit(self.pessoa.email)
        self.nascimento = campo_data(
            self.pessoa.nascimento, permitir_vazio=True, texto_vazio="não informada"
        )
        self.endereco = QLineEdit(self.pessoa.endereco)
        self.cidade = QLineEdit(self.pessoa.cidade)

        self.admitido_em = campo_data(
            self.pessoa.admitido_em, permitir_vazio=True, texto_vazio="não informada"
        )

        self.observacoes = QPlainTextEdit(self.pessoa.observacoes)
        self.observacoes.setPlaceholderText("Especialidade, horário, o que for útil saber")
        self.observacoes.setFixedHeight(60)

        self.adicionar("Nome", self.nome, 0, 0)
        self.adicionar("Como chamam", self.apelido, 0, 1)
        self.adicionar("Função", self.funcao, 1, 0, dica="Decide em quais listas a pessoa aparece.")
        self.adicionar("Entrou na equipe em", self.admitido_em, 1, 1, dica="Conta o tempo de casa.")
        self.adicionar("CPF", self.documento, 2, 0)
        self.adicionar("Data de nascimento", self.nascimento, 2, 1)
        self.adicionar("Telefone", self.telefone, 3, 0)
        self.adicionar("WhatsApp", self.whatsapp, 3, 1)
        self.adicionar("E-mail", self.email, 4, 0)
        self.adicionar("Cidade", self.cidade, 4, 1)
        self.adicionar("Endereço", self.endereco, 5, 0, 2)
        self.adicionar("Observações", self.observacoes, 6, 0, 2)

        # ------------------------------------------------------- comissão
        self.grade.addWidget(rotulo("COMISSÃO", "Secao"), 7, 0, 1, 2)

        self.comissao_servico = campo_percentual()
        self.comissao_servico.setValue(self.pessoa.comissao_servico)
        self.comissao_venda = campo_percentual()
        self.comissao_venda.setValue(self.pessoa.comissao_venda)

        self.meta = campo_dinheiro(999_999.0)
        self.meta.setValue(em_reais(self.pessoa.meta_mensal))

        self.adicionar(
            "Sobre a mão de obra",
            self.comissao_servico,
            8,
            0,
            dica="Das ordens que ele entrega. A peça é custo da loja.",
        )
        self.adicionar("Sobre as vendas", self.comissao_venda, 8, 1, dica="Do total de cada venda.")
        self.adicionar("Meta mensal", self.meta, 9, 0, dica="0 = sem meta.")

        # ------------------------------------------- comissão por aparelho
        self.bloco_tipos = self._montar_comissao_por_tipo()
        self.grade.addWidget(self.bloco_tipos, 10, 0, 1, 2)

        self._ao_trocar_papel()
        self.nome.setFocus()

    # -------------------------------------------------------------- montagem

    def _montar_comissao_por_tipo(self) -> QWidget:
        """Percentual diferente por tipo de aparelho, para o técnico."""
        caixa = QWidget()
        from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(8)

        camada.addWidget(
            rotulo(
                "Percentual por aparelho — quando um tipo dá mais trabalho que o padrão. "
                "Sem regra aqui, vale o percentual acima.",
                "Suave",
                quebra=True,
            )
        )

        linha = QHBoxLayout()
        self.tipo_aparelho = combo([(t, t) for t in TIPOS_APARELHO])
        linha.addWidget(self.tipo_aparelho)

        self.percentual_do_tipo = campo_percentual()
        linha.addWidget(self.percentual_do_tipo)

        acrescentar = botao("Definir")
        acrescentar.clicked.connect(self._definir_tipo)
        linha.addWidget(acrescentar)

        remover = botao("Remover", perigo=True)
        remover.clicked.connect(self._remover_tipo)
        linha.addWidget(remover)
        linha.addStretch(1)
        camada.addLayout(linha)

        self.grade_tipos = tabela(["Tipo de aparelho", "Percentual"], estica=0, ordenavel=False)
        # Sem altura mínima a tabela era espremida até sobrar só o cabeçalho —
        # e regra que não aparece é regra que ninguém confere.
        self.grade_tipos.setMinimumHeight(104)
        self.grade_tipos.setMaximumHeight(140)
        camada.addWidget(self.grade_tipos)

        #: As regras só podem ser gravadas depois que a pessoa existe; para
        #: alguém novo, elas ficam guardadas aqui até o Salvar.
        self.tipos_pendentes: dict[str, float] = {}
        self._preencher_tipos()

        return caixa

    # ----------------------------------------------------------------- ações

    @property
    def e_tecnico(self) -> bool:
        return self.funcao.currentData() in ("TECNICO", "AMBOS")

    @property
    def e_vendedor(self) -> bool:
        return self.funcao.currentData() in ("VENDEDOR", "AMBOS")

    def _ao_trocar_papel(self) -> None:
        """A função liga só a comissão que faz sentido para ela."""
        self.comissao_servico.setEnabled(self.e_tecnico)
        self.comissao_venda.setEnabled(self.e_vendedor)
        self.bloco_tipos.setVisible(self.e_tecnico)

        if not self.e_tecnico:
            self.comissao_servico.setValue(0.0)
        if not self.e_vendedor:
            self.comissao_venda.setValue(0.0)

    def _regras_atuais(self) -> dict[str, float]:
        if self.pessoa.id:
            return {
                r.tipo_aparelho: r.percentual
                for r in self.repo.listar_comissoes_por_tipo(self.pessoa.id)
            }
        return dict(self.tipos_pendentes)

    def _definir_tipo(self) -> None:
        tipo = self.tipo_aparelho.currentData()
        percentual = self.percentual_do_tipo.value()

        if percentual <= 0:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(
                self,
                "Percentual vazio",
                "Informe o percentual deste tipo — para apagar a regra, use Remover.",
            )
            return

        if self.pessoa.id:
            self.repo.definir_comissao_por_tipo(self.pessoa.id, tipo, percentual)
        else:
            self.tipos_pendentes[tipo] = percentual

        self._preencher_tipos()

    def _remover_tipo(self) -> None:
        linha = self.grade_tipos.currentRow()
        if linha < 0:
            return

        tipo = self.grade_tipos.item(linha, 0).text()
        if self.pessoa.id:
            self.repo.definir_comissao_por_tipo(self.pessoa.id, tipo, 0)
        else:
            self.tipos_pendentes.pop(tipo, None)

        self._preencher_tipos()

    def _preencher_tipos(self) -> None:
        regras = sorted(self._regras_atuais().items())

        with preenchendo(self.grade_tipos):
            self.grade_tipos.setRowCount(len(regras))
            for linha, (tipo, taxa) in enumerate(regras):
                from .widgets import celula, celula_numero

                self.grade_tipos.setItem(linha, 0, celula(tipo, negrito=True))
                self.grade_tipos.setItem(
                    linha,
                    1,
                    celula_numero(round(taxa * 10), percentual(taxa), tema.MARCA),
                )

    # ------------------------------------------------------------ gravação

    def validar(self) -> bool:
        nome = self.nome.text().strip()
        if not nome:
            return self.reclamar("Informe o nome da pessoa.")

        repetida = self.repo.pessoa_por_nome(nome)
        if repetida is not None and repetida.id != self.pessoa.id:
            return self.reclamar(
                f"Já existe alguém cadastrado como “{nome}”.\n\n"
                "O nome é o que liga as ordens e as vendas a quem atendeu, "
                "então precisa ser único."
            )

        admissao = data_do_campo(self.admitido_em)
        if admissao and admissao > date.today():
            return self.reclamar("A entrada na equipe está no futuro — confira a data.")

        return True

    def salvar(self) -> None:
        self.pessoa.nome = self.nome.text()
        self.pessoa.apelido = self.apelido.text()
        self.pessoa.tecnico = self.e_tecnico
        self.pessoa.vendedor = self.e_vendedor
        self.pessoa.documento = self.documento.text()
        self.pessoa.telefone = self.telefone.text()
        self.pessoa.whatsapp = self.whatsapp.text()
        self.pessoa.email = self.email.text()
        self.pessoa.nascimento = data_do_campo(self.nascimento)
        self.pessoa.endereco = self.endereco.text()
        self.pessoa.cidade = self.cidade.text()
        self.pessoa.admitido_em = data_do_campo(self.admitido_em)
        self.pessoa.observacoes = self.observacoes.toPlainText()
        self.pessoa.comissao_servico = self.comissao_servico.value()
        self.pessoa.comissao_venda = self.comissao_venda.value()
        self.pessoa.meta_mensal = centavos(self.meta.value())

        self.id_salvo = self.repo.salvar_pessoa(self.pessoa)

        # As regras esperaram a pessoa existir para poderem apontar para ela.
        for tipo, taxa in self.tipos_pendentes.items():
            self.repo.definir_comissao_por_tipo(self.id_salvo, tipo, taxa)
        self.tipos_pendentes.clear()


class DialogoPagamentoDeComissao(DialogoBase):
    """Acerto de comissão: paga tudo, ou um adiantamento."""

    def __init__(self, pai: QWidget | None, repo: Repositorio, pessoa: Pessoa, saldo: dict) -> None:
        super().__init__(pai, f"Pagar comissão — {pessoa.tratamento}", 520)
        self.repo = repo
        self.pessoa = pessoa
        self.saldo = saldo

        self.grade.addWidget(
            rotulo(
                f"Acumulada {reais(saldo['acumulado'])} · já paga {reais(saldo['pago'])} · "
                f"a receber {reais(saldo['saldo'])}",
                quebra=True,
            ),
            0,
            0,
            1,
            2,
        )

        self.valor = campo_dinheiro()
        self.valor.setValue(em_reais(saldo["saldo"]))

        self.forma = combo(
            [(f.rotulo, f.codigo) for f in repo.listar_formas(apenas_ativas=True) if not f.a_prazo]
        )
        self.data = campo_data(date.today())
        self.observacao = QLineEdit()
        self.observacao.setPlaceholderText("Fechamento de agosto, adiantamento…")

        self.adicionar("Valor a pagar", self.valor, 1, 0, dica="Pode ser um adiantamento.")
        self.adicionar("Forma", self.forma, 1, 1)
        self.adicionar("Data", self.data, 2, 0)
        self.adicionar("Observação", self.observacao, 2, 1)

        self.aviso = rotulo("", "Fraco", quebra=True)
        self.grade.addWidget(self.aviso, 3, 0, 1, 2)
        self.valor.valueChanged.connect(self._recalcular)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Registrar pagamento")
        self._recalcular()
        self.valor.setFocus()
        self.valor.selectAll()

    def _recalcular(self) -> None:
        restante = self.saldo["saldo"] - centavos(self.valor.value())
        if restante > 0:
            self.aviso.setText(f"Fica {reais(restante)} a receber depois deste pagamento.")
            self.aviso.setStyleSheet(f"color: {tema.ALERTA};")
        elif restante < 0:
            self.aviso.setText(
                f"Este valor passa {reais(-restante)} do que ela tem a receber — "
                "vira adiantamento da comissão dos próximos serviços."
            )
            self.aviso.setStyleSheet(f"color: {tema.MARCA};")
        else:
            self.aviso.setText("Quita a comissão em aberto.")
            self.aviso.setStyleSheet(f"color: {tema.OK};")

    def validar(self) -> bool:
        if centavos(self.valor.value()) <= 0:
            return self.reclamar("Informe um valor maior que zero.")
        return True

    def salvar(self) -> None:
        self.repo.registrar_pagamento_de_comissao(
            PagamentoComissao(
                pessoa_id=self.pessoa.id,
                valor=centavos(self.valor.value()),
                pago_em=data_do_campo(self.data) or date.today(),
                forma=self.forma.currentData() or "",
                observacao=self.observacao.text(),
            )
        )


__all__ = ["DialogoPagamentoDeComissao", "DialogoPessoa", "Qt"]
