"""Formulários do sistema de administração.

Aproveitam a base de diálogo do sistema da loja: mesma grade, mesma rolagem,
mesmo par de botões. Manter dois estilos de formulário no mesmo projeto só
renderia duas listas de defeitos.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from assistec.formato import reais
from assistec.licenca import Plano
from assistec.ui.dialogos import DialogoBase
from assistec.ui.widgets import (
    campo_data,
    campo_dinheiro,
    campo_inteiro,
    combo,
    data_do_campo,
    definir_data,
    rotulo,
)

from ..dominio import (
    Assinatura,
    Cliente,
    Cobranca,
    Periodicidade,
    SituacaoCliente,
)
from ..emissor import fim_do_periodo
from ..repositorio import Repositorio

#: Estados da federação, para o combo da cidade.
ESTADOS = [
    "AC",
    "AL",
    "AM",
    "AP",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MG",
    "MS",
    "MT",
    "PA",
    "PB",
    "PE",
    "PI",
    "PR",
    "RJ",
    "RN",
    "RO",
    "RR",
    "RS",
    "SC",
    "SE",
    "SP",
    "TO",
]


class DialogoCliente(DialogoBase):
    """A loja e o que ela contratou, no mesmo formulário.

    Separar em duas telas obrigaria a cadastrar a loja, salvar, procurá-la de
    novo e só então dizer quanto ela paga — três passos para um assunto só.
    """

    def __init__(
        self,
        pai: QWidget | None,
        repo: Repositorio,
        cliente: Cliente | None = None,
    ) -> None:
        super().__init__(pai, "Loja" if cliente else "Nova loja", 720)
        self.repo = repo
        self.cliente = cliente or Cliente()
        self.assinatura = (
            repo.assinatura_do_cliente(self.cliente.id) if self.cliente.id else None
        ) or Assinatura()

        # ------------------------------------------------------- a loja
        self.nome = QLineEdit(self.cliente.nome)
        self.fantasia = QLineEdit(self.cliente.fantasia)
        self.documento = QLineEdit(self.cliente.documento)
        self.contato = QLineEdit(self.cliente.contato)
        self.telefone = QLineEdit(self.cliente.telefone)
        self.email = QLineEdit(self.cliente.email)
        self.cidade = QLineEdit(self.cliente.cidade)

        self.estado = combo([(uf, uf) for uf in ESTADOS])
        indice = self.estado.findData(self.cliente.estado or "SP")
        self.estado.setCurrentIndex(max(0, indice))

        self.situacao = combo([(s.rotulo, s) for s in SituacaoCliente])
        self.situacao.setCurrentIndex(max(0, self.situacao.findData(self.cliente.situacao)))

        linha = 0
        self.adicionar("Razão social", self.nome, linha, 0, 2)
        linha += 1
        self.adicionar("Nome fantasia", self.fantasia, linha, 0)
        self.adicionar("CNPJ ou CPF", self.documento, linha, 1)
        linha += 1
        self.adicionar("Quem fala com a gente", self.contato, linha, 0)
        self.adicionar("Telefone", self.telefone, linha, 1)
        linha += 1
        self.adicionar("E-mail", self.email, linha, 0)
        self.adicionar("Cidade", self.cidade, linha, 1)
        linha += 1
        self.adicionar("Estado", self.estado, linha, 0)
        self.adicionar(
            "Situação",
            self.situacao,
            linha,
            1,
            dica="Só quem está ativo entra na geração de cobranças.",
        )

        # --------------------------------------------------- a assinatura
        linha += 1
        self.grade.addWidget(rotulo("O QUE A LOJA CONTRATOU", "Secao"), linha, 0, 1, 2)

        self.plano = combo([(p.rotulo, p) for p in Plano])
        self.plano.setCurrentIndex(max(0, self.plano.findData(self.assinatura.plano)))

        self.periodicidade = combo([(p.rotulo, p) for p in Periodicidade])
        self.periodicidade.setCurrentIndex(
            max(0, self.periodicidade.findData(self.assinatura.periodicidade))
        )
        self.periodicidade.currentIndexChanged.connect(self._atualizar_aviso)

        self.valor = campo_dinheiro(99_999.0)
        self.valor.setValue(self.assinatura.valor / 100)
        self.valor.valueChanged.connect(self._atualizar_aviso)

        self.inicio = campo_data()
        definir_data(self.inicio, self.assinatura.inicio)

        self.dia_vencimento = campo_inteiro(28)
        self.dia_vencimento.setMinimum(1)
        self.dia_vencimento.setValue(self.assinatura.dia_vencimento)

        self.tolerancia = campo_inteiro(60)
        self.tolerancia.setValue(self.assinatura.tolerancia_dias)

        self.ativa = QCheckBox("Assinatura em vigor")
        self.ativa.setChecked(self.assinatura.ativa)

        linha += 1
        self.adicionar("Plano", self.plano, linha, 0)
        self.adicionar("Periodicidade", self.periodicidade, linha, 1)
        linha += 1
        self.adicionar(
            "Valor do período",
            self.valor,
            linha,
            0,
            dica="Do período inteiro, não do mês.",
        )
        self.adicionar("Início do contrato", self.inicio, linha, 1)
        linha += 1
        self.adicionar("Dia do vencimento", self.dia_vencimento, linha, 0)
        self.adicionar(
            "Tolerância (dias)",
            self.tolerancia,
            linha,
            1,
            dica="Depois disso o sistema da loja fica só de leitura.",
        )
        linha += 1
        self.grade.addWidget(self.ativa, linha, 0, 1, 2)

        linha += 1
        self.aviso = rotulo("", "Suave", quebra=True)
        self.grade.addWidget(self.aviso, linha, 0, 1, 2)

        linha += 1
        self.observacoes = QPlainTextEdit(self.cliente.observacoes)
        self.observacoes.setFixedHeight(70)
        self.adicionar("Observações", self.observacoes, linha, 0, 2)

        self._atualizar_aviso()

    def _atualizar_aviso(self) -> None:
        mensal = round(self.valor.value() * 100) // self.periodicidade.currentData().meses
        cobertura = fim_do_periodo(
            Assinatura(periodicidade=self.periodicidade.currentData()),
            date.today(),
        )
        self.aviso.setText(
            f"Equivale a {reais(mensal)} por mês. Um período pago hoje cobriria "
            f"até {cobertura.strftime('%d/%m/%Y')}."
        )

    def validar(self) -> bool:
        if not self.nome.text().strip():
            return self.reclamar("A razão social é o nome que identifica a loja.")
        return True

    def salvar(self) -> None:
        self.cliente.nome = self.nome.text()
        self.cliente.fantasia = self.fantasia.text()
        self.cliente.documento = self.documento.text()
        self.cliente.contato = self.contato.text()
        self.cliente.telefone = self.telefone.text()
        self.cliente.email = self.email.text()
        self.cliente.cidade = self.cidade.text()
        self.cliente.estado = self.estado.currentData()
        self.cliente.situacao = self.situacao.currentData()
        self.cliente.observacoes = self.observacoes.toPlainText()
        self.cliente = self.repo.salvar_cliente(self.cliente)

        self.assinatura.cliente_id = self.cliente.id or 0
        self.assinatura.plano = self.plano.currentData()
        self.assinatura.periodicidade = self.periodicidade.currentData()
        self.assinatura.valor = round(self.valor.value() * 100)
        self.assinatura.inicio = data_do_campo(self.inicio) or date.today()
        self.assinatura.dia_vencimento = self.dia_vencimento.value()
        self.assinatura.tolerancia_dias = self.tolerancia.value()
        self.assinatura.ativa = self.ativa.isChecked()
        self.repo.salvar_assinatura(self.assinatura)


class DialogoEmitirLicenca(DialogoBase):
    """A licença a emitir: até quando vale e a quais máquinas se prende."""

    def __init__(
        self,
        pai: QWidget | None,
        cliente: Cliente,
        assinatura: Assinatura,
        sugerido: date,
    ) -> None:
        super().__init__(pai, f"Emitir licença — {cliente.rotulo}", 620)
        self.cliente = cliente
        self.assinatura = assinatura

        self.vale_ate = campo_data()
        definir_data(self.vale_ate, sugerido)

        self.tolerancia = campo_inteiro(60)
        self.tolerancia.setValue(assinatura.tolerancia_dias)

        self.maquinas = QPlainTextEdit()
        self.maquinas.setFixedHeight(70)
        self.maquinas.setPlaceholderText("Uma impressão por linha. Vazio = sem trava.")

        self.observacao = QLineEdit()

        self.adicionar(
            "Vale até",
            self.vale_ate,
            0,
            0,
            dica="Sugerido a partir do fim da licença anterior.",
        )
        self.adicionar(
            "Tolerância (dias)",
            self.tolerancia,
            0,
            1,
            dica="Dias de graça depois do vencimento.",
        )
        self.adicionar(
            "Prender às máquinas",
            self.maquinas,
            1,
            0,
            2,
            dica=(
                "A impressão aparece na tela Licença do sistema da loja. "
                "Deixe vazio a menos que haja motivo: prender e errar tranca a loja."
            ),
        )
        self.adicionar("Observação", self.observacao, 2, 0, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Emitir")

    def validar(self) -> bool:
        alvo = data_do_campo(self.vale_ate)
        if alvo is None:
            return self.reclamar("Informe até quando a licença vale.")
        if alvo < date.today():
            return self.reclamar(
                "A data já passou. Uma licença emitida vencida entra direto em "
                "somente leitura na loja."
            )
        return True

    def salvar(self) -> None:
        """Nada a gravar: quem emite é a tela, com o que fica em :attr:`escolha`."""

    @property
    def escolha(self) -> tuple[date, int, list[str], str]:
        linhas = [
            linha.strip() for linha in self.maquinas.toPlainText().splitlines() if linha.strip()
        ]
        return (
            data_do_campo(self.vale_ate) or date.today() + timedelta(days=30),
            self.tolerancia.value(),
            linhas,
            self.observacao.text().strip(),
        )


class DialogoCobranca(DialogoBase):
    """Uma parcela avulsa, ou o acerto de uma que já existe."""

    def __init__(
        self,
        pai: QWidget | None,
        repo: Repositorio,
        cliente: Cliente,
        cobranca: Cobranca | None = None,
    ) -> None:
        super().__init__(pai, f"Cobrança — {cliente.rotulo}", 560)
        self.repo = repo
        self.cobranca = cobranca or Cobranca(cliente_id=cliente.id or 0)

        self.competencia = QLineEdit(
            self.cobranca.competencia or f"{date.today().year:04d}-{date.today().month:02d}"
        )
        self.valor = campo_dinheiro(99_999.0)
        self.valor.setValue(self.cobranca.valor / 100)

        self.vencimento = campo_data()
        definir_data(self.vencimento, self.cobranca.vencimento)

        self.forma = QLineEdit(self.cobranca.forma)
        self.observacoes = QLineEdit(self.cobranca.observacoes)

        self.adicionar("Competência", self.competencia, 0, 0, dica="No formato AAAA-MM.")
        self.adicionar("Vencimento", self.vencimento, 0, 1)
        self.adicionar("Valor", self.valor, 1, 0)
        self.adicionar("Forma", self.forma, 1, 1, dica="Pix, boleto, cartão…")
        self.adicionar("Observações", self.observacoes, 2, 0, 2)

    def validar(self) -> bool:
        texto = self.competencia.text().strip()
        partes = texto.split("-")
        if len(partes) != 2 or not partes[0].isdigit() or not partes[1].isdigit():
            return self.reclamar("A competência vai no formato AAAA-MM, como 2026-09.")
        if not 1 <= int(partes[1]) <= 12:
            return self.reclamar("O mês da competência tem de estar entre 01 e 12.")

        outra = self.repo.cobranca_da_competencia(self.cobranca.cliente_id, texto)
        if outra is not None and outra.id != self.cobranca.id:
            return self.reclamar(
                f"Esta loja já tem uma cobrança de {texto}. Cobrar duas vezes o "
                "mesmo mês é o engano que o cadastro evita."
            )
        return True

    def salvar(self) -> None:
        self.cobranca.competencia = self.competencia.text().strip()
        self.cobranca.valor = round(self.valor.value() * 100)
        self.cobranca.vencimento = data_do_campo(self.vencimento) or date.today()
        self.cobranca.forma = self.forma.text()
        self.cobranca.observacoes = self.observacoes.text()
        self.repo.salvar_cobranca(self.cobranca)


__all__ = [
    "ESTADOS",
    "DialogoCliente",
    "DialogoCobranca",
    "DialogoEmitirLicenca",
]
