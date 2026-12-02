"""Banco de dados local (SQLite).

O arquivo fica na pasta de dados do usuário do Windows, fora do diretório do
programa, para que atualizar ou reinstalar o sistema nunca apague os registros
da loja.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

VERSAO_ESQUEMA = 13

ESQUEMA = """
-- O cadastro cobre os dois níveis: o simples do balcão e o completo, que é
-- o que a nota fiscal exige. Quem começou simples completa depois, sem
-- recadastrar.
CREATE TABLE IF NOT EXISTS clientes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT NOT NULL,
    documento     TEXT NOT NULL DEFAULT '',
    telefone      TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    endereco      TEXT NOT NULL DEFAULT '',
    cidade        TEXT NOT NULL DEFAULT '',
    observacoes   TEXT NOT NULL DEFAULT '',
    whatsapp             TEXT NOT NULL DEFAULT '',
    whatsapp_secundario  TEXT NOT NULL DEFAULT '',
    nascimento           TEXT,
    juridica             INTEGER NOT NULL DEFAULT 0,
    inscricao_estadual   TEXT NOT NULL DEFAULT '',
    razao_social         TEXT NOT NULL DEFAULT '',
    cep           TEXT NOT NULL DEFAULT '',
    numero        TEXT NOT NULL DEFAULT '',
    complemento   TEXT NOT NULL DEFAULT '',
    bairro        TEXT NOT NULL DEFAULT '',
    estado        TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- A equipe. O nome é a chave: as ordens e as vendas guardam o nome de quem
-- atendeu, e renomear alguém arrasta o histórico junto.
CREATE TABLE IF NOT EXISTS pessoas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT NOT NULL UNIQUE,
    apelido       TEXT NOT NULL DEFAULT '',
    tecnico       INTEGER NOT NULL DEFAULT 0,
    vendedor      INTEGER NOT NULL DEFAULT 0,
    documento     TEXT NOT NULL DEFAULT '',
    telefone      TEXT NOT NULL DEFAULT '',
    whatsapp      TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    nascimento    TEXT,
    endereco      TEXT NOT NULL DEFAULT '',
    cidade        TEXT NOT NULL DEFAULT '',
    admitido_em   TEXT,
    desligado_em  TEXT,
    observacoes   TEXT NOT NULL DEFAULT '',
    comissao_venda    REAL NOT NULL DEFAULT 0,
    comissao_servico  REAL NOT NULL DEFAULT 0,
    meta_mensal   INTEGER NOT NULL DEFAULT 0,
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Percentual do técnico por tipo de aparelho, quando difere do padrão dele.
CREATE TABLE IF NOT EXISTS comissoes_por_tipo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id     INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    tipo_aparelho TEXT NOT NULL,
    percentual    REAL NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_comissao_tipo
    ON comissoes_por_tipo(pessoa_id, tipo_aparelho);

-- Comissão já paga. O saldo é o acumulado menos o que passou por aqui.
CREATE TABLE IF NOT EXISTS pagamentos_comissao (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id  INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    valor      INTEGER NOT NULL,
    pago_em    TEXT NOT NULL,
    forma      TEXT NOT NULL DEFAULT '',
    observacao TEXT NOT NULL DEFAULT '',
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_comissao_paga ON pagamentos_comissao(pessoa_id, pago_em);

CREATE TABLE IF NOT EXISTS aparelhos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id    INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL DEFAULT 'Celular',
    marca         TEXT NOT NULL DEFAULT '',
    modelo        TEXT NOT NULL DEFAULT '',
    serie         TEXT NOT NULL DEFAULT '',
    cor           TEXT NOT NULL DEFAULT '',
    acessorios    TEXT NOT NULL DEFAULT '',
    senha         TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_aparelhos_cliente ON aparelhos(cliente_id);

CREATE TABLE IF NOT EXISTS produtos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo         TEXT NOT NULL UNIQUE,
    nome           TEXT NOT NULL,
    categoria      TEXT NOT NULL DEFAULT '',
    quantidade     INTEGER NOT NULL DEFAULT 0,
    estoque_minimo INTEGER NOT NULL DEFAULT 0,
    custo          INTEGER NOT NULL DEFAULT 0,
    preco          INTEGER NOT NULL DEFAULT 0,
    fornecedor     TEXT NOT NULL DEFAULT '',
    localizacao    TEXT NOT NULL DEFAULT '',
    tipo           TEXT NOT NULL DEFAULT 'PECA',
    marca          TEXT NOT NULL DEFAULT '',
    codigo_barras  TEXT NOT NULL DEFAULT '',
    -- O que a nota fiscal exige de cada linha. Nasce vazio: a tela de Produtos
    -- mostra o que ainda falta, em vez de barrar o cadastro do dia a dia.
    ncm            TEXT NOT NULL DEFAULT '',
    cest           TEXT NOT NULL DEFAULT '',
    cfop           TEXT NOT NULL DEFAULT '',
    unidade        TEXT NOT NULL DEFAULT '',
    origem         TEXT NOT NULL DEFAULT '',
    csosn          TEXT NOT NULL DEFAULT '',
    cst_icms       TEXT NOT NULL DEFAULT '',
    cst_pis        TEXT NOT NULL DEFAULT '',
    cst_cofins     TEXT NOT NULL DEFAULT '',
    aliquota_icms  REAL NOT NULL DEFAULT 0,
    aliquota_pis   REAL NOT NULL DEFAULT 0,
    aliquota_cofins REAL NOT NULL DEFAULT 0,
    codigo_servico TEXT NOT NULL DEFAULT '',
    codigo_nbs     TEXT NOT NULL DEFAULT '',
    aliquota_iss   REAL NOT NULL DEFAULT 0,
    controla_serie INTEGER NOT NULL DEFAULT 0,
    garantia_dias  INTEGER NOT NULL DEFAULT 0,
    ativo          INTEGER NOT NULL DEFAULT 1,
    criado_em      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_produtos_barras ON produtos(codigo_barras);
CREATE INDEX IF NOT EXISTS idx_produtos_tipo ON produtos(tipo, ativo);

-- Cada aparelho identificado, um por linha: é o IMEI que diz o que sobrou.
CREATE TABLE IF NOT EXISTS series (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    serie      TEXT NOT NULL,
    custo      INTEGER NOT NULL DEFAULT 0,
    situacao   TEXT NOT NULL DEFAULT 'ESTOQUE',
    venda_id   INTEGER REFERENCES vendas(id) ON DELETE SET NULL,
    compra_id  INTEGER REFERENCES compras(id) ON DELETE SET NULL,
    observacao TEXT NOT NULL DEFAULT '',
    -- Avaliação do seminovo: grau, saúde da bateria e o laudo em texto.
    grau           TEXT NOT NULL DEFAULT '',
    saude_bateria  INTEGER NOT NULL DEFAULT 0,
    avaliacao      TEXT NOT NULL DEFAULT '',
    entrada_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    saida_em   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_series_numero ON series(serie);
CREATE INDEX IF NOT EXISTS idx_series_produto ON series(produto_id, situacao);

CREATE TABLE IF NOT EXISTS fornecedores (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT NOT NULL,
    documento     TEXT NOT NULL DEFAULT '',
    telefone      TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    endereco      TEXT NOT NULL DEFAULT '',
    observacoes   TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- A sessão da gaveta: abre com um fundo de troco e fecha com a conferência.
CREATE TABLE IF NOT EXISTS caixas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    aberto_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    fechado_em  TEXT,
    aberto_por  TEXT NOT NULL DEFAULT '',
    fechado_por TEXT NOT NULL DEFAULT '',
    fundo       INTEGER NOT NULL DEFAULT 0,
    contado     INTEGER NOT NULL DEFAULT 0,
    observacao  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS movimentos_caixa (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    caixa_id  INTEGER NOT NULL REFERENCES caixas(id) ON DELETE CASCADE,
    tipo      TEXT NOT NULL,
    valor     INTEGER NOT NULL,
    motivo    TEXT NOT NULL DEFAULT '',
    por       TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_movimentos_caixa ON movimentos_caixa(caixa_id);

CREATE TABLE IF NOT EXISTS vendas (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    numero       INTEGER NOT NULL UNIQUE,
    cliente_id   INTEGER REFERENCES clientes(id) ON DELETE SET NULL,
    ordem_id     INTEGER REFERENCES ordens(id) ON DELETE SET NULL,
    caixa_id     INTEGER REFERENCES caixas(id) ON DELETE SET NULL,
    vendedor     TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'ABERTA',
    desconto     INTEGER NOT NULL DEFAULT 0,
    observacao   TEXT NOT NULL DEFAULT '',
    criado_em    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    concluida_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_vendas_status ON vendas(status, concluida_em);
CREATE INDEX IF NOT EXISTS idx_vendas_cliente ON vendas(cliente_id);

CREATE TABLE IF NOT EXISTS itens_venda (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    venda_id       INTEGER NOT NULL REFERENCES vendas(id) ON DELETE CASCADE,
    produto_id     INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
    serie_id       INTEGER REFERENCES series(id) ON DELETE SET NULL,
    descricao      TEXT NOT NULL,
    quantidade     INTEGER NOT NULL DEFAULT 1,
    valor_unitario INTEGER NOT NULL DEFAULT 0,
    desconto       INTEGER NOT NULL DEFAULT 0,
    custo_unitario INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_itens_venda ON itens_venda(venda_id);

CREATE TABLE IF NOT EXISTS compras (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    numero        INTEGER NOT NULL UNIQUE,
    origem        TEXT NOT NULL DEFAULT 'FORNECEDOR',
    fornecedor_id INTEGER REFERENCES fornecedores(id) ON DELETE SET NULL,
    cliente_id    INTEGER REFERENCES clientes(id) ON DELETE SET NULL,
    documento     TEXT NOT NULL DEFAULT '',
    data          TEXT NOT NULL,
    frete         INTEGER NOT NULL DEFAULT 0,
    observacao    TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_compras_data ON compras(data);

CREATE TABLE IF NOT EXISTS itens_compra (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    compra_id      INTEGER NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
    produto_id     INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    descricao      TEXT NOT NULL DEFAULT '',
    quantidade     INTEGER NOT NULL DEFAULT 1,
    custo_unitario INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_itens_compra ON itens_compra(compra_id);

CREATE TABLE IF NOT EXISTS contas_a_pagar (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    descricao     TEXT NOT NULL,
    categoria     TEXT NOT NULL DEFAULT '',
    fornecedor_id INTEGER REFERENCES fornecedores(id) ON DELETE SET NULL,
    compra_id     INTEGER REFERENCES compras(id) ON DELETE CASCADE,
    valor         INTEGER NOT NULL DEFAULT 0,
    vencimento    TEXT NOT NULL,
    pago_em       TEXT,
    forma         TEXT,
    observacao    TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_contas_vencimento ON contas_a_pagar(pago_em, vencimento);

CREATE TABLE IF NOT EXISTS ordens (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    numero        INTEGER NOT NULL UNIQUE,
    cliente_id    INTEGER NOT NULL REFERENCES clientes(id),
    aparelho_id   INTEGER NOT NULL REFERENCES aparelhos(id),
    defeito       TEXT NOT NULL DEFAULT '',
    laudo         TEXT NOT NULL DEFAULT '',
    solucao       TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'ORCAMENTO',
    prioridade    TEXT NOT NULL DEFAULT 'NORMAL',
    tecnico       TEXT NOT NULL DEFAULT '',
    entrada_em    TEXT NOT NULL,
    previsao_em   TEXT,
    entregue_em   TEXT,
    valor_servico INTEGER NOT NULL DEFAULT 0,
    desconto      INTEGER NOT NULL DEFAULT 0,
    garantia_dias INTEGER NOT NULL DEFAULT 90,
    observacoes   TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_ordens_status ON ordens(status);
CREATE INDEX IF NOT EXISTS idx_ordens_cliente ON ordens(cliente_id);

CREATE TABLE IF NOT EXISTS itens_os (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem_id       INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
    produto_id        INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
    descricao      TEXT NOT NULL,
    quantidade     INTEGER NOT NULL DEFAULT 1,
    valor_unitario INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_itens_ordem ON itens_os(ordem_id);

CREATE TABLE IF NOT EXISTS movimentos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id    INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    tipo       TEXT NOT NULL,
    quantidade INTEGER NOT NULL,
    motivo     TEXT NOT NULL DEFAULT '',
    ordem_id   INTEGER REFERENCES ordens(id) ON DELETE SET NULL,
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_movimentos_produto ON movimentos(produto_id);

-- Um pagamento pertence a uma ordem **ou** a uma venda: o caixa do dia é um só.
CREATE TABLE IF NOT EXISTS pagamentos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem_id   INTEGER REFERENCES ordens(id) ON DELETE CASCADE,
    venda_id   INTEGER REFERENCES vendas(id) ON DELETE CASCADE,
    caixa_id   INTEGER REFERENCES caixas(id) ON DELETE SET NULL,
    valor      INTEGER NOT NULL,
    forma      TEXT NOT NULL,
    pago_em    TEXT NOT NULL,
    observacao TEXT NOT NULL DEFAULT '',
    parcelas   INTEGER NOT NULL DEFAULT 1,
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (ordem_id IS NOT NULL OR venda_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_pagamentos_ordem ON pagamentos(ordem_id);
CREATE INDEX IF NOT EXISTS idx_pagamentos_venda ON pagamentos(venda_id);
CREATE INDEX IF NOT EXISTS idx_pagamentos_data ON pagamentos(pago_em);

CREATE TABLE IF NOT EXISTS historico_os (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem_id    INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
    de_status   TEXT,
    para_status TEXT NOT NULL,
    em          TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    por         TEXT NOT NULL DEFAULT '',
    nota        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_historico_ordem ON historico_os(ordem_id);

CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

-- As formas de receber são cadastro da loja: nome, taxa da maquininha e prazo.
-- O código é a chave gravada em cada pagamento, então renomear não perde nada.
CREATE TABLE IF NOT EXISTS formas_pagamento (
    codigo     TEXT PRIMARY KEY,
    nome       TEXT NOT NULL,
    em_especie INTEGER NOT NULL DEFAULT 0,
    taxa       REAL NOT NULL DEFAULT 0,
    prazo_dias INTEGER NOT NULL DEFAULT 0,
    parcelavel INTEGER NOT NULL DEFAULT 0,
    a_prazo    INTEGER NOT NULL DEFAULT 0,
    ativo      INTEGER NOT NULL DEFAULT 1,
    posicao    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS itens_checklist (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem_id      INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL,
    descricao     TEXT NOT NULL,
    estado        TEXT NOT NULL DEFAULT 'PENDENTE',
    observacao    TEXT NOT NULL DEFAULT '',
    posicao       INTEGER NOT NULL DEFAULT 0,
    conferido_em  TEXT,
    por           TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_checklist_ordem ON itens_checklist(ordem_id, tipo, posicao);

CREATE TABLE IF NOT EXISTS fotos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem_id  INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
    momento   TEXT NOT NULL,
    arquivo   TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    por       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_fotos_ordem ON fotos(ordem_id, momento, id);

-- O orçamento é a proposta antes do compromisso: pode ter só produto, só
-- serviço, ou os dois. Tem tabela própria, e não um rascunho de venda, porque
-- proposta não mexe em estoque nem em caixa — e porque um orçamento recusado
-- também é informação.
--
-- Aprovado, ele gera uma venda ou uma ordem de serviço, e passa a apontar
-- para ela: a partir daí quem manda no dinheiro é o documento gerado. O
-- orçamento vira histórico do que foi combinado.
CREATE TABLE IF NOT EXISTS orcamentos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    numero        INTEGER NOT NULL UNIQUE,
    cliente_id    INTEGER REFERENCES clientes(id) ON DELETE SET NULL,
    aparelho_id   INTEGER REFERENCES aparelhos(id) ON DELETE SET NULL,
    vendedor      TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'ABERTO',
    desconto      INTEGER NOT NULL DEFAULT 0,
    -- Até quando o preço vale. Sem isso, um orçamento de seis meses atrás
    -- volta para o balcão como se ainda valesse.
    validade_ate  TEXT,
    prazo_entrega TEXT NOT NULL DEFAULT '',
    observacao    TEXT NOT NULL DEFAULT '',
    criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    respondido_em TEXT,
    venda_id      INTEGER REFERENCES vendas(id) ON DELETE SET NULL,
    ordem_id      INTEGER REFERENCES ordens(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_orcamentos_status ON orcamentos(status, criado_em);
CREATE INDEX IF NOT EXISTS idx_orcamentos_cliente ON orcamentos(cliente_id);

-- A linha do orçamento guarda a descrição e o preço do dia, mesmo quando
-- aponta para um produto: o preço do produto muda, e o que foi prometido ao
-- cliente não pode mudar junto.
CREATE TABLE IF NOT EXISTS itens_orcamento (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    orcamento_id   INTEGER NOT NULL REFERENCES orcamentos(id) ON DELETE CASCADE,
    tipo           TEXT NOT NULL DEFAULT 'PRODUTO',
    produto_id     INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
    descricao      TEXT NOT NULL,
    quantidade     INTEGER NOT NULL DEFAULT 1,
    valor_unitario INTEGER NOT NULL DEFAULT 0,
    desconto       INTEGER NOT NULL DEFAULT 0,
    custo_unitario INTEGER NOT NULL DEFAULT 0,
    posicao        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_itens_orcamento ON itens_orcamento(orcamento_id, posicao, id);

-- O texto que a loja escreve uma vez e reaproveita. Os campos entre chaves
-- são trocados pelos dados do atendimento na hora de gerar o contrato.
CREATE TABLE IF NOT EXISTS modelos_contrato (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo      TEXT NOT NULL DEFAULT 'SERVICO',
    nome      TEXT NOT NULL,
    corpo     TEXT NOT NULL DEFAULT '',
    padrao    INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_modelos_contrato ON modelos_contrato(tipo, padrao DESC, nome);

-- O contrato guarda o texto **já resolvido**, e não uma referência ao modelo:
-- corrigir o modelo amanhã não pode reescrever o que o cliente assinou hoje.
CREATE TABLE IF NOT EXISTS contratos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    numero              INTEGER NOT NULL UNIQUE,
    tipo                TEXT NOT NULL DEFAULT 'SERVICO',
    modelo_id           INTEGER REFERENCES modelos_contrato(id) ON DELETE SET NULL,
    cliente_id          INTEGER REFERENCES clientes(id) ON DELETE SET NULL,
    aparelho_id         INTEGER REFERENCES aparelhos(id) ON DELETE SET NULL,
    ordem_id            INTEGER REFERENCES ordens(id) ON DELETE SET NULL,
    venda_id            INTEGER REFERENCES vendas(id) ON DELETE SET NULL,
    titulo              TEXT NOT NULL DEFAULT '',
    corpo               TEXT NOT NULL DEFAULT '',
    valor               INTEGER NOT NULL DEFAULT 0,
    entrada             INTEGER NOT NULL DEFAULT 0,
    parcelas            INTEGER NOT NULL DEFAULT 0,
    primeiro_vencimento TEXT,
    inicio              TEXT,
    fim                 TEXT,
    observacao          TEXT NOT NULL DEFAULT '',
    criado_em           TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    assinado_em         TEXT
);
CREATE INDEX IF NOT EXISTS idx_contratos_tipo ON contratos(tipo, criado_em);
CREATE INDEX IF NOT EXISTS idx_contratos_cliente ON contratos(cliente_id);
CREATE INDEX IF NOT EXISTS idx_contratos_vigencia ON contratos(fim);

-- O logotipo mora no banco, e não num arquivo ao lado: assim ele acompanha a
-- cópia de segurança sem esforço e aparece também no caixa que abre o banco
-- por uma pasta da rede, sem precisar copiar imagem nenhuma para lá.
-- Cada nota enviada à Focus NFe, com o que ela respondeu. Guardar aqui é o
-- que permite reabrir o XML meses depois, conferir o que foi recusado e não
-- emitir duas vezes o mesmo documento.
CREATE TABLE IF NOT EXISTS notas_fiscais (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    referencia    TEXT NOT NULL UNIQUE,
    tipo          TEXT NOT NULL DEFAULT 'NFE',
    venda_id      INTEGER REFERENCES vendas(id) ON DELETE SET NULL,
    ordem_id      INTEGER REFERENCES ordens(id) ON DELETE SET NULL,
    status        TEXT NOT NULL DEFAULT '',
    numero        TEXT NOT NULL DEFAULT '',
    serie         TEXT NOT NULL DEFAULT '',
    chave         TEXT NOT NULL DEFAULT '',
    mensagem      TEXT NOT NULL DEFAULT '',
    caminho_xml   TEXT NOT NULL DEFAULT '',
    caminho_pdf   TEXT NOT NULL DEFAULT '',
    ambiente      TEXT NOT NULL DEFAULT 'homologacao',
    valor         INTEGER NOT NULL DEFAULT 0,
    enviada_em    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizada_em TEXT,
    cancelada_em  TEXT
);
CREATE INDEX IF NOT EXISTS idx_notas_status ON notas_fiscais(status, enviada_em);
CREATE INDEX IF NOT EXISTS idx_notas_venda ON notas_fiscais(venda_id);
CREATE INDEX IF NOT EXISTS idx_notas_ordem ON notas_fiscais(ordem_id);

CREATE TABLE IF NOT EXISTS arquivos_loja (
    chave         TEXT PRIMARY KEY,
    tipo          TEXT NOT NULL DEFAULT 'image/png',
    dado          BLOB NOT NULL,
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""


class BancoMaisNovo(Exception):
    """O banco foi gravado por uma versão mais nova do que este programa.

    É o engano mais caro possível numa atualização, e o mais silencioso: um
    executável antigo abre o banco já migrado, não reconhece as tabelas novas,
    e passa a gravar como se elas não existissem. Acontece de verdade quando a
    loja tem dois computadores no mesmo banco da rede e só um foi atualizado.

    Recusar a abertura é a única resposta segura. O programa antigo não tem
    como saber o que a versão nova mudou.
    """

    def __init__(self, do_banco: int, do_programa: int) -> None:
        super().__init__(
            f"Este banco foi criado por uma versão mais nova do AssisTec "
            f"(esquema {do_banco}; este programa entende até o {do_programa}).\n\n"
            "Atualize este computador antes de abrir. Abrir assim mesmo faria o "
            "sistema gravar sem enxergar o que a versão nova acrescentou."
        )
        self.do_banco = do_banco
        self.do_programa = do_programa


def caminho_padrao() -> Path:
    """Onde o banco fica gravado.

    ``ASSISTEC_DB`` tem prioridade: é assim que a loja aponta o sistema para uma
    pasta compartilhada na rede quando quer usar o mesmo cadastro em mais de um
    computador. Sem ela, vale a pasta de dados do usuário no Windows.
    """
    escolhido = os.environ.get("ASSISTEC_DB")
    if escolhido:
        return Path(escolhido)

    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    raiz = Path(base) if base else Path.home() / ".local" / "share"
    return raiz / "AssisTec" / "assistec.db"


#: Quanto tempo esperar por uma escrita de outro programa antes de desistir.
#: Com o caixa em outro computador, duas gravações ao mesmo tempo deixaram de
#: ser hipótese; sem esta espera, a segunda morre com "database is locked".
ESPERA_MS = 8000

#: Marca gravada no próprio banco quando ele é aberto pela rede uma vez.
CHAVE_COMPARTILHADO = "banco_compartilhado"


def copia_antes_de_migrar(
    conexao: sqlite3.Connection, caminho: Path | str, de: int, para: int
) -> Path | None:
    """Guarda o banco como está, antes de a migração encostar nele.

    A cópia diária já existe, mas ela é do dia — e uma atualização acontece
    justo depois de o sistema ter rodado a manhã inteira. Esta é do instante
    anterior à conversão, e fica com o número do esquema no nome para que dê
    para saber a qual versão ela pertence.

    Devolve ``None`` quando não há o que copiar: banco em memória, ou banco
    novo em folha, que não tem dado nenhum a perder.
    """
    if str(caminho) == ":memory:" or de <= 0:
        return None

    from . import backup

    destino = backup.pasta_de_backups(Path(caminho)) / f"antes-do-esquema-{para}.db"
    if destino.exists():
        # Já existe: a conversão foi tentada antes e não chegou ao fim. A
        # cópia boa é a primeira, e sobrescrevê-la com o estado meio
        # convertido apagaria justamente o que salvaria a loja.
        return destino

    try:
        return backup.gravar_copia(conexao, destino)
    except (OSError, sqlite3.Error):
        # Sem espaço ou sem permissão. A migração segue: recusar a abertura
        # por causa da cópia deixaria a loja parada por precaução.
        return None


def em_rede(caminho: Path | str) -> bool:
    r"""Diz se o arquivo está na pasta de outro computador.

    Caminho de rede reconhecido de duas formas: o ``\\servidor\pasta`` escrito
    direto, e a letra de unidade mapeada — que só o Windows sabe classificar.
    """
    texto = str(caminho)
    if texto.startswith(("\\\\", "//")):
        return True

    unidade = os.path.splitdrive(texto)[0]
    if not unidade or os.name != "nt":
        return False

    try:
        import ctypes

        #: 4 é DRIVE_REMOTE na API do Windows.
        return ctypes.windll.kernel32.GetDriveTypeW(unidade + "\\") == 4
    except (AttributeError, OSError):  # pragma: no cover - fora do Windows
        return False


def conectar(caminho: Path | str | None = None) -> sqlite3.Connection:
    """Abre o banco, criando as tabelas na primeira execução.

    Use ``':memory:'`` nos testes.

    O modo de diário depende de **onde o arquivo está**. Na máquina, o WAL
    deixa o sistema ler enquanto grava. Numa pasta compartilhada, o WAL não
    funciona: ele coordena os programas por memória compartilhada, que não
    atravessa a rede — e um banco em WAL aberto por dois computadores corrompe.
    Por isso o banco que já foi alcançado pela rede fica marcado, e volta a
    abrir fora do WAL mesmo no computador que o hospeda.
    """
    alvo = caminho or caminho_padrao()
    na_rede = False

    if alvo != ":memory:":
        alvo = Path(alvo)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        na_rede = em_rede(alvo)

    conexao = sqlite3.connect(str(alvo), detect_types=0, timeout=ESPERA_MS / 1000)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute(f"PRAGMA busy_timeout = {ESPERA_MS}")
    conexao.execute("PRAGMA journal_mode = " + ("DELETE" if na_rede else "WAL"))

    _preparar(conexao, alvo)

    if na_rede:
        _marcar_compartilhado(conexao)
    elif _foi_compartilhado(conexao):
        # Alguém já abriu este banco pela rede: voltar ao WAL agora deixaria
        # aquele computador sem conseguir abrir.
        conexao.execute("PRAGMA journal_mode = DELETE")

    return conexao


def _foi_compartilhado(conexao: sqlite3.Connection) -> bool:
    linha = conexao.execute(
        "SELECT valor FROM config WHERE chave = ?", (CHAVE_COMPARTILHADO,)
    ).fetchone()
    return bool(linha and linha["valor"] == "1")


def _marcar_compartilhado(conexao: sqlite3.Connection) -> None:
    with conexao:
        conexao.execute(
            """INSERT INTO config (chave, valor) VALUES (?, '1')
               ON CONFLICT(chave) DO UPDATE SET valor='1'""",
            (CHAVE_COMPARTILHADO,),
        )


def _preparar(conexao: sqlite3.Connection, caminho: Path | str = ":memory:") -> None:
    """Cria o que falta e converte o que mudou de forma.

    A versão é lida **antes** de aplicar o esquema: parte da migração precisa
    acontecer com as tabelas ainda no formato antigo — um índice novo sobre uma
    coluna que ainda não foi renomeada faria o programa nem abrir.

    Antes de converter qualquer coisa, duas travas: recusar banco mais novo do
    que este programa, e guardar uma cópia do estado atual.
    """
    versao = conexao.execute("PRAGMA user_version").fetchone()[0]

    if versao > VERSAO_ESQUEMA:
        raise BancoMaisNovo(versao, VERSAO_ESQUEMA)

    if versao < VERSAO_ESQUEMA:
        copia_antes_de_migrar(conexao, caminho, versao, VERSAO_ESQUEMA)

    if versao < 4:
        _renomear_pecas_para_produtos(conexao)
        _unificar_pagamentos(conexao)

    if versao < 5:
        _acrescentar_avaliacao_do_seminovo(conexao)

    if versao < 7:
        _acrescentar_cadastro_completo(conexao)

    if versao < 8:
        _criar_equipe(conexao)

    conexao.executescript(ESQUEMA)

    # As migrações são aplicadas em ordem. Como o esquema acima usa
    # "CREATE TABLE IF NOT EXISTS", tabelas novas nascem prontas em bancos
    # novos e antigos; os blocos abaixo tratam o que muda em tabela existente.
    if versao < 2:
        # Versão 2 acrescentou os checklists de entrada e de bancada. A tabela
        # é criada pelo esquema; nada a converter nos dados já gravados.
        pass

    if versao < 3:
        # Versão 3 acrescentou as fotos do aparelho. Os arquivos ficam em disco,
        # ao lado do banco; aqui só a tabela que aponta para eles.
        pass

    if versao < 9:
        # Versão 9 acrescentou os orçamentos. As duas tabelas nascem do esquema
        # acima; não há nada a converter, porque antes disso a proposta só
        # existia no papel.
        pass

    if versao < 10:
        # Versão 10 acrescentou os contratos. Nada a converter: o que existia
        # antes era o termo de garantia impresso junto da ficha da ordem, e ele
        # continua onde estava.
        pass

    if versao < 11:
        # Versão 11 acrescentou o logotipo. A tabela nasce vazia; quem não
        # subir imagem nenhuma continua vendo só o nome da loja.
        pass

    if versao < 12:
        _acrescentar_campos_fiscais(conexao)

    if versao < 13:
        # Versão 13 acrescentou o registro das notas emitidas. A tabela nasce
        # do esquema acima; quem ainda não emitiu nada não sente diferença.
        pass

    # A tabela de formas nasce vazia; sem as formas padrão o balcão não teria
    # como receber nada na primeira abertura.
    _semear_formas_de_pagamento(conexao)
    _semear_modelos_de_contrato(conexao)

    if versao < VERSAO_ESQUEMA:
        conexao.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA}")

    conexao.commit()


def _semear_modelos_de_contrato(conexao: sqlite3.Connection) -> None:
    """Põe os modelos de fábrica quando o tipo ainda não tem nenhum.

    Por tipo, e não por tabela vazia: assim uma loja que apagou o modelo de
    garantia estendida não o vê voltar, mas quem atualizar o sistema ganha os
    tipos novos sem precisar escrever tudo do zero.
    """
    from .contratos import MODELOS_PADRAO

    tipos = {
        linha["tipo"] for linha in conexao.execute("SELECT DISTINCT tipo FROM modelos_contrato")
    }
    semeados_antes = {
        linha["valor"]
        for linha in conexao.execute(
            "SELECT valor FROM config WHERE chave = 'modelos_contrato_semeados'"
        )
    }
    ja_semeados = tipos | {t for texto in semeados_antes for t in texto.split(",") if t}

    novos = [(tipo, nome, corpo) for tipo, nome, corpo in MODELOS_PADRAO if tipo not in ja_semeados]
    if not novos:
        return

    conexao.executemany(
        "INSERT INTO modelos_contrato (tipo, nome, corpo, padrao) VALUES (?,?,?,1)",
        novos,
    )
    conexao.execute(
        """INSERT INTO config (chave, valor) VALUES ('modelos_contrato_semeados', ?)
           ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor""",
        (",".join(sorted(ja_semeados | {tipo for tipo, _, _ in novos})),),
    )


def _acrescentar_campos_fiscais(conexao: sqlite3.Connection) -> None:
    """Versão 12: o que a nota fiscal exige de cada produto.

    Todos entram vazios: nenhum produto vira inválido da noite para o dia, e a
    tela de Produtos passa a mostrar quais ainda não podem ir para uma nota.
    """
    if "produtos" not in _tabelas(conexao):
        return

    existentes = _colunas(conexao, "produtos")
    novas = (
        ("ncm", "TEXT NOT NULL DEFAULT ''"),
        ("cest", "TEXT NOT NULL DEFAULT ''"),
        ("cfop", "TEXT NOT NULL DEFAULT ''"),
        ("unidade", "TEXT NOT NULL DEFAULT ''"),
        ("origem", "TEXT NOT NULL DEFAULT ''"),
        ("csosn", "TEXT NOT NULL DEFAULT ''"),
        ("cst_icms", "TEXT NOT NULL DEFAULT ''"),
        ("cst_pis", "TEXT NOT NULL DEFAULT ''"),
        ("cst_cofins", "TEXT NOT NULL DEFAULT ''"),
        ("aliquota_icms", "REAL NOT NULL DEFAULT 0"),
        ("aliquota_pis", "REAL NOT NULL DEFAULT 0"),
        ("aliquota_cofins", "REAL NOT NULL DEFAULT 0"),
        ("codigo_servico", "TEXT NOT NULL DEFAULT ''"),
        ("codigo_nbs", "TEXT NOT NULL DEFAULT ''"),
        ("aliquota_iss", "REAL NOT NULL DEFAULT 0"),
    )

    for nome, tipo in novas:
        if nome not in existentes:
            conexao.execute(f"ALTER TABLE produtos ADD COLUMN {nome} {tipo}")


def _colunas(conexao: sqlite3.Connection, tabela: str) -> set[str]:
    return {linha["name"] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}


def _tabelas(conexao: sqlite3.Connection) -> set[str]:
    return {
        linha["name"]
        for linha in conexao.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }


#: Colunas que a versão 4 acrescentou ao catálogo de produtos.
_COLUNAS_DA_LOJA = (
    ("tipo", "TEXT NOT NULL DEFAULT 'PECA'"),
    ("marca", "TEXT NOT NULL DEFAULT ''"),
    ("codigo_barras", "TEXT NOT NULL DEFAULT ''"),
    ("controla_serie", "INTEGER NOT NULL DEFAULT 0"),
    ("garantia_dias", "INTEGER NOT NULL DEFAULT 0"),
    ("ativo", "INTEGER NOT NULL DEFAULT 1"),
)


def _renomear_pecas_para_produtos(conexao: sqlite3.Connection) -> None:
    """Versão 4, primeira metade: ``pecas`` vira ``produtos``.

    A loja não vende só peça de reparo — vende acessório e aparelho pela mesma
    prateleira. Renomear a tabela preserva os ids, então nada precisa ser
    religado: as ordens continuam apontando para o mesmo item.

    Roda antes do esquema porque os índices novos usam ``produto_id``, coluna
    que só existe depois desta troca.
    """
    tabelas = _tabelas(conexao)
    if "pecas" not in tabelas:
        return

    # Renomear tabela referenciada por chave estrangeira exige a checagem
    # desligada; o SQLite reescreve as referências sozinho.
    conexao.execute("PRAGMA foreign_keys = OFF")
    try:
        if "produtos" in tabelas:
            # Situação de banco meio migrado: a tabela nova existe e está vazia.
            conexao.execute("DROP TABLE produtos")
        conexao.execute("ALTER TABLE pecas RENAME TO produtos")

        for tabela in ("itens_os", "movimentos"):
            if tabela in tabelas and "peca_id" in _colunas(conexao, tabela):
                conexao.execute(f"ALTER TABLE {tabela} RENAME COLUMN peca_id TO produto_id")

        existentes = _colunas(conexao, "produtos")
        for coluna, definicao in _COLUNAS_DA_LOJA:
            if coluna not in existentes:
                conexao.execute(f"ALTER TABLE produtos ADD COLUMN {coluna} {definicao}")

        conexao.commit()
    finally:
        conexao.execute("PRAGMA foreign_keys = ON")


def _unificar_pagamentos(conexao: sqlite3.Connection) -> None:
    """Versão 4, segunda metade: o recebimento deixa de ser só da ordem.

    ``ordem_id`` era obrigatório, e afrouxar uma restrição exige refazer a
    tabela — o SQLite não altera isso no lugar. Também roda antes do esquema:
    o índice de ``venda_id`` não existiria na tabela antiga.
    """
    # Banco novo: a tabela nem existe ainda, o esquema a criará já pronta.
    if "pagamentos" not in _tabelas(conexao):
        return
    if "venda_id" in _colunas(conexao, "pagamentos"):
        return

    conexao.execute("PRAGMA foreign_keys = OFF")
    try:
        conexao.execute("ALTER TABLE pagamentos RENAME TO pagamentos_antigos")
        conexao.executescript(ESQUEMA)
        conexao.execute(
            """INSERT INTO pagamentos (id, ordem_id, valor, forma, pago_em, observacao, criado_em)
               SELECT id, ordem_id, valor, forma, pago_em, observacao, criado_em
                 FROM pagamentos_antigos"""
        )
        conexao.execute("DROP TABLE pagamentos_antigos")
        conexao.commit()
    finally:
        conexao.execute("PRAGMA foreign_keys = ON")


def _acrescentar_avaliacao_do_seminovo(conexao: sqlite3.Connection) -> None:
    """Versão 5: o aparelho usado passa a guardar o laudo da avaliação.

    Grau, saúde da bateria e o resumo do que foi conferido ficam na própria
    unidade — é o que sustenta o preço na revenda meses depois.
    """
    if "series" not in _tabelas(conexao):
        return

    existentes = _colunas(conexao, "series")
    for coluna, definicao in (
        ("grau", "TEXT NOT NULL DEFAULT ''"),
        ("saude_bateria", "INTEGER NOT NULL DEFAULT 0"),
        ("avaliacao", "TEXT NOT NULL DEFAULT ''"),
    ):
        if coluna not in existentes:
            conexao.execute(f"ALTER TABLE series ADD COLUMN {coluna} {definicao}")
    conexao.commit()


def _semear_formas_de_pagamento(conexao: sqlite3.Connection) -> None:
    """Põe as formas padrão na primeira vez, e só na primeira.

    Depois disso a tabela é da loja: se ela apagou o boleto porque não usa, o
    boleto não volta na próxima abertura.
    """
    if conexao.execute("SELECT COUNT(*) FROM formas_pagamento").fetchone()[0]:
        return

    from .dominio import FORMAS_PADRAO

    conexao.executemany(
        """INSERT INTO formas_pagamento
           (codigo, nome, em_especie, taxa, prazo_dias, parcelavel, a_prazo, ativo, posicao)
           VALUES (?,?,?,?,?,?,?,1,?)""",
        [
            (
                f.codigo,
                f.nome,
                int(f.em_especie),
                f.taxa,
                f.prazo_dias,
                int(f.parcelavel),
                int(f.a_prazo),
                f.posicao,
            )
            for f in FORMAS_PADRAO
        ],
    )
    conexao.commit()


#: Campos que a versão 7 acrescentou ao cliente, para a nota fiscal.
_COLUNAS_DO_CLIENTE = (
    ("whatsapp", "TEXT NOT NULL DEFAULT ''"),
    ("whatsapp_secundario", "TEXT NOT NULL DEFAULT ''"),
    ("nascimento", "TEXT"),
    ("juridica", "INTEGER NOT NULL DEFAULT 0"),
    ("inscricao_estadual", "TEXT NOT NULL DEFAULT ''"),
    ("razao_social", "TEXT NOT NULL DEFAULT ''"),
    ("cep", "TEXT NOT NULL DEFAULT ''"),
    ("numero", "TEXT NOT NULL DEFAULT ''"),
    ("complemento", "TEXT NOT NULL DEFAULT ''"),
    ("bairro", "TEXT NOT NULL DEFAULT ''"),
    ("estado", "TEXT NOT NULL DEFAULT ''"),
)


def _acrescentar_cadastro_completo(conexao: sqlite3.Connection) -> None:
    """Versão 7: o cliente passa a caber no que a nota fiscal pede.

    Os cadastros que já existem continuam válidos — ficam como cadastro
    simples, e a tela mostra o que falta quando for preciso emitir nota.
    """
    if "clientes" not in _tabelas(conexao):
        return

    existentes = _colunas(conexao, "clientes")
    for coluna, definicao in _COLUNAS_DO_CLIENTE:
        if coluna not in existentes:
            conexao.execute(f"ALTER TABLE clientes ADD COLUMN {coluna} {definicao}")
    conexao.commit()


def _criar_equipe(conexao: sqlite3.Connection) -> None:
    """Versão 8: técnicos e vendedores viram cadastro.

    Antes eram dois campos de texto nas preferências e um percentual guardado
    à parte. A conversão junta as três fontes — as listas, os percentuais e os
    nomes que já aparecem em ordens e vendas — para que ninguém apareça só
    depois, no meio de um relatório.
    """
    import json

    if "pessoas" not in _tabelas(conexao):
        return
    if conexao.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]:
        return

    def _config(chave: str) -> dict:
        linha = conexao.execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
        if linha is None:
            return {}
        try:
            return json.loads(linha["valor"])
        except (ValueError, TypeError):
            return {}

    loja = _config("loja")
    tecnicos = {str(n).strip() for n in loja.get("tecnicos", []) if str(n).strip()}
    vendedores = {str(n).strip() for n in loja.get("vendedores", []) if str(n).strip()}

    # Quem já atendeu entra mesmo sem estar na lista das preferências.
    tabelas = _tabelas(conexao)
    if "ordens" in tabelas:
        tecnicos.update(
            linha["tecnico"].strip()
            for linha in conexao.execute("SELECT DISTINCT tecnico FROM ordens")
            if (linha["tecnico"] or "").strip()
        )
    if "vendas" in tabelas:
        vendedores.update(
            linha["vendedor"].strip()
            for linha in conexao.execute("SELECT DISTINCT vendedor FROM vendas")
            if (linha["vendedor"] or "").strip()
        )

    percentuais = {str(k): float(v) for k, v in _config("comissoes").items()}

    for nome in sorted(tecnicos | vendedores):
        conexao.execute(
            """INSERT INTO pessoas (nome, tecnico, vendedor, comissao_venda)
               VALUES (?,?,?,?)""",
            (
                nome,
                int(nome in tecnicos),
                int(nome in vendedores),
                percentuais.get(nome, 0.0),
            ),
        )

    conexao.commit()


# ------------------------------------------------------- somente leitura

#: As operações que criam, alteram ou apagam registros. Consultar não está
#: aqui: uma loja sem licença continua vendo, imprimindo e exportando tudo.
ESCRITAS = (
    sqlite3.SQLITE_INSERT,
    sqlite3.SQLITE_UPDATE,
    sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_ALTER_TABLE,
)


def pasta_de_dados() -> Path:
    """A pasta onde o banco e as fotos ficam."""
    return caminho_padrao().parent


def somente_leitura(conexao: sqlite3.Connection, ligado: bool) -> None:
    """Liga ou desliga a trava de escrita do banco.

    Feita no próprio SQLite, e não na interface, porque é a única forma de a
    trava ser completa: toda gravação do sistema passa por aqui, e desabilitar
    botões um a um sempre deixaria um caminho de fora.

    O que ela protege é o combinado comercial, não os dados da loja: consultar,
    imprimir, exportar e fazer cópia de segurança continuam liberados mesmo com
    a licença vencida.
    """
    if not ligado:
        conexao.set_authorizer(None)
        return

    def autorizar(acao, _um, _dois, _tres, _quatro):
        return sqlite3.SQLITE_DENY if acao in ESCRITAS else sqlite3.SQLITE_OK

    conexao.set_authorizer(autorizar)
