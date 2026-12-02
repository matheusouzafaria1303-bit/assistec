"""Testes do tema: as setas dos campos e os estados visuais.

A folha de estilo do Qt tem uma armadilha: ao estilizar um campo, o desenho
nativo dos subcontroles deixa de ser feito. Sem as regras próprias, os botões
de aumentar e diminuir ficam em branco e a lista suspensa some — foi o que
aconteceu na primeira versão.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from assistec.ui import icones, tema
from assistec.ui.widgets import campo_data, campo_dinheiro, campo_inteiro, combo
from testes.test_interface import montar_aplicativo


class TestSetasNaFolhaDeEstilo(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()
        cls.css = tema.folha_de_estilo()

    def test_campos_numericos_desenham_as_duas_setas(self) -> None:
        for subcontrole in ("up-arrow", "down-arrow"):
            with self.subTest(subcontrole=subcontrole):
                regra = re.search(
                    rf"QDoubleSpinBox::{subcontrole}[^{{]*{{[^}}]*image:[^}}]*}}", self.css
                )
                self.assertIsNotNone(regra, f"sem imagem para {subcontrole}")

    def test_lista_suspensa_desenha_a_seta(self) -> None:
        regra = re.search(r"QComboBox::down-arrow[^{]*{[^}]*image:[^}]*}", self.css)
        self.assertIsNotNone(regra, "a lista ficaria igual a um campo de texto")

    def test_botoes_de_aumentar_e_diminuir_tem_posicao(self) -> None:
        for subcontrole, posicao in (("up-button", "top right"), ("down-button", "bottom right")):
            with self.subTest(subcontrole=subcontrole):
                regra = re.search(rf"QDoubleSpinBox::{subcontrole}[^{{]*{{([^}}]*)}}", self.css)
                self.assertIsNotNone(regra)
                self.assertIn(posicao, regra.group(1))

    def test_estado_vem_depois_do_subcontrole(self) -> None:
        """``QSpinBox:disabled::up-arrow`` faz o Qt desenhar uma seta solta no
        meio do campo, além da que fica no botão. A forma correta é
        ``QSpinBox::up-arrow:disabled``."""
        sem_comentarios = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        invertidas = re.findall(r"Q\w+:(?:disabled|off|hover)::[\w-]+", sem_comentarios)
        self.assertEqual(invertidas, [], f"seletores invertidos: {invertidas}")

    def test_arquivos_das_setas_sao_gravados(self) -> None:
        caminhos = tema._gerar_setas()

        self.assertEqual(set(caminhos), {"cima", "baixo", "cima_apagada", "baixo_apagada"})
        for nome, caminho in caminhos.items():
            with self.subTest(seta=nome):
                arquivo = Path(caminho)
                self.assertTrue(arquivo.exists(), f"{nome} não foi gravada")
                self.assertGreater(arquivo.stat().st_size, 0)

    def test_caminho_das_setas_usa_barras_normais(self) -> None:
        # A folha de estilo do Qt não aceita a barra invertida do Windows.
        for caminho in tema._gerar_setas().values():
            self.assertNotIn("\\", caminho)

    def test_campos_bloqueados_mudam_de_fundo(self) -> None:
        regra = re.search(r"QLineEdit:disabled[^{]*{([^}]*)}", self.css)
        self.assertIsNotNone(regra)
        seletor = self.css[regra.start() : regra.start() + regra.group(0).index("{")]

        # Todos os tipos de campo precisam parecer bloqueados, não só os de texto.
        for campo in ("QSpinBox", "QDoubleSpinBox", "QDateEdit", "QComboBox"):
            with self.subTest(campo=campo):
                self.assertIn(f"{campo}:disabled", seletor)


class TestDesenhoDasSetas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    def test_seta_tem_pixels_desenhados(self) -> None:
        for sentido in ("cima", "baixo"):
            with self.subTest(sentido=sentido):
                mapa = icones.seta(sentido, "#000000")
                imagem = mapa.toImage()
                pintados = sum(
                    1
                    for x in range(imagem.width())
                    for y in range(imagem.height())
                    if imagem.pixelColor(x, y).alpha() > 0
                )
                self.assertGreater(pintados, 5, "a seta saiu em branco")

    def test_setas_apontam_para_lados_diferentes(self) -> None:
        def ponta(sentido: str) -> tuple[int, int]:
            """Extremos verticais da coluna central, onde fica a ponta."""
            imagem = icones.seta(sentido, "#000000").toImage()
            meio = imagem.width() // 2
            alturas = [
                y
                for x in (meio - 1, meio, meio + 1)
                for y in range(imagem.height())
                if imagem.pixelColor(x, y).alpha() > 0
            ]
            return min(alturas), max(alturas)

        topo_cima, base_cima = ponta("cima")
        topo_baixo, base_baixo = ponta("baixo")

        # A ponta da seta para cima é o ponto mais alto do desenho; a de baixo,
        # o mais baixo. Nas laterais acontece o contrário.
        self.assertLess(topo_cima, topo_baixo)
        self.assertLess(base_cima, base_baixo)


class TestCamposNaTela(unittest.TestCase):
    """Confere na renderização: as setas aparecem, e só onde devem."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()
        tema.aplicar(cls.aplicativo)

    def _renderizar(self, campo: QWidget, largura: int = 300, altura: int = 60):
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(10, 10, 10, 10)
        camada.addWidget(campo)

        caixa.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        caixa.resize(largura, altura)
        caixa.show()
        self.aplicativo.processEvents()
        return caixa.grab().toImage()

    @staticmethod
    def _tem_desenho(imagem, x1: int, x2: int, y1: int, y2: int) -> bool:
        return any(
            imagem.pixelColor(x, y).lightness() < 170 for x in range(x1, x2) for y in range(y1, y2)
        )

    def test_campo_de_valor_mostra_setas_a_direita(self) -> None:
        imagem = self._renderizar(campo_dinheiro())

        largura = imagem.width()
        # Faixa dos botões, no canto direito do campo.
        self.assertTrue(
            self._tem_desenho(imagem, largura - 34, largura - 12, 14, 46),
            "as setas não apareceram no botão",
        )

    def test_campo_de_valor_nao_tem_seta_solta_no_meio(self) -> None:
        imagem = self._renderizar(campo_dinheiro())

        # O valor fica alinhado à direita, então a metade esquerda do campo
        # está vazia: qualquer desenho ali é uma seta fora de lugar.
        self.assertFalse(
            self._tem_desenho(imagem, 30, 140, 18, 42),
            "há uma seta desenhada fora do botão",
        )

    def test_lista_suspensa_mostra_a_seta(self) -> None:
        imagem = self._renderizar(combo([("Normal", 1), ("Urgente", 2)]))

        largura = imagem.width()
        self.assertTrue(
            self._tem_desenho(imagem, largura - 32, largura - 12, 16, 44),
            "sem a seta, a lista parece um campo de texto",
        )

    def test_campo_de_data_mostra_a_seta(self) -> None:
        imagem = self._renderizar(campo_data())

        largura = imagem.width()
        self.assertTrue(self._tem_desenho(imagem, largura - 32, largura - 12, 16, 44))

    def test_campo_bloqueado_fica_com_fundo_diferente(self) -> None:
        ativo = campo_inteiro()
        bloqueado = campo_inteiro()
        bloqueado.setEnabled(False)

        fundo_ativo = self._renderizar(ativo).pixelColor(150, 30)
        fundo_bloqueado = self._renderizar(bloqueado).pixelColor(150, 30)

        self.assertNotEqual(fundo_ativo.name(), fundo_bloqueado.name())


if __name__ == "__main__":
    unittest.main()
