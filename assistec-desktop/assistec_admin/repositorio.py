"""Leitura e gravação do banco de administração.

Mesma divisão do sistema da loja: SQL fica aqui, e o resto do programa conversa
com objetos de domínio. Quem chama nunca vê ``sqlite3.Row``.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import date, datetime

from assistec.licenca import Plano

from .dominio import (
    Assinatura,
    Cliente,
    Cobranca,
    EmpresaFocus,
    Instalacao,
    LicencaEmitida,
    Periodicidade,
    SituacaoCliente,
    SituacaoCobranca,
    Versao,
)


def _data(valor) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _momento(valor) -> datetime:
    if not valor:
        return datetime.now()
    try:
        return datetime.fromisoformat(valor)
    except ValueError:
        return datetime.now()


class Repositorio:
    def __init__(self, conexao: sqlite3.Connection) -> None:
        self.conexao = conexao

    # ------------------------------------------------------------ clientes

    def novo_codigo(self) -> str:
        """Um código de loja que ainda não existe.

        Curto o bastante para caber num e-mail e ser lido em voz alta, e
        aleatório o bastante para não sugerir quantos clientes existem — o que
        um contador sequencial entregaria a qualquer um que visse uma licença.
        """
        while True:
            codigo = secrets.token_hex(4)
            ja_existe = self.conexao.execute(
                "SELECT 1 FROM clientes WHERE codigo = ?", (codigo,)
            ).fetchone()
            if not ja_existe:
                return codigo

    def salvar_cliente(self, cliente: Cliente) -> Cliente:
        if not cliente.codigo:
            cliente.codigo = self.novo_codigo()

        campos = (
            cliente.codigo,
            cliente.nome.strip(),
            cliente.fantasia.strip(),
            cliente.documento.strip(),
            cliente.contato.strip(),
            cliente.telefone.strip(),
            cliente.email.strip(),
            cliente.cidade.strip(),
            cliente.estado.strip().upper(),
            cliente.situacao.value,
            cliente.observacoes.strip(),
        )

        if cliente.id is None:
            cursor = self.conexao.execute(
                """INSERT INTO clientes
                   (codigo, nome, fantasia, documento, contato, telefone, email,
                    cidade, estado, situacao, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                campos,
            )
            cliente.id = int(cursor.lastrowid)
        else:
            self.conexao.execute(
                """UPDATE clientes SET codigo = ?, nome = ?, fantasia = ?, documento = ?,
                       contato = ?, telefone = ?, email = ?, cidade = ?, estado = ?,
                       situacao = ?, observacoes = ?
                   WHERE id = ?""",
                (*campos, cliente.id),
            )

        self.conexao.commit()
        return cliente

    def listar_clientes(self, busca: str = "", situacao: SituacaoCliente | None = None) -> list:
        sql = "SELECT * FROM clientes"
        condicoes: list[str] = []
        valores: list = []

        if busca.strip():
            condicoes.append(
                "(nome LIKE ? OR fantasia LIKE ? OR documento LIKE ? OR "
                "cidade LIKE ? OR codigo LIKE ?)"
            )
            alvo = f"%{busca.strip()}%"
            valores.extend([alvo] * 5)

        if situacao is not None:
            condicoes.append("situacao = ?")
            valores.append(situacao.value)

        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY nome COLLATE NOCASE"

        return [self._cliente(linha) for linha in self.conexao.execute(sql, valores)]

    def obter_cliente(self, cliente_id: int) -> Cliente | None:
        linha = self.conexao.execute(
            "SELECT * FROM clientes WHERE id = ?", (cliente_id,)
        ).fetchone()
        return self._cliente(linha) if linha else None

    def cliente_por_codigo(self, codigo: str) -> Cliente | None:
        linha = self.conexao.execute(
            "SELECT * FROM clientes WHERE codigo = ?", (codigo,)
        ).fetchone()
        return self._cliente(linha) if linha else None

    def apagar_cliente(self, cliente_id: int) -> None:
        self.conexao.execute("DELETE FROM clientes WHERE id = ?", (cliente_id,))
        self.conexao.commit()

    @staticmethod
    def _cliente(linha: sqlite3.Row) -> Cliente:
        return Cliente(
            id=linha["id"],
            codigo=linha["codigo"],
            nome=linha["nome"],
            fantasia=linha["fantasia"],
            documento=linha["documento"],
            contato=linha["contato"],
            telefone=linha["telefone"],
            email=linha["email"],
            cidade=linha["cidade"],
            estado=linha["estado"],
            situacao=SituacaoCliente(linha["situacao"]),
            observacoes=linha["observacoes"],
            criado_em=_momento(linha["criado_em"]),
        )

    # --------------------------------------------------------- assinaturas

    def salvar_assinatura(self, assinatura: Assinatura) -> Assinatura:
        campos = (
            assinatura.cliente_id,
            assinatura.plano.value,
            assinatura.periodicidade.value,
            int(assinatura.valor),
            assinatura.inicio.isoformat(),
            int(assinatura.dia_vencimento),
            int(assinatura.tolerancia_dias),
            1 if assinatura.ativa else 0,
            assinatura.observacoes.strip(),
        )

        if assinatura.id is None:
            cursor = self.conexao.execute(
                """INSERT INTO assinaturas
                   (cliente_id, plano, periodicidade, valor, inicio, dia_vencimento,
                    tolerancia_dias, ativa, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (cliente_id) DO UPDATE SET
                       plano = excluded.plano,
                       periodicidade = excluded.periodicidade,
                       valor = excluded.valor,
                       inicio = excluded.inicio,
                       dia_vencimento = excluded.dia_vencimento,
                       tolerancia_dias = excluded.tolerancia_dias,
                       ativa = excluded.ativa,
                       observacoes = excluded.observacoes""",
                campos,
            )
            assinatura.id = int(cursor.lastrowid)
        else:
            self.conexao.execute(
                """UPDATE assinaturas SET cliente_id = ?, plano = ?, periodicidade = ?,
                       valor = ?, inicio = ?, dia_vencimento = ?, tolerancia_dias = ?,
                       ativa = ?, observacoes = ?
                   WHERE id = ?""",
                (*campos, assinatura.id),
            )

        self.conexao.commit()
        return self.assinatura_do_cliente(assinatura.cliente_id) or assinatura

    def assinatura_do_cliente(self, cliente_id: int) -> Assinatura | None:
        linha = self.conexao.execute(
            "SELECT * FROM assinaturas WHERE cliente_id = ?", (cliente_id,)
        ).fetchone()
        if not linha:
            return None
        return Assinatura(
            id=linha["id"],
            cliente_id=linha["cliente_id"],
            plano=Plano(linha["plano"]),
            periodicidade=Periodicidade(linha["periodicidade"]),
            valor=linha["valor"],
            inicio=_data(linha["inicio"]) or date.today(),
            dia_vencimento=linha["dia_vencimento"],
            tolerancia_dias=linha["tolerancia_dias"],
            ativa=bool(linha["ativa"]),
            observacoes=linha["observacoes"],
        )

    # ------------------------------------------------------------ licenças

    def salvar_licenca(self, emitida: LicencaEmitida) -> LicencaEmitida:
        cursor = self.conexao.execute(
            """INSERT INTO licencas
               (cliente_id, plano, emitida_em, vale_ate, tolerancia, maquinas,
                texto, observacao, revogada_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                emitida.cliente_id,
                emitida.plano.value,
                emitida.emitida_em.isoformat(),
                emitida.vale_ate.isoformat(),
                int(emitida.tolerancia),
                json.dumps(emitida.maquinas),
                emitida.texto,
                emitida.observacao.strip(),
                emitida.revogada_em.isoformat() if emitida.revogada_em else None,
            ),
        )
        emitida.id = int(cursor.lastrowid)
        self.conexao.commit()
        return emitida

    def listar_licencas(self, cliente_id: int | None = None) -> list:
        sql = "SELECT * FROM licencas"
        valores: list = []
        if cliente_id is not None:
            sql += " WHERE cliente_id = ?"
            valores.append(cliente_id)
        sql += " ORDER BY emitida_em DESC, id DESC"
        return [self._licenca(linha) for linha in self.conexao.execute(sql, valores)]

    def licenca_vigente(self, cliente_id: int) -> LicencaEmitida | None:
        """A última licença não revogada — é a que a loja deve estar usando."""
        for emitida in self.listar_licencas(cliente_id):
            if not emitida.revogada:
                return emitida
        return None

    def revogar_licenca(self, licenca_id: int, quando: date | None = None) -> None:
        self.conexao.execute(
            "UPDATE licencas SET revogada_em = ? WHERE id = ?",
            ((quando or date.today()).isoformat(), licenca_id),
        )
        self.conexao.commit()

    @staticmethod
    def _licenca(linha: sqlite3.Row) -> LicencaEmitida:
        try:
            maquinas = json.loads(linha["maquinas"] or "[]")
        except ValueError:
            maquinas = []
        return LicencaEmitida(
            id=linha["id"],
            cliente_id=linha["cliente_id"],
            plano=Plano(linha["plano"]),
            emitida_em=_data(linha["emitida_em"]) or date.today(),
            vale_ate=_data(linha["vale_ate"]) or date.today(),
            tolerancia=linha["tolerancia"],
            maquinas=[str(item) for item in maquinas],
            texto=linha["texto"],
            observacao=linha["observacao"],
            revogada_em=_data(linha["revogada_em"]),
        )

    # ----------------------------------------------------------- cobranças

    def salvar_cobranca(self, cobranca: Cobranca) -> Cobranca:
        campos = (
            cobranca.cliente_id,
            cobranca.competencia,
            int(cobranca.valor),
            cobranca.vencimento.isoformat(),
            cobranca.pago_em.isoformat() if cobranca.pago_em else None,
            cobranca.situacao.value,
            cobranca.forma.strip(),
            cobranca.observacoes.strip(),
        )

        if cobranca.id is None:
            cursor = self.conexao.execute(
                """INSERT INTO cobrancas
                   (cliente_id, competencia, valor, vencimento, pago_em, situacao,
                    forma, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                campos,
            )
            cobranca.id = int(cursor.lastrowid)
        else:
            self.conexao.execute(
                """UPDATE cobrancas SET cliente_id = ?, competencia = ?, valor = ?,
                       vencimento = ?, pago_em = ?, situacao = ?, forma = ?, observacoes = ?
                   WHERE id = ?""",
                (*campos, cobranca.id),
            )

        self.conexao.commit()
        return cobranca

    def listar_cobrancas(
        self,
        cliente_id: int | None = None,
        situacao: SituacaoCobranca | None = None,
        ate: date | None = None,
    ) -> list:
        sql = "SELECT * FROM cobrancas"
        condicoes: list[str] = []
        valores: list = []

        if cliente_id is not None:
            condicoes.append("cliente_id = ?")
            valores.append(cliente_id)
        if situacao is not None:
            condicoes.append("situacao = ?")
            valores.append(situacao.value)
        if ate is not None:
            condicoes.append("vencimento <= ?")
            valores.append(ate.isoformat())

        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY vencimento DESC, id DESC"

        return [self._cobranca(linha) for linha in self.conexao.execute(sql, valores)]

    def cobranca_da_competencia(self, cliente_id: int, competencia: str) -> Cobranca | None:
        linha = self.conexao.execute(
            "SELECT * FROM cobrancas WHERE cliente_id = ? AND competencia = ?",
            (cliente_id, competencia),
        ).fetchone()
        return self._cobranca(linha) if linha else None

    def apagar_cobranca(self, cobranca_id: int) -> None:
        self.conexao.execute("DELETE FROM cobrancas WHERE id = ?", (cobranca_id,))
        self.conexao.commit()

    @staticmethod
    def _cobranca(linha: sqlite3.Row) -> Cobranca:
        return Cobranca(
            id=linha["id"],
            cliente_id=linha["cliente_id"],
            competencia=linha["competencia"],
            valor=linha["valor"],
            vencimento=_data(linha["vencimento"]) or date.today(),
            pago_em=_data(linha["pago_em"]),
            situacao=SituacaoCobranca(linha["situacao"]),
            forma=linha["forma"],
            observacoes=linha["observacoes"],
        )

    # -------------------------------------------------------- Focus NFe

    def salvar_empresa_focus(self, empresa: EmpresaFocus) -> EmpresaFocus:
        self.conexao.execute(
            """INSERT INTO empresas_focus
               (cliente_id, empresa_id, cnpj, razao_social, token_producao,
                token_homologacao, certificado_de, certificado_ate, observacoes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (cliente_id) DO UPDATE SET
                   empresa_id = excluded.empresa_id,
                   cnpj = excluded.cnpj,
                   razao_social = excluded.razao_social,
                   token_producao = excluded.token_producao,
                   token_homologacao = excluded.token_homologacao,
                   certificado_de = excluded.certificado_de,
                   certificado_ate = excluded.certificado_ate,
                   observacoes = excluded.observacoes""",
            (
                empresa.cliente_id,
                empresa.empresa_id,
                empresa.cnpj,
                empresa.razao_social,
                empresa.token_producao,
                empresa.token_homologacao,
                empresa.certificado_de.isoformat() if empresa.certificado_de else None,
                empresa.certificado_ate.isoformat() if empresa.certificado_ate else None,
                empresa.observacoes.strip(),
            ),
        )
        self.conexao.commit()
        return self.empresa_focus_do_cliente(empresa.cliente_id) or empresa

    def empresa_focus_do_cliente(self, cliente_id: int) -> EmpresaFocus | None:
        linha = self.conexao.execute(
            "SELECT * FROM empresas_focus WHERE cliente_id = ?", (cliente_id,)
        ).fetchone()
        return self._empresa(linha) if linha else None

    def listar_empresas_focus(self) -> list:
        return [
            self._empresa(linha)
            for linha in self.conexao.execute("SELECT * FROM empresas_focus ORDER BY id")
        ]

    @staticmethod
    def _empresa(linha: sqlite3.Row) -> EmpresaFocus:
        return EmpresaFocus(
            id=linha["id"],
            cliente_id=linha["cliente_id"],
            empresa_id=linha["empresa_id"],
            cnpj=linha["cnpj"],
            razao_social=linha["razao_social"],
            token_producao=linha["token_producao"],
            token_homologacao=linha["token_homologacao"],
            certificado_de=_data(linha["certificado_de"]),
            certificado_ate=_data(linha["certificado_ate"]),
            criada_em=_momento(linha["criada_em"]),
            observacoes=linha["observacoes"],
        )

    # -------------------------------------------------------- instalações

    def registrar_instalacao(self, instalacao: Instalacao) -> None:
        """Guarda a máquina, ou só atualiza a última vez que ela apareceu."""
        self.conexao.execute(
            """INSERT INTO instalacoes (cliente_id, impressao, descricao, versao)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (cliente_id, impressao) DO UPDATE SET
                   descricao = excluded.descricao,
                   versao = excluded.versao,
                   ultima_vez = datetime('now', 'localtime')""",
            (
                instalacao.cliente_id,
                instalacao.impressao,
                instalacao.descricao.strip(),
                instalacao.versao.strip(),
            ),
        )
        self.conexao.commit()

    def listar_instalacoes(self, cliente_id: int | None = None) -> list:
        sql = "SELECT * FROM instalacoes"
        valores: list = []
        if cliente_id is not None:
            sql += " WHERE cliente_id = ?"
            valores.append(cliente_id)
        sql += " ORDER BY ultima_vez DESC"

        return [
            Instalacao(
                id=linha["id"],
                cliente_id=linha["cliente_id"],
                impressao=linha["impressao"],
                descricao=linha["descricao"],
                versao=linha["versao"],
                primeira_vez=_momento(linha["primeira_vez"]),
                ultima_vez=_momento(linha["ultima_vez"]),
            )
            for linha in self.conexao.execute(sql, valores)
        ]

    def apagar_instalacao(self, instalacao_id: int) -> None:
        self.conexao.execute("DELETE FROM instalacoes WHERE id = ?", (instalacao_id,))
        self.conexao.commit()

    # ------------------------------------------------------------ versões

    def salvar_versao(self, versao: Versao) -> Versao:
        campos = (
            versao.numero.strip(),
            versao.publicada_em.isoformat(),
            1 if versao.obrigatoria else 0,
            versao.notas.strip(),
            versao.endereco.strip(),
        )
        if versao.id is None:
            cursor = self.conexao.execute(
                """INSERT INTO versoes (numero, publicada_em, obrigatoria, notas, endereco)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (numero) DO UPDATE SET
                       publicada_em = excluded.publicada_em,
                       obrigatoria = excluded.obrigatoria,
                       notas = excluded.notas,
                       endereco = excluded.endereco""",
                campos,
            )
            versao.id = int(cursor.lastrowid)
        else:
            self.conexao.execute(
                """UPDATE versoes SET numero = ?, publicada_em = ?, obrigatoria = ?,
                       notas = ?, endereco = ? WHERE id = ?""",
                (*campos, versao.id),
            )
        self.conexao.commit()
        return versao

    def listar_versoes(self) -> list:
        return [
            Versao(
                id=linha["id"],
                numero=linha["numero"],
                publicada_em=_data(linha["publicada_em"]) or date.today(),
                obrigatoria=bool(linha["obrigatoria"]),
                notas=linha["notas"],
                endereco=linha["endereco"],
            )
            for linha in self.conexao.execute(
                "SELECT * FROM versoes ORDER BY publicada_em DESC, id DESC"
            )
        ]

    def apagar_versao(self, versao_id: int) -> None:
        self.conexao.execute("DELETE FROM versoes WHERE id = ?", (versao_id,))
        self.conexao.commit()

    # ------------------------------------------------------------- config

    def ler_config(self, chave: str, padrao: str = "") -> str:
        linha = self.conexao.execute(
            "SELECT valor FROM config WHERE chave = ?", (chave,)
        ).fetchone()
        return linha["valor"] if linha else padrao

    def gravar_config(self, chave: str, valor: str) -> None:
        self.conexao.execute(
            """INSERT INTO config (chave, valor) VALUES (?, ?)
               ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor""",
            (chave, valor),
        )
        self.conexao.commit()


__all__ = ["Repositorio"]
