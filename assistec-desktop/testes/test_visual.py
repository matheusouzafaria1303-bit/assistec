"""O tema alcança todas as telas, e todas cabem em qualquer monitor.

Duas famílias de defeito reais estão presas aqui.

A primeira: tabela de cor guardada em constante de módulo. Ela é lida uma vez,
no arranque, e congela a paleta daquele instante — depois de trocar para o tema
escuro, as etiquetas de situação continuavam com o fundo claro em cinco telas.
A conferência troca o tema e procura, em cada tela, qualquer cor que só exista
na paleta do outro.

A segunda: página mais larga que a janela. As Configurações rolavam para o lado
em qualquer monitor abaixo de 1400 px, e num monitor de 1024 o próprio mínimo
da janela não cabia na tela. A conferência abre as vinte telas em cada tamanho
de monitor que a loja pode ter.
"""

from __future__ import annotations

import unittest

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from assistec.ui import tema
from assistec.ui.janela import TELAS
from assistec.ui.widgets import Metrica
from testes.test_interface import BaseInterface

#: Resolução de cada monitor e a altura que sobra para a janela depois da
#: barra de tarefas do Windows. O de 1024x768 é o piso: é o monitor mais
#: modesto que ainda aparece em balcão de loja.
MONITORES = [
    ("1024x768", 1024, 720),
    ("1280x720", 1280, 672),
    ("1280x1024", 1280, 976),
    ("1366x768", 1366, 720),
    ("1440x900", 1440, 852),
    ("1600x900", 1600, 852),
    ("1920x1080", 1920, 1032),
    ("2560x1440", 2560, 1392),
    ("3840x2160", 3840, 2112),
]


def _cores_exclusivas(paleta: str) -> dict[str, str]:
    """As cores que existem numa paleta e não na outra, por valor."""
    outra = "escuro" if paleta == "claro" else "claro"
    return {
        valor.lower(): nome
        for nome, valor in tema.PALETAS[paleta].items()
        if valor.lower() != tema.PALETAS[outra][nome].lower()
    }


class TestTemaAlcancaTodasAsTelas(BaseInterface):
    def _sobras(self, paleta_antiga: str) -> list[str]:
        """Widgets que ainda pintam com cor da paleta anterior."""
        proibidas = _cores_exclusivas(paleta_antiga)

        sobras = []
        for chave, _ in TELAS:
            self.janela.ir_para(chave)
            self.processar()
            # Sem isto, os widgets da atualização anterior ainda estão vivos à
            # espera da destruição e apareceriam como sobra.
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

            for filho in self.janela.paginas[chave].findChildren(QWidget):
                folha = filho.styleSheet().lower()
                for valor, nome in proibidas.items():
                    if valor in folha:
                        sobras.append(f"{chave}: {type(filho).__name__} com {nome}")
        return sorted(set(sobras))

    def test_nenhuma_tela_guarda_cor_do_tema_anterior(self) -> None:
        try:
            # Passa por todas uma vez para que tudo seja montado no claro.
            for chave, _ in TELAS:
                self.janela.ir_para(chave)
                self.processar()

            self.janela.trocar_tema("escuro")
            self.processar()
            sobras = self._sobras("claro")
            self.assertEqual(sobras, [], "cores do tema claro no escuro:\n" + "\n".join(sobras))

            self.janela.trocar_tema("claro")
            self.processar()
            sobras = self._sobras("escuro")
            self.assertEqual(sobras, [], "cores do tema escuro no claro:\n" + "\n".join(sobras))
        finally:
            # A paleta é do módulo: deixá-la trocada contaminaria os testes
            # seguintes, que esperam o tema de fábrica.
            self.janela.trocar_tema(tema.PADRAO)
            self.processar()


class TestLadrilhosSeguemOTema(BaseInterface):
    def _ladrilhos_fora_do_tema(self) -> list[str]:
        fora = []
        for chave, _ in TELAS:
            self.janela.ir_para(chave)
            self.processar()

            for ladrilho in self.janela.paginas[chave].findChildren(Metrica):
                folha = ladrilho.styleSheet()
                topo = getattr(tema, Metrica.MATIZES[ladrilho.matiz])
                if topo not in folha or tema.METRICA_BASE not in folha:
                    fora.append(f"{chave}: {ladrilho.matiz}")
        return fora

    def test_o_degrade_acompanha_a_troca_de_tema(self) -> None:
        try:
            self.janela.trocar_tema("escuro")
            self.processar()
            self.assertEqual(self._ladrilhos_fora_do_tema(), [], "no tema escuro")

            self.janela.trocar_tema("claro")
            self.processar()
            self.assertEqual(self._ladrilhos_fora_do_tema(), [], "de volta ao claro")
        finally:
            self.janela.trocar_tema(tema.PADRAO)
            self.processar()


class TestCabeEmQualquerMonitor(BaseInterface):
    def test_nenhuma_tela_rola_para_o_lado(self) -> None:
        problemas = []

        for nome, largura, altura in MONITORES:
            self.janela.resize(largura, altura)
            self.processar()

            if (self.janela.width(), self.janela.height()) != (largura, altura):
                problemas.append(
                    f"{nome}: a janela não cabe — mínimo "
                    f"{self.janela.minimumWidth()}x{self.janela.minimumHeight()}"
                )
                continue

            for chave, _ in TELAS:
                self.janela.ir_para(chave)
                self.processar()

                for area in self.janela.paginas[chave].findChildren(QScrollArea):
                    if area.widget() is None:
                        continue
                    if not area.horizontalScrollBar().isVisible():
                        continue
                    falta = area.widget().minimumSizeHint().width() - area.viewport().width()
                    problemas.append(f"{nome}: {chave} rola para o lado (faltam {falta} px)")

        self.assertEqual(
            sorted(set(problemas)),
            [],
            "Telas que não cabem no monitor:\n" + "\n".join(sorted(set(problemas))),
        )


if __name__ == "__main__":
    unittest.main()
