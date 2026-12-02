"""Onde **este computador** guarda o caminho do banco.

O sistema completo trabalha com o banco da própria máquina. O balcão pode
trabalhar com ele ou com o banco de outro computador da loja, numa pasta
compartilhada — e essa escolha não pode morar dentro do banco, porque é ela que
diz qual banco abrir.

Por isso um arquivinho ao lado da pasta de dados, e não uma preferência do
sistema: quem responde "onde estão os dados?" precisa ser respondido antes de
qualquer conexão.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

#: A variável de ambiente continua mandando em tudo: é como a loja aponta a
#: máquina inteira para a rede, sem passar por tela nenhuma.
VARIAVEL = "ASSISTEC_DB"

ARQUIVO = "local.json"


def pasta_de_dados() -> Path:
    """A pasta do usuário no Windows — a mesma que guarda o banco padrão."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    raiz = Path(base) if base else Path.home() / ".local" / "share"
    return raiz / "AssisTec"


def arquivo_de_preferencia() -> Path:
    return pasta_de_dados() / ARQUIVO


def banco_escolhido() -> Path | None:
    """O banco que este computador deve abrir, ou ``None`` se ninguém escolheu.

    Ordem: a variável de ambiente, depois o que foi escolhido na tela. Se as
    duas faltarem, quem chama decide — o sistema usa o banco local, o balcão
    pergunta.
    """
    do_ambiente = os.environ.get(VARIAVEL)
    if do_ambiente:
        return Path(do_ambiente)

    arquivo = arquivo_de_preferencia()
    if not arquivo.is_file():
        return None

    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Arquivo corrompido não pode impedir o balcão de abrir: vale como
        # "ninguém escolheu ainda", e a tela pergunta de novo.
        return None

    caminho = dados.get("banco")
    return Path(caminho) if caminho else None


def gravar_banco(caminho: Path | str) -> None:
    arquivo = arquivo_de_preferencia()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(
        json.dumps({"banco": str(caminho)}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def esquecer_banco() -> None:
    """Apaga a escolha; na próxima abertura o balcão pergunta de novo."""
    arquivo = arquivo_de_preferencia()
    if arquivo.is_file():
        arquivo.unlink()


__all__ = [
    "ARQUIVO",
    "VARIAVEL",
    "arquivo_de_preferencia",
    "banco_escolhido",
    "esquecer_banco",
    "gravar_banco",
    "pasta_de_dados",
]
