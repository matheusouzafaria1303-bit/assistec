"""Dados da própria loja, usados no cabeçalho e na ficha impressa."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .repositorio import Repositorio

CHAVE = "loja"
CHAVE_SERVIDOR = "servidor"
CHAVE_FOCUS = "focus"

TEXTO_GARANTIA_PADRAO = (
    "A garantia cobre exclusivamente o serviço executado e as peças substituídas nesta ordem. "
    "Não cobre danos por queda, contato com líquidos, mau uso ou violação do lacre. "
    "Aparelhos não retirados em até 90 dias após a conclusão poderão ser vendidos para cobrir "
    "os custos do serviço."
)


TEXTO_CUPOM_PADRAO = (
    "Troca em até 7 dias, com este cupom e o produto lacrado. "
    "Aparelhos têm a garantia do fabricante; acessórios, 90 dias contra defeito de fabricação. "
    "Este documento não tem valor fiscal."
)


@dataclass(slots=True)
class ConfigLoja:
    nome: str = "Minha Assistência Técnica"
    documento: str = ""
    telefone: str = ""
    endereco: str = ""
    tecnicos: list[str] = field(default_factory=lambda: ["Rafael", "Marina"])
    #: Quem atende no balcão. Separado dos técnicos porque a comissão da venda
    #: e o relatório da bancada olham pessoas diferentes — mesmo quando são as
    #: mesmas pessoas.
    vendedores: list[str] = field(default_factory=lambda: ["Bia", "Rafael"])
    texto_garantia: str = TEXTO_GARANTIA_PADRAO
    garantia_padrao_dias: int = 90
    #: Rodapé do cupom da venda: troca, prazo, o que a loja quiser avisar.
    texto_cupom: str = TEXTO_CUPOM_PADRAO
    #: Idioma da interface. Ver :mod:`assistec.ui.idioma`.
    idioma: str = "pt_BR"
    #: Tema da interface: "claro" ou "escuro". Ver :mod:`assistec.ui.tema`.
    tema: str = "claro"

    # ------------------------------------------------------------- fiscal
    #
    # O cabeçalho de toda nota fala da loja. Ver :mod:`assistec.fiscal`.
    inscricao_estadual: str = ""
    inscricao_municipal: str = ""
    #: Campo ``CRT`` da NF-e: 1 e 2 são Simples, 3 é regime normal.
    regime: str = "1"
    cnae: str = ""
    municipio: str = ""
    #: Código IBGE do município, 7 dígitos, exigido pela nota.
    codigo_municipio: str = ""
    uf: str = ""
    cep: str = ""


@dataclass(slots=True)
class ConfigServidor:
    """Aplicativo do técnico servido pelo próprio computador da loja."""

    ligado: bool = False
    porta: int = 8800
    senha: str = ""


def carregar_servidor(repo: Repositorio) -> ConfigServidor:
    bruto = repo.ler_config(CHAVE_SERVIDOR, "")
    if not bruto:
        return ConfigServidor()

    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        return ConfigServidor()

    padrao = ConfigServidor()
    return ConfigServidor(
        ligado=bool(dados.get("ligado", padrao.ligado)),
        porta=int(dados.get("porta", padrao.porta)),
        senha=str(dados.get("senha", padrao.senha)),
    )


def salvar_servidor(repo: Repositorio, config: ConfigServidor) -> None:
    repo.gravar_config(CHAVE_SERVIDOR, json.dumps(asdict(config), ensure_ascii=False))


@dataclass(slots=True)
class ConfigFocus:
    """Acesso à Focus NFe, que é quem emite a nota de verdade.

    O token fica aqui, e não em :class:`ConfigLoja`, porque é credencial: quem
    exporta os dados da loja para o contador não deveria levar junto a chave
    que emite nota em nome dela.
    """

    token: str = ""
    #: Falso enquanto a loja estiver testando. Nota de homologação não vale.
    producao: bool = False
    #: Série da NF-e. A Focus usa 1 quando não se diz outra coisa.
    serie: int = 1


def carregar_focus(repo: Repositorio) -> ConfigFocus:
    bruto = repo.ler_config(CHAVE_FOCUS, "")
    if not bruto:
        return ConfigFocus()

    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        return ConfigFocus()

    padrao = ConfigFocus()
    return ConfigFocus(
        token=str(dados.get("token", padrao.token)),
        producao=bool(dados.get("producao", padrao.producao)),
        serie=int(dados.get("serie", padrao.serie)),
    )


def salvar_focus(repo: Repositorio, config: ConfigFocus) -> None:
    repo.gravar_config(CHAVE_FOCUS, json.dumps(asdict(config), ensure_ascii=False))


def carregar(repo: Repositorio) -> ConfigLoja:
    bruto = repo.ler_config(CHAVE, "")
    if not bruto:
        return ConfigLoja()

    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        return ConfigLoja()

    padrao = ConfigLoja()
    return ConfigLoja(
        nome=dados.get("nome", padrao.nome),
        documento=dados.get("documento", ""),
        telefone=dados.get("telefone", ""),
        endereco=dados.get("endereco", ""),
        tecnicos=[t for t in dados.get("tecnicos", padrao.tecnicos) if str(t).strip()],
        vendedores=[v for v in dados.get("vendedores", padrao.vendedores) if str(v).strip()],
        texto_garantia=dados.get("texto_garantia", padrao.texto_garantia),
        garantia_padrao_dias=int(dados.get("garantia_padrao_dias", padrao.garantia_padrao_dias)),
        texto_cupom=dados.get("texto_cupom", padrao.texto_cupom),
        idioma=dados.get("idioma", padrao.idioma),
        tema=dados.get("tema", padrao.tema),
        inscricao_estadual=dados.get("inscricao_estadual", ""),
        inscricao_municipal=dados.get("inscricao_municipal", ""),
        regime=dados.get("regime", padrao.regime),
        cnae=dados.get("cnae", ""),
        municipio=dados.get("municipio", ""),
        codigo_municipio=dados.get("codigo_municipio", ""),
        uf=dados.get("uf", ""),
        cep=dados.get("cep", ""),
    )


def salvar(repo: Repositorio, config: ConfigLoja) -> None:
    repo.gravar_config(CHAVE, json.dumps(asdict(config), ensure_ascii=False))
