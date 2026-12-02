"""Cópias de segurança automáticas.

A loja que usa o sistema em um computador só não tem outra rede de proteção: se
o disco falhar ou alguém apagar o arquivo, os registros somem. Por isso o
aplicativo guarda sozinho uma cópia por dia, ao ser fechado, e mantém as últimas
para que dê tempo de perceber um estrago e voltar atrás.

Isso não substitui a cópia manual em pendrive ou nuvem — as cópias automáticas
ficam no mesmo computador. A tela de configurações diz isso ao usuário.
"""

from __future__ import annotations

import sqlite3
from contextlib import suppress
from datetime import date
from pathlib import Path

#: Quantas cópias diárias ficam guardadas antes de as mais antigas saírem.
QUANTIDADE_MANTIDA = 10

PREFIXO = "assistec-"


def pasta_de_backups(caminho_banco: Path) -> Path:
    return Path(caminho_banco).parent / "backups"


def listar(caminho_banco: Path) -> list[Path]:
    """Cópias existentes, da mais recente para a mais antiga."""
    pasta = pasta_de_backups(caminho_banco)
    if not pasta.exists():
        return []
    return sorted(pasta.glob(f"{PREFIXO}*.db"), reverse=True)


def nome_do_dia(dia: date | None = None) -> str:
    return f"{PREFIXO}{(dia or date.today()).isoformat()}.db"


def gravar_copia(conexao: sqlite3.Connection, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)

    copia = sqlite3.connect(str(destino))
    try:
        with copia:
            conexao.backup(copia)
    finally:
        copia.close()

    return destino


def limpar_antigas(caminho_banco: Path, manter: int = QUANTIDADE_MANTIDA) -> int:
    """Apaga as cópias que excedem o limite. Devolve quantas saíram."""
    copias = listar(caminho_banco)
    excedentes = copias[manter:]

    for arquivo in excedentes:
        # Uma cópia em uso ou sem permissão não deve impedir o fechamento.
        with suppress(OSError):
            arquivo.unlink()

    return len(excedentes)


def copia_diaria(
    conexao: sqlite3.Connection, caminho_banco: Path, manter: int = QUANTIDADE_MANTIDA
) -> Path | None:
    """Grava a cópia do dia, se ainda não existir, e poda as antigas.

    Devolve o caminho gravado, ou ``None`` quando a cópia de hoje já existia ou
    a gravação falhou — fechar o aplicativo nunca pode travar por causa disso.
    """
    caminho_banco = Path(caminho_banco)
    if str(caminho_banco) == ":memory:":
        return None

    destino = pasta_de_backups(caminho_banco) / nome_do_dia()
    if destino.exists():
        return None

    try:
        gravar_copia(conexao, destino)
    except (sqlite3.Error, OSError):
        return None

    limpar_antigas(caminho_banco, manter)
    return destino


# --------------------------------------------------------- cópia para levar


def salvar_pacote(
    conexao: sqlite3.Connection, caminho_banco: Path, destino: Path
) -> tuple[int, int]:
    """Grava um ZIP com o banco e as fotos, para levar em pendrive ou nuvem.

    As fotos ficam fora do banco, então uma cópia só do arquivo `.db` traria os
    registros sem as imagens. Devolve quantas fotos entraram e o tamanho final.
    """
    import tempfile
    import zipfile

    from . import fotos as arquivo_de_fotos

    caminho_banco = Path(caminho_banco)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temporario:
        # O banco é copiado pelo próprio SQLite: pegar o arquivo direto poderia
        # capturá-lo no meio de uma escrita.
        instantaneo = Path(temporario) / "assistec.db"
        gravar_copia(conexao, instantaneo)

        pasta_fotos = arquivo_de_fotos.pasta_das_fotos(caminho_banco)
        imagens = [a for a in pasta_fotos.rglob("*") if a.is_file()] if pasta_fotos.exists() else []

        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as pacote:
            pacote.write(instantaneo, "assistec.db")
            for imagem in imagens:
                pacote.write(imagem, f"fotos/{imagem.relative_to(pasta_fotos).as_posix()}")

    return len(imagens), destino.stat().st_size


def restaurar_pacote(caminho_banco: Path, origem: Path) -> Path:
    """Extrai o pacote e devolve o caminho do banco a ser restaurado.

    As fotos voltam direto para a pasta definitiva; o banco fica em um arquivo
    temporário, que quem chamou copia por cima do banco em uso.
    """
    import tempfile
    import zipfile

    from . import fotos as arquivo_de_fotos

    caminho_banco = Path(caminho_banco)
    pasta_fotos = arquivo_de_fotos.pasta_das_fotos(caminho_banco)

    with zipfile.ZipFile(origem) as pacote:
        nomes = pacote.namelist()
        if "assistec.db" not in nomes:
            raise ValueError("Este arquivo não é uma cópia de segurança do AssisTec.")

        temporario = Path(tempfile.mkdtemp())
        pacote.extract("assistec.db", temporario)

        for nome in nomes:
            if not nome.startswith("fotos/") or nome.endswith("/"):
                continue
            # Nome com ".." poderia escrever fora da pasta de fotos.
            relativo = Path(nome[len("fotos/") :])
            if relativo.is_absolute() or ".." in relativo.parts:
                continue

            alvo = pasta_fotos / relativo
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(pacote.read(nome))

    return temporario / "assistec.db"
