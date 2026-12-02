"""Fotos do aparelho.

As imagens ficam em disco, numa pasta ao lado do banco, e não dentro dele: um
arquivo SQLite com fotos ficaria grande demais para as cópias diárias, e a pasta
pode ser aberta por qualquer visualizador se um dia for preciso.

Ao entrar, cada foto é reduzida para no máximo 1600 pixels no maior lado e
regravada em JPEG. Fotos de celular chegam com 3 a 5 MB e caem para algo em
torno de 300 KB, sem perder o que interessa — um trinco, uma placa oxidada, o
número de série.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

#: Maior lado da imagem guardada, em pixels.
LADO_MAXIMO = 1600

#: Qualidade do JPEG gravado (0 a 100).
QUALIDADE = 85

EXTENSOES_ACEITAS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic"}


def pasta_das_fotos(caminho_banco: Path | str) -> Path:
    return Path(caminho_banco).parent / "fotos"


def pasta_da_ordem(caminho_banco: Path | str, ordem_id: int) -> Path:
    return pasta_das_fotos(caminho_banco) / str(ordem_id)


def caminho_da_foto(caminho_banco: Path | str, arquivo: str) -> Path:
    """``arquivo`` é sempre relativo à pasta de fotos, como ``12/abc.jpg``."""
    return pasta_das_fotos(caminho_banco) / arquivo


def _reduzir(origem: Path, destino: Path) -> bool:
    """Grava a versão reduzida em JPEG. Devolve ``False`` se não for imagem.

    O Qt entra aqui só para processar a imagem — o resto deste módulo não
    depende de interface gráfica.
    """
    from PySide6.QtGui import QImage

    imagem = QImage(str(origem))
    if imagem.isNull():
        return False

    if max(imagem.width(), imagem.height()) > LADO_MAXIMO:
        from PySide6.QtCore import Qt

        imagem = imagem.scaled(
            LADO_MAXIMO,
            LADO_MAXIMO,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    destino.parent.mkdir(parents=True, exist_ok=True)
    return imagem.save(str(destino), "JPEG", QUALIDADE)


def guardar(caminho_banco: Path | str, ordem_id: int, origem: Path | str) -> str | None:
    """Copia a foto para a pasta da ordem e devolve o caminho relativo.

    Devolve ``None`` quando o arquivo não é uma imagem que o sistema consiga
    abrir — assim a tela pode avisar em vez de gravar lixo.
    """
    origem = Path(origem)
    if not origem.is_file():
        return None

    nome = f"{uuid.uuid4().hex}.jpg"
    relativo = f"{ordem_id}/{nome}"
    destino = caminho_da_foto(caminho_banco, relativo)

    if _reduzir(origem, destino):
        return relativo

    # Formato que o Qt não abre (HEIC de iPhone, por exemplo): guarda como veio,
    # para não perder a foto. Ela não será exibida, mas continua acessível.
    if origem.suffix.lower() in EXTENSOES_ACEITAS:
        relativo = f"{ordem_id}/{uuid.uuid4().hex}{origem.suffix.lower()}"
        destino = caminho_da_foto(caminho_banco, relativo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origem, destino)
        return relativo

    return None


def guardar_bytes(caminho_banco: Path | str, ordem_id: int, dados: bytes) -> str | None:
    """Mesma coisa, para a foto que chega pelo aplicativo do técnico."""
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as temporario:
        temporario.write(dados)
        caminho = Path(temporario.name)

    try:
        return guardar(caminho_banco, ordem_id, caminho)
    finally:
        caminho.unlink(missing_ok=True)


def apagar(caminho_banco: Path | str, arquivo: str) -> None:
    caminho = caminho_da_foto(caminho_banco, arquivo)
    caminho.unlink(missing_ok=True)

    # Remove a pasta da ordem quando ela fica vazia.
    pasta = caminho.parent
    if pasta.is_dir() and not any(pasta.iterdir()):
        pasta.rmdir()


def espaco_usado(caminho_banco: Path | str) -> tuple[int, int]:
    """Quantas fotos há e quantos bytes elas ocupam."""
    pasta = pasta_das_fotos(caminho_banco)
    if not pasta.exists():
        return 0, 0

    arquivos = [a for a in pasta.rglob("*") if a.is_file()]
    return len(arquivos), sum(a.stat().st_size for a in arquivos)
