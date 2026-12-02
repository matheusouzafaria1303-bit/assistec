"""Etiquetas de prateleira com código de barras.

O código é desenhado aqui mesmo, com o pincel do Qt: uma biblioteca externa só
para isto obrigaria a loja a instalar mais coisa, e o padrão Code 128 cabe em
meia página de tabela.

O que sai é uma folha A4 com várias etiquetas, pronta para papel adesivo comum.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from ..dominio import Produto
from ..formato import reais

# --------------------------------------------------------------- Code 128

#: Largura de cada um dos 6 traços/espaços de cada símbolo do Code 128 B.
#: A tabela é o próprio padrão: cada linha diz quantos módulos tem cada barra.
#: Escrita como texto de propósito — a lista de 107 itens caberia em uma linha
#: só e ninguém conseguiria conferir contra a norma.
_PADROES = (  # noqa: SIM905
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232 2331112"
).split()

#: Início do conjunto B (letras e números) e o símbolo de parada.
_INICIO_B = 104
_PARADA = 106

#: Largura de um módulo, em pixels **inteiros**.
#:
#: Precisa ser inteiro: com largura fracionária cada barra cai em uma fração de
#: pixel diferente, o arredondamento engorda umas e afina outras, e o leitor do
#: balcão passa a errar a leitura. Por isso a folha é desenhada no dobro do
#: tamanho de uma A4 a 96 dpi e reduzida só na hora de imprimir — assim sobra
#: pixel para cada módulo sem apertar o desenho.
MODULO = 2
ALTURA_BARRAS = 84

#: A4 a 96 dpi, no dobro: 794x1123 vira 1588x2246.
ESCALA = 2
LARGURA_FOLHA = 794 * ESCALA
ALTURA_FOLHA = 1123 * ESCALA
MARGEM = 28 * ESCALA

LARGURA_ETIQUETA = 236 * ESCALA
ALTURA_ETIQUETA = 128 * ESCALA
ESPACO = 11 * ESCALA
COLUNAS = 3


def _simbolos(texto: str) -> list[int]:
    """Converte o texto nos códigos do conjunto B, com o dígito de verificação."""
    valores = [ord(c) - 32 for c in texto if 32 <= ord(c) <= 126]

    soma = _INICIO_B
    for posicao, valor in enumerate(valores, start=1):
        soma += valor * posicao

    return [_INICIO_B, *valores, soma % 103, _PARADA]


def desenhar_codigo(pintor: QPainter, texto: str, x: int, y: int, altura: int) -> int:
    """Desenha o código de barras e devolve a largura ocupada, em pixels.

    Tudo em inteiro e sem suavização: uma barra com meio pixel de borda cinza é
    uma barra que o leitor pode medir errado.
    """
    pintor.save()
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    pintor.setPen(Qt.PenStyle.NoPen)
    pintor.setBrush(QColor("#000000"))

    posicao = int(x)
    for simbolo in _simbolos(texto):
        barra = True
        for largura in _PADROES[simbolo]:
            passo = int(largura) * MODULO
            if barra:
                pintor.drawRect(posicao, int(y), passo, int(altura))
            posicao += passo
            barra = not barra

    pintor.restore()
    return posicao - int(x)


def largura_do_codigo(texto: str) -> int:
    return sum(
        int(modulos) * MODULO for simbolo in _simbolos(texto) for modulos in _PADROES[simbolo]
    )


# ------------------------------------------------------------- a etiqueta


#: Onde o código de barras começa dentro da etiqueta.
TOPO_DAS_BARRAS = 56 * ESCALA


def desenhar_etiqueta(pintor: QPainter, produto: Produto, x: int, y: int) -> None:
    """Uma etiqueta: nome, preço, código de barras e o código legível."""
    pintor.save()
    pintor.translate(int(x), int(y))

    pintor.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pintor.setPen(QColor("#c8ced6"))
    pintor.setBrush(Qt.BrushStyle.NoBrush)
    pintor.drawRoundedRect(QRectF(0, 0, LARGURA_ETIQUETA, ALTURA_ETIQUETA), 4 * ESCALA, 4 * ESCALA)

    pintor.setPen(QColor("#000000"))

    fonte = QFont("Segoe UI", 8 * ESCALA)
    fonte.setWeight(QFont.Weight.DemiBold)
    pintor.setFont(fonte)
    pintor.drawText(
        QRectF(8 * ESCALA, 6 * ESCALA, LARGURA_ETIQUETA - 16 * ESCALA, 26 * ESCALA),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
        produto.descricao_curta,
    )

    preco = QFont("Segoe UI", 13 * ESCALA)
    preco.setWeight(QFont.Weight.Bold)
    pintor.setFont(preco)
    pintor.drawText(
        QRectF(8 * ESCALA, 30 * ESCALA, LARGURA_ETIQUETA - 16 * ESCALA, 22 * ESCALA),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        reais(produto.preco),
    )

    codigo = produto.codigo_barras.strip() or produto.codigo.strip()
    if codigo:
        largura = largura_do_codigo(codigo)
        # A posição do código também é inteira, senão o desenho volta a
        # cair entre pixels.
        inicio = max(6 * ESCALA, (LARGURA_ETIQUETA - largura) // 2)
        desenhar_codigo(pintor, codigo, inicio, TOPO_DAS_BARRAS, ALTURA_BARRAS)

        legivel = QFont("Consolas", 8 * ESCALA)
        pintor.setFont(legivel)
        pintor.drawText(
            QRectF(
                6 * ESCALA,
                TOPO_DAS_BARRAS + ALTURA_BARRAS + 2 * ESCALA,
                LARGURA_ETIQUETA - 12 * ESCALA,
                14 * ESCALA,
            ),
            int(Qt.AlignmentFlag.AlignCenter),
            codigo,
        )

    pintor.restore()


def folha_de_etiquetas(produtos: list[Produto], por_produto: int = 1) -> QImage:
    """Monta a folha A4 com as etiquetas, na ordem em que foram escolhidas."""
    fila = [p for p in produtos for _ in range(max(1, por_produto))]

    linhas = max(1, -(-len(fila) // COLUNAS))
    altura = max(ALTURA_FOLHA, MARGEM * 2 + linhas * (ALTURA_ETIQUETA + ESPACO))

    folha = QImage(LARGURA_FOLHA, altura, QImage.Format.Format_RGB32)
    folha.fill(0xFFFFFFFF)

    pintor = QPainter(folha)

    for indice, produto in enumerate(fila):
        coluna = indice % COLUNAS
        linha = indice // COLUNAS
        desenhar_etiqueta(
            pintor,
            produto,
            MARGEM + coluna * (LARGURA_ETIQUETA + ESPACO),
            MARGEM + linha * (ALTURA_ETIQUETA + ESPACO),
        )

    pintor.end()
    return folha


# ------------------------------------------------------------- catálogo


def html_catalogo(produtos: list[Produto], nome_da_loja: str, telefone: str = "") -> str:
    """Lista de preços para mandar ao cliente, em uma página que imprime bem.

    Sem custo, sem saldo exato: o cliente precisa saber o que tem e por quanto,
    não o quanto a loja pagou.
    """
    por_categoria: dict[str, list[Produto]] = {}
    for produto in produtos:
        por_categoria.setdefault(produto.categoria or "Outros", []).append(produto)

    blocos = []
    for categoria in sorted(por_categoria):
        linhas = "".join(
            f"<tr><td>{escape(p.descricao_curta)}</td>"
            f"<td align='right'><b>{reais(p.preco)}</b></td></tr>"
            for p in sorted(por_categoria[categoria], key=lambda p: p.nome.lower())
        )
        blocos.append(
            f"<h3 style='margin:16px 0 4px 0; font-size:11pt;'>{escape(categoria)}</h3>"
            f"<table width='100%' cellspacing='0' cellpadding='4'>{linhas}</table>"
        )

    contato = f"<p style='color:#54595f;'>{escape(telefone)}</p>" if telefone else ""

    return f"""
    <html><body style="font-family:'Segoe UI', Arial, sans-serif; font-size:10pt;">
    <h1 style="font-size:16pt; margin:0;">{escape(nome_da_loja)}</h1>
    <p style="color:#54595f; margin:2px 0 0 0;">Catálogo de produtos e preços</p>
    {contato}
    <hr style="border:0; border-top:1px solid #dfe3e8;">
    {"".join(blocos)}
    <p style="color:#54595f; font-size:8pt; margin-top:18px;">
      Preços sujeitos a alteração e à disponibilidade em estoque.
    </p>
    </body></html>
    """
