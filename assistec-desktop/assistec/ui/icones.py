"""Ícones desenhados em código.

Evita depender de arquivos de imagem: o executável final não precisa carregar
nenhum recurso externo, e os traços acompanham a cor que a tela pedir.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

LADO = 20


def _icone(desenho: Callable[[QPainter], None], cor: str, lado: int = LADO) -> QIcon:
    mapa = QPixmap(lado, lado)
    mapa.fill(Qt.GlobalColor.transparent)

    pintor = QPainter(mapa)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)

    caneta = QPen(QColor(cor))
    caneta.setWidthF(1.6)
    caneta.setCapStyle(Qt.PenCapStyle.RoundCap)
    caneta.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pintor.setPen(caneta)
    pintor.setBrush(Qt.BrushStyle.NoBrush)

    desenho(pintor)
    pintor.end()

    return QIcon(mapa)


def _painel(p: QPainter) -> None:
    """Quatro blocos, como um quadro de indicadores."""
    p.drawRoundedRect(QRectF(3, 3, 6, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(11, 3, 6, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(3, 11, 6, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(11, 11, 6, 6), 1.5, 1.5)


def _ordens(p: QPainter) -> None:
    """Folha de ordem de serviço com linhas escritas."""
    p.drawRoundedRect(QRectF(4, 2.5, 12, 15), 2, 2)
    p.drawLine(QPointF(7, 7), QPointF(13, 7))
    p.drawLine(QPointF(7, 10), QPointF(13, 10))
    p.drawLine(QPointF(7, 13), QPointF(11, 13))


def _notas(p: QPainter) -> None:
    """Documento com o canto dobrado — a nota que sai impressa."""
    p.drawLine(QPointF(4, 3), QPointF(12, 3))
    p.drawLine(QPointF(4, 3), QPointF(4, 17))
    p.drawLine(QPointF(4, 17), QPointF(16, 17))
    p.drawLine(QPointF(16, 17), QPointF(16, 7))
    p.drawLine(QPointF(12, 3), QPointF(16, 7))
    p.drawLine(QPointF(12, 3), QPointF(12, 7))
    p.drawLine(QPointF(12, 7), QPointF(16, 7))
    p.drawLine(QPointF(6.5, 10), QPointF(13.5, 10))
    p.drawLine(QPointF(6.5, 13.5), QPointF(11, 13.5))


def _contratos(p: QPainter) -> None:
    """Folha com o traço de uma assinatura embaixo."""
    p.drawRoundedRect(QRectF(4, 2.5, 12, 15), 2, 2)
    p.drawLine(QPointF(6.8, 6.5), QPointF(13.2, 6.5))
    p.drawLine(QPointF(6.8, 9), QPointF(13.2, 9))
    p.drawArc(QRectF(6.5, 11.5, 4, 3.4), 200 * 16, 250 * 16)
    p.drawArc(QRectF(9.5, 11.5, 4, 3.4), 200 * 16, 250 * 16)


def _licenca(p: QPainter) -> None:
    """Um selo redondo com a fita embaixo — o carimbo de quem autorizou."""
    p.drawEllipse(QRectF(4.5, 2.5, 11, 11))
    p.drawLine(QPointF(7.5, 8), QPointF(9.2, 9.8))
    p.drawLine(QPointF(9.2, 9.8), QPointF(12.5, 5.8))
    p.drawLine(QPointF(7, 13.4), QPointF(6, 17.5))
    p.drawLine(QPointF(6, 17.5), QPointF(10, 15.8))
    p.drawLine(QPointF(10, 15.8), QPointF(14, 17.5))
    p.drawLine(QPointF(14, 17.5), QPointF(13, 13.4))


def _orcamentos(p: QPainter) -> None:
    """Folha de proposta com um visto de aprovação no canto."""
    p.drawRoundedRect(QRectF(3, 2.5, 11.5, 15), 2, 2)
    p.drawLine(QPointF(5.8, 6.5), QPointF(11.7, 6.5))
    p.drawLine(QPointF(5.8, 9.5), QPointF(11.7, 9.5))
    p.drawLine(QPointF(5.8, 12.5), QPointF(9.5, 12.5))
    p.drawLine(QPointF(12.5, 14.5), QPointF(14.5, 16.5))
    p.drawLine(QPointF(14.5, 16.5), QPointF(18, 11.5))


def _clientes(p: QPainter) -> None:
    """Cabeça e ombros."""
    p.drawEllipse(QPointF(10, 7), 3.2, 3.2)
    caminho = QRectF(3.5, 11.5, 13, 11)
    p.drawArc(caminho, 20 * 16, 140 * 16)


def _estoque(p: QPainter) -> None:
    """Caixa fechada, vista de frente."""
    p.drawRoundedRect(QRectF(3, 5.5, 14, 11.5), 1.8, 1.8)
    p.drawLine(QPointF(3, 9), QPointF(17, 9))
    p.drawLine(QPointF(8, 5.5), QPointF(8, 9))
    p.drawLine(QPointF(12, 5.5), QPointF(12, 9))


def _financeiro(p: QPainter) -> None:
    """Cédula com a marca no centro."""
    p.drawRoundedRect(QRectF(2.5, 5, 15, 10), 2, 2)
    p.drawEllipse(QPointF(10, 10), 2.4, 2.4)


def _relatorios(p: QPainter) -> None:
    """Barras de um gráfico simples."""
    p.drawLine(QPointF(3.5, 16.5), QPointF(16.5, 16.5))
    p.drawLine(QPointF(6.5, 16.5), QPointF(6.5, 11))
    p.drawLine(QPointF(10, 16.5), QPointF(10, 6.5))
    p.drawLine(QPointF(13.5, 16.5), QPointF(13.5, 9))


def _pdv(p: QPainter) -> None:
    """Etiqueta de preço com o furo do barbante: o produto no balcão."""
    p.drawLine(QPointF(3, 11), QPointF(10.5, 3.5))
    p.drawLine(QPointF(10.5, 3.5), QPointF(16.5, 3.5))
    p.drawLine(QPointF(16.5, 3.5), QPointF(16.5, 9.5))
    p.drawLine(QPointF(16.5, 9.5), QPointF(9, 17))
    p.drawLine(QPointF(9, 17), QPointF(3, 11))
    p.drawEllipse(QPointF(13.4, 6.6), 1.2, 1.2)


def _vendas(p: QPainter) -> None:
    """Sacola de compras."""
    p.drawRoundedRect(QRectF(4, 7, 12, 10.5), 1.8, 1.8)
    p.drawArc(QRectF(7, 3.2, 6, 7.6), 0, 180 * 16)


def _compras(p: QPainter) -> None:
    """Caminhão de entrega, de perfil."""
    p.drawRoundedRect(QRectF(2.5, 6.5, 8.5, 7), 1.2, 1.2)
    p.drawLine(QPointF(11, 9), QPointF(14.5, 9))
    p.drawLine(QPointF(14.5, 9), QPointF(17, 11.5))
    p.drawLine(QPointF(17, 11.5), QPointF(17, 13.5))
    p.drawLine(QPointF(11, 13.5), QPointF(17, 13.5))
    p.drawEllipse(QPointF(6, 15.5), 1.6, 1.6)
    p.drawEllipse(QPointF(14, 15.5), 1.6, 1.6)


def _caixa(p: QPainter) -> None:
    """Gaveta de dinheiro com a fresta e o puxador."""
    p.drawRoundedRect(QRectF(2.5, 6, 15, 9.5), 1.8, 1.8)
    p.drawLine(QPointF(2.5, 10), QPointF(17.5, 10))
    p.drawLine(QPointF(8, 12.6), QPointF(12, 12.6))
    p.drawLine(QPointF(6.5, 6), QPointF(13.5, 6))
    p.drawLine(QPointF(8.5, 3.5), QPointF(11.5, 3.5))


def _equipe(p: QPainter) -> None:
    """Duas pessoas lado a lado: a equipe."""
    p.drawEllipse(QPointF(7.5, 7), 2.6, 2.6)
    p.drawArc(QRectF(2.5, 10.5, 10, 9), 0, 180 * 16)
    p.drawArc(QRectF(11, 3.2, 7, 7.6), 300 * 16, 300 * 16)
    p.drawArc(QRectF(10.5, 10.5, 8, 9), 0, 120 * 16)


def _ferramentas(p: QPainter) -> None:
    """Chave inglesa: as contas de bancada do balcão."""
    p.drawLine(QPointF(4.5, 15.5), QPointF(11.5, 8.5))
    p.drawArc(QRectF(9.5, 2.5, 8, 8), 300 * 16, 300 * 16)
    p.drawEllipse(QPointF(5.2, 14.8), 0.9, 0.9)


def _avaliacao(p: QPainter) -> None:
    """Etiqueta de preço: quanto vale o aparelho do cliente."""
    p.drawRoundedRect(QRectF(2.5, 2.5, 11, 11), 2, 2)
    p.drawEllipse(QPointF(6, 6), 1.2, 1.2)
    p.drawLine(QPointF(9.5, 9.5), QPointF(17, 17))
    p.drawLine(QPointF(13.5, 13.5), QPointF(17, 13.5))
    p.drawLine(QPointF(17, 13.5), QPointF(17, 17))


def _troca(p: QPainter) -> None:
    """Duas setas em sentidos opostos: o usado sai, o novo entra."""
    p.drawLine(QPointF(3.5, 7), QPointF(14, 7))
    p.drawLine(QPointF(11.5, 4.2), QPointF(14.4, 7))
    p.drawLine(QPointF(14.4, 7), QPointF(11.5, 9.8))
    p.drawLine(QPointF(16.5, 13), QPointF(6, 13))
    p.drawLine(QPointF(8.5, 10.2), QPointF(5.6, 13))
    p.drawLine(QPointF(5.6, 13), QPointF(8.5, 15.8))


def _taxa(p: QPainter) -> None:
    """Sinal de porcentagem: o que a maquininha leva."""
    p.drawEllipse(QPointF(6.3, 6.3), 2.4, 2.4)
    p.drawEllipse(QPointF(13.7, 13.7), 2.4, 2.4)
    p.drawLine(QPointF(15, 4.5), QPointF(5, 15.5))


def _imei(p: QPainter) -> None:
    """Código de barras: o número que identifica o aparelho."""
    for x, altura in ((4, 12), (6.5, 8), (8.5, 12), (11.5, 8), (13.5, 12), (16, 9)):
        p.drawLine(QPointF(x, 4), QPointF(x, 4 + altura))


def _etiquetas(p: QPainter) -> None:
    """Folha com etiquetas recortadas."""
    p.drawRoundedRect(QRectF(3, 2.5, 14, 15), 2, 2)
    p.drawLine(QPointF(3, 7.5), QPointF(17, 7.5))
    p.drawLine(QPointF(3, 12.5), QPointF(17, 12.5))
    p.drawLine(QPointF(10, 2.5), QPointF(10, 17.5))


def _tema_escuro(p: QPainter) -> None:
    """Lua: o que se ganha ao clicar."""
    p.drawArc(QRectF(3.5, 3.5, 13, 13), 55 * 16, 250 * 16)
    p.drawArc(QRectF(6.5, 3.5, 13, 13), 130 * 16, 100 * 16)


def _tema_claro(p: QPainter) -> None:
    """Sol: núcleo cheio e raios soltos.

    Cheio de propósito. Um círculo vazado com traços em volta é exatamente o
    desenho da engrenagem das Configurações — os dois ficavam idênticos no
    menu, um embaixo do outro. O que separa um sol de uma engrenagem é o
    miolo sólido e o espaço entre o miolo e os raios.
    """
    p.save()
    p.setBrush(p.pen().color())
    p.drawEllipse(QPointF(10, 10), 3.1, 3.1)
    p.restore()

    for passo in range(8):
        angulo = math.radians(passo * 45)
        cosseno, seno = math.cos(angulo), math.sin(angulo)
        p.drawLine(
            QPointF(10 + cosseno * 5.4, 10 + seno * 5.4),
            QPointF(10 + cosseno * 7.8, 10 + seno * 7.8),
        )


def _config(p: QPainter) -> None:
    """Engrenagem: aro, furo no meio e dentes encostados no aro.

    O furo e os dentes que tocam o aro são o que faz ler como peça mecânica,
    e não como sol.
    """
    p.drawEllipse(QPointF(10, 10), 4.4, 4.4)
    p.drawEllipse(QPointF(10, 10), 1.6, 1.6)

    for passo in range(8):
        angulo = math.radians(passo * 45 + 22.5)
        seno, cosseno = math.sin(angulo), math.cos(angulo)
        p.drawLine(
            QPointF(10 + cosseno * 4.0, 10 + seno * 4.0),
            QPointF(10 + cosseno * 7.2, 10 + seno * 7.2),
        )


def _aplicativo(p: QPainter) -> None:
    """Ícone da janela: chave de fenda sobre um aparelho."""
    p.drawRoundedRect(QRectF(3.5, 2.5, 13, 15), 2.5, 2.5)
    p.drawLine(QPointF(7, 6.5), QPointF(13, 6.5))
    p.drawLine(QPointF(7, 10), QPointF(13, 10))
    p.drawEllipse(QPointF(10, 14), 1.4, 1.4)


_DESENHOS: dict[str, Callable[[QPainter], None]] = {
    "painel": _painel,
    "pdv": _pdv,
    "ordens": _ordens,
    "orcamentos": _orcamentos,
    "contratos": _contratos,
    "licenca": _licenca,
    "notas": _notas,
    "vendas": _vendas,
    "compras": _compras,
    "caixa": _caixa,
    "equipe": _equipe,
    "ferramentas": _ferramentas,
    "ferramenta_avaliacao": _avaliacao,
    "ferramenta_troca": _troca,
    "ferramenta_taxa": _taxa,
    "ferramenta_imei": _imei,
    "ferramenta_etiquetas": _etiquetas,
    "tema_escuro": _tema_escuro,
    "tema_claro": _tema_claro,
    "clientes": _clientes,
    "estoque": _estoque,
    "financeiro": _financeiro,
    "relatorios": _relatorios,
    "config": _config,
    "aplicativo": _aplicativo,
}


def seta(sentido: str, cor: str, lado: int = 12, espessura: float = 1.5) -> QPixmap:
    """Desenha o pequeno chevron das listas e dos campos numéricos.

    Ao estilizar esses campos por folha de estilo, o Qt deixa de desenhar as
    setas nativas: sem estas imagens os botões aparecem em branco e a lista
    suspensa não se distingue de um campo de texto comum.
    """
    mapa = QPixmap(lado, lado)
    mapa.fill(Qt.GlobalColor.transparent)

    pintor = QPainter(mapa)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)

    caneta = QPen(QColor(cor))
    caneta.setWidthF(espessura)
    caneta.setCapStyle(Qt.PenCapStyle.RoundCap)
    caneta.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pintor.setPen(caneta)

    meio = lado / 2
    largura = lado * 0.28
    altura = lado * 0.16

    if sentido == "cima":
        pontos = [
            QPointF(meio - largura, meio + altura),
            QPointF(meio, meio - altura),
            QPointF(meio + largura, meio + altura),
        ]
    else:
        pontos = [
            QPointF(meio - largura, meio - altura),
            QPointF(meio, meio + altura),
            QPointF(meio + largura, meio - altura),
        ]

    pintor.drawPolyline(pontos)
    pintor.end()

    return mapa


def obter(nome: str, cor: str = "#ffffff", lado: int = LADO) -> QIcon:
    desenho = _DESENHOS.get(nome)
    if desenho is None:
        return QIcon()
    return _icone(desenho, cor, lado)


def icone_janela(cor_fundo: str, cor_traco: str = "#ffffff") -> QIcon:
    """Ícone do aplicativo: quadrado da marca com o desenho por cima."""
    icone = QIcon()

    for lado in (16, 32, 64, 256):
        mapa = QPixmap(lado, lado)
        mapa.fill(Qt.GlobalColor.transparent)

        pintor = QPainter(mapa)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)

        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(QColor(cor_fundo))
        raio = lado * 0.2
        pintor.drawRoundedRect(QRectF(0, 0, lado, lado), raio, raio)

        escala = lado / LADO
        pintor.scale(escala, escala)

        caneta = QPen(QColor(cor_traco))
        caneta.setWidthF(1.5)
        caneta.setCapStyle(Qt.PenCapStyle.RoundCap)
        pintor.setPen(caneta)
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        _aplicativo(pintor)

        pintor.end()
        icone.addPixmap(mapa)

    return icone
