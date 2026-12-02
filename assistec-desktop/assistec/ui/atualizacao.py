"""O cartão de atualização, dentro das Configurações da loja.

A loja não decide o que instalar: ela vê o que foi publicado, lê o que mudou e
escolhe a hora. Atualizar sozinho no meio do expediente fecharia o sistema com
a fila no balcão.

O que a tela promete, e o motor cumpre: os registros não estão na pasta que vai
ser trocada, a versão anterior fica guardada, e um pacote que não confere não
chega a ser aberto.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QProgressBar,
)

import assistec

from .. import atualizacao as motor
from .. import banco
from ..repositorio import Repositorio
from . import tema
from .widgets import Cartao, alinhar_pela_base, botao, campo_com_rotulo, rotulo

#: Onde o endereço do aviso fica guardado no banco da loja.
CHAVE_ORIGEM = "atualizacao_origem"

#: Subpasta dos downloads, ao lado do banco. Fora da pasta do programa de
#: propósito: ela é justamente a que vai ser trocada.
PASTA = "atualizacoes"


def pasta_de_trabalho() -> Path:
    return banco.caminho_padrao().parent / PASTA


class _Baixando(QThread):
    """Baixa o pacote fora da thread da tela.

    Sem isto a janela congela durante o download, e uma janela congelada faz a
    loja achar que o sistema travou — e fechar no meio.
    """

    progresso = Signal(int, int)
    terminou = Signal(str)
    falhou = Signal(str)

    def __init__(self, manifesto: motor.Manifesto, destino: Path) -> None:
        super().__init__()
        self.manifesto = manifesto
        self.destino = destino

    def run(self) -> None:
        try:
            arquivo = motor.baixar(self.manifesto, self.destino, progresso=self.progresso.emit)
        except motor.ErroDeAtualizacao as erro:
            self.falhou.emit(str(erro))
            return
        self.terminou.emit(str(arquivo))


class CartaoDeAtualizacao(Cartao):
    """Procurar, baixar e trocar de versão."""

    def __init__(self, repo: Repositorio, alvo: str = "sistema", nome: str = "AssisTec") -> None:
        super().__init__("Atualizações")
        self.repo = repo
        self.alvo = alvo
        self.nome = nome
        self.manifesto: motor.Manifesto | None = None
        self.tarefa: _Baixando | None = None

        self.adicionar(
            rotulo(
                "Os registros da loja não ficam na pasta do programa: atualizar troca "
                "só o programa, e o banco, as fotos e as cópias continuam onde estão. "
                "A versão anterior fica guardada — se a nova não abrir, ela volta.",
                "Suave",
                quebra=True,
            )
        )

        self.origem = QLineEdit(self.repo.ler_config(CHAVE_ORIGEM, ""))
        self.origem.setPlaceholderText("https://… ou \\\\servidor\\pasta\\atualizacao.txt")
        self.adicionar(
            campo_com_rotulo(
                "Onde procurar",
                self.origem,
                "O endereço que quem fornece o sistema passou.",
            )
        )

        self.situacao = rotulo("", "Suave", quebra=True)
        self.adicionar(self.situacao)

        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setVisible(False)
        self.adicionar(self.barra)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        self.botao_salvar = botao("Salvar endereço")
        self.botao_salvar.clicked.connect(self.salvar_origem)
        acoes.addWidget(self.botao_salvar)

        self.botao_procurar = botao("Procurar atualização")
        self.botao_procurar.clicked.connect(self.procurar)
        acoes.addWidget(self.botao_procurar)

        self.botao_instalar = botao("Baixar e instalar", principal=True)
        self.botao_instalar.clicked.connect(self.instalar)
        acoes.addWidget(self.botao_instalar)

        self.adicionar(alinhar_pela_base(acoes))
        self.atualizar()

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        self.origem.setText(self.repo.ler_config(CHAVE_ORIGEM, ""))
        self._acertar_situacao()

    def _acertar_situacao(self, mensagem: str = "", cor: str = "") -> None:
        if mensagem:
            self.situacao.setText(mensagem)
            self.situacao.setStyleSheet(f"color: {cor or tema.TINTA_SUAVE};")
        elif self.manifesto is None:
            self.situacao.setText(f"Versão instalada: {assistec.__version__}.")
            self.situacao.setStyleSheet(f"color: {tema.TINTA_SUAVE};")

        tem_novidade = motor.ha_novidade(self.manifesto, assistec.__version__)
        self.botao_instalar.setEnabled(tem_novidade and self.tarefa is None)
        self.botao_procurar.setEnabled(self.tarefa is None)

    # --------------------------------------------------------------- ações

    def salvar_origem(self) -> None:
        self.repo.gravar_config(CHAVE_ORIGEM, self.origem.text().strip())
        self._acertar_situacao("Endereço guardado.")

    def procurar(self) -> None:
        endereco = self.origem.text().strip()
        if not endereco:
            self._acertar_situacao(
                "Informe onde procurar. Quem fornece o sistema passa esse endereço.",
                tema.ALERTA,
            )
            return

        self.repo.gravar_config(CHAVE_ORIGEM, endereco)

        try:
            manifesto = motor.buscar(endereco)
        except motor.ErroDeAtualizacao as erro:
            self.manifesto = None
            self._acertar_situacao(str(erro).splitlines()[0], tema.PERIGO)
            return

        if manifesto is not None and manifesto.alvo != self.alvo:
            self.manifesto = None
            self._acertar_situacao(
                f"O aviso encontrado é do {manifesto.alvo}, e não deste programa.",
                tema.ALERTA,
            )
            return

        self.manifesto = manifesto

        if not motor.ha_novidade(manifesto, assistec.__version__):
            self._acertar_situacao(
                f"O sistema já está na versão mais nova ({assistec.__version__}).",
                tema.OK,
            )
            return

        obrigatoria = " (atualização obrigatória)" if manifesto.obrigatoria else ""
        notas = f"\n\n{manifesto.notas}" if manifesto.notas else ""
        self._acertar_situacao(
            f"Versão {manifesto.versao} disponível{obrigatoria}. "
            f"Você está na {assistec.__version__}.{notas}",
            tema.MARCA,
        )

    def instalar(self) -> None:
        if self.manifesto is None:
            return

        if not motor.esta_congelado():
            QMessageBox.information(
                self,
                "Rodando do código",
                "A troca automática só funciona no programa instalado. Aqui o "
                "sistema está rodando a partir do código-fonte — atualize com o "
                "controle de versão.",
            )
            return

        resposta = QMessageBox.question(
            self,
            "Instalar a versão nova",
            f"Baixar e instalar a versão {self.manifesto.versao}?\n\n"
            "O sistema vai fechar e abrir sozinho. Nenhum registro é tocado: "
            "eles ficam fora da pasta do programa.\n\n"
            "Feche as outras telas antes — o que estiver sendo digitado e não "
            "salvo se perde ao fechar.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.barra.setVisible(True)
        self.barra.setRange(0, self.manifesto.tamanho or 0)
        self._acertar_situacao("Baixando…")

        self.tarefa = _Baixando(self.manifesto, pasta_de_trabalho() / "pacote.zip")
        self.tarefa.progresso.connect(self._andamento)
        self.tarefa.terminou.connect(self._baixou)
        self.tarefa.falhou.connect(self._nao_baixou)
        self.tarefa.start()
        self._acertar_situacao("Baixando…")

    def _andamento(self, feito: int, total: int) -> None:
        if total:
            self.barra.setRange(0, total)
            self.barra.setValue(feito)
        else:
            self.barra.setRange(0, 0)

    def _nao_baixou(self, mensagem: str) -> None:
        self.tarefa = None
        self.barra.setVisible(False)
        self._acertar_situacao(mensagem.splitlines()[0], tema.PERIGO)
        QMessageBox.warning(self, "Não deu para atualizar", mensagem)

    def _baixou(self, caminho: str) -> None:
        self.tarefa = None
        self.barra.setRange(0, 0)
        self._acertar_situacao("Conferindo e preparando a troca…")

        try:
            nova = motor.extrair(Path(caminho), pasta_de_trabalho() / "nova")
            instalada = motor.pasta_instalada()
            script = motor.montar_script(
                nome=self.nome,
                atual=instalada,
                nova=nova,
                executavel=instalada / Path(sys.executable).name,
                pid=os.getpid(),
                destino=pasta_de_trabalho() / "trocar.cmd",
            )
        except motor.ErroDeAtualizacao as erro:
            self.barra.setVisible(False)
            self._acertar_situacao(str(erro).splitlines()[0], tema.PERIGO)
            QMessageBox.warning(self, "Não deu para atualizar", str(erro))
            return

        QMessageBox.information(
            self,
            "Tudo pronto",
            "O sistema vai fechar agora e abrir de novo já atualizado.\n\n"
            "Se a versão nova não abrir, a anterior fica guardada ao lado da "
            "pasta do programa, com o final .anterior.",
        )

        try:
            motor.aplicar(script)
        except motor.ErroDeAtualizacao as erro:
            self.barra.setVisible(False)
            QMessageBox.warning(self, "Não deu para atualizar", str(erro))
            return

        self._fechar_o_programa()

    @staticmethod
    def _fechar_o_programa() -> None:
        from PySide6.QtWidgets import QApplication

        aplicativo = QApplication.instance()
        if aplicativo is not None:
            aplicativo.quit()


def procurar_em_silencio(repo: Repositorio, alvo: str = "sistema") -> motor.Manifesto | None:
    """Consulta o aviso sem incomodar ninguém, na abertura do sistema.

    Engole a falha de propósito: a loja não deve ver um aviso vermelho porque
    a internet caiu na hora de abrir. Devolve o manifesto só quando há mesmo
    versão nova para este programa.
    """
    try:
        manifesto = motor.buscar(repo.ler_config(CHAVE_ORIGEM, ""))
    except motor.ErroDeAtualizacao:
        return None

    if manifesto is None or manifesto.alvo != alvo:
        return None
    if not motor.ha_novidade(manifesto, assistec.__version__):
        return None
    return manifesto


__all__ = [
    "CHAVE_ORIGEM",
    "PASTA",
    "CartaoDeAtualizacao",
    "pasta_de_trabalho",
    "procurar_em_silencio",
]
