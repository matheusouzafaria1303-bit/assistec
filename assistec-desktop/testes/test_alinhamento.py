"""Toda linha horizontal termina na mesma base.

Um campo com rótulo é mais alto que um botão ou uma busca: no alinhamento
padrão do Qt o mais baixo é centralizado e sobe, ficando acima da caixa do
vizinho. Foi o que apareceu no cabeçalho do Balcão, no filtro das Compras e na
porta do aplicativo do técnico — três vezes o mesmo engano.

A conferência é geométrica de propósito: ela olha onde os controles caíram na
tela, e não como o código foi escrito.
"""

from __future__ import annotations

import unittest

from PySide6.QtCore import QByteArray
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from assistec.ui.janela import TELAS
from testes.test_interface import BaseInterface

#: Os controles cuja base o olho compara numa linha.
CONTROLES = (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPushButton)

#: Um pixel de diferença ninguém vê; três, sim.
FOLGA = 2


def _controle(alvo: QWidget | None) -> QWidget | None:
    """O controle que representa um item da linha.

    Direto quando o item já é um controle; descendo um nível quando é o
    invólucro de ``campo_com_rotulo``, que põe o rótulo sobre o campo.
    """
    if alvo is None:
        return None
    if isinstance(alvo, CONTROLES):
        return alvo

    interno = alvo.layout()
    if isinstance(interno, QVBoxLayout):
        for indice in range(interno.count()):
            filho = interno.itemAt(indice).widget()
            if isinstance(filho, CONTROLES):
                return filho
    return None


def _linhas(raiz: QWidget) -> list[list[QWidget]]:
    """Os controles de cada linha horizontal da tela, na ordem em que aparecem."""
    encontradas: list[list[QWidget]] = []

    for camada in raiz.findChildren(QHBoxLayout):
        controles = []
        for indice in range(camada.count()):
            alvo = _controle(camada.itemAt(indice).widget())
            if alvo is not None and alvo.isVisible() and alvo.height() > 0:
                controles.append(alvo)

        if len(controles) > 1:
            encontradas.append(controles)

    return encontradas


def _base(alvo: QWidget, referencia: QWidget) -> int:
    return alvo.mapTo(referencia, alvo.rect().bottomLeft()).y()


def _descrever(alvo: QWidget) -> str:
    texto = alvo.text() if isinstance(alvo, QPushButton | QLineEdit) else ""
    return f"{type(alvo).__name__} {texto or alvo.objectName()}".strip()


class TestLinhasAlinhadas(BaseInterface):
    def test_nenhuma_linha_das_telas_esta_torta(self) -> None:
        for chave, nome in TELAS:
            self.janela.ir_para(chave)
            self.processar()
            pagina = self.janela.paginas[chave]

            for controles in _linhas(pagina):
                bases = [_base(c, pagina) for c in controles]
                if max(bases) - min(bases) <= FOLGA:
                    continue

                detalhe = "\n".join(
                    f"        base {base}  {_descrever(c)}"
                    for base, c in sorted(zip(bases, controles, strict=True), key=lambda p: p[0])
                )
                self.fail(f"{nome}: controles em bases diferentes\n{detalhe}")

    def test_nenhuma_linha_dos_dialogos_esta_torta(self) -> None:
        from assistec.ui.dialogos import DialogoCliente, DialogoProduto
        from assistec.ui.dialogos_contrato import DialogoContrato, DialogoModeloContrato
        from assistec.ui.dialogos_equipe import DialogoPessoa
        from assistec.ui.dialogos_orcamento import DialogoItemDeOrcamento, DialogoOrcamento
        from assistec.ui.nova_os import DialogoNovaOS

        dialogos = [
            ("cliente", DialogoCliente(None, self.repo)),
            ("produto", DialogoProduto(None, self.repo)),
            ("pessoa", DialogoPessoa(None, self.repo)),
            ("orçamento", DialogoOrcamento(None, self.repo)),
            ("linha do orçamento", DialogoItemDeOrcamento(None, self.repo)),
            ("contrato", DialogoContrato(None, self.repo, self.janela.loja)),
            ("modelo de contrato", DialogoModeloContrato(None, self.repo)),
            ("nova OS", DialogoNovaOS(None, self.repo, self.janela.loja)),
        ]

        for nome, dialogo in dialogos:
            self.sem_pai(dialogo)
            for controles in _linhas(dialogo):
                bases = [_base(c, dialogo) for c in controles]
                with self.subTest(dialogo=nome):
                    self.assertLessEqual(
                        max(bases) - min(bases),
                        FOLGA,
                        f"{nome}: " + ", ".join(map(_descrever, controles)),
                    )

    def test_todo_campo_de_formulario_tem_a_mesma_altura(self) -> None:
        """Campo com setas reservava espaço para elas e ficava mais alto."""
        alturas = {}
        for classe in (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit):
            alvo = classe()
            alvo.show()
            self.processar()
            alturas[classe.__name__] = alvo.sizeHint().height()
            alvo.close()

        self.assertEqual(len(set(alturas.values())), 1, alturas)

    def test_a_varredura_enxerga_um_desalinhamento(self) -> None:
        """Guarda o próprio teste: uma linha torta de verdade tem que aparecer."""
        from assistec.ui.widgets import botao, campo_busca, campo_com_rotulo

        caixa = QWidget()
        linha = QHBoxLayout(caixa)
        linha.addWidget(campo_com_rotulo("Com rótulo", campo_busca("x")))
        linha.addWidget(botao("Sem rótulo"))
        caixa.resize(400, 80)
        self.sem_pai(caixa)

        controles = _linhas(caixa)
        self.assertEqual(len(controles), 1)
        bases = [_base(c, caixa) for c in controles[0]]
        self.assertGreater(max(bases) - min(bases), FOLGA)

    def test_a_linha_alinhada_conserta(self) -> None:
        from assistec.ui.widgets import alinhar_pela_base, botao, campo_busca, campo_com_rotulo

        caixa = QWidget()
        linha = QHBoxLayout(caixa)
        linha.addWidget(campo_com_rotulo("Com rótulo", campo_busca("x")))
        linha.addWidget(botao("Sem rótulo"))
        alinhar_pela_base(linha)
        caixa.resize(400, 80)
        self.sem_pai(caixa)

        bases = [_base(c, caixa) for c in _linhas(caixa)[0]]
        self.assertLessEqual(max(bases) - min(bases), FOLGA)


class TestIconesDistintos(BaseInterface):
    """Dois ícones iguais mandam o operador para a tela errada.

    Aconteceu: o sol do "Modo claro" era a engrenagem das Configurações com
    dois décimos de diferença no raio — dois desenhos idênticos, um embaixo do
    outro no menu.
    """

    def test_nenhum_icone_e_igual_a_outro(self) -> None:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtWidgets import QApplication

        from assistec.ui import icones

        _ = QApplication.instance()
        desenhados: dict[bytes, str] = {}

        for nome in sorted(icones._DESENHOS):
            mapa = icones.obter(nome, "#ffffff", 32).pixmap(32, 32)

            dados = QByteArray()
            buffer = QBuffer(dados)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            mapa.save(buffer, "PNG")
            buffer.close()

            impressao = bytes(dados)
            # assertNotIn despejaria o dicionário inteiro na falha; o que
            # interessa é só qual par de ícones ficou igual.
            if impressao in desenhados:
                self.fail(f"“{nome}” tem o mesmo desenho de “{desenhados[impressao]}”")
            desenhados[impressao] = nome

    def test_toda_tela_do_menu_tem_icone(self) -> None:
        from assistec.ui import icones
        from assistec.ui.janela import TELAS

        for chave, nome in TELAS:
            with self.subTest(tela=nome):
                self.assertFalse(icones.obter(chave).isNull(), f"{nome} está sem ícone")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
