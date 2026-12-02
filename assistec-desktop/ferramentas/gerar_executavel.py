"""Gera os executáveis do AssisTec para Windows.

    python ferramentas/gerar_executavel.py            os dois
    python ferramentas/gerar_executavel.py sistema    só o sistema completo
    python ferramentas/gerar_executavel.py balcao     só o caixa

São dois programas sobre o mesmo banco:

* ``dist/AssisTec`` — o sistema inteiro, para o computador do escritório;
* ``dist/AssisTecBalcao`` — só o caixa, para o computador da frente da loja.

Cada um sai numa pasta própria, com a sua cópia do Qt. Duplica bibliotecas, mas
permite copiar **só a pasta do balcão** para o computador do caixa — que é
justamente o computador onde o resto do sistema não deveria estar.

Para instalar na loja, copie a pasta inteira (ou compacte em ZIP) e crie um
atalho para o .exe na área de trabalho.

Não é gerado um arquivo único: o modo ``--onefile`` do PyInstaller precisa
descompactar cerca de 40 MB a cada abertura e, com o PySide6, a janela não chega
a aparecer. A pasta abre em poucos segundos e é o modo recomendado para Qt.

O banco de dados não vai junto — ele é criado na pasta de dados do usuário na
primeira execução, então atualizar o programa nunca apaga os registros da loja.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

#: Cada alvo: nome do executável, arquivo que ele executa e o que ele é.
ALVOS = {
    "sistema": ("AssisTec", "executar.py"),
    "balcao": ("AssisTecBalcao", "executar_balcao.py"),
    # O sistema de quem vende. Fica no mesmo projeto porque compartilha as
    # regras da licença com o sistema da loja — e é justamente por partilhar
    # que os dois nunca podem discordar sobre o que uma licença quer dizer.
    "admin": ("AssisTecAdmin", "executar_admin.py"),
}

NOME = "AssisTec"


def _traducoes(destino: Path) -> Path:
    """Separa os .qm dos idiomas que o sistema oferece.

    O executável não herda o caminho do Qt instalado; sem levar os arquivos
    junto, a escolha de idioma não teria efeito na loja. Vão só os idiomas
    oferecidos: a pasta do Qt tem todos e engordaria o pacote em 14 MB à toa.
    """
    from PySide6.QtCore import QLibraryInfo

    from assistec.ui.idioma import IDIOMAS

    origem = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
    pasta = destino / "traducoes"
    pasta.mkdir(parents=True, exist_ok=True)

    for idioma in IDIOMAS:
        for catalogo in idioma.catalogos:
            arquivo = origem / f"{catalogo}.qm"
            if arquivo.is_file():
                shutil.copy2(arquivo, pasta / arquivo.name)

    return pasta


def gerar_icone(destino: Path, nome: str = NOME) -> Path | None:
    """Escreve o ícone do aplicativo em .ico, para o executável e os atalhos."""
    try:
        from PySide6.QtWidgets import QApplication

        from assistec.ui import icones, tema
    except ImportError:
        return None

    aplicativo = QApplication.instance() or QApplication([])
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / f"{nome.lower()}.ico"

    if not icones.icone_janela(tema.MARCA).pixmap(256, 256).save(str(caminho), "ICO"):
        return None

    del aplicativo
    return caminho


def foi_regravado(exe: Path, desde: float) -> bool:
    """Diz se o executável no disco é mesmo o desta geração.

    O PyInstaller sai com código 0 mesmo quando não consegue substituir o que
    já está lá — é o que acontece com o programa aberto: o Windows tranca as
    bibliotecas do Qt, ele avisa e segue adiante. Sem esta conferência, uma
    geração que não gerou nada era anunciada como pronta, e a loja continuava
    com a versão antiga sem ninguém desconfiar.
    """
    return exe.is_file() and exe.stat().st_mtime >= desde


def gerar(alvo: str) -> int:
    """Empacota um dos programas. Devolve o código de saída do PyInstaller."""
    nome, entrada = ALVOS[alvo]

    construcao = RAIZ / "construcao"
    icone = gerar_icone(construcao, nome)

    comando = [
        # Chamado como módulo do Python atual: o `pyinstaller` do PATH pode ser
        # de outro ambiente, sem o PySide6 que o sistema precisa empacotar.
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        nome,
        "--windowed",  # sem janela de console atrás do aplicativo
        "--onedir",
        "--distpath",
        str(RAIZ / "dist"),
        "--workpath",
        str(construcao / "trabalho"),
        "--specpath",
        str(construcao),
        # O aplicativo do técnico é feito de arquivos avulsos: sem isto o
        # executável subiria o servidor e não teria página para servir.
        "--add-data",
        f"{RAIZ / 'assistec' / 'servidor' / 'web'}{os.pathsep}assistec/servidor/web",
        # A tradução do Qt: sem ela o .exe volta a perguntar "Yes/No".
        "--add-data",
        f"{_traducoes(construcao)}{os.pathsep}traducoes",
        # Módulos do Qt que o sistema não usa só engordariam o pacote.
        "--exclude-module",
        "PySide6.QtQml",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "tkinter",
    ]

    if icone is not None:
        comando += ["--icon", str(icone)]

    comando.append(str(RAIZ / entrada))

    print(f"Gerando {nome} — isso leva alguns minutos.\n")
    comecou = time.time()
    resultado = subprocess.run(comando, cwd=RAIZ)

    if resultado.returncode != 0:
        return resultado.returncode

    pasta = RAIZ / "dist" / nome
    exe = pasta / f"{nome}.exe"

    if not foi_regravado(exe, comecou):
        print(
            f"\n{nome} NÃO foi gerado: o arquivo em {exe} continua sendo o de antes.\n"
            "Quase sempre é o programa aberto — o Windows tranca as bibliotecas do "
            "Qt e o empacotador não consegue substituí-las.\n"
            "Feche o AssisTec (e o Balcão) e rode de novo."
        )
        return 1

    print(f"\nPronto: {pasta}")
    print(f"Execute {exe} ou copie a pasta inteira para a loja.")
    return 0


def main(argumentos: list[str] | None = None) -> int:
    escolhidos = list(argumentos if argumentos is not None else sys.argv[1:])

    desconhecidos = [a for a in escolhidos if a not in ALVOS]
    if desconhecidos:
        print(f"Não conheço {', '.join(desconhecidos)}. Use: {', '.join(ALVOS)}.")
        return 1

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller não encontrado. Instale com:\n\n    pip install pyinstaller\n")
        return 1

    try:
        import PySide6  # noqa: F401
    except ImportError:
        # Já aconteceu: o `pyinstaller` do PATH era de outra instalação de
        # Python e o executável saiu com 20 MB, sem o Qt dentro.
        print(
            "Este Python não tem PySide6, então o executável sairia sem o Qt.\n"
            "Gere pelo mesmo Python que executa o sistema:\n\n"
            "    .venv\\Scripts\\python ferramentas\\gerar_executavel.py\n"
        )
        return 1

    for alvo in escolhidos or list(ALVOS):
        codigo = gerar(alvo)
        if codigo != 0:
            return codigo

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
