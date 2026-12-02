"""A tela de licença do sistema da loja.

Mostra em que pé está o direito de uso, o que fazer quando vence, e a impressão
deste computador — que é o número que o fornecedor pede quando precisa prender
a licença a uma máquina.

O texto é conferido na hora de colar. Guardar sem conferir só adiaria a
descoberta do erro para a próxima abertura, quando quem colou já foi embora.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import assinatura_da_loja
from .. import licenca as regras
from ..repositorio import Repositorio
from . import tema
from .widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    Etiqueta,
    alinhar_pela_base,
    botao,
    celula,
    preenchendo,
    rotulo,
    tabela,
)

#: Nome do par fundo/tinta de cada situação, resolvido ao pintar.
CORES: dict[regras.Situacao, tuple[str, str]] = {
    regras.Situacao.LIVRE: ("OK_FUNDO", "OK"),
    regras.Situacao.ATIVA: ("OK_FUNDO", "OK"),
    regras.Situacao.AVALIACAO: ("MARCA_FUNDO", "MARCA"),
    regras.Situacao.TOLERANCIA: ("ALERTA_FUNDO", "ALERTA"),
    regras.Situacao.VENCIDA: ("PERIGO_FUNDO", "PERIGO"),
    regras.Situacao.SEM_LICENCA: ("PERIGO_FUNDO", "PERIGO"),
    regras.Situacao.INVALIDA: ("PERIGO_FUNDO", "PERIGO"),
}


class PaginaLicenca(QWidget):
    """Situação da licença, o que ela libera e onde informar a nova."""

    #: Avisa a janela de que a trava de escrita pode ter mudado.
    licenca_alterada = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        raiz.addWidget(
            CabecalhoPagina(
                "Licença",
                "Até quando o sistema pode gravar, e o que fazer quando o prazo acabar.",
            )
        )

        raiz.addWidget(Colunas([self._montar_situacao(), self._montar_informar()]), 1)
        self.atualizar()

    # ------------------------------------------------------------ montagem

    def _montar_situacao(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Situação")

        linha = QHBoxLayout()
        self.selo = Etiqueta("", tema.REALCE, tema.TINTA_SUAVE)
        linha.addWidget(self.selo)
        self.prazo = rotulo("", negrito=True)
        linha.addWidget(self.prazo)
        linha.addStretch(1)
        cartao.adicionar(linha)

        self.explicacao = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.explicacao)

        self.detalhes = tabela(["Item", "Valor"], estica=1, ordenavel=False)
        self.detalhes.setFixedHeight(190)
        cartao.adicionar(self.detalhes)
        camada.addWidget(cartao)

        # ------------------------------------------------------- a máquina
        cartao_maquina = Cartao("Este computador")
        cartao_maquina.adicionar(
            rotulo(
                "Quando o fornecedor precisar prender a licença a esta máquina, "
                "é este número que ele pede. Ele muda se o Windows for "
                "reinstalado.",
                "Suave",
                quebra=True,
            )
        )

        self.impressao = rotulo("", negrito=True)
        cartao_maquina.adicionar(self.impressao)

        linha_maquina = QHBoxLayout()
        linha_maquina.addStretch(1)
        copiar = botao("Copiar impressão")
        copiar.clicked.connect(self.copiar_impressao)
        linha_maquina.addWidget(copiar)
        cartao_maquina.adicionar(alinhar_pela_base(linha_maquina))

        camada.addWidget(cartao_maquina)
        camada.addStretch(1)
        return caixa

    def _montar_informar(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Informar licença")
        cartao.adicionar(
            rotulo(
                "Cole aqui o texto que o fornecedor enviou. Ele começa com AT1. e "
                "é uma linha só — pode vir por e-mail, WhatsApp ou num arquivo "
                ".licenca.",
                "Suave",
                quebra=True,
            )
        )

        self.entrada = QPlainTextEdit()
        self.entrada.setFixedHeight(110)
        self.entrada.setPlaceholderText("AT1.…")
        cartao.adicionar(self.entrada)

        self.aviso = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.aviso)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        arquivo = botao("Abrir arquivo…")
        arquivo.clicked.connect(self.abrir_arquivo)
        acoes.addWidget(arquivo)

        aplicar = botao("Aplicar licença", principal=True)
        aplicar.clicked.connect(self.aplicar)
        acoes.addWidget(aplicar)

        cartao.adicionar(alinhar_pela_base(acoes))
        camada.addWidget(cartao)

        # ------------------------------------------------- o que fica valendo
        cartao_regras = Cartao("O que acontece quando vence")
        cartao_regras.adicionar(
            rotulo(
                "Nada é apagado, e nada fica trancado para leitura. O sistema "
                "continua abrindo: dá para consultar ordens, imprimir ficha e "
                "cupom, gerar relatório, exportar planilha e fazer cópia de "
                "segurança.\n\n"
                "O que para é gravar: abrir ordem, registrar venda, mexer no "
                "estoque e no caixa. Assim que a licença nova for informada, "
                "tudo volta na hora, sem reinstalar nada.",
                "Suave",
                quebra=True,
            )
        )
        camada.addWidget(cartao_regras)
        camada.addStretch(1)
        return caixa

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        estado = assinatura_da_loja.situacao(self.repo)
        fundo, tinta = tema.cores(*CORES.get(estado.situacao, ("REALCE", "TINTA_SUAVE")))
        self.selo.aplicar(estado.situacao.rotulo, fundo, tinta)

        self.prazo.setText(self._prazo(estado))
        self.explicacao.setText(estado.motivo or self._explicar(estado))
        self.impressao.setText(assinatura_da_loja.impressao_desta_maquina())

        self._preencher_detalhes(estado)
        self._acertar_aviso(estado)

    @staticmethod
    def _prazo(estado: regras.Estado) -> str:
        if estado.situacao is regras.Situacao.LIVRE:
            return "sem prazo"
        if estado.situacao is regras.Situacao.ATIVA:
            return f"faltam {estado.dias_restantes} dia(s)"
        if estado.situacao is regras.Situacao.AVALIACAO:
            return f"faltam {estado.dias_restantes} dia(s) de avaliação"
        if estado.situacao is regras.Situacao.TOLERANCIA:
            return f"tolerância de mais {estado.dias_restantes} dia(s)"
        return "o sistema não está gravando"

    @staticmethod
    def _explicar(estado: regras.Estado) -> str:
        if estado.pode_gravar:
            return "O sistema está liberado para uso normal."
        return (
            "O sistema abre para consulta, impressão e exportação. Para voltar a "
            "gravar, informe a licença ao lado."
        )

    def _preencher_detalhes(self, estado: regras.Estado) -> None:
        linhas: list[tuple[str, str]] = []
        conteudo = estado.licenca

        if conteudo is None:
            linhas.append(("Licença", "não informada"))
        else:
            linhas.append(("Loja", conteudo.nome))
            linhas.append(("Código", conteudo.loja))
            linhas.append(("Plano", conteudo.plano.rotulo))
            linhas.append(("Emitida em", conteudo.emitida_em.strftime("%d/%m/%Y")))
            linhas.append(("Vale até", conteudo.vale_ate.strftime("%d/%m/%Y")))
            linhas.append(("Tolerância", f"{conteudo.tolerancia} dia(s)"))
            if conteudo.maquinas:
                linhas.append(("Presa a", f"{len(conteudo.maquinas)} computador(es)"))
            if conteudo.observacao:
                linhas.append(("Observação", conteudo.observacao))

        contratados = [r.rotulo for r in regras.Recurso if estado.tem(r)]
        linhas.append(("Liberado", ", ".join(contratados) if contratados else "nada"))
        linhas.append(("Grava", "sim" if estado.pode_gravar else "não"))

        with preenchendo(self.detalhes) as grade:
            grade.setRowCount(len(linhas))
            for indice, (nome, valor) in enumerate(linhas):
                grade.setItem(indice, 0, celula(nome, cor=tema.TINTA_SUAVE))
                cor = None
                if nome == "Grava":
                    cor = tema.OK if estado.pode_gravar else tema.PERIGO
                grade.setItem(indice, 1, celula(valor, cor=cor, negrito=nome == "Grava"))

    def _acertar_aviso(self, estado: regras.Estado) -> None:
        if estado.pode_gravar:
            self.aviso.setText("")
            return
        self.aviso.setText("Enquanto não houver licença válida, o sistema não grava.")
        self.aviso.setStyleSheet(f"color: {tema.ALERTA};")

    # --------------------------------------------------------------- ações

    def copiar_impressao(self) -> None:
        QApplication.clipboard().setText(assinatura_da_loja.impressao_desta_maquina())
        self.impressao.setText(f"{assinatura_da_loja.impressao_desta_maquina()}   (copiada)")

    def abrir_arquivo(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Arquivo da licença",
            "",
            "Licença do AssisTec (*.licenca);;Todos os arquivos (*)",
        )
        if not caminho:
            return

        try:
            self.entrada.setPlainText(Path(caminho).read_text(encoding="utf-8").strip())
        except OSError as erro:
            QMessageBox.warning(self, "Não deu para ler", str(erro))

    def aplicar(self) -> None:
        from .. import banco

        texto = self.entrada.toPlainText()

        # A trava de escrita é desligada só para esta gravação: com a licença
        # vencida o banco recusa qualquer escrita, e a própria licença nova
        # não conseguiria entrar.
        banco.somente_leitura(self.repo.conexao, False)
        try:
            estado = assinatura_da_loja.guardar(self.repo, texto)
        except regras.ErroDeLicenca as erro:
            QMessageBox.warning(self, "Licença recusada", str(erro))
            self.licenca_alterada.emit()
            return
        finally:
            self.entrada.clear()

        self.atualizar()
        self.licenca_alterada.emit()

        conteudo = estado.licenca
        QMessageBox.information(
            self,
            "Licença aplicada",
            f"Licença de “{conteudo.nome}” aceita, válida até "
            f"{conteudo.vale_ate.strftime('%d/%m/%Y')}.\n\n"
            "O sistema já está liberado — não precisa reabrir.",
        )


def data_de_hoje() -> date:
    """Isolada para o teste conseguir fixar o dia."""
    return date.today()


__all__ = ["CORES", "PaginaLicenca"]
