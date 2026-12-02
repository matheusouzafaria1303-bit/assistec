"""Ponto de entrada do sistema de administração."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from assistec.ui import idioma, tema

from . import banco
from .repositorio import Repositorio
from .ui.janela import CHAVE_TEMA, JanelaAdmin


def main(argumentos: list[str] | None = None) -> int:
    argumentos = sys.argv if argumentos is None else argumentos

    aplicativo = QApplication.instance() or QApplication(argumentos)
    aplicativo.setApplicationName("AssisTec Administração")
    aplicativo.setOrganizationName("AssisTec")

    conexao = banco.conectar()
    repo = Repositorio(conexao)

    idioma.aplicar(aplicativo)
    tema.aplicar(aplicativo, repo.ler_config(CHAVE_TEMA, tema.PADRAO))

    janela = JanelaAdmin(repo)
    janela.show()

    codigo = aplicativo.exec()
    conexao.close()
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
