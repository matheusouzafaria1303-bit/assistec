"""Ponto de entrada do aplicativo."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from . import backup, banco, configuracao
from .repositorio import Repositorio
from .ui import idioma, tema
from .ui.janela import JanelaPrincipal


def executar(argumentos: list[str] | None = None) -> int:
    argumentos = sys.argv if argumentos is None else argumentos

    # Reaproveita a instância quando já existe — é o caso dos testes.
    aplicativo = QApplication.instance() or QApplication(argumentos)
    aplicativo.setApplicationName("AssisTec")
    aplicativo.setOrganizationName("AssisTec")

    caminho = banco.caminho_padrao()
    conexao = banco.conectar(caminho)

    # O idioma e o tema vêm das preferências da loja, e precisam entrar antes
    # de montar qualquer tela: o que o Qt escreve sozinho é decidido na
    # construção, e as cores são lidas na hora de desenhar.
    preferencias = configuracao.carregar(Repositorio(conexao))
    idioma.aplicar(aplicativo, preferencias.idioma)
    tema.aplicar(aplicativo, preferencias.tema)

    # Cópia logo na abertura: guarda o estado antes das mudanças do dia e não
    # depende de o aplicativo ser fechado direito — queda de energia inclusive.
    backup.copia_diaria(conexao, Path(caminho))

    janela = JanelaPrincipal(Repositorio(conexao), Path(caminho))
    janela.show()
    janela.primeira_abertura()

    codigo = aplicativo.exec()

    # E de novo ao sair, para o caso de o aplicativo ter ficado aberto
    # atravessando a virada do dia.
    backup.copia_diaria(conexao, Path(caminho))

    conexao.close()
    return codigo


if __name__ == "__main__":
    raise SystemExit(executar())
