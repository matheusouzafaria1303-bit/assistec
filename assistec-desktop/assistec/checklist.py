"""Modelos de checklist da loja.

São duas listas de conferência:

* **Entrada** — o estado em que o aparelho chegou. É o que protege a loja e o
  cliente: fica registrado o que já estava quebrado antes de qualquer reparo.
* **Bancada** — o que o técnico confere durante e ao fim do serviço, para que
  nada saia pela porta pela metade.

Os itens padrão ficam nas configurações e podem ser trocados pela loja; o que
está aqui é o ponto de partida, pensado para assistência de eletrônicos.
"""

from __future__ import annotations

import json

from .dominio import TipoChecklist
from .repositorio import Repositorio

CHAVE = "checklists"

PADRAO_ENTRADA: list[str] = [
    "Aparelho liga",
    "Tela sem trincos ou manchas",
    "Touch responde em toda a tela",
    "Botões físicos funcionando",
    "Conector de carga firme",
    "Câmeras (frontal e traseira)",
    "Alto-falante e microfone",
    "Sinais de contato com líquido",
    "Lacres e parafusos originais",
    "Acessórios recebidos conferidos",
    "Senha de desbloqueio informada",
    "Cliente ciente do risco de perda de dados",
]

PADRAO_BANCADA: list[str] = [
    "Defeito reproduzido na bancada",
    "Peça conferida antes de instalar",
    "Limpeza interna feita",
    "Vedação e adesivos recolocados",
    "Todos os parafusos no lugar",
    "Teste de carga e bateria",
    "Teste de chamada, rede e Wi-Fi",
    "Câmeras e sensores testados",
    "Defeito relatado resolvido",
    "Aparelho limpo para entrega",
]


def modelos(repo: Repositorio) -> dict[TipoChecklist, list[str]]:
    """Itens padrão de cada checklist, com os ajustes salvos pela loja."""
    bruto = repo.ler_config(CHAVE, "")
    padrao = {TipoChecklist.ENTRADA: PADRAO_ENTRADA, TipoChecklist.BANCADA: PADRAO_BANCADA}

    if not bruto:
        return padrao

    try:
        salvo = json.loads(bruto)
    except json.JSONDecodeError:
        return padrao

    return {
        tipo: [str(item).strip() for item in salvo.get(tipo.value, itens) if str(item).strip()]
        or itens
        for tipo, itens in padrao.items()
    }


def criar_para_ordem(repo: Repositorio, ordem_id: int) -> None:
    """Monta os dois checklists da ordem com os modelos da loja.

    Chamado na abertura da OS: o de entrada é preenchido no balcão, com o
    cliente presente, e o de bancada espera o técnico.
    """
    for tipo, itens in modelos(repo).items():
        repo.criar_checklist(ordem_id, tipo, itens)


def salvar_modelos(repo: Repositorio, novos: dict[TipoChecklist, list[str]]) -> None:
    repo.gravar_config(
        CHAVE,
        json.dumps({tipo.value: itens for tipo, itens in novos.items()}, ensure_ascii=False),
    )
