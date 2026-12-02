"""O que a nota fiscal exige de cada produto — e o que ainda falta.

O AssisTec **não emite** nota: emitir exige certificado digital e conversa com
a SEFAZ do estado. O que ele faz é guardar, conferir e exportar tudo o que o
emissor (ou o contador) precisa receber, para que ninguém descubra que falta o
NCM de um produto na hora em que o cliente está esperando a nota.

As duas notas de uma assistência que também é loja:

* **NF-e / NFC-e** para a mercadoria — peça, acessório, aparelho. O que o
  produto precisa carregar está em :data:`CAMPOS_DA_MERCADORIA`.
* **NFS-e** para o serviço — o conserto. Municipal, com a lista da Lei
  Complementar 116 e, no padrão nacional, o código NBS.

Referência dos campos: manual de orientação da NF-e 4.00, grupo ``prod`` e
grupo ``imposto``; e o padrão nacional da NFS-e.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------- a loja

#: Regime tributário da loja (campo ``CRT`` da NF-e). É ele que decide se o
#: produto leva CSOSN (Simples) ou CST de ICMS (regime normal) — por isso a
#: pergunta é da loja, e não de cada produto.
REGIMES: tuple[tuple[str, str], ...] = (
    ("1", "Simples Nacional"),
    ("2", "Simples Nacional — excesso de sublimite"),
    ("3", "Regime normal (Lucro Presumido ou Real)"),
)


def opcoes(tabela: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
    """Vira a tabela do jeito que o combo da interface espera.

    As tabelas ficam em ``(código, rótulo)`` porque é assim que se lê a
    legislação; o combo pede ``(rótulo, valor)``. Trocar na mão em cada tela
    foi exatamente o engano que fez a unidade ser gravada como
    "UN — unidade" em vez de "UN".
    """
    return [(rotulo, codigo) for codigo, rotulo in tabela]


def usa_csosn(regime: str) -> bool:
    """Simples usa CSOSN; regime normal usa o CST do ICMS."""
    return regime in ("1", "2")


# ---------------------------------------------------------- a mercadoria

#: Origem da mercadoria (``orig``), obrigatória em toda linha da nota.
ORIGENS: tuple[tuple[str, str], ...] = (
    ("0", "0 — Nacional"),
    ("1", "1 — Estrangeira, importação direta"),
    ("2", "2 — Estrangeira, comprada no mercado interno"),
    ("3", "3 — Nacional, com mais de 40% de conteúdo importado"),
    ("4", "4 — Nacional, produção conforme processos básicos"),
    ("5", "5 — Nacional, com até 40% de conteúdo importado"),
    ("6", "6 — Estrangeira, importação direta, sem similar nacional"),
    ("7", "7 — Estrangeira, mercado interno, sem similar nacional"),
    ("8", "8 — Nacional, com mais de 70% de conteúdo importado"),
)

#: Unidade comercial (``uCom``). A nota aceita até seis caracteres; estas são
#: as que aparecem numa loja de celular.
UNIDADES: tuple[tuple[str, str], ...] = (
    ("UN", "UN — unidade"),
    ("PC", "PC — peça"),
    ("CX", "CX — caixa"),
    ("PCT", "PCT — pacote"),
    ("KIT", "KIT — conjunto"),
    ("M", "M — metro"),
    ("KG", "KG — quilograma"),
    ("L", "L — litro"),
    ("SERV", "SERV — serviço"),
)

#: CSOSN — a situação do ICMS de quem está no Simples Nacional.
CSOSN: tuple[tuple[str, str], ...] = (
    ("101", "101 — Tributada com permissão de crédito"),
    ("102", "102 — Tributada sem permissão de crédito"),
    ("103", "103 — Isenção do ICMS para faixa de receita bruta"),
    ("201", "201 — Tributada com permissão de crédito e com ICMS ST"),
    ("202", "202 — Tributada sem permissão de crédito e com ICMS ST"),
    ("203", "203 — Isenção para faixa de receita bruta e com ICMS ST"),
    ("300", "300 — Imune"),
    ("400", "400 — Não tributada"),
    ("500", "500 — ICMS cobrado antes por substituição tributária"),
    ("900", "900 — Outros"),
)

#: CST do ICMS — a mesma pergunta, para quem está no regime normal.
CST_ICMS: tuple[tuple[str, str], ...] = (
    ("00", "00 — Tributada integralmente"),
    ("10", "10 — Tributada e com cobrança por ST"),
    ("20", "20 — Com redução de base de cálculo"),
    ("40", "40 — Isenta"),
    ("41", "41 — Não tributada"),
    ("50", "50 — Com suspensão"),
    ("51", "51 — Com diferimento"),
    ("60", "60 — ICMS cobrado antes por substituição tributária"),
    ("70", "70 — Com redução de base e cobrança por ST"),
    ("90", "90 — Outras"),
)

#: CST de PIS e COFINS — as mesmas situações valem para as duas.
CST_PIS_COFINS: tuple[tuple[str, str], ...] = (
    ("01", "01 — Operação tributável, alíquota básica"),
    ("02", "02 — Operação tributável, alíquota diferenciada"),
    ("04", "04 — Monofásica, alíquota zero"),
    ("06", "06 — Alíquota zero"),
    ("07", "07 — Operação isenta"),
    ("08", "08 — Operação sem incidência"),
    ("09", "09 — Operação com suspensão"),
    ("49", "49 — Outras operações de saída"),
    ("99", "99 — Outras operações"),
)

#: Os CFOP de saída que uma loja de varejo usa no dia a dia.
CFOP_DE_VENDA: tuple[tuple[str, str], ...] = (
    ("5102", "5102 — Venda de mercadoria de terceiros, dentro do estado"),
    ("6102", "6102 — Venda de mercadoria de terceiros, para outro estado"),
    ("5405", "5405 — Venda de mercadoria com ICMS já pago por ST, no estado"),
    ("5101", "5101 — Venda de produção própria, dentro do estado"),
    ("5949", "5949 — Outra saída não especificada"),
)

#: Item da lista da Lei Complementar 116 que cobre o conserto de aparelhos.
#: É o código que a prefeitura espera na NFS-e da assistência.
SERVICO_PADRAO = "14.01"

SERVICOS_LC116: tuple[tuple[str, str], ...] = (
    ("14.01", "14.01 — Conserto, restauração e manutenção de aparelhos"),
    ("14.02", "14.02 — Assistência técnica"),
    ("14.03", "14.03 — Recondicionamento de máquinas"),
    ("14.06", "14.06 — Instalação e montagem de aparelhos"),
    ("01.07", "01.07 — Suporte técnico em informática"),
    ("17.01", "17.01 — Assessoria e consultoria"),
)

#: O que a NF-e escreve quando o produto não tem código de barras. Deixar o
#: campo vazio faz a nota ser rejeitada; a palavra é literal e obrigatória.
SEM_GTIN = "SEM GTIN"


# ------------------------------------------------------------ conferência


def ncm_valido(valor: str) -> bool:
    """Oito dígitos. O capítulo de dois só vale para o que não é mercadoria."""
    return bool(re.fullmatch(r"\d{8}", _digitos(valor)))


def cest_valido(valor: str) -> bool:
    """Sete dígitos, e só quando o produto está sujeito à ST."""
    return bool(re.fullmatch(r"\d{7}", _digitos(valor)))


def cfop_valido(valor: str) -> bool:
    return bool(re.fullmatch(r"\d{4}", _digitos(valor)))


def gtin_valido(valor: str) -> bool:
    """GTIN tem 8, 12, 13 ou 14 dígitos — o resto a SEFAZ recusa."""
    digitos = _digitos(valor)
    return len(digitos) in (8, 12, 13, 14)


def gtin_para_nota(codigo_barras: str) -> str:
    """O que vai no campo ``cEAN``: o número, ou a palavra que a nota exige."""
    return _digitos(codigo_barras) if gtin_valido(codigo_barras) else SEM_GTIN


def servico_valido(valor: str) -> bool:
    """Item da LC 116 no formato 00.00."""
    return bool(re.fullmatch(r"\d{2}\.\d{2}", (valor or "").strip()))


def _digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


# ------------------------------------------------- o que ainda falta

#: Cada pendência: o campo e a frase que a tela mostra.
FALTA_NCM = "NCM — a classificação de 8 dígitos da mercadoria"
FALTA_UNIDADE = "Unidade — como o produto é vendido (UN, PC, CX…)"
FALTA_ORIGEM = "Origem — se a mercadoria é nacional ou importada"
FALTA_CFOP = "CFOP — o código da operação de venda"
FALTA_SITUACAO_ICMS = "Situação do ICMS — CSOSN no Simples, CST no regime normal"
FALTA_PIS = "Situação do PIS"
FALTA_COFINS = "Situação da COFINS"
FALTA_SERVICO = "Código do serviço — o item da lista da LC 116"


def pendencias_do_produto(produto, regime: str = "1") -> list[str]:
    """O que impede este produto de entrar numa nota, em português.

    Serviço e mercadoria são cobrados por notas diferentes, então a lista de
    exigências também é diferente: pedir NCM de um conserto não faria sentido.
    """
    from .dominio import TipoProduto

    if produto.tipo is TipoProduto.SERVICO:
        return [] if servico_valido(produto.codigo_servico) else [FALTA_SERVICO]

    faltas = []
    if not ncm_valido(produto.ncm):
        faltas.append(FALTA_NCM)
    if not produto.unidade.strip():
        faltas.append(FALTA_UNIDADE)
    if not produto.origem.strip():
        faltas.append(FALTA_ORIGEM)
    if not cfop_valido(produto.cfop):
        faltas.append(FALTA_CFOP)

    situacao = produto.csosn if usa_csosn(regime) else produto.cst_icms
    if not situacao.strip():
        faltas.append(FALTA_SITUACAO_ICMS)

    if not produto.cst_pis.strip():
        faltas.append(FALTA_PIS)
    if not produto.cst_cofins.strip():
        faltas.append(FALTA_COFINS)

    return faltas


def pronto_para_nota(produto, regime: str = "1") -> bool:
    return not pendencias_do_produto(produto, regime)


#: O que a nota exige da própria loja, no cabeçalho.
def pendencias_da_loja(loja) -> list[str]:
    """O emitente também tem exigências — e elas valem para toda nota."""
    faltas = []
    if len(_digitos(loja.documento)) not in (11, 14):
        faltas.append("CNPJ ou CPF da loja")
    if not loja.inscricao_estadual.strip():
        faltas.append("Inscrição estadual — ou a palavra ISENTO")
    if not loja.regime.strip():
        faltas.append("Regime tributário")
    if not loja.municipio.strip() or len(_digitos(loja.codigo_municipio)) != 7:
        faltas.append("Município e o código IBGE de 7 dígitos")
    if not loja.uf.strip():
        faltas.append("UF")
    if not loja.endereco.strip():
        faltas.append("Endereço completo")
    return faltas


#: Resumo dos campos da mercadoria, para a documentação e para a tela de ajuda.
CAMPOS_DA_MERCADORIA: tuple[tuple[str, str, str], ...] = (
    ("cProd", "Código do produto", "o código interno já cadastrado"),
    ("cEAN", "Código de barras (GTIN)", f'o número, ou "{SEM_GTIN}" quando não há'),
    ("xProd", "Descrição", "o nome do produto, até 120 caracteres"),
    ("NCM", "Classificação da mercadoria", "8 dígitos, obrigatório"),
    ("CEST", "Substituição tributária", "7 dígitos, só para produto sujeito a ST"),
    ("CFOP", "Operação", "4 dígitos: 5102 no estado, 6102 fora dele"),
    ("uCom", "Unidade comercial", "UN, PC, CX — como o produto é vendido"),
    ("orig", "Origem", "0 a 8: nacional, importada, com conteúdo importado"),
    ("CSOSN / CST", "Situação do ICMS", "CSOSN no Simples, CST no regime normal"),
    ("CST PIS", "Situação do PIS", "01, 49, 99…"),
    ("CST COFINS", "Situação da COFINS", "a mesma tabela do PIS"),
)


__all__ = [
    "CAMPOS_DA_MERCADORIA",
    "CFOP_DE_VENDA",
    "CSOSN",
    "CST_ICMS",
    "CST_PIS_COFINS",
    "ORIGENS",
    "REGIMES",
    "SEM_GTIN",
    "SERVICOS_LC116",
    "SERVICO_PADRAO",
    "UNIDADES",
    "cest_valido",
    "cfop_valido",
    "gtin_para_nota",
    "gtin_valido",
    "ncm_valido",
    "opcoes",
    "pendencias_da_loja",
    "pendencias_do_produto",
    "pronto_para_nota",
    "servico_valido",
    "usa_csosn",
]
