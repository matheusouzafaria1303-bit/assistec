"""Banco do sistema de administração.

Fica numa pasta própria, separada do banco das lojas. A separação não é
organizacional: é para que a cópia de segurança que um cliente eventualmente
receba nunca carregue o cadastro comercial dos outros.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

VERSAO_ESQUEMA = 1

ESQUEMA = """
-- A loja que comprou o sistema. O código é o que vai dentro da licença: é
-- gerado uma vez e não muda, para que renomear a loja não invalide o que já
-- está instalado nela.
CREATE TABLE IF NOT EXISTS clientes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo      TEXT NOT NULL UNIQUE,
    nome        TEXT NOT NULL,
    fantasia    TEXT NOT NULL DEFAULT '',
    documento   TEXT NOT NULL DEFAULT '',
    contato     TEXT NOT NULL DEFAULT '',
    telefone    TEXT NOT NULL DEFAULT '',
    email       TEXT NOT NULL DEFAULT '',
    cidade      TEXT NOT NULL DEFAULT '',
    estado      TEXT NOT NULL DEFAULT '',
    situacao    TEXT NOT NULL DEFAULT 'PROSPECTO',
    observacoes TEXT NOT NULL DEFAULT '',
    criado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Uma assinatura por cliente. O valor é do período inteiro, em centavos.
CREATE TABLE IF NOT EXISTS assinaturas (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id     INTEGER NOT NULL UNIQUE REFERENCES clientes(id) ON DELETE CASCADE,
    plano          TEXT NOT NULL DEFAULT 'COMPLETO',
    periodicidade  TEXT NOT NULL DEFAULT 'MENSAL',
    valor          INTEGER NOT NULL DEFAULT 0,
    inicio         TEXT NOT NULL,
    dia_vencimento INTEGER NOT NULL DEFAULT 10,
    tolerancia_dias INTEGER NOT NULL DEFAULT 7,
    ativa          INTEGER NOT NULL DEFAULT 1,
    observacoes    TEXT NOT NULL DEFAULT ''
);

-- Toda licença assinada fica guardada com o texto entregue. Reenviar o mesmo
-- é melhor do que emitir outro: duas licenças válidas para a mesma loja é
-- exatamente o que não se quer espalhar.
CREATE TABLE IF NOT EXISTS licencas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id  INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    plano       TEXT NOT NULL DEFAULT 'COMPLETO',
    emitida_em  TEXT NOT NULL,
    vale_ate    TEXT NOT NULL,
    tolerancia  INTEGER NOT NULL DEFAULT 7,
    maquinas    TEXT NOT NULL DEFAULT '',
    texto       TEXT NOT NULL,
    observacao  TEXT NOT NULL DEFAULT '',
    revogada_em TEXT
);

CREATE INDEX IF NOT EXISTS idx_licencas_cliente ON licencas(cliente_id);

-- As parcelas. A competência (AAAA-MM) é o que identifica a parcela, e por
-- isso é única por cliente: gerar o mesmo mês duas vezes seria cobrar duas.
CREATE TABLE IF NOT EXISTS cobrancas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id  INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    competencia TEXT NOT NULL,
    valor       INTEGER NOT NULL DEFAULT 0,
    vencimento  TEXT NOT NULL,
    pago_em     TEXT,
    situacao    TEXT NOT NULL DEFAULT 'ABERTA',
    forma       TEXT NOT NULL DEFAULT '',
    observacoes TEXT NOT NULL DEFAULT '',
    UNIQUE (cliente_id, competencia)
);

-- O cadastro da loja na Focus NFe, com os tokens que ela devolveu.
CREATE TABLE IF NOT EXISTS empresas_focus (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id         INTEGER NOT NULL UNIQUE REFERENCES clientes(id) ON DELETE CASCADE,
    empresa_id         TEXT NOT NULL DEFAULT '',
    cnpj               TEXT NOT NULL DEFAULT '',
    razao_social       TEXT NOT NULL DEFAULT '',
    token_producao     TEXT NOT NULL DEFAULT '',
    token_homologacao  TEXT NOT NULL DEFAULT '',
    certificado_de     TEXT,
    certificado_ate    TEXT,
    criada_em          TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    observacoes        TEXT NOT NULL DEFAULT ''
);

-- Onde o sistema de cada loja está rodando. A impressão é a mesma que o
-- sistema da loja calcula e mostra na tela de licença.
CREATE TABLE IF NOT EXISTS instalacoes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id   INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    impressao    TEXT NOT NULL,
    descricao    TEXT NOT NULL DEFAULT '',
    versao       TEXT NOT NULL DEFAULT '',
    primeira_vez TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ultima_vez   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (cliente_id, impressao)
);

-- As versões publicadas do sistema da loja.
CREATE TABLE IF NOT EXISTS versoes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    numero       TEXT NOT NULL UNIQUE,
    publicada_em TEXT NOT NULL,
    obrigatoria  INTEGER NOT NULL DEFAULT 0,
    notas        TEXT NOT NULL DEFAULT '',
    endereco     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


class BancoMaisNovo(Exception):
    """O banco foi gravado por uma versão mais nova deste programa.

    Mesma trava do sistema da loja, e pelo mesmo motivo: um programa antigo que
    abre um banco já migrado grava sem enxergar o que foi acrescentado.
    """

    def __init__(self, do_banco: int, do_programa: int) -> None:
        super().__init__(
            f"Este banco foi criado por uma versão mais nova do AssisTec "
            f"Administração (esquema {do_banco}; este programa entende até o "
            f"{do_programa}).\n\nAtualize o programa antes de abrir."
        )
        self.do_banco = do_banco
        self.do_programa = do_programa


def pasta_de_dados() -> Path:
    """A pasta do sistema de administração, na área do usuário do Windows."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / "AssisTecAdmin"
    return Path.home() / ".assistec-admin"


def caminho_padrao() -> Path:
    return pasta_de_dados() / "admin.db"


def conectar(caminho: str | Path = "") -> sqlite3.Connection:
    """Abre (ou cria) o banco e deixa o esquema no dia."""
    alvo = Path(caminho) if caminho else caminho_padrao()
    if str(alvo) != ":memory:":
        alvo.parent.mkdir(parents=True, exist_ok=True)

    conexao = sqlite3.connect(str(alvo))
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")

    # A conferência de versão vem antes do esquema: se o banco é de uma versão
    # mais nova, este programa não deve encostar nele nem para criar tabela.
    _conferir_versao(conexao)

    conexao.executescript(ESQUEMA)
    _migrar(conexao)
    return conexao


def _conferir_versao(conexao: sqlite3.Connection) -> None:
    versao = conexao.execute("PRAGMA user_version").fetchone()[0]
    if versao > VERSAO_ESQUEMA:
        raise BancoMaisNovo(versao, VERSAO_ESQUEMA)


def _migrar(conexao: sqlite3.Connection) -> None:
    """Leva o banco até a versão atual do esquema.

    Hoje só marca a versão: o esquema nasceu inteiro. A função existe desde já
    para que a primeira mudança tenha lugar certo para entrar, em vez de virar
    um ``ALTER TABLE`` solto no meio do código.
    """
    versao = conexao.execute("PRAGMA user_version").fetchone()[0]
    if versao == VERSAO_ESQUEMA:
        return

    conexao.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA}")
    conexao.commit()


__all__ = [
    "ESQUEMA",
    "VERSAO_ESQUEMA",
    "BancoMaisNovo",
    "caminho_padrao",
    "conectar",
    "pasta_de_dados",
]
