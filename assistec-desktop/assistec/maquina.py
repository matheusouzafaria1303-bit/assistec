"""A identidade do computador onde o sistema está instalado.

Serve para dois usos: dizer ao vendedor em quantas máquinas a licença está
rodando, e — quando o vendedor decidir prender a licença — recusar uma cópia
levada para outro computador.

A impressão é derivada do identificador que o Windows cria na instalação
(``MachineGuid``). Ele sobrevive a troca de peça, a formatação de disco de
dados e a mudança de rede — o que importa aqui, porque uma impressão que muda
sozinha trancaria a loja num sábado por causa de um HD trocado. Só muda quando
o Windows é reinstalado, e aí é justo o vendedor saber.

Fora do Windows, e quando a leitura falha, o sistema cria um identificador
próprio e o guarda ao lado do banco. Vale menos como trava, mas continua
servindo para contar instalações.
"""

from __future__ import annotations

import hashlib
import platform
import secrets
import sys
from pathlib import Path

#: Prefixo do resumo, para que a impressão não pareça um dado do Windows a
#: quem a vê num e-mail. O que sai daqui não permite voltar ao MachineGuid.
TEMPERO = b"assistec-maquina-v1"

ARQUIVO_ALTERNATIVO = "maquina.id"


def _guid_do_windows() -> str:
    """O MachineGuid do registro, ou vazio se não der para ler."""
    if sys.platform != "win32":
        return ""

    try:
        import winreg
    except ImportError:  # pragma: no cover - só fora do Windows
        return ""

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            # A chave mora na visão de 64 bits; sem isto um Python de 32 bits
            # leria outro ramo do registro e acharia que a máquina é outra.
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as chave:
            valor, _ = winreg.QueryValueEx(chave, "MachineGuid")
            return str(valor).strip()
    except OSError:
        return ""


def _identificador_guardado(pasta: Path) -> str:
    """Um identificador próprio, criado uma vez e guardado ao lado do banco."""
    arquivo = pasta / ARQUIVO_ALTERNATIVO
    try:
        if arquivo.is_file():
            guardado = arquivo.read_text(encoding="utf-8").strip()
            if guardado:
                return guardado

        novo = secrets.token_hex(16)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(novo, encoding="utf-8")
        return novo
    except OSError:
        # Pasta somente leitura: sem identificador guardado, resta o nome da
        # máquina. Duas máquinas com o mesmo nome ficariam iguais, e é por isso
        # que este é o último recurso, e não o primeiro.
        return platform.node()


def impressao(pasta_de_dados: Path | None = None) -> str:
    """A impressão digital desta máquina: 32 caracteres hexadecimais."""
    origem = _guid_do_windows()
    if not origem and pasta_de_dados is not None:
        origem = _identificador_guardado(pasta_de_dados)
    if not origem:
        origem = platform.node()

    resumo = hashlib.sha256(TEMPERO + origem.encode("utf-8")).hexdigest()
    return resumo[:32]


def descricao() -> str:
    """Como a máquina se apresenta no cadastro do vendedor."""
    return f"{platform.node()} · {platform.system()} {platform.release()}"


__all__ = ["descricao", "impressao"]
