"""A chave que assina as licenças.

É o item mais importante do sistema de administração, e o único que não pode
ser refeito. A chave pública correspondente vai **embutida no executável** que
cada loja instala: perder a chave privada significa que nenhuma licença nova
pode ser assinada para os executáveis já distribuídos, e a única saída seria
publicar uma versão nova do sistema para todas as lojas ao mesmo tempo.

Por isso o arquivo fica fora da pasta do programa — atualizar ou reinstalar
não o alcança — e por isso o sistema insiste na cópia de segurança.
"""

from __future__ import annotations

from pathlib import Path

from assistec import ed25519

from .banco import pasta_de_dados

ARQUIVO = "emissor.chave"

AVISO = (
    "Guarde uma cópia desta chave fora deste computador.\n\n"
    "Ela é o que assina as licenças. Sem ela, nenhuma licença nova pode ser "
    "emitida para os sistemas que já estão instalados nas lojas — e a única "
    "saída seria publicar uma versão nova para todas elas."
)


class ErroDaChave(Exception):
    """A chave não pôde ser lida, criada ou importada."""


def caminho(pasta: Path | None = None) -> Path:
    return (pasta or pasta_de_dados()) / ARQUIVO


def existe(pasta: Path | None = None) -> bool:
    return caminho(pasta).is_file()


def carregar(pasta: Path | None = None) -> bytes:
    """A semente privada, criando-a na primeira vez.

    Criar sozinho na primeira abertura é intencional: uma pergunta a mais na
    estreia do programa só adiaria a única resposta possível.
    """
    arquivo = caminho(pasta)
    if arquivo.is_file():
        return _ler(arquivo)

    semente = ed25519.gerar_semente()
    _gravar(arquivo, semente)
    return semente


def publica(pasta: Path | None = None) -> str:
    """A chave pública em hexadecimal — a que vai embutida no sistema da loja."""
    return ed25519.chave_publica(carregar(pasta)).hex()


def exportar(destino: Path, pasta: Path | None = None) -> Path:
    """Grava a cópia de segurança da chave privada onde o usuário escolher."""
    semente = carregar(pasta)
    destino = Path(destino)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(_texto(semente), encoding="utf-8")
    except OSError as erro:
        raise ErroDaChave(f"Não deu para gravar a cópia em {destino}.\n\n{erro}") from erro
    return destino


def importar(origem: Path, pasta: Path | None = None) -> None:
    """Recoloca uma chave a partir da cópia de segurança.

    Substituir a chave em uso invalidaria todas as licenças já emitidas, então
    quem chama tem de ter certeza — a tela pergunta antes.
    """
    origem = Path(origem)
    try:
        bruto = origem.read_text(encoding="utf-8")
    except OSError as erro:
        raise ErroDaChave(f"Não deu para ler {origem}.\n\n{erro}") from erro

    semente = _interpretar(bruto)
    _gravar(caminho(pasta), semente)


def _texto(semente: bytes) -> str:
    return (
        "# AssisTec — chave privada do emissor de licenças\n"
        "# Guarde este arquivo em local seguro e fora deste computador.\n"
        f"{semente.hex()}\n"
    )


def _interpretar(bruto: str) -> bytes:
    for linha in bruto.splitlines():
        limpa = linha.strip()
        if not limpa or limpa.startswith("#"):
            continue
        try:
            semente = bytes.fromhex(limpa)
        except ValueError as erro:
            raise ErroDaChave("O arquivo não parece uma chave do AssisTec.") from erro
        if len(semente) != ed25519.TAMANHO_SEMENTE:
            raise ErroDaChave(
                f"A chave tem {len(semente)} bytes; o esperado são {ed25519.TAMANHO_SEMENTE}."
            )
        return semente
    raise ErroDaChave("O arquivo está vazio.")


def _ler(arquivo: Path) -> bytes:
    try:
        return _interpretar(arquivo.read_text(encoding="utf-8"))
    except OSError as erro:
        raise ErroDaChave(f"Não deu para ler a chave em {arquivo}.\n\n{erro}") from erro


def _gravar(arquivo: Path, semente: bytes) -> None:
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(_texto(semente), encoding="utf-8")
        # No Windows não há modo de arquivo como no Unix; o que protege é a
        # pasta do usuário. Ainda assim, tirar a permissão de grupo/outros faz
        # diferença quando a mesma pasta for sincronizada para outro sistema.
        arquivo.chmod(0o600)
    except OSError as erro:
        raise ErroDaChave(f"Não deu para gravar a chave em {arquivo}.\n\n{erro}") from erro


__all__ = [
    "ARQUIVO",
    "AVISO",
    "ErroDaChave",
    "caminho",
    "carregar",
    "existe",
    "exportar",
    "importar",
    "publica",
]
