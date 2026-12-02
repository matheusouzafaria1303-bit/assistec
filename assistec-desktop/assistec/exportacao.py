"""Exportação dos registros para planilha.

Separado da interface de propósito: a gravação é uma operação de dados, e manter
o diálogo de aviso fora daqui deixa a exportação testável e reutilizável.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .formato import data_curta, reais
from .repositorio import Repositorio

CABECALHO_ORDENS = [
    "OS",
    "Cliente",
    "Aparelho",
    "Situação",
    "Entrada",
    "Previsão",
    "Entrega",
    "Mão de obra",
    "Peças",
    "Desconto",
    "Total",
    "Pago",
    "Saldo",
    "Técnico",
]

CABECALHO_PAGAMENTOS = ["Data", "Documento", "Cliente", "Forma", "Parcelas", "Observação", "Valor"]

CABECALHO_VENDAS = [
    "Venda",
    "Data",
    "Cliente",
    "Vendedor",
    "Itens",
    "Total",
    "Custo",
    "Lucro",
    "Situação",
]

CABECALHO_PRODUTOS = [
    "Código",
    "Código de barras",
    "Produto",
    "Tipo",
    "Marca",
    "Categoria",
    "Estoque",
    "Mínimo",
    "Custo",
    "Venda",
    "Margem %",
    "Ativo",
]


def gravar_csv(destino: str | Path, cabecalho: list[str], linhas: list[list[str]]) -> None:
    """Grava o arquivo no formato que o Excel em português abre sem ajustes:
    separador ponto e vírgula e UTF-8 com marca de ordem de bytes."""
    with open(destino, "w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.writer(arquivo, delimiter=";")
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)


def linhas_de_ordens(repo: Repositorio) -> list[list[str]]:
    return [
        [
            ordem.identificacao,
            ordem.cliente_nome,
            ordem.aparelho_descricao,
            ordem.status.rotulo,
            data_curta(ordem.entrada_em),
            data_curta(ordem.previsao_em),
            data_curta(ordem.entregue_em),
            reais(ordem.valor_servico),
            reais(ordem.total_itens),
            reais(ordem.desconto),
            reais(ordem.total),
            reais(ordem.pago),
            reais(ordem.saldo),
            ordem.tecnico,
        ]
        for ordem in repo.listar_ordens()
    ]


def linhas_de_pagamentos(repo: Repositorio) -> list[list[str]]:
    """Entradas de serviço e de balcão na mesma planilha.

    A coluna "Documento" já vem pronta do repositório — "OS-00007" ou
    "V-00012" —, porque um pagamento de venda não tem número de ordem.
    """
    return [
        [
            data_curta(pagamento["pago_em"]),
            pagamento["documento"],
            pagamento["cliente_nome"],
            pagamento["forma"].rotulo,
            str(pagamento["parcelas"]),
            pagamento["observacao"],
            reais(pagamento["valor"]),
        ]
        for pagamento in repo.listar_pagamentos()
    ]


def linhas_de_vendas(repo: Repositorio) -> list[list[str]]:
    return [
        [
            venda.identificacao,
            data_curta(venda.concluida_em or venda.criado_em),
            venda.cliente_nome,
            venda.vendedor,
            str(venda.quantidade_de_itens),
            reais(venda.total),
            reais(venda.custo),
            reais(venda.lucro),
            venda.status.rotulo,
        ]
        for venda in repo.listar_vendas()
    ]


def linhas_de_produtos(repo: Repositorio) -> list[list[str]]:
    return [
        [
            produto.codigo,
            produto.codigo_barras,
            produto.nome,
            produto.tipo.rotulo,
            produto.marca,
            produto.categoria,
            str(produto.quantidade),
            str(produto.estoque_minimo),
            reais(produto.custo),
            reais(produto.preco),
            str(produto.margem_percentual).replace(".", ","),
            "sim" if produto.ativo else "não",
        ]
        for produto in repo.listar_produtos()
    ]
