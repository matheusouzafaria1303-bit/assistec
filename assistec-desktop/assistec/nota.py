"""Monta o que a Focus NFe espera receber.

Aqui a venda vira NF-e e a ordem de serviço vira NFS-e. É só tradução: nada
neste módulo conversa com a internet nem grava no banco, o que permite conferir
o documento inteiro num teste, sem emitir nada.

Os valores vão em reais com centavos — a API espera número decimal, enquanto o
sistema guarda tudo em centavos inteiros. A conversão acontece só aqui, na
fronteira.
"""

from __future__ import annotations

import re
from datetime import datetime

from . import fiscal
from .configuracao import ConfigLoja
from .dominio import OrdemServico, TipoProduto, Venda
from .repositorio import Repositorio

#: Natureza da operação que sai numa venda de balcão.
NATUREZA_DE_VENDA = "Venda de mercadoria"

#: 1 = saída. O que a loja emite é sempre saída.
SAIDA = 1

#: 1 = emissão normal (nem complementar, nem ajuste, nem devolução).
NORMAL = 1

#: Presença do comprador: 1 é operação presencial, que é o balcão.
PRESENCIAL = 1


def referencia_da_venda(venda: Venda) -> str:
    """A chave que identifica esta nota na Focus, escolhida por nós.

    Reenviar a mesma referência não duplica a nota, então ela precisa ser
    estável: é o que torna seguro tentar de novo depois de uma queda de
    internet.
    """
    return f"venda-{venda.id}"


def referencia_da_ordem(ordem: OrdemServico) -> str:
    return f"ordem-{ordem.id}"


# --------------------------------------------------------------- NF-e


def json_da_venda(repo: Repositorio, venda: Venda, loja: ConfigLoja) -> dict:
    """A venda do balcão como NF-e.

    Serviço vendido no balcão entra como item da nota de produto: a NFS-e é
    para o conserto, que passa pela bancada e tem ordem própria.
    """
    cliente = repo.obter_cliente(venda.cliente_id) if venda.cliente_id else None

    documento = {
        "natureza_operacao": NATUREZA_DE_VENDA,
        "data_emissao": _agora(),
        "tipo_documento": SAIDA,
        "finalidade_emissao": NORMAL,
        "presenca_comprador": PRESENCIAL,
        "consumidor_final": 1,
        "cnpj_emitente": _digitos(loja.documento),
        "nome_emitente": loja.nome,
        "inscricao_estadual_emitente": loja.inscricao_estadual,
        "items": _itens_da_venda(repo, venda),
    }

    if venda.desconto:
        documento["valor_desconto"] = _reais(venda.desconto)

    documento.update(_destinatario(cliente))
    return documento


def _itens_da_venda(repo: Repositorio, venda: Venda) -> list[dict]:
    itens = []
    for numero, item in enumerate(venda.itens, start=1):
        produto = repo.obter_produto(item.produto_id) if item.produto_id else None
        itens.append(_item(numero, item, produto))
    return itens


def _item(numero: int, item, produto) -> dict:
    """Uma linha da nota. Sem produto cadastrado, sai com o que a venda tem."""
    unidade = (produto.unidade if produto and produto.unidade else "UN").upper()

    linha = {
        "numero_item": numero,
        "codigo_produto": produto.codigo if produto else f"AVULSO-{numero}",
        "descricao": item.descricao[:120],
        "codigo_ncm": _digitos(produto.ncm) if produto else "",
        "cfop": produto.cfop if produto else "",
        "unidade_comercial": unidade,
        "quantidade_comercial": item.quantidade,
        "valor_unitario_comercial": _reais(item.valor_unitario),
        "valor_bruto": _reais(item.quantidade * item.valor_unitario),
        "unidade_tributavel": unidade,
        "quantidade_tributavel": item.quantidade,
        "valor_unitario_tributavel": _reais(item.valor_unitario),
        # Sem isto a nota fecha com total zerado: é o campo que diz que a
        # linha entra na soma.
        "inclui_no_total": 1,
    }

    if item.desconto:
        linha["valor_desconto"] = _reais(item.desconto)

    if produto is not None:
        linha["codigo_barras_comercial"] = fiscal.gtin_para_nota(produto.codigo_barras)
        linha["icms_origem"] = produto.origem
        if produto.cest:
            linha["cest"] = _digitos(produto.cest)

        # CSOSN e CST respondem à mesma pergunta em regimes diferentes; a Focus
        # aceita o que vier preenchido.
        if produto.csosn:
            linha["icms_situacao_tributaria"] = produto.csosn
        elif produto.cst_icms:
            linha["icms_situacao_tributaria"] = produto.cst_icms

        if produto.aliquota_icms:
            linha["icms_aliquota"] = produto.aliquota_icms
        if produto.cst_pis:
            linha["pis_situacao_tributaria"] = produto.cst_pis
        if produto.cst_cofins:
            linha["cofins_situacao_tributaria"] = produto.cst_cofins

    return linha


def _destinatario(cliente) -> dict:
    """Sem cliente, a nota sai como consumidor não identificado."""
    if cliente is None:
        return {}

    documento = _digitos(cliente.documento)
    dados: dict = {
        "nome_destinatario": cliente.razao_social or cliente.nome,
        "logradouro_destinatario": cliente.endereco,
        "numero_destinatario": cliente.numero,
        "bairro_destinatario": cliente.bairro,
        "municipio_destinatario": cliente.cidade,
        "uf_destinatario": cliente.estado,
        "cep_destinatario": _digitos(cliente.cep),
    }

    if len(documento) == 14:
        dados["cnpj_destinatario"] = documento
        dados["inscricao_estadual_destinatario"] = cliente.inscricao_estadual or "ISENTO"
    elif len(documento) == 11:
        dados["cpf_destinatario"] = documento

    if cliente.complemento:
        dados["complemento_destinatario"] = cliente.complemento
    if cliente.email:
        dados["email_destinatario"] = cliente.email

    return {chave: valor for chave, valor in dados.items() if valor}


# --------------------------------------------------------------- NFS-e


def json_da_ordem(repo: Repositorio, ordem: OrdemServico, loja: ConfigLoja) -> dict:
    """A mão de obra da ordem como NFS-e.

    Só o serviço entra: as peças aplicadas são mercadoria, e mercadoria vai em
    NF-e. Misturar as duas na mesma nota é o engano que a prefeitura devolve.
    """
    cliente = repo.obter_cliente(ordem.cliente_id)
    aparelho = repo.obter_aparelho(ordem.aparelho_id)
    # O código do serviço vem do produto do tipo Serviço que a loja cadastrou;
    # sem nenhum, cai no item da lista que cobre conserto de aparelhos.
    servico = _servico_padrao(repo)
    item = (servico.codigo_servico if servico else "") or fiscal.SERVICO_PADRAO
    aliquota = servico.aliquota_iss if servico else 0.0

    return {
        "data_emissao": _agora(),
        "natureza_operacao": "1",
        "optante_simples_nacional": fiscal.usa_csosn(loja.regime),
        "prestador": {
            "cnpj": _digitos(loja.documento),
            "inscricao_municipal": loja.inscricao_municipal,
            "codigo_municipio": _digitos(loja.codigo_municipio),
        },
        "tomador": _tomador(cliente),
        "servico": {
            "valor_servicos": _reais(ordem.valor_servico),
            "discriminacao": _discriminacao(ordem, aparelho),
            "item_lista_servico": item,
            "codigo_municipio": _digitos(loja.codigo_municipio),
            "iss_retido": False,
            "aliquota": aliquota,
        },
    }


def _servico_padrao(repo: Repositorio):
    """O primeiro serviço cadastrado que já tem código da LC 116.

    A loja costuma ter um só — "mão de obra" — e é dele que sai a alíquota de
    ISS e o item da lista para toda ordem.
    """
    for produto in repo.listar_produtos(tipo=TipoProduto.SERVICO):
        if fiscal.servico_valido(produto.codigo_servico):
            return produto
    return None


def _tomador(cliente) -> dict:
    documento = _digitos(cliente.documento) if cliente else ""
    dados: dict = {
        "razao_social": (cliente.razao_social or cliente.nome) if cliente else "",
        "email": cliente.email if cliente else "",
        "endereco": {
            "logradouro": cliente.endereco if cliente else "",
            "numero": cliente.numero if cliente else "",
            "bairro": cliente.bairro if cliente else "",
            "uf": cliente.estado if cliente else "",
            "cep": _digitos(cliente.cep) if cliente else "",
        },
    }

    if len(documento) == 14:
        dados["cnpj"] = documento
    elif len(documento) == 11:
        dados["cpf"] = documento

    dados["endereco"] = {c: v for c, v in dados["endereco"].items() if v}
    return {c: v for c, v in dados.items() if v}


def _discriminacao(ordem: OrdemServico, aparelho) -> str:
    """O que sai escrito na nota — é o que o cliente lê para conferir."""
    partes = [ordem.identificacao]
    if aparelho is not None:
        partes.append(aparelho.descricao)
    if ordem.solucao:
        partes.append(ordem.solucao)
    elif ordem.defeito:
        partes.append(f"Defeito relatado: {ordem.defeito}")
    return " — ".join(partes)[:2000]


# ------------------------------------------------------------- conferência


def pendencias_da_venda(repo: Repositorio, venda: Venda, loja: ConfigLoja) -> list[str]:
    """O que impede esta venda de virar nota, antes de gastar uma chamada."""
    faltas = list(fiscal.pendencias_da_loja(loja))

    if not venda.itens:
        faltas.append("A venda não tem itens")

    for item in venda.itens:
        produto = repo.obter_produto(item.produto_id) if item.produto_id else None
        if produto is None:
            faltas.append(f"“{item.descricao}” não está no cadastro de produtos")
            continue
        for falta in fiscal.pendencias_do_produto(produto, loja.regime):
            faltas.append(f"{produto.nome}: {falta}")

    return faltas


def pendencias_da_ordem(repo: Repositorio, ordem: OrdemServico, loja: ConfigLoja) -> list[str]:
    faltas = list(fiscal.pendencias_da_loja(loja))

    if not loja.inscricao_municipal.strip():
        faltas.append("Inscrição municipal da loja — a NFS-e é da prefeitura")
    if not ordem.valor_servico:
        faltas.append("A ordem está sem mão de obra: não há serviço a faturar")

    cliente = repo.obter_cliente(ordem.cliente_id)
    if cliente is None or len(_digitos(cliente.documento)) not in (11, 14):
        faltas.append("CPF ou CNPJ do cliente")

    return faltas


# ---------------------------------------------------------------- apoio


def _reais(centavos: int) -> float:
    """A API fala em reais; o sistema guarda centavos."""
    return round(centavos / 100, 2)


def _digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


def _agora() -> str:
    """Data e hora com fuso, como a NF-e exige."""
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


__all__ = [
    "json_da_ordem",
    "json_da_venda",
    "pendencias_da_ordem",
    "pendencias_da_venda",
    "referencia_da_ordem",
    "referencia_da_venda",
]
