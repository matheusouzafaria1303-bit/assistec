"""Ponto de entrada do balcão: o mesmo sistema, reduzido ao caixa.

    python executar_balcao.py

Abre só as telas de venda e de gaveta, sobre o mesmo banco do sistema
completo — o que é vendido aqui aparece lá, e o estoque é um só.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from . import backup, banco, configuracao, local
from .repositorio import Repositorio
from .ui import idioma, tema
from .ui.balcao import DialogoOndeEstaOBanco, JanelaBalcao


def escolher_banco() -> Path | None:
    """O banco desta máquina, perguntando na primeira vez.

    Devolve ``None`` quando o operador desiste — aí o programa fecha sem
    tocar em nada, que é melhor do que abrir sobre um banco escolhido no
    chute.
    """
    escolhido = local.banco_escolhido()
    if escolhido is not None:
        return escolhido

    dialogo = DialogoOndeEstaOBanco()
    if dialogo.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialogo.caminho


def executar(argumentos: list[str] | None = None) -> int:
    argumentos = sys.argv if argumentos is None else argumentos

    aplicativo = QApplication.instance() or QApplication(argumentos)
    aplicativo.setApplicationName("AssisTec Balcão")
    aplicativo.setOrganizationName("AssisTec")

    caminho = escolher_banco()
    if caminho is None:
        return 0

    try:
        conexao = banco.conectar(caminho)
    except Exception as erro:  # qualquer falha vira aviso na tela, não traceback
        # Pasta da rede fora do ar é o caso comum: dizer qual caminho falhou
        # poupa o telefonema para o escritório.
        QMessageBox.critical(
            None,
            "Não deu para abrir os dados",
            f"O balcão não conseguiu abrir {caminho}.\n\n{erro}\n\n"
            "Confira se o computador do escritório está ligado e se a pasta "
            "compartilhada está acessível.",
        )
        local.esquecer_banco()
        return 1

    repo = Repositorio(conexao)
    preferencias = configuracao.carregar(repo)
    idioma.aplicar(aplicativo, preferencias.idioma)
    tema.aplicar(aplicativo, preferencias.tema)

    # A cópia diária é do banco, não da máquina: rodar aqui também garante o
    # backup nos dias em que só o caixa foi aberto.
    backup.copia_diaria(conexao, Path(caminho))

    janela = JanelaBalcao(repo, Path(caminho))
    janela.show()

    codigo = aplicativo.exec()

    backup.copia_diaria(conexao, Path(caminho))
    conexao.close()
    return codigo


if __name__ == "__main__":
    raise SystemExit(executar())
