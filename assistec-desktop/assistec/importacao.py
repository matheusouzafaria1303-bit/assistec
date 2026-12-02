"""Importação de produtos a partir de uma planilha.

Serve para dois momentos: trazer o cadastro de um sistema antigo e receber a
lista de preços do fornecedor sem redigitar item por item.

A leitura nunca grava direto. Primeiro devolve o que entendeu, linha a linha,
com o motivo de cada recusa — quem confere é a pessoa, olhando a prévia.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

from .dominio import Produto, TipoProduto
from .formato import centavos, normalizar
from .repositorio import Repositorio

#: Nomes de coluna aceitos para cada campo. A planilha de cada loja vem com um
#: cabeçalho diferente; exigir um formato só faria a importação não servir.
COLUNAS: dict[str, tuple[str, ...]] = {
    "codigo": ("codigo", "cod", "codigo interno", "sku", "referencia", "ref"),
    "codigo_barras": ("codigo de barras", "codigo barras", "barras", "ean", "gtin"),
    "nome": ("nome", "produto", "descricao", "item", "titulo"),
    "marca": ("marca", "fabricante"),
    "categoria": ("categoria", "grupo", "familia", "tipo de produto", "secao"),
    "tipo": ("tipo",),
    "quantidade": ("quantidade", "qtd", "qtde", "estoque", "saldo"),
    "estoque_minimo": ("estoque minimo", "minimo", "min", "estoque min"),
    "custo": ("custo", "preco de custo", "custo unitario", "valor de custo"),
    "preco": ("preco", "preco de venda", "venda", "valor", "preco venda"),
    "fornecedor": ("fornecedor",),
    "localizacao": ("localizacao", "local", "prateleira", "gaveta"),
    "garantia_dias": ("garantia", "garantia dias", "garantia em dias"),
}

#: Como o texto da planilha vira o tipo do produto.
TIPOS: dict[str, TipoProduto] = {
    "peca": TipoProduto.PECA,
    "pecas": TipoProduto.PECA,
    "acessorio": TipoProduto.ACESSORIO,
    "acessorios": TipoProduto.ACESSORIO,
    "aparelho": TipoProduto.APARELHO,
    "aparelhos": TipoProduto.APARELHO,
    "celular": TipoProduto.APARELHO,
    "smartphone": TipoProduto.APARELHO,
    "servico": TipoProduto.SERVICO,
    "servicos": TipoProduto.SERVICO,
    "mao de obra": TipoProduto.SERVICO,
}


@dataclass(slots=True)
class LinhaLida:
    """O que a leitura entendeu de uma linha da planilha."""

    numero: int = 0
    produto: Produto | None = None
    #: Produto já cadastrado com o mesmo código, se houver.
    existente: Produto | None = None
    problema: str = ""

    @property
    def aproveitavel(self) -> bool:
        return self.produto is not None and not self.problema

    @property
    def atualiza(self) -> bool:
        return self.aproveitavel and self.existente is not None


@dataclass(slots=True)
class Leitura:
    """O resultado de ler a planilha inteira, antes de gravar nada."""

    linhas: list[LinhaLida] = field(default_factory=list)
    colunas_reconhecidas: dict[str, str] = field(default_factory=dict)
    colunas_ignoradas: list[str] = field(default_factory=list)
    erro: str = ""

    @property
    def novos(self) -> list[LinhaLida]:
        return [linha for linha in self.linhas if linha.aproveitavel and not linha.atualiza]

    @property
    def atualizados(self) -> list[LinhaLida]:
        return [linha for linha in self.linhas if linha.atualiza]

    @property
    def recusados(self) -> list[LinhaLida]:
        return [linha for linha in self.linhas if linha.problema]


def _numero(bruto: str) -> float:
    """Aceita "1.234,56", "1234.56" e "R$ 89,90" — é o que sai das planilhas."""
    limpo = bruto.strip().replace("R$", "").replace(" ", "")
    if not limpo:
        return 0.0

    if "," in limpo:
        # Formato brasileiro: o ponto é separador de milhar.
        limpo = limpo.replace(".", "").replace(",", ".")

    try:
        return float(limpo)
    except ValueError:
        return 0.0


def _inteiro(bruto: str) -> int:
    return int(_numero(bruto))


def _mapear(cabecalho: list[str]) -> tuple[dict[str, str], list[str]]:
    """Descobre qual coluna da planilha corresponde a cada campo."""
    reconhecidas: dict[str, str] = {}
    ignoradas: list[str] = []

    for coluna in cabecalho:
        chave = normalizar(coluna)
        for campo, aceitos in COLUNAS.items():
            if campo in reconhecidas:
                continue
            if chave in aceitos:
                reconhecidas[campo] = coluna
                break
        else:
            if coluna.strip():
                ignoradas.append(coluna)

    return reconhecidas, ignoradas


def _separador(amostra: str) -> str:
    """Ponto e vírgula é o do Excel em português; vírgula, o do resto."""
    try:
        return csv.Sniffer().sniff(amostra, delimiters=";,\t").delimiter
    except csv.Error:
        return ";" if amostra.count(";") >= amostra.count(",") else ","


def ler(caminho: str | Path, repo: Repositorio) -> Leitura:
    """Lê a planilha e diz o que faria, sem gravar nada."""
    try:
        # utf-8-sig come a marca de ordem que o Excel escreve; latin-1 é o
        # que sobra de planilha antiga.
        bruto = Path(caminho).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        bruto = Path(caminho).read_text(encoding="latin-1")
    except OSError as erro:
        return Leitura(erro=f"Não foi possível abrir o arquivo.\n{erro}")

    if not bruto.strip():
        return Leitura(erro="A planilha está vazia.")

    separador = _separador(bruto[:2048])
    leitor = csv.DictReader(io.StringIO(bruto), delimiter=separador)

    if not leitor.fieldnames:
        return Leitura(erro="A planilha não tem cabeçalho.")

    reconhecidas, ignoradas = _mapear(list(leitor.fieldnames))

    if "nome" not in reconhecidas:
        return Leitura(
            erro=(
                "A planilha precisa de uma coluna com o nome do produto.\n\n"
                "Colunas encontradas: " + ", ".join(leitor.fieldnames)
            )
        )

    leitura = Leitura(colunas_reconhecidas=reconhecidas, colunas_ignoradas=ignoradas)
    por_codigo = {p.codigo.strip().upper(): p for p in repo.listar_produtos()}
    vistos: set[str] = set()

    def valor_de(linha: dict, nome: str) -> str:
        coluna = reconhecidas.get(nome)
        return (linha.get(coluna) or "").strip() if coluna else ""

    for numero, bruta in enumerate(leitor, start=2):  # a linha 1 é o cabeçalho

        def campo(nome: str, linha: dict = bruta) -> str:
            return valor_de(linha, nome)

        nome = campo("nome")
        if not nome:
            # Linha em branco no fim da planilha é comum; não é erro a relatar.
            if not any((valor or "").strip() for valor in bruta.values()):
                continue
            leitura.linhas.append(LinhaLida(numero=numero, problema="Sem nome do produto."))
            continue

        codigo = campo("codigo").upper() or _codigo_automatico(nome, vistos)
        if codigo in vistos:
            leitura.linhas.append(
                LinhaLida(numero=numero, problema=f"Código {codigo} repetido na planilha.")
            )
            continue
        vistos.add(codigo)

        preco = centavos(_numero(campo("preco")))
        custo = centavos(_numero(campo("custo")))
        if preco and custo > preco:
            leitura.linhas.append(
                LinhaLida(
                    numero=numero,
                    problema=f"Custo maior que o preço de venda ({nome}).",
                )
            )
            continue

        existente = por_codigo.get(codigo)
        produto = Produto(
            id=existente.id if existente else None,
            codigo=codigo,
            codigo_barras=campo("codigo_barras"),
            nome=nome,
            marca=campo("marca"),
            categoria=campo("categoria"),
            tipo=TIPOS.get(normalizar(campo("tipo")), TipoProduto.ACESSORIO),
            quantidade=_inteiro(campo("quantidade")),
            estoque_minimo=_inteiro(campo("estoque_minimo")),
            custo=custo,
            preco=preco,
            fornecedor=campo("fornecedor"),
            localizacao=campo("localizacao"),
            garantia_dias=_inteiro(campo("garantia_dias")),
        )

        leitura.linhas.append(LinhaLida(numero=numero, produto=produto, existente=existente))

    if not leitura.linhas:
        leitura.erro = "A planilha tem cabeçalho, mas nenhuma linha de produto."

    return leitura


def _codigo_automatico(nome: str, usados: set[str]) -> str:
    """Planilha sem coluna de código: gera um a partir do nome."""
    base = "".join(c for c in normalizar(nome).upper() if c.isalnum())[:10] or "ITEM"
    codigo = base
    sufixo = 2
    while codigo in usados:
        codigo = f"{base}-{sufixo}"
        sufixo += 1
    return codigo


def gravar(leitura: Leitura, repo: Repositorio, atualizar_existentes: bool = True) -> dict:
    """Grava o que a leitura aprovou e devolve o que foi feito.

    O saldo de um produto que já existe **não** é sobrescrito: quem manda no
    estoque é a movimentação, e uma planilha desatualizada apagaria a contagem
    real da prateleira. Para acertar saldo existe o ajuste de inventário.
    """
    criados = 0
    atualizados = 0

    for linha in leitura.linhas:
        if not linha.aproveitavel:
            continue

        if linha.existente is None:
            repo.salvar_produto(linha.produto)
            criados += 1
            continue

        if not atualizar_existentes:
            continue

        produto = linha.produto
        produto.quantidade = linha.existente.quantidade
        # O que a planilha não trouxe fica como estava.
        for campo in ("codigo_barras", "marca", "categoria", "fornecedor", "localizacao"):
            if not getattr(produto, campo):
                setattr(produto, campo, getattr(linha.existente, campo))
        if not produto.preco:
            produto.preco = linha.existente.preco
        if not produto.custo:
            produto.custo = linha.existente.custo

        repo.salvar_produto(produto)
        atualizados += 1

    return {
        "criados": criados,
        "atualizados": atualizados,
        "recusados": len(leitura.recusados),
    }


def modelo_csv() -> tuple[list[str], list[list[str]]]:
    """Cabeçalho e uma linha de exemplo, para a loja saber o formato."""
    cabecalho = [
        "Código",
        "Código de barras",
        "Nome",
        "Marca",
        "Categoria",
        "Tipo",
        "Quantidade",
        "Estoque mínimo",
        "Custo",
        "Preço",
        "Fornecedor",
        "Localização",
        "Garantia",
    ]
    exemplo = [
        [
            "CAP-S22",
            "7891234500011",
            "Capa antichoque Galaxy S22",
            "Spigen",
            "Capas",
            "Acessório",
            "24",
            "6",
            "18,00",
            "59,00",
            "Acessórios Prime",
            "Expositor 1",
            "90",
        ]
    ]
    return cabecalho, exemplo
