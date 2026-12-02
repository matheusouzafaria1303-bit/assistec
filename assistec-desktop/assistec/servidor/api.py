"""Operações que o aplicativo do técnico consome.

Cada função recebe o repositório e os dados já decodificados, e devolve um
dicionário pronto para virar JSON. O transporte HTTP fica em
:mod:`assistec.servidor.servico` — assim estas regras podem ser testadas sem
subir servidor nenhum.
"""

from __future__ import annotations

from datetime import date, datetime

from ..configuracao import carregar as carregar_loja
from ..dominio import (
    EstadoItem,
    Foto,
    MomentoFoto,
    OrdemServico,
    Papel,
    Status,
    TipoChecklist,
)
from ..formato import reais
from ..repositorio import Repositorio


class ErroDaApi(Exception):
    """Erro que vira resposta HTTP com código próprio."""

    def __init__(self, mensagem: str, codigo: int = 400) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


#: Etapas que o técnico pode aplicar do aplicativo. As decisões comerciais —
#: entregar, cancelar, recusar — continuam no balcão.
ETAPAS_DO_TECNICO: tuple[Status, ...] = (
    Status.EM_REPARO,
    Status.AGUARDANDO_PECA,
    Status.PRONTO,
    Status.AGUARDANDO_APROVACAO,
)


def _data(valor: date | datetime | None) -> str | None:
    return valor.isoformat() if valor else None


def resumo_da_ordem(repo: Repositorio, ordem: OrdemServico) -> dict:
    entrada = repo.resumo_checklist(ordem.id, TipoChecklist.ENTRADA)
    bancada = repo.resumo_checklist(ordem.id, TipoChecklist.BANCADA)

    return {
        "id": ordem.id,
        "numero": ordem.numero,
        "identificacao": ordem.identificacao,
        "cliente": ordem.cliente_nome,
        "aparelho": ordem.aparelho_descricao,
        "defeito": ordem.defeito,
        "status": ordem.status.value,
        "status_rotulo": ordem.status.rotulo,
        "prioridade": ordem.prioridade.value,
        "urgente": ordem.prioridade.value == "URGENTE",
        "tecnico": ordem.tecnico,
        "entrada_em": _data(ordem.entrada_em),
        "previsao_em": _data(ordem.previsao_em),
        "atrasada": ordem.atrasada,
        "total": ordem.total,
        "total_texto": reais(ordem.total),
        "checklists": {
            "entrada": entrada,
            "bancada": bancada,
        },
        "fotos": repo.contar_fotos(ordem.id)["total"],
    }


def foto_para_json(foto: Foto) -> dict:
    return {
        "id": foto.id,
        "momento": foto.momento.value,
        "momento_rotulo": foto.momento.rotulo,
        "descricao": foto.descricao,
        "criado_em": _data(foto.criado_em),
        "por": foto.por,
        # O aplicativo busca a imagem por este endereço.
        "url": f"/api/fotos/{foto.id}",
    }


def item_para_json(item) -> dict:
    return {
        "id": item.id,
        "tipo": item.tipo.value,
        "descricao": item.descricao,
        "estado": item.estado.value,
        "estado_rotulo": item.estado.rotulo,
        "observacao": item.observacao,
        "conferido_em": _data(item.conferido_em),
        "por": item.por,
    }


# ------------------------------------------------------------------- sessão


def abrir_sessao(repo: Repositorio) -> dict:
    """Dados que o aplicativo precisa para se apresentar e listar técnicos."""
    loja = carregar_loja(repo)
    return {
        "loja": loja.nome,
        # Do cadastro da equipe, e só quem está ativo: técnico desligado
        # não deve aparecer na lista do celular da bancada.
        "tecnicos": repo.nomes_por_papel(Papel.TECNICO),
        "etapas": [{"valor": etapa.value, "rotulo": etapa.rotulo} for etapa in ETAPAS_DO_TECNICO],
    }


# ------------------------------------------------------------------- ordens


def listar_ordens(repo: Repositorio, filtro: str = "bancada", tecnico: str = "") -> dict:
    """Fila de trabalho do técnico.

    ``bancada`` traz o que está em suas mãos ou esperando peça; ``abertas``
    traz tudo que ainda não saiu da loja.
    """
    if filtro == "abertas":
        ordens = repo.listar_ordens(apenas_abertas=True)
    elif filtro == "bancada":
        ordens = [
            o
            for o in repo.listar_ordens(apenas_abertas=True)
            if o.status in (Status.EM_REPARO, Status.AGUARDANDO_PECA, Status.APROVADO)
        ]
    elif filtro == "minhas":
        if not tecnico:
            raise ErroDaApi("Informe o técnico para filtrar as ordens dele.")
        ordens = [o for o in repo.listar_ordens(apenas_abertas=True) if o.tecnico == tecnico]
    else:
        raise ErroDaApi(f"Filtro desconhecido: {filtro}")

    # Urgentes primeiro, depois as que estão há mais tempo esperando.
    ordens.sort(key=lambda o: (o.prioridade.value != "URGENTE", o.entrada_em))
    return {"ordens": [resumo_da_ordem(repo, o) for o in ordens]}


def detalhar_ordem(repo: Repositorio, ordem_id: int) -> dict:
    ordem = repo.obter_ordem(ordem_id)
    if ordem is None:
        raise ErroDaApi("Ordem não encontrada.", 404)

    cliente = repo.obter_cliente(ordem.cliente_id)
    aparelho = repo.obter_aparelho(ordem.aparelho_id)
    itens = repo.listar_checklist(ordem_id)

    dados = resumo_da_ordem(repo, ordem)
    dados.update(
        {
            "laudo": ordem.laudo,
            "solucao": ordem.solucao,
            "observacoes": ordem.observacoes,
            "valor_servico": ordem.valor_servico,
            "desconto": ordem.desconto,
            "produtos": [
                {
                    "descricao": item.descricao,
                    "quantidade": item.quantidade,
                    "valor_unitario": item.valor_unitario,
                    "subtotal": item.subtotal,
                    "subtotal_texto": reais(item.subtotal),
                }
                for item in ordem.itens
            ],
            "total_itens": ordem.total_itens,
            "pago": ordem.pago,
            "saldo": ordem.saldo,
            "garantia_dias": ordem.garantia_dias,
            "cliente_telefone": cliente.telefone if cliente else "",
            "aparelho_detalhes": {
                "tipo": aparelho.tipo if aparelho else "",
                "serie": aparelho.serie if aparelho else "",
                "cor": aparelho.cor if aparelho else "",
                "acessorios": aparelho.acessorios if aparelho else "",
                "senha": aparelho.senha if aparelho else "",
            },
            "fotos_da_ordem": [foto_para_json(f) for f in repo.listar_fotos(ordem_id)],
            "itens_checklist": {
                "entrada": [item_para_json(i) for i in itens if i.tipo is TipoChecklist.ENTRADA],
                "bancada": [item_para_json(i) for i in itens if i.tipo is TipoChecklist.BANCADA],
            },
        }
    )
    return dados


def mudar_etapa(repo: Repositorio, ordem_id: int, dados: dict) -> dict:
    ordem = repo.obter_ordem(ordem_id)
    if ordem is None:
        raise ErroDaApi("Ordem não encontrada.", 404)

    bruto = str(dados.get("status", "")).strip()
    try:
        destino = Status(bruto)
    except ValueError as erro:
        raise ErroDaApi(f"Etapa desconhecida: {bruto}") from erro

    if destino not in ETAPAS_DO_TECNICO:
        raise ErroDaApi(
            f"“{destino.rotulo}” é uma decisão do balcão e não pode ser feita pelo aplicativo.",
            403,
        )

    repo.mudar_status(ordem_id, destino, str(dados.get("tecnico", "")).strip())
    return detalhar_ordem(repo, ordem_id)


def salvar_laudo(repo: Repositorio, ordem_id: int, dados: dict) -> dict:
    ordem = repo.obter_ordem(ordem_id)
    if ordem is None:
        raise ErroDaApi("Ordem não encontrada.", 404)

    if "laudo" in dados:
        ordem.laudo = str(dados["laudo"])
    if "solucao" in dados:
        ordem.solucao = str(dados["solucao"])
    if dados.get("tecnico"):
        ordem.tecnico = str(dados["tecnico"])

    repo.salvar_ordem(ordem)
    return detalhar_ordem(repo, ordem_id)


def revisar_orcamento(repo: Repositorio, ordem_id: int, dados: dict) -> dict:
    """Ajusta o orçamento com o que a bancada descobriu.

    Quando o técnico pede, a ordem volta para a aprovação do cliente — é o
    caminho honesto quando o serviço cresce depois de aberto o aparelho.
    """
    ordem = repo.obter_ordem(ordem_id)
    if ordem is None:
        raise ErroDaApi("Ordem não encontrada.", 404)

    if "valor_servico" in dados:
        ordem.valor_servico = max(0, int(dados["valor_servico"]))
    if "desconto" in dados:
        ordem.desconto = max(0, int(dados["desconto"]))
    if dados.get("laudo"):
        ordem.laudo = str(dados["laudo"])

    repo.salvar_ordem(ordem)

    if dados.get("reenviar"):
        repo.mudar_status(
            ordem_id,
            Status.AGUARDANDO_APROVACAO,
            str(dados.get("tecnico", "")).strip(),
            "Orçamento revisado na bancada",
        )

    return detalhar_ordem(repo, ordem_id)


# -------------------------------------------------------------------- fotos


def registrar_foto(repo: Repositorio, caminho_banco, ordem_id: int, dados: dict) -> dict:
    """Recebe a foto tirada no celular e guarda junto com a ordem.

    A imagem chega em base64 dentro do JSON: o volume é baixo — poucas fotos
    por ordem — e evita montar upload em várias partes no aplicativo.
    """
    import base64

    from .. import fotos as arquivo_de_fotos

    if repo.obter_ordem(ordem_id) is None:
        raise ErroDaApi("Ordem não encontrada.", 404)

    bruto = str(dados.get("momento", MomentoFoto.BANCADA.value))
    try:
        momento = MomentoFoto(bruto)
    except ValueError as erro:
        raise ErroDaApi(f"Momento desconhecido: {bruto}") from erro

    conteudo = str(dados.get("imagem", ""))
    if "," in conteudo:
        # O navegador manda "data:image/jpeg;base64,....".
        conteudo = conteudo.split(",", 1)[1]

    try:
        binario = base64.b64decode(conteudo, validate=True)
    except (ValueError, TypeError) as erro:
        raise ErroDaApi("A foto chegou corrompida. Tente de novo.") from erro

    if not binario:
        raise ErroDaApi("Nenhuma foto foi enviada.")

    relativo = arquivo_de_fotos.guardar_bytes(caminho_banco, ordem_id, binario)
    if relativo is None:
        raise ErroDaApi("Não foi possível ler esta imagem.")

    repo.registrar_foto(
        Foto(
            ordem_id=ordem_id,
            momento=momento,
            arquivo=relativo,
            descricao=str(dados.get("descricao", "")),
            por=str(dados.get("tecnico", "")).strip(),
        )
    )
    return detalhar_ordem(repo, ordem_id)


def descrever_foto(repo: Repositorio, foto_id: int, dados: dict) -> dict:
    foto = repo.obter_foto(foto_id)
    if foto is None:
        raise ErroDaApi("Foto não encontrada.", 404)

    repo.descrever_foto(foto_id, str(dados.get("descricao", "")))
    return {"foto": foto_para_json(repo.obter_foto(foto_id))}


def remover_foto(repo: Repositorio, caminho_banco, foto_id: int) -> dict:
    from .. import fotos as arquivo_de_fotos

    foto = repo.obter_foto(foto_id)
    if foto is None:
        raise ErroDaApi("Foto não encontrada.", 404)

    arquivo_de_fotos.apagar(caminho_banco, foto.arquivo)
    repo.remover_foto(foto_id)
    return detalhar_ordem(repo, foto.ordem_id)


# --------------------------------------------------------------- checklists


def responder_checklist(repo: Repositorio, item_id: int, dados: dict) -> dict:
    bruto = str(dados.get("estado", "")).strip()
    try:
        estado = EstadoItem(bruto)
    except ValueError as erro:
        raise ErroDaApi(f"Resposta desconhecida: {bruto}") from erro

    observacao = dados.get("observacao")
    repo.responder_item(
        item_id,
        estado,
        None if observacao is None else str(observacao),
        str(dados.get("tecnico", "")).strip(),
    )

    item = next((i for i in repo.listar_checklist(int(dados["ordem_id"])) if i.id == item_id), None)
    if item is None:
        raise ErroDaApi("Item não encontrado.", 404)

    return {"item": item_para_json(item)}


def acrescentar_item(repo: Repositorio, ordem_id: int, dados: dict) -> dict:
    descricao = str(dados.get("descricao", "")).strip()
    if not descricao:
        raise ErroDaApi("Escreva o que precisa ser conferido.")

    bruto = str(dados.get("tipo", TipoChecklist.BANCADA.value))
    try:
        tipo = TipoChecklist(bruto)
    except ValueError as erro:
        raise ErroDaApi(f"Checklist desconhecido: {bruto}") from erro

    repo.adicionar_item_checklist(ordem_id, tipo, descricao)
    return detalhar_ordem(repo, ordem_id)
