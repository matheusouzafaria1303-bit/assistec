"""Idioma da interface.

Duas camadas de texto convivem no sistema:

* o que **o Qt escreve sozinho** — "Sim/Não" das caixas de pergunta, o
  calendário, o menu de copiar e colar, a barra da pré-visualização de
  impressão. Esse texto vem pronto e troca de idioma com um catálogo;
* o que **o sistema escreve** — rótulos, avisos, títulos de tela. Esse está
  escrito em português no próprio código.

Trocar o idioma aqui troca a primeira camada e o formato de números e datas.
A segunda camada continua em português enquanto não houver uma tradução dela;
:data:`IDIOMAS` diz, para cada idioma, se o sistema já está traduzido.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True, slots=True)
class Idioma:
    codigo: str
    nome: str
    #: Catálogos do Qt, em ordem de tentativa. O `qtbase` traz os diálogos e os
    #: controles; o `qt` é o guarda-chuva que alguns empacotamentos usam.
    catalogos: tuple[str, ...]
    #: Se o texto escrito pelo próprio sistema já existe neste idioma.
    sistema_traduzido: bool


#: Os idiomas que o sistema oferece.
#:
#: O inglês troca o que o Qt escreve e o formato de números e datas; os textos
#: do próprio sistema seguem em português até que exista a tradução deles.
IDIOMAS: tuple[Idioma, ...] = (
    Idioma("pt_BR", "Português (Brasil)", ("qtbase_pt_BR", "qt_pt_BR"), True),
    Idioma("en", "English", ("qtbase_en", "qt_en"), False),
)

PADRAO = IDIOMAS[0]

#: Os tradutores precisam continuar vivos enquanto o aplicativo roda: se forem
#: coletados, o Qt volta ao inglês sem avisar.
_carregados: list[QTranslator] = []


def por_codigo(codigo: str) -> Idioma:
    """O idioma pedido, ou o padrão quando o código não é conhecido."""
    return next((i for i in IDIOMAS if i.codigo == codigo), PADRAO)


def pastas_de_traducao() -> list[Path]:
    """Onde procurar os arquivos .qm, na ordem.

    Dentro do executável o PyInstaller descompacta tudo em uma pasta
    temporária; fora dele, o caminho vem do próprio Qt.
    """
    pastas: list[Path] = []

    empacotado = getattr(sys, "_MEIPASS", "")
    if empacotado:
        pastas.append(Path(empacotado) / "traducoes")

    pastas.append(Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)))
    return [p for p in pastas if p.is_dir()]


def aplicar(aplicativo: QApplication, codigo: str = PADRAO.codigo) -> list[str]:
    """Põe a interface no idioma pedido e devolve os catálogos que entraram.

    Devolver a lista permite conferir: sem nenhum catálogo o Qt volta ao inglês,
    e é melhor saber disso por um teste do que pelo balcão.
    """
    idioma = por_codigo(codigo)

    # O formato de número e data acompanha o idioma: um computador em inglês
    # mostraria "1,500.00" na tela e "R$ 1.500,00" no papel.
    QLocale.setDefault(QLocale(idioma.codigo))

    for tradutor in _carregados:
        aplicativo.removeTranslator(tradutor)
    _carregados.clear()

    pastas = pastas_de_traducao()
    entraram: list[str] = []

    for catalogo in idioma.catalogos:
        for pasta in pastas:
            tradutor = QTranslator()
            if not tradutor.load(catalogo, str(pasta)):
                continue
            if aplicativo.installTranslator(tradutor):
                _carregados.append(tradutor)
                entraram.append(catalogo)
            break

    return entraram
