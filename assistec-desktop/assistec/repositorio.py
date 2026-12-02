"""Operações de dados do sistema.

Toda a interface conversa com o banco por aqui. Regras que envolvem mais de uma
tabela — dar baixa no estoque ao usar uma peça, registrar a mudança de etapa de
uma ordem — vivem neste módulo, dentro de uma transação, para que a interface
nunca precise coordená-las.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta

from .dominio import (
    STATUS_ABERTOS,
    STATUS_SEM_COBRANCA,
    Aparelho,
    Caixa,
    Cliente,
    ComissaoPorTipo,
    Compra,
    ContaAPagar,
    Contrato,
    EstadoItem,
    EventoOS,
    FormaPagamento,
    Fornecedor,
    Foto,
    Indicadores,
    ItemChecklist,
    ItemCompra,
    ItemOrcamento,
    ItemOS,
    ItemVenda,
    ModeloContrato,
    MomentoFoto,
    MovimentoCaixa,
    NotaFiscal,
    Orcamento,
    OrdemServico,
    OrigemCompra,
    Pagamento,
    PagamentoComissao,
    Papel,
    Pessoa,
    Prioridade,
    Produto,
    SerieProduto,
    SituacaoSerie,
    Status,
    StatusOrcamento,
    StatusVenda,
    TipoChecklist,
    TipoContrato,
    TipoItemOrcamento,
    TipoMovimento,
    TipoMovimentoCaixa,
    TipoNota,
    TipoProduto,
    Venda,
    forma_desconhecida,
)
from .formato import data_curta, normalizar, reais
from .formato import documento as _documento
from .formato import telefone as _telefone

#: Rótulo das ordens que ainda não têm um técnico responsável.
SEM_TECNICO = "Sem técnico definido"

#: Mesma ideia no balcão: a venda saiu, mas ninguém assinou.
SEM_VENDEDOR = "Sem vendedor definido"

_ABERTOS = tuple(s.value for s in STATUS_ABERTOS)
_SEM_COBRANCA = tuple(s.value for s in STATUS_SEM_COBRANCA)


def _codigo_de(nome: str) -> str:
    """Transforma "Stone Débito 12x" em "STONE_DEBITO_12X"."""
    limpo = normalizar(nome).upper()
    return re.sub(r"[^A-Z0-9]+", "_", limpo).strip("_")


def _para_data(texto: str | None) -> date | None:
    return date.fromisoformat(texto[:10]) if texto else None


def _de_hora(valor: datetime | None) -> str | None:
    return valor.strftime("%Y-%m-%d %H:%M:%S") if valor else None


def _de_data(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None


def _para_hora(texto: str | None) -> datetime:
    if not texto:
        return datetime.now()
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        return datetime.now()


class Repositorio:
    """Fachada de acesso ao banco. Uma instância por aplicação."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        self.conexao = conexao

    # ------------------------------------------------------------- clientes

    #: Colunas do cliente, na ordem em que entram na consulta.
    _CAMPOS_DO_CLIENTE = (
        "nome",
        "documento",
        "telefone",
        "email",
        "endereco",
        "cidade",
        "observacoes",
        "whatsapp",
        "whatsapp_secundario",
        "nascimento",
        "juridica",
        "inscricao_estadual",
        "razao_social",
        "cep",
        "numero",
        "complemento",
        "bairro",
        "estado",
    )

    def salvar_cliente(self, cliente: Cliente) -> int:
        campos = (
            cliente.nome.strip(),
            cliente.documento.strip(),
            cliente.telefone.strip(),
            cliente.email.strip(),
            cliente.endereco.strip(),
            cliente.cidade.strip(),
            cliente.observacoes.strip(),
            cliente.whatsapp.strip(),
            cliente.whatsapp_secundario.strip(),
            _de_data(cliente.nascimento),
            int(bool(cliente.juridica)),
            cliente.inscricao_estadual.strip(),
            cliente.razao_social.strip(),
            cliente.cep.strip(),
            cliente.numero.strip(),
            cliente.complemento.strip(),
            cliente.bairro.strip(),
            cliente.estado.strip().upper(),
        )
        colunas = ", ".join(self._CAMPOS_DO_CLIENTE)
        marcadores = ", ".join("?" * len(self._CAMPOS_DO_CLIENTE))
        atribuicoes = ", ".join(f"{campo}=?" for campo in self._CAMPOS_DO_CLIENTE)

        with self.conexao:
            if cliente.id:
                self.conexao.execute(
                    f"""UPDATE clientes SET {atribuicoes},
                        atualizado_em=datetime('now','localtime') WHERE id=?""",
                    (*campos, cliente.id),
                )
                return cliente.id

            cursor = self.conexao.execute(
                f"INSERT INTO clientes ({colunas}) VALUES ({marcadores})", campos
            )
            cliente.id = int(cursor.lastrowid)
            return cliente.id

    def obter_cliente(self, cliente_id: int) -> Cliente | None:
        linha = self.conexao.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        return self._monta_cliente(linha) if linha else None

    def listar_clientes(self, busca: str = "") -> list[Cliente]:
        linhas = self.conexao.execute(
            "SELECT * FROM clientes ORDER BY nome COLLATE NOCASE"
        ).fetchall()
        clientes = [self._monta_cliente(linha) for linha in linhas]

        termo = normalizar(busca.strip())
        if not termo:
            return clientes

        return [
            c
            for c in clientes
            if termo
            in normalizar(
                " ".join(
                    [
                        c.nome,
                        c.razao_social,
                        c.telefone,
                        c.whatsapp,
                        c.whatsapp_secundario,
                        c.documento,
                        c.email,
                        c.cidade,
                        c.bairro,
                    ]
                )
            )
        ]

    def clientes_sem_cadastro_completo(self) -> list[Cliente]:
        """Quem não tem o suficiente para uma nota fiscal.

        Serve para a loja completar antes de precisar, e não no balcão com o
        cliente esperando.
        """
        return [c for c in self.listar_clientes() if not c.pronto_para_nota]

    def remover_cliente(self, cliente_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM clientes WHERE id=?", (cliente_id,))

    def cliente_tem_ordens(self, cliente_id: int) -> int:
        return int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM ordens WHERE cliente_id=?", (cliente_id,)
            ).fetchone()[0]
        )

    @staticmethod
    def _monta_cliente(linha: sqlite3.Row) -> Cliente:
        return Cliente(
            id=linha["id"],
            nome=linha["nome"],
            documento=linha["documento"],
            telefone=linha["telefone"],
            email=linha["email"],
            endereco=linha["endereco"],
            cidade=linha["cidade"],
            observacoes=linha["observacoes"],
            whatsapp=linha["whatsapp"],
            whatsapp_secundario=linha["whatsapp_secundario"],
            nascimento=_para_data(linha["nascimento"]),
            juridica=bool(linha["juridica"]),
            inscricao_estadual=linha["inscricao_estadual"],
            razao_social=linha["razao_social"],
            cep=linha["cep"],
            numero=linha["numero"],
            complemento=linha["complemento"],
            bairro=linha["bairro"],
            estado=linha["estado"],
        )

    # ------------------------------------------------------------ aparelhos

    def salvar_aparelho(self, aparelho: Aparelho) -> int:
        campos = (
            aparelho.cliente_id,
            aparelho.tipo.strip(),
            aparelho.marca.strip(),
            aparelho.modelo.strip(),
            aparelho.serie.strip(),
            aparelho.cor.strip(),
            aparelho.acessorios.strip(),
            aparelho.senha.strip(),
        )
        with self.conexao:
            if aparelho.id:
                self.conexao.execute(
                    """UPDATE aparelhos SET cliente_id=?, tipo=?, marca=?, modelo=?,
                       serie=?, cor=?, acessorios=?, senha=?,
                       atualizado_em=datetime('now','localtime') WHERE id=?""",
                    (*campos, aparelho.id),
                )
                return aparelho.id

            cursor = self.conexao.execute(
                """INSERT INTO aparelhos (cliente_id, tipo, marca, modelo, serie, cor,
                   acessorios, senha) VALUES (?,?,?,?,?,?,?,?)""",
                campos,
            )
            aparelho.id = int(cursor.lastrowid)
            return aparelho.id

    def obter_aparelho(self, aparelho_id: int) -> Aparelho | None:
        linha = self.conexao.execute(
            "SELECT * FROM aparelhos WHERE id=?", (aparelho_id,)
        ).fetchone()
        return self._monta_aparelho(linha) if linha else None

    def listar_aparelhos(self, cliente_id: int | None = None) -> list[Aparelho]:
        if cliente_id is None:
            linhas = self.conexao.execute(
                "SELECT * FROM aparelhos ORDER BY marca, modelo"
            ).fetchall()
        else:
            linhas = self.conexao.execute(
                "SELECT * FROM aparelhos WHERE cliente_id=? ORDER BY marca, modelo",
                (cliente_id,),
            ).fetchall()
        return [self._monta_aparelho(linha) for linha in linhas]

    def remover_aparelho(self, aparelho_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM aparelhos WHERE id=?", (aparelho_id,))

    def aparelho_tem_ordens(self, aparelho_id: int) -> int:
        return int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM ordens WHERE aparelho_id=?", (aparelho_id,)
            ).fetchone()[0]
        )

    @staticmethod
    def _monta_aparelho(linha: sqlite3.Row) -> Aparelho:
        return Aparelho(
            id=linha["id"],
            cliente_id=linha["cliente_id"],
            tipo=linha["tipo"],
            marca=linha["marca"],
            modelo=linha["modelo"],
            serie=linha["serie"],
            cor=linha["cor"],
            acessorios=linha["acessorios"],
            senha=linha["senha"],
        )

    # ------------------------------------------------------------- produtos

    def salvar_produto(self, produto: Produto) -> int:
        campos = (
            produto.codigo.strip(),
            produto.nome.strip(),
            produto.categoria.strip(),
            int(produto.quantidade),
            int(produto.estoque_minimo),
            int(produto.custo),
            int(produto.preco),
            produto.fornecedor.strip(),
            produto.localizacao.strip(),
            produto.tipo.value,
            produto.marca.strip(),
            produto.codigo_barras.strip(),
            int(bool(produto.controla_serie)),
            int(produto.garantia_dias),
            int(bool(produto.ativo)),
            # O que a nota exige. Guardado do jeito que foi digitado, sem
            # completar nada: campo fiscal chutado é pior do que campo vazio.
            produto.ncm.strip(),
            produto.cest.strip(),
            produto.cfop.strip(),
            produto.unidade.strip().upper(),
            produto.origem.strip(),
            produto.csosn.strip(),
            produto.cst_icms.strip(),
            produto.cst_pis.strip(),
            produto.cst_cofins.strip(),
            float(produto.aliquota_icms),
            float(produto.aliquota_pis),
            float(produto.aliquota_cofins),
            produto.codigo_servico.strip(),
            produto.codigo_nbs.strip(),
            float(produto.aliquota_iss),
        )
        with self.conexao:
            if produto.id:
                self.conexao.execute(
                    """UPDATE produtos SET codigo=?, nome=?, categoria=?, quantidade=?,
                       estoque_minimo=?, custo=?, preco=?, fornecedor=?, localizacao=?,
                       tipo=?, marca=?, codigo_barras=?, controla_serie=?, garantia_dias=?,
                       ativo=?, ncm=?, cest=?, cfop=?, unidade=?, origem=?, csosn=?,
                       cst_icms=?, cst_pis=?, cst_cofins=?, aliquota_icms=?,
                       aliquota_pis=?, aliquota_cofins=?, codigo_servico=?, codigo_nbs=?,
                       aliquota_iss=?, atualizado_em=datetime('now','localtime')
                       WHERE id=?""",
                    (*campos, produto.id),
                )
                return produto.id

            cursor = self.conexao.execute(
                """INSERT INTO produtos (codigo, nome, categoria, quantidade, estoque_minimo,
                   custo, preco, fornecedor, localizacao, tipo, marca, codigo_barras,
                   controla_serie, garantia_dias, ativo, ncm, cest, cfop, unidade,
                   origem, csosn, cst_icms, cst_pis, cst_cofins, aliquota_icms,
                   aliquota_pis, aliquota_cofins, codigo_servico, codigo_nbs, aliquota_iss)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                campos,
            )
            produto.id = int(cursor.lastrowid)
            return produto.id

    def obter_produto(self, produto_id: int) -> Produto | None:
        linha = self.conexao.execute("SELECT * FROM produtos WHERE id=?", (produto_id,)).fetchone()
        return self._monta_produto(linha) if linha else None

    def produto_por_codigo(self, codigo: str) -> Produto | None:
        """Busca exata para o leitor de código de barras do balcão.

        O leitor digita e aperta Enter; se não bater com o código de barras,
        tenta o código interno — muitas lojas etiquetam com o próprio código.
        """
        termo = codigo.strip()
        if not termo:
            return None

        linha = self.conexao.execute(
            """SELECT * FROM produtos
                WHERE ativo = 1 AND (codigo_barras = ? OR codigo = ?)
                ORDER BY CASE WHEN codigo_barras = ? THEN 0 ELSE 1 END LIMIT 1""",
            (termo, termo, termo),
        ).fetchone()
        return self._monta_produto(linha) if linha else None

    def listar_produtos(
        self,
        busca: str = "",
        apenas_repor: bool = False,
        tipo: TipoProduto | None = None,
        incluir_inativos: bool = True,
    ) -> list[Produto]:
        linhas = self.conexao.execute(
            "SELECT * FROM produtos ORDER BY nome COLLATE NOCASE"
        ).fetchall()
        produtos = [self._monta_produto(linha) for linha in linhas]

        if not incluir_inativos:
            produtos = [p for p in produtos if p.ativo]
        if tipo is not None:
            produtos = [p for p in produtos if p.tipo is tipo]
        if apenas_repor:
            produtos = [p for p in produtos if p.precisa_repor]

        termo = normalizar(busca.strip())
        if not termo:
            return produtos

        return [
            p
            for p in produtos
            if termo
            in normalizar(
                " ".join(
                    [
                        p.nome,
                        p.codigo,
                        p.codigo_barras,
                        p.marca,
                        p.categoria,
                        p.fornecedor,
                        p.localizacao,
                    ]
                )
            )
        ]

    def remover_produto(self, produto_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM produtos WHERE id=?", (produto_id,))

    def produto_foi_vendido(self, produto_id: int) -> int:
        """Quantas vendas já levaram este produto — impede excluir o histórico."""
        return int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM itens_venda WHERE produto_id=?", (produto_id,)
            ).fetchone()[0]
        )

    @staticmethod
    def _monta_produto(linha: sqlite3.Row) -> Produto:
        return Produto(
            id=linha["id"],
            codigo=linha["codigo"],
            nome=linha["nome"],
            categoria=linha["categoria"],
            quantidade=linha["quantidade"],
            estoque_minimo=linha["estoque_minimo"],
            custo=linha["custo"],
            preco=linha["preco"],
            fornecedor=linha["fornecedor"],
            localizacao=linha["localizacao"],
            tipo=TipoProduto(linha["tipo"]),
            marca=linha["marca"],
            codigo_barras=linha["codigo_barras"],
            controla_serie=bool(linha["controla_serie"]),
            garantia_dias=linha["garantia_dias"],
            ativo=bool(linha["ativo"]),
            ncm=linha["ncm"],
            cest=linha["cest"],
            cfop=linha["cfop"],
            unidade=linha["unidade"],
            origem=linha["origem"],
            csosn=linha["csosn"],
            cst_icms=linha["cst_icms"],
            cst_pis=linha["cst_pis"],
            cst_cofins=linha["cst_cofins"],
            aliquota_icms=linha["aliquota_icms"],
            aliquota_pis=linha["aliquota_pis"],
            aliquota_cofins=linha["aliquota_cofins"],
            codigo_servico=linha["codigo_servico"],
            codigo_nbs=linha["codigo_nbs"],
            aliquota_iss=linha["aliquota_iss"],
        )

    # ------------------------------------------------------- séries e IMEI

    def registrar_serie(self, serie: SerieProduto) -> int:
        """Guarda um aparelho individual e soma uma unidade ao saldo do modelo."""
        numero = serie.serie.strip()
        if not numero:
            raise ValueError("O IMEI ou número de série não pode ficar em branco.")

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO series (produto_id, serie, custo, situacao, compra_id,
                   observacao, grau, saude_bateria, avaliacao)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    serie.produto_id,
                    numero,
                    int(serie.custo),
                    serie.situacao.value,
                    serie.compra_id,
                    serie.observacao.strip(),
                    serie.grau.strip(),
                    int(serie.saude_bateria),
                    serie.avaliacao.strip(),
                ),
            )
            serie.id = int(cursor.lastrowid)
            self._recontar_series(serie.produto_id)
        return serie.id

    def listar_series(
        self,
        produto_id: int | None = None,
        situacao: SituacaoSerie | None = None,
        busca: str = "",
    ) -> list[SerieProduto]:
        sql = """SELECT s.*, p.nome AS produto_nome FROM series s
                 JOIN produtos p ON p.id = s.produto_id"""
        condicoes: list[str] = []
        parametros: list = []

        if produto_id is not None:
            condicoes.append("s.produto_id = ?")
            parametros.append(produto_id)
        if situacao is not None:
            condicoes.append("s.situacao = ?")
            parametros.append(situacao.value)
        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY s.id DESC"

        series = [self._monta_serie(linha) for linha in self.conexao.execute(sql, parametros)]

        termo = normalizar(busca.strip())
        if not termo:
            return series
        return [s for s in series if termo in normalizar(f"{s.serie} {s.produto_nome}")]

    def obter_serie(self, serie_id: int) -> SerieProduto | None:
        linha = self.conexao.execute(
            """SELECT s.*, p.nome AS produto_nome FROM series s
               JOIN produtos p ON p.id = s.produto_id WHERE s.id=?""",
            (serie_id,),
        ).fetchone()
        return self._monta_serie(linha) if linha else None

    def serie_por_numero(self, numero: str) -> SerieProduto | None:
        linha = self.conexao.execute(
            """SELECT s.*, p.nome AS produto_nome FROM series s
               JOIN produtos p ON p.id = s.produto_id WHERE s.serie=?""",
            (numero.strip(),),
        ).fetchone()
        return self._monta_serie(linha) if linha else None

    def mudar_situacao_da_serie(
        self, serie_id: int, situacao: SituacaoSerie, venda_id: int | None = None
    ) -> None:
        serie = self.obter_serie(serie_id)
        if serie is None:
            return

        saiu = situacao is not SituacaoSerie.ESTOQUE
        with self.conexao:
            self.conexao.execute(
                "UPDATE series SET situacao=?, venda_id=?, saida_em=? WHERE id=?",
                (
                    situacao.value,
                    venda_id,
                    datetime.now().isoformat(timespec="seconds") if saiu else None,
                    serie_id,
                ),
            )
            self._recontar_series(serie.produto_id)

    def remover_serie(self, serie_id: int) -> None:
        serie = self.obter_serie(serie_id)
        if serie is None:
            return
        with self.conexao:
            self.conexao.execute("DELETE FROM series WHERE id=?", (serie_id,))
            self._recontar_series(serie.produto_id)

    def _recontar_series(self, produto_id: int) -> None:
        """O saldo de um produto com IMEI é a contagem das unidades em estoque.

        Chamado dentro da transação de quem mexeu nas séries: assim o saldo
        nunca fica diferente do que existe na prateleira.
        """
        self.conexao.execute(
            """UPDATE produtos SET quantidade = (
                   SELECT COUNT(*) FROM series
                    WHERE produto_id = produtos.id AND situacao = 'ESTOQUE'),
                   atualizado_em = datetime('now','localtime')
                 WHERE id = ? AND controla_serie = 1""",
            (produto_id,),
        )

    @staticmethod
    def _monta_serie(linha: sqlite3.Row) -> SerieProduto:
        chaves = linha.keys()
        return SerieProduto(
            id=linha["id"],
            produto_id=linha["produto_id"],
            serie=linha["serie"],
            custo=linha["custo"],
            situacao=SituacaoSerie(linha["situacao"]),
            venda_id=linha["venda_id"],
            compra_id=linha["compra_id"],
            observacao=linha["observacao"],
            grau=linha["grau"],
            saude_bateria=linha["saude_bateria"],
            avaliacao=linha["avaliacao"],
            entrada_em=_para_hora(linha["entrada_em"]),
            saida_em=_para_hora(linha["saida_em"]) if linha["saida_em"] else None,
            produto_nome=linha["produto_nome"] if "produto_nome" in chaves else "",
        )

    def movimentar_estoque(
        self,
        produto_id: int,
        tipo: TipoMovimento,
        quantidade: int,
        motivo: str = "",
        ordem_id: int | None = None,
    ) -> None:
        """Lança o movimento e ajusta o saldo da peça na mesma transação.

        Em ``AJUSTE`` a quantidade informada passa a ser o saldo, e não uma
        variação — é o caso da contagem de inventário.
        """
        produto = self.obter_produto(produto_id)
        if produto is None:
            return

        if tipo is TipoMovimento.ENTRADA:
            saldo = produto.quantidade + quantidade
        elif tipo is TipoMovimento.SAIDA:
            saldo = produto.quantidade - quantidade
        else:
            saldo = quantidade

        with self.conexao:
            self.conexao.execute(
                """UPDATE produtos SET quantidade=?, atualizado_em=datetime('now','localtime')
                   WHERE id=?""",
                (max(0, saldo), produto_id),
            )
            self.conexao.execute(
                """INSERT INTO movimentos (produto_id, tipo, quantidade, motivo, ordem_id)
                   VALUES (?,?,?,?,?)""",
                (produto_id, tipo.value, quantidade, motivo, ordem_id),
            )

    def listar_movimentos(self, produto_id: int | None = None, limite: int = 50) -> list[dict]:
        sql = """SELECT m.*, p.nome AS produto_nome, o.numero AS ordem_numero
                 FROM movimentos m
                 LEFT JOIN produtos p ON p.id = m.produto_id
                 LEFT JOIN ordens o ON o.id = m.ordem_id"""
        parametros: tuple = ()
        if produto_id is not None:
            sql += " WHERE m.produto_id=?"
            parametros = (produto_id,)
        sql += " ORDER BY m.id DESC LIMIT ?"

        linhas = self.conexao.execute(sql, (*parametros, limite)).fetchall()
        return [
            {
                "id": linha["id"],
                "produto_nome": linha["produto_nome"] or "Peça removida",
                "tipo": TipoMovimento(linha["tipo"]),
                "quantidade": linha["quantidade"],
                "motivo": linha["motivo"],
                "ordem_numero": linha["ordem_numero"],
                "em": _para_hora(linha["criado_em"]),
            }
            for linha in linhas
        ]

    # --------------------------------------------------------------- ordens

    def proximo_numero(self) -> int:
        atual = self.conexao.execute("SELECT COALESCE(MAX(numero), 0) FROM ordens").fetchone()[0]
        return int(atual) + 1

    def criar_ordem(self, ordem: OrdemServico) -> int:
        """Abre a ordem já com o primeiro evento do histórico."""
        with self.conexao:
            numero = ordem.numero or self.proximo_numero()
            cursor = self.conexao.execute(
                """INSERT INTO ordens (numero, cliente_id, aparelho_id, defeito, laudo,
                   solucao, status, prioridade, tecnico, entrada_em, previsao_em,
                   entregue_em, valor_servico, desconto, garantia_dias, observacoes)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    numero,
                    ordem.cliente_id,
                    ordem.aparelho_id,
                    ordem.defeito.strip(),
                    ordem.laudo.strip(),
                    ordem.solucao.strip(),
                    ordem.status.value,
                    ordem.prioridade.value,
                    ordem.tecnico.strip(),
                    _de_data(ordem.entrada_em or date.today()),
                    _de_data(ordem.previsao_em),
                    _de_data(ordem.entregue_em),
                    int(ordem.valor_servico),
                    int(ordem.desconto),
                    int(ordem.garantia_dias),
                    ordem.observacoes.strip(),
                ),
            )
            ordem.id = int(cursor.lastrowid)
            ordem.numero = numero

            self.conexao.execute(
                """INSERT INTO historico_os (ordem_id, de_status, para_status, por, nota)
                   VALUES (?, NULL, ?, ?, 'Abertura da ordem')""",
                (ordem.id, ordem.status.value, ordem.tecnico.strip()),
            )

        return ordem.id

    def salvar_ordem(self, ordem: OrdemServico) -> None:
        """Grava os campos editáveis. A etapa muda por :meth:`mudar_status`."""
        with self.conexao:
            self.conexao.execute(
                """UPDATE ordens SET defeito=?, laudo=?, solucao=?, prioridade=?, tecnico=?,
                   previsao_em=?, valor_servico=?, desconto=?, garantia_dias=?, observacoes=?,
                   atualizado_em=datetime('now','localtime') WHERE id=?""",
                (
                    ordem.defeito.strip(),
                    ordem.laudo.strip(),
                    ordem.solucao.strip(),
                    ordem.prioridade.value,
                    ordem.tecnico.strip(),
                    _de_data(ordem.previsao_em),
                    int(ordem.valor_servico),
                    int(ordem.desconto),
                    int(ordem.garantia_dias),
                    ordem.observacoes.strip(),
                    ordem.id,
                ),
            )

    def mudar_status(self, ordem_id: int, novo: Status, por: str = "", nota: str = "") -> None:
        """Avança a ordem e registra a passagem no histórico."""
        linha = self.conexao.execute("SELECT status FROM ordens WHERE id=?", (ordem_id,)).fetchone()
        if linha is None:
            return

        atual = Status(linha["status"])
        if atual is novo:
            return

        entregue = _de_data(date.today()) if novo is Status.ENTREGUE else None

        with self.conexao:
            if entregue:
                self.conexao.execute(
                    """UPDATE ordens SET status=?, entregue_em=?,
                       atualizado_em=datetime('now','localtime') WHERE id=?""",
                    (novo.value, entregue, ordem_id),
                )
            else:
                self.conexao.execute(
                    """UPDATE ordens SET status=?,
                       atualizado_em=datetime('now','localtime') WHERE id=?""",
                    (novo.value, ordem_id),
                )

            self.conexao.execute(
                """INSERT INTO historico_os (ordem_id, de_status, para_status, por, nota)
                   VALUES (?,?,?,?,?)""",
                (ordem_id, atual.value, novo.value, por, nota),
            )

    def obter_ordem(self, ordem_id: int) -> OrdemServico | None:
        linha = self.conexao.execute(
            """SELECT o.*, c.nome AS cliente_nome,
                      a.marca AS marca, a.modelo AS modelo,
                      (SELECT COALESCE(SUM(valor), 0) FROM pagamentos WHERE ordem_id = o.id) AS pago
               FROM ordens o
               JOIN clientes c ON c.id = o.cliente_id
               JOIN aparelhos a ON a.id = o.aparelho_id
               WHERE o.id = ?""",
            (ordem_id,),
        ).fetchone()
        if linha is None:
            return None

        ordem = self._monta_ordem(linha)
        ordem.itens = self.listar_itens(ordem_id)
        ordem.historico = self.listar_historico(ordem_id)
        return ordem

    def listar_ordens(
        self,
        busca: str = "",
        status: Status | None = None,
        apenas_abertas: bool = False,
        cliente_id: int | None = None,
    ) -> list[OrdemServico]:
        sql = """SELECT o.*, c.nome AS cliente_nome, c.telefone AS cliente_telefone,
                        a.marca AS marca, a.modelo AS modelo, a.serie AS serie,
                        (SELECT COALESCE(SUM(valor), 0)
                           FROM pagamentos WHERE ordem_id = o.id) AS pago,
                        (SELECT COALESCE(SUM(quantidade * valor_unitario), 0)
                           FROM itens_os WHERE ordem_id = o.id) AS total_itens
                 FROM ordens o
                 JOIN clientes c ON c.id = o.cliente_id
                 JOIN aparelhos a ON a.id = o.aparelho_id"""
        condicoes: list[str] = []
        parametros: list = []

        if cliente_id is not None:
            condicoes.append("o.cliente_id = ?")
            parametros.append(cliente_id)

        if status is not None:
            condicoes.append("o.status = ?")
            parametros.append(status.value)
        elif apenas_abertas:
            condicoes.append(f"o.status IN ({','.join('?' * len(_ABERTOS))})")
            parametros.extend(_ABERTOS)

        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY o.numero DESC"

        linhas = self.conexao.execute(sql, parametros).fetchall()

        ordens: list[OrdemServico] = []
        for linha in linhas:
            ordem = self._monta_ordem(linha)
            ordem.total_itens_listagem = int(linha["total_itens"])
            ordens.append(ordem)

        termo = normalizar(busca.strip())
        if not termo:
            return ordens

        def combina(o: OrdemServico, linha: sqlite3.Row) -> bool:
            alvo = " ".join(
                [
                    o.identificacao,
                    str(o.numero),
                    o.cliente_nome,
                    linha["cliente_telefone"] or "",
                    o.aparelho_descricao,
                    linha["serie"] or "",
                    o.defeito,
                    o.tecnico,
                ]
            )
            return termo in normalizar(alvo)

        return [o for o, linha in zip(ordens, linhas, strict=True) if combina(o, linha)]

    def garantia_vigente(
        self, aparelho_id: int, ignorar_ordem: int | None = None
    ) -> OrdemServico | None:
        """Serviço entregue neste aparelho que ainda está dentro da garantia.

        É o que responde, no balcão, se o cliente está voltando com um problema
        coberto pelo reparo anterior.
        """
        entregues = [
            ordem
            for ordem in self.listar_ordens(status=Status.ENTREGUE)
            if ordem.aparelho_id == aparelho_id and ordem.id != ignorar_ordem and ordem.em_garantia
        ]
        if not entregues:
            return None
        return max(entregues, key=lambda o: o.entregue_em or date.min)

    def ordens_do_cliente(self, cliente_id: int) -> list[OrdemServico]:
        return self.listar_ordens(cliente_id=cliente_id)

    def ordens_abertas_por_cliente(self) -> dict[int, int]:
        """Quantas ordens abertas cada cliente tem, em uma única consulta.

        A lista de clientes precisa desse número em toda linha; sem o
        agrupamento aqui, a tela consultaria o banco uma vez por cliente.
        """
        marcador = ",".join("?" * len(_ABERTOS))
        linhas = self.conexao.execute(
            f"""SELECT cliente_id, COUNT(*) AS total FROM ordens
                WHERE status IN ({marcador}) GROUP BY cliente_id""",
            _ABERTOS,
        ).fetchall()
        return {int(linha["cliente_id"]): int(linha["total"]) for linha in linhas}

    def ordem_tem_pagamentos(self, ordem_id: int) -> int:
        return int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM pagamentos WHERE ordem_id=?", (ordem_id,)
            ).fetchone()[0]
        )

    def remover_ordem(self, ordem_id: int) -> None:
        """Apaga a ordem devolvendo ao estoque as peças que ela havia baixado.

        Serve para desfazer uma abertura errada. Ordens já pagas não devem
        passar por aqui — quem decide isso é a tela, que oferece o cancelamento
        no lugar para preservar o registro do dinheiro.
        """
        numero = self.conexao.execute(
            "SELECT numero FROM ordens WHERE id=?", (ordem_id,)
        ).fetchone()

        for item in self.listar_itens(ordem_id):
            if item.produto_id:
                self.movimentar_estoque(
                    item.produto_id,
                    TipoMovimento.ENTRADA,
                    item.quantidade,
                    f"Devolvida da OS-{numero['numero']:05d} excluída"
                    if numero
                    else "Devolvida de ordem excluída",
                )

        with self.conexao:
            self.conexao.execute("DELETE FROM ordens WHERE id=?", (ordem_id,))

    @staticmethod
    def _monta_ordem(linha: sqlite3.Row) -> OrdemServico:
        return OrdemServico(
            id=linha["id"],
            numero=linha["numero"],
            cliente_id=linha["cliente_id"],
            aparelho_id=linha["aparelho_id"],
            defeito=linha["defeito"],
            laudo=linha["laudo"],
            solucao=linha["solucao"],
            status=Status(linha["status"]),
            prioridade=Prioridade(linha["prioridade"]),
            tecnico=linha["tecnico"],
            entrada_em=_para_data(linha["entrada_em"]) or date.today(),
            previsao_em=_para_data(linha["previsao_em"]),
            entregue_em=_para_data(linha["entregue_em"]),
            valor_servico=linha["valor_servico"],
            desconto=linha["desconto"],
            garantia_dias=linha["garantia_dias"],
            observacoes=linha["observacoes"],
            cliente_nome=linha["cliente_nome"],
            aparelho_descricao=f"{linha['marca']} {linha['modelo']}".strip(),
            pago=linha["pago"],
        )

    # ------------------------------------------------------- itens da ordem

    def listar_itens(self, ordem_id: int) -> list[ItemOS]:
        linhas = self.conexao.execute(
            "SELECT * FROM itens_os WHERE ordem_id=? ORDER BY id", (ordem_id,)
        ).fetchall()
        return [
            ItemOS(
                id=linha["id"],
                ordem_id=linha["ordem_id"],
                produto_id=linha["produto_id"],
                descricao=linha["descricao"],
                quantidade=linha["quantidade"],
                valor_unitario=linha["valor_unitario"],
            )
            for linha in linhas
        ]

    def adicionar_item(self, item: ItemOS) -> int:
        """Lança a peça na ordem; quando vem do catálogo, dá baixa no estoque."""
        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO itens_os
                   (ordem_id, produto_id, descricao, quantidade, valor_unitario)
                   VALUES (?,?,?,?,?)""",
                (
                    item.ordem_id,
                    item.produto_id,
                    item.descricao.strip(),
                    int(item.quantidade),
                    int(item.valor_unitario),
                ),
            )
            item.id = int(cursor.lastrowid)

        if item.produto_id:
            numero = self.conexao.execute(
                "SELECT numero FROM ordens WHERE id=?", (item.ordem_id,)
            ).fetchone()
            self.movimentar_estoque(
                item.produto_id,
                TipoMovimento.SAIDA,
                item.quantidade,
                f"Usada na OS-{numero['numero']:05d}" if numero else "Usada em ordem de serviço",
                item.ordem_id,
            )

        return item.id

    def remover_item(self, item_id: int) -> None:
        """Tira a peça da ordem e devolve ao estoque o que havia sido baixado."""
        linha = self.conexao.execute("SELECT * FROM itens_os WHERE id=?", (item_id,)).fetchone()
        if linha is None:
            return

        with self.conexao:
            self.conexao.execute("DELETE FROM itens_os WHERE id=?", (item_id,))

        if linha["produto_id"]:
            numero = self.conexao.execute(
                "SELECT numero FROM ordens WHERE id=?", (linha["ordem_id"],)
            ).fetchone()
            self.movimentar_estoque(
                linha["produto_id"],
                TipoMovimento.ENTRADA,
                linha["quantidade"],
                f"Devolvida da OS-{numero['numero']:05d}" if numero else "Devolvida de ordem",
                linha["ordem_id"],
            )

    # ------------------------------------------------------------ checklists

    def criar_checklist(
        self, ordem_id: int, tipo: TipoChecklist, itens: list[str]
    ) -> list[ItemChecklist]:
        """Monta o checklist da ordem a partir do modelo da loja.

        Se a ordem já tiver esse checklist, nada é refeito: as respostas já
        dadas valem mais que uma mudança posterior no modelo.
        """
        existentes = self.listar_checklist(ordem_id, tipo)
        if existentes:
            return existentes

        with self.conexao:
            for posicao, descricao in enumerate(itens):
                self.conexao.execute(
                    """INSERT INTO itens_checklist (ordem_id, tipo, descricao, posicao)
                       VALUES (?,?,?,?)""",
                    (ordem_id, tipo.value, descricao.strip(), posicao),
                )

        return self.listar_checklist(ordem_id, tipo)

    def listar_checklist(
        self, ordem_id: int, tipo: TipoChecklist | None = None
    ) -> list[ItemChecklist]:
        sql = "SELECT * FROM itens_checklist WHERE ordem_id=?"
        parametros: list = [ordem_id]

        if tipo is not None:
            sql += " AND tipo=?"
            parametros.append(tipo.value)

        sql += " ORDER BY tipo, posicao, id"

        return [
            self._monta_item_checklist(linha) for linha in self.conexao.execute(sql, parametros)
        ]

    def responder_item(
        self,
        item_id: int,
        estado: EstadoItem,
        observacao: str | None = None,
        por: str = "",
    ) -> None:
        """Grava a resposta de um item, com quem conferiu e quando."""
        atual = self.conexao.execute(
            "SELECT observacao FROM itens_checklist WHERE id=?", (item_id,)
        ).fetchone()
        if atual is None:
            return

        texto = atual["observacao"] if observacao is None else observacao.strip()
        quando = None if estado is EstadoItem.PENDENTE else datetime.now().isoformat(" ", "seconds")

        with self.conexao:
            self.conexao.execute(
                """UPDATE itens_checklist SET estado=?, observacao=?, conferido_em=?, por=?
                   WHERE id=?""",
                (estado.value, texto, quando, por, item_id),
            )

    def adicionar_item_checklist(self, ordem_id: int, tipo: TipoChecklist, descricao: str) -> int:
        """Item avulso, para o que o modelo não previa."""
        ultimo = self.conexao.execute(
            "SELECT COALESCE(MAX(posicao), -1) FROM itens_checklist WHERE ordem_id=? AND tipo=?",
            (ordem_id, tipo.value),
        ).fetchone()[0]

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO itens_checklist (ordem_id, tipo, descricao, posicao)
                   VALUES (?,?,?,?)""",
                (ordem_id, tipo.value, descricao.strip(), int(ultimo) + 1),
            )
            return int(cursor.lastrowid)

    def remover_item_checklist(self, item_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM itens_checklist WHERE id=?", (item_id,))

    def resumo_checklist(self, ordem_id: int, tipo: TipoChecklist) -> dict[str, int]:
        """Quantos itens há, quantos foram respondidos e quantos deram problema."""
        itens = self.listar_checklist(ordem_id, tipo)
        return {
            "total": len(itens),
            "respondidos": sum(1 for i in itens if i.estado.respondido),
            "problemas": sum(1 for i in itens if i.estado is EstadoItem.PROBLEMA),
        }

    @staticmethod
    def _monta_item_checklist(linha: sqlite3.Row) -> ItemChecklist:
        return ItemChecklist(
            id=linha["id"],
            ordem_id=linha["ordem_id"],
            tipo=TipoChecklist(linha["tipo"]),
            descricao=linha["descricao"],
            estado=EstadoItem(linha["estado"]),
            observacao=linha["observacao"],
            posicao=linha["posicao"],
            conferido_em=_para_hora(linha["conferido_em"]) if linha["conferido_em"] else None,
            por=linha["por"],
        )

    # ----------------------------------------------------------------- fotos

    def registrar_foto(self, foto: Foto) -> int:
        """Grava a referência da imagem já copiada para a pasta de fotos."""
        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO fotos (ordem_id, momento, arquivo, descricao, por)
                   VALUES (?,?,?,?,?)""",
                (
                    foto.ordem_id,
                    foto.momento.value,
                    foto.arquivo,
                    foto.descricao.strip(),
                    foto.por.strip(),
                ),
            )
            foto.id = int(cursor.lastrowid)
            return foto.id

    def listar_fotos(self, ordem_id: int, momento: MomentoFoto | None = None) -> list[Foto]:
        sql = "SELECT * FROM fotos WHERE ordem_id=?"
        parametros: list = [ordem_id]

        if momento is not None:
            sql += " AND momento=?"
            parametros.append(momento.value)

        sql += " ORDER BY id"
        return [self._monta_foto(linha) for linha in self.conexao.execute(sql, parametros)]

    def obter_foto(self, foto_id: int) -> Foto | None:
        linha = self.conexao.execute("SELECT * FROM fotos WHERE id=?", (foto_id,)).fetchone()
        return self._monta_foto(linha) if linha else None

    def descrever_foto(self, foto_id: int, descricao: str) -> None:
        with self.conexao:
            self.conexao.execute(
                "UPDATE fotos SET descricao=? WHERE id=?", (descricao.strip(), foto_id)
            )

    def remover_foto(self, foto_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM fotos WHERE id=?", (foto_id,))

    def contar_fotos(self, ordem_id: int) -> dict[str, int]:
        linhas = self.conexao.execute(
            "SELECT momento, COUNT(*) AS total FROM fotos WHERE ordem_id=? GROUP BY momento",
            (ordem_id,),
        ).fetchall()

        contagem = {momento.value: 0 for momento in MomentoFoto}
        for linha in linhas:
            contagem[linha["momento"]] = int(linha["total"])
        contagem["total"] = sum(contagem[m.value] for m in MomentoFoto)
        return contagem

    @staticmethod
    def _monta_foto(linha: sqlite3.Row) -> Foto:
        return Foto(
            id=linha["id"],
            ordem_id=linha["ordem_id"],
            momento=MomentoFoto(linha["momento"]),
            arquivo=linha["arquivo"],
            descricao=linha["descricao"],
            criado_em=_para_hora(linha["criado_em"]),
            por=linha["por"],
        )

    # ------------------------------------------------------ relatório por técnico

    def desempenho_por_tecnico(self, de: date, ate: date) -> list[dict]:
        """Como cada técnico se saiu no período.

        Conta pelas ordens **entregues** dentro do intervalo: é o momento em que
        o serviço de fato terminou e virou dinheiro. As ordens ainda em aberto
        aparecem à parte, como carga de trabalho atual.
        """
        entregues = [
            o
            for o in self.listar_ordens(status=Status.ENTREGUE)
            if o.entregue_em and de <= o.entregue_em <= ate
        ]
        abertas = self.listar_ordens(apenas_abertas=True)

        nomes = {o.tecnico.strip() for o in entregues + abertas if o.tecnico.strip()}
        if any(not o.tecnico.strip() for o in entregues + abertas):
            nomes.add("")

        relatorio: list[dict] = []
        for nome in sorted(nomes, key=lambda n: (n == "", n.lower())):
            minhas = [o for o in entregues if o.tecnico.strip() == nome]
            em_aberto = [o for o in abertas if o.tecnico.strip() == nome]

            faturado = sum(o.total for o in minhas)
            custo = sum(
                sum(
                    (self.obter_produto(i.produto_id).custo if i.produto_id else 0) * i.quantidade
                    for i in self.listar_itens(o.id)
                )
                for o in minhas
            )
            dias = [
                (o.entregue_em - o.entrada_em).days
                for o in minhas
                if o.entregue_em and o.entrada_em
            ]

            relatorio.append(
                {
                    "tecnico": nome or SEM_TECNICO,
                    "entregues": len(minhas),
                    "faturado": faturado,
                    "custo_produtos": custo,
                    "lucro": faturado - custo,
                    "ticket_medio": round(faturado / len(minhas)) if minhas else 0,
                    "dias_medios": round(sum(dias) / len(dias), 1) if dias else 0.0,
                    "abertas": len(em_aberto),
                    "atrasadas": sum(1 for o in em_aberto if o.atrasada),
                    "conferencias_pendentes": sum(
                        self.resumo_checklist(o.id, tipo)["total"]
                        - self.resumo_checklist(o.id, tipo)["respondidos"]
                        for o in em_aberto
                        for tipo in TipoChecklist
                    ),
                }
            )

        return relatorio

    # -------------------------------------------------------- perfil do cliente

    def perfil_do_cliente(self, cliente_id: int) -> dict:
        """Tudo que a loja precisa saber sobre um cliente em uma só consulta.

        Reúne o que hoje estava espalhado: histórico de serviços com datas e
        horários, quanto já pagou, o que ainda deve e como costuma pagar.
        """
        cliente = self.obter_cliente(cliente_id)
        if cliente is None:
            return {}

        ordens = self.ordens_do_cliente(cliente_id)
        vendas = self.vendas_do_cliente(cliente_id)
        # Serviço e balcão: o cliente pagou a mesma loja nos dois casos.
        das_ordens = {o.id for o in ordens}
        das_vendas = {v.id for v in vendas}
        pagamentos = [
            p
            for p in self.listar_pagamentos()
            if p["ordem_id"] in das_ordens or p["venda_id"] in das_vendas
        ]

        cobraveis = [o for o in ordens if o.status not in STATUS_SEM_COBRANCA]
        total_servicos = sum(o.total for o in cobraveis)
        total_pago = sum(p["valor"] for p in pagamentos)
        em_aberto = sum(o.saldo for o in cobraveis)

        entregues = [o for o in ordens if o.entregue_em]
        formas: dict[str, int] = {}
        for pagamento in pagamentos:
            rotulo = pagamento["forma"].rotulo
            formas[rotulo] = formas.get(rotulo, 0) + pagamento["valor"]

        # O que ele levou do balcão conta como cliente tanto quanto o conserto.
        gasto_em_compras = sum(v.total for v in vendas if v.status is StatusVenda.CONCLUIDA)
        saldo_das_compras = sum(v.saldo for v in vendas if v.status is StatusVenda.CONCLUIDA)

        return {
            "cliente": cliente,
            "ordens": ordens,
            "vendas": vendas,
            "aparelhos": self.listar_aparelhos(cliente_id),
            "pagamentos": pagamentos,
            "total_servicos": total_servicos,
            "total_compras": gasto_em_compras,
            "total_geral": total_servicos + gasto_em_compras,
            "total_pago": total_pago,
            "em_aberto": em_aberto + saldo_das_compras,
            "ticket_medio": round(total_servicos / len(cobraveis)) if cobraveis else 0,
            "primeira_visita": min((o.entrada_em for o in ordens), default=None),
            "ultima_visita": max((o.entrada_em for o in ordens), default=None),
            "atendimentos_concluidos": len(entregues),
            "compras_concluidas": sum(1 for v in vendas if v.status is StatusVenda.CONCLUIDA),
            "abertas": sum(1 for o in ordens if o.status.aberto),
            "formas_de_pagamento": dict(
                sorted(formas.items(), key=lambda par: par[1], reverse=True)
            ),
        }

    def historico_de_uma_ordem(self, ordem_id: int) -> list[dict]:
        """Linha do tempo da ordem: etapas, pagamentos e conferências, em ordem.

        É o que a ficha do cliente mostra para responder "o que aconteceu, e
        quando" sem precisar abrir três telas.
        """
        eventos: list[dict] = []

        # O histórico vem do mais recente para o mais antigo; a numeração serve
        # para desempatar eventos gravados no mesmo segundo.
        etapas = list(reversed(self.listar_historico(ordem_id)))
        for sequencia, evento in enumerate(etapas):
            eventos.append(
                {
                    "em": evento.em,
                    "sequencia": sequencia,
                    "tipo": "etapa",
                    "titulo": evento.para_status.rotulo,
                    "detalhe": (
                        f"antes: {evento.de_status.rotulo}"
                        if evento.de_status
                        else "abertura da ordem"
                    ),
                    "por": evento.por,
                }
            )

        for pagamento in self.listar_pagamentos(ordem_id=ordem_id):
            eventos.append(
                {
                    "em": datetime.combine(pagamento["pago_em"], datetime.min.time()),
                    "tipo": "pagamento",
                    "titulo": f"Pagamento em {pagamento['forma'].rotulo}",
                    "detalhe": pagamento["observacao"],
                    "valor": pagamento["valor"],
                    "por": "",
                }
            )

        for item in self.listar_checklist(ordem_id):
            if item.conferido_em is None:
                continue
            eventos.append(
                {
                    "em": item.conferido_em,
                    "tipo": "checklist",
                    "titulo": f"{'Entrada' if item.tipo is TipoChecklist.ENTRADA else 'Bancada'}"
                    f": {item.descricao}",
                    "detalhe": f"{item.estado.rotulo}"
                    + (f" — {item.observacao}" if item.observacao else ""),
                    "por": item.por,
                }
            )

        return sorted(eventos, key=lambda e: (e["em"], e.get("sequencia", 0)))

    # ------------------------------------------------------------- caixa

    def caixa_aberto(self) -> Caixa | None:
        """A sessão de gaveta em uso. Só pode haver uma por vez."""
        linha = self.conexao.execute(
            "SELECT * FROM caixas WHERE fechado_em IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return self._monta_caixa(linha) if linha else None

    def abrir_caixa(self, fundo: int = 0, por: str = "") -> int:
        """Começa o dia com o fundo de troco na gaveta.

        Se já houver caixa aberto, devolve o mesmo: abrir dois esconderia
        metade do movimento na hora de conferir.
        """
        atual = self.caixa_aberto()
        if atual is not None:
            return atual.id

        with self.conexao:
            cursor = self.conexao.execute(
                "INSERT INTO caixas (aberto_por, fundo) VALUES (?,?)", (por.strip(), int(fundo))
            )
            return int(cursor.lastrowid)

    def fechar_caixa(
        self, caixa_id: int, contado: int, por: str = "", observacao: str = ""
    ) -> None:
        with self.conexao:
            self.conexao.execute(
                """UPDATE caixas SET fechado_em=datetime('now','localtime'), fechado_por=?,
                   contado=?, observacao=? WHERE id=? AND fechado_em IS NULL""",
                (por.strip(), int(contado), observacao.strip(), caixa_id),
            )

    def registrar_movimento_de_caixa(self, movimento: MovimentoCaixa) -> int:
        if movimento.valor <= 0:
            raise ValueError("O valor precisa ser maior que zero.")

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO movimentos_caixa (caixa_id, tipo, valor, motivo, por)
                   VALUES (?,?,?,?,?)""",
                (
                    movimento.caixa_id,
                    movimento.tipo.value,
                    int(movimento.valor),
                    movimento.motivo.strip(),
                    movimento.por.strip(),
                ),
            )
            return int(cursor.lastrowid)

    def listar_movimentos_de_caixa(self, caixa_id: int) -> list[MovimentoCaixa]:
        linhas = self.conexao.execute(
            "SELECT * FROM movimentos_caixa WHERE caixa_id=? ORDER BY id", (caixa_id,)
        ).fetchall()
        return [
            MovimentoCaixa(
                id=linha["id"],
                caixa_id=linha["caixa_id"],
                tipo=TipoMovimentoCaixa(linha["tipo"]),
                valor=linha["valor"],
                motivo=linha["motivo"],
                por=linha["por"],
                criado_em=_para_hora(linha["criado_em"]),
            )
            for linha in linhas
        ]

    def obter_caixa(self, caixa_id: int) -> Caixa | None:
        linha = self.conexao.execute("SELECT * FROM caixas WHERE id=?", (caixa_id,)).fetchone()
        return self._monta_caixa(linha) if linha else None

    def listar_caixas(self, limite: int = 30) -> list[Caixa]:
        linhas = self.conexao.execute(
            "SELECT * FROM caixas ORDER BY id DESC LIMIT ?", (limite,)
        ).fetchall()
        return [self._monta_caixa(linha) for linha in linhas]

    def resumo_do_caixa(self, caixa_id: int) -> dict:
        """O que deveria estar na gaveta e como o movimento se distribuiu.

        Só o dinheiro em espécie entra na conferência: cartão e Pix não passam
        pela gaveta, mas aparecem à parte porque o fechamento também confere as
        maquininhas.
        """
        caixa = self.obter_caixa(caixa_id)
        if caixa is None:
            return {}

        por_forma: dict[FormaPagamento, int] = {}
        for linha in self.conexao.execute(
            "SELECT forma, COALESCE(SUM(valor),0) AS total FROM pagamentos WHERE caixa_id=? "
            "GROUP BY forma",
            (caixa_id,),
        ):
            por_forma[self.obter_forma(linha["forma"])] = int(linha["total"])

        movimentos = self.listar_movimentos_de_caixa(caixa_id)
        suprimentos = sum(m.valor for m in movimentos if m.tipo is TipoMovimentoCaixa.SUPRIMENTO)
        sangrias = sum(m.valor for m in movimentos if m.tipo is TipoMovimentoCaixa.SANGRIA)

        # A gaveta só recebe o que a loja marcou como espécie — pode ser mais de
        # uma forma, se ela criou "Dinheiro" e "Vale" as duas em espécie.
        em_especie = sum(valor for forma, valor in por_forma.items() if forma.em_especie)
        esperado = caixa.fundo + em_especie + suprimentos - sangrias

        vendas = int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM vendas WHERE caixa_id=? AND status='CONCLUIDA'", (caixa_id,)
            ).fetchone()[0]
        )

        return {
            "caixa": caixa,
            "fundo": caixa.fundo,
            "em_especie": em_especie,
            "suprimentos": suprimentos,
            "sangrias": sangrias,
            "esperado": esperado,
            "recebido": sum(por_forma.values()),
            "por_forma": por_forma,
            "vendas": vendas,
            "diferenca": (caixa.contado - esperado) if not caixa.aberto else 0,
        }

    @staticmethod
    def _monta_caixa(linha: sqlite3.Row) -> Caixa:
        return Caixa(
            id=linha["id"],
            aberto_em=_para_hora(linha["aberto_em"]),
            fechado_em=_para_hora(linha["fechado_em"]) if linha["fechado_em"] else None,
            aberto_por=linha["aberto_por"],
            fechado_por=linha["fechado_por"],
            fundo=linha["fundo"],
            contado=linha["contado"],
            observacao=linha["observacao"],
        )

    # ------------------------------------------------------------- vendas

    def proximo_numero_de_venda(self) -> int:
        atual = self.conexao.execute("SELECT COALESCE(MAX(numero), 0) FROM vendas").fetchone()[0]
        return int(atual) + 1

    def abrir_venda(self, vendedor: str = "", cliente_id: int | None = None) -> int:
        """Cria a venda em rascunho: o carrinho do balcão."""
        caixa = self.caixa_aberto()
        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO vendas (numero, cliente_id, caixa_id, vendedor, status)
                   VALUES (?,?,?,?,'ABERTA')""",
                (
                    self.proximo_numero_de_venda(),
                    cliente_id,
                    caixa.id if caixa else None,
                    vendedor.strip(),
                ),
            )
            return int(cursor.lastrowid)

    def salvar_venda(self, venda: Venda) -> None:
        with self.conexao:
            self.conexao.execute(
                """UPDATE vendas SET cliente_id=?, ordem_id=?, vendedor=?, desconto=?,
                   observacao=? WHERE id=?""",
                (
                    venda.cliente_id,
                    venda.ordem_id,
                    venda.vendedor.strip(),
                    max(0, int(venda.desconto)),
                    venda.observacao.strip(),
                    venda.id,
                ),
            )

    def adicionar_item_de_venda(self, item: ItemVenda) -> int:
        """Coloca o produto no carrinho e tira do estoque na mesma transação.

        A baixa acontece aqui, e não no fecho: enquanto o item está no carrinho
        ele não pode ser vendido de novo em outro balcão.
        """
        produto = self.obter_produto(item.produto_id) if item.produto_id else None

        if produto is not None:
            item.descricao = item.descricao or produto.nome
            if not item.valor_unitario:
                item.valor_unitario = produto.preco
            item.custo_unitario = item.custo_unitario or produto.custo

        if item.serie_id:
            serie = self.obter_serie(item.serie_id)
            if serie is None or serie.situacao is not SituacaoSerie.ESTOQUE:
                raise ValueError("Este aparelho não está disponível em estoque.")
            item.quantidade = 1
            item.custo_unitario = serie.custo or item.custo_unitario
            item.descricao = f"{item.descricao} · IMEI {serie.serie}".strip(" ·")

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO itens_venda (venda_id, produto_id, serie_id, descricao,
                   quantidade, valor_unitario, desconto, custo_unitario)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    item.venda_id,
                    item.produto_id,
                    item.serie_id,
                    item.descricao.strip(),
                    max(1, int(item.quantidade)),
                    int(item.valor_unitario),
                    max(0, int(item.desconto)),
                    int(item.custo_unitario),
                ),
            )
            item.id = int(cursor.lastrowid)

        if item.serie_id:
            self.mudar_situacao_da_serie(item.serie_id, SituacaoSerie.VENDIDO, item.venda_id)
        elif produto is not None and produto.tipo.controla_estoque:
            self.movimentar_estoque(
                produto.id,
                TipoMovimento.SAIDA,
                item.quantidade,
                motivo=f"Venda {item.venda_id}",
            )

        return item.id

    def remover_item_de_venda(self, item_id: int) -> None:
        """Tira do carrinho e devolve ao estoque o que tinha saído."""
        linha = self.conexao.execute("SELECT * FROM itens_venda WHERE id=?", (item_id,)).fetchone()
        if linha is None:
            return

        with self.conexao:
            self.conexao.execute("DELETE FROM itens_venda WHERE id=?", (item_id,))

        if linha["serie_id"]:
            self.mudar_situacao_da_serie(linha["serie_id"], SituacaoSerie.ESTOQUE, None)
        elif linha["produto_id"]:
            produto = self.obter_produto(linha["produto_id"])
            if produto is not None and produto.tipo.controla_estoque:
                self.movimentar_estoque(
                    produto.id,
                    TipoMovimento.ENTRADA,
                    linha["quantidade"],
                    motivo="Item retirado da venda",
                )

    def listar_itens_de_venda(self, venda_id: int) -> list[ItemVenda]:
        linhas = self.conexao.execute(
            "SELECT * FROM itens_venda WHERE venda_id=? ORDER BY id", (venda_id,)
        ).fetchall()
        return [
            ItemVenda(
                id=linha["id"],
                venda_id=linha["venda_id"],
                produto_id=linha["produto_id"],
                serie_id=linha["serie_id"],
                descricao=linha["descricao"],
                quantidade=linha["quantidade"],
                valor_unitario=linha["valor_unitario"],
                desconto=linha["desconto"],
                custo_unitario=linha["custo_unitario"],
            )
            for linha in linhas
        ]

    def concluir_venda(self, venda_id: int) -> None:
        """Fecha a venda depois de recebida. O estoque já saiu item a item."""
        with self.conexao:
            self.conexao.execute(
                """UPDATE vendas SET status='CONCLUIDA',
                   concluida_em=datetime('now','localtime')
                   WHERE id=? AND status='ABERTA'""",
                (venda_id,),
            )

    def cancelar_venda(self, venda_id: int, motivo: str = "") -> None:
        """Desfaz a venda por inteiro: estoque volta e os pagamentos somem.

        É o caminho da devolução no mesmo dia e o do engano no balcão.
        """
        venda = self.obter_venda(venda_id)
        if venda is None or venda.status is StatusVenda.CANCELADA:
            return

        for item in venda.itens:
            if item.serie_id:
                self.mudar_situacao_da_serie(item.serie_id, SituacaoSerie.ESTOQUE, None)
                continue
            if not item.produto_id:
                continue
            produto = self.obter_produto(item.produto_id)
            if produto is not None and produto.tipo.controla_estoque:
                self.movimentar_estoque(
                    produto.id,
                    TipoMovimento.ENTRADA,
                    item.quantidade,
                    motivo=f"Devolução da venda {venda.identificacao}",
                )

        with self.conexao:
            self.conexao.execute("DELETE FROM pagamentos WHERE venda_id=?", (venda_id,))
            self.conexao.execute(
                "UPDATE vendas SET status='CANCELADA', observacao=? WHERE id=?",
                ((venda.observacao + f"\nCancelada: {motivo}").strip(), venda_id),
            )

    def devolver_item_de_venda(self, item_id: int, quantidade: int = 0) -> int:
        """Devolve parte de uma venda já concluída.

        O cliente levou três capas e trouxe uma de volta: o produto volta ao
        estoque, o item da venda encolhe e o total cai junto — o que gera saldo
        a devolver, cobrado no financeiro como qualquer outro acerto.

        Devolve quanto foi abatido do total, em centavos.
        """
        linha = self.conexao.execute("SELECT * FROM itens_venda WHERE id=?", (item_id,)).fetchone()
        if linha is None:
            return 0

        devolver = min(int(quantidade or linha["quantidade"]), linha["quantidade"])
        if devolver <= 0:
            return 0

        # O desconto do item acompanha a proporção devolvida.
        proporcao = devolver / linha["quantidade"]
        desconto_devolvido = round(linha["desconto"] * proporcao)
        abatido = devolver * linha["valor_unitario"] - desconto_devolvido

        restante = linha["quantidade"] - devolver

        with self.conexao:
            if restante:
                self.conexao.execute(
                    "UPDATE itens_venda SET quantidade=?, desconto=? WHERE id=?",
                    (restante, linha["desconto"] - desconto_devolvido, item_id),
                )
            else:
                self.conexao.execute("DELETE FROM itens_venda WHERE id=?", (item_id,))

        if linha["serie_id"]:
            self.mudar_situacao_da_serie(linha["serie_id"], SituacaoSerie.DEVOLVIDO, None)
        elif linha["produto_id"]:
            produto = self.obter_produto(linha["produto_id"])
            if produto is not None and produto.tipo.controla_estoque:
                self.movimentar_estoque(
                    produto.id,
                    TipoMovimento.ENTRADA,
                    devolver,
                    motivo=f"Devolução da venda {linha['venda_id']}",
                )

        return abatido

    def obter_venda(self, venda_id: int) -> Venda | None:
        linha = self.conexao.execute(
            """SELECT v.*, c.nome AS cliente_nome,
                      (SELECT COALESCE(SUM(valor),0) FROM pagamentos WHERE venda_id=v.id) AS pago
                 FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id WHERE v.id=?""",
            (venda_id,),
        ).fetchone()
        if linha is None:
            return None

        venda = self._monta_venda(linha)
        venda.itens = self.listar_itens_de_venda(venda_id)
        return venda

    def listar_vendas(
        self,
        busca: str = "",
        de: date | None = None,
        ate: date | None = None,
        status: StatusVenda | None = None,
        cliente_id: int | None = None,
    ) -> list[Venda]:
        sql = """SELECT v.*, c.nome AS cliente_nome,
                        (SELECT COALESCE(SUM(valor),0) FROM pagamentos
                          WHERE venda_id=v.id) AS pago,
                        (SELECT COALESCE(SUM(quantidade*valor_unitario - desconto),0)
                           FROM itens_venda WHERE venda_id=v.id) AS total_itens,
                        (SELECT COALESCE(SUM(quantidade*custo_unitario),0)
                           FROM itens_venda WHERE venda_id=v.id) AS custo,
                        (SELECT COALESCE(SUM(quantidade),0)
                           FROM itens_venda WHERE venda_id=v.id) AS unidades
                   FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id"""
        condicoes: list[str] = []
        parametros: list = []

        if status is not None:
            condicoes.append("v.status = ?")
            parametros.append(status.value)
        if cliente_id is not None:
            condicoes.append("v.cliente_id = ?")
            parametros.append(cliente_id)
        if de is not None:
            condicoes.append("date(COALESCE(v.concluida_em, v.criado_em)) >= ?")
            parametros.append(de.isoformat())
        if ate is not None:
            condicoes.append("date(COALESCE(v.concluida_em, v.criado_em)) <= ?")
            parametros.append(ate.isoformat())

        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY v.numero DESC"

        vendas = [self._monta_venda(linha) for linha in self.conexao.execute(sql, parametros)]

        termo = normalizar(busca.strip())
        if not termo:
            return vendas
        return [
            v
            for v in vendas
            if termo in normalizar(f"{v.identificacao} {v.numero} {v.cliente_nome} {v.vendedor}")
        ]

    def vendas_do_cliente(self, cliente_id: int) -> list[Venda]:
        return self.listar_vendas(cliente_id=cliente_id)

    def vendas_da_ordem(self, ordem_id: int) -> list[Venda]:
        """O que foi vendido no balcão junto com este serviço.

        Acontece toda hora: o cliente busca o aparelho consertado e leva uma
        capa. São dois documentos, mas o mesmo atendimento.
        """
        linhas = self.conexao.execute(
            """SELECT v.*, c.nome AS cliente_nome,
                      (SELECT COALESCE(SUM(valor),0) FROM pagamentos
                        WHERE venda_id=v.id) AS pago,
                      (SELECT COALESCE(SUM(quantidade*valor_unitario - desconto),0)
                         FROM itens_venda WHERE venda_id=v.id) AS total_itens,
                      (SELECT COALESCE(SUM(quantidade*custo_unitario),0)
                         FROM itens_venda WHERE venda_id=v.id) AS custo,
                      (SELECT COALESCE(SUM(quantidade),0)
                         FROM itens_venda WHERE venda_id=v.id) AS unidades
                 FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id
                WHERE v.ordem_id = ? AND v.status <> 'CANCELADA'
                ORDER BY v.numero DESC""",
            (ordem_id,),
        )
        return [self._monta_venda(linha) for linha in linhas]

    def ligar_venda_a_ordem(self, venda_id: int, ordem_id: int | None) -> None:
        with self.conexao:
            self.conexao.execute("UPDATE vendas SET ordem_id=? WHERE id=?", (ordem_id, venda_id))

    @staticmethod
    def _monta_venda(linha: sqlite3.Row) -> Venda:
        chaves = linha.keys()
        return Venda(
            id=linha["id"],
            numero=linha["numero"],
            cliente_id=linha["cliente_id"],
            ordem_id=linha["ordem_id"],
            caixa_id=linha["caixa_id"],
            vendedor=linha["vendedor"],
            status=StatusVenda(linha["status"]),
            desconto=linha["desconto"],
            observacao=linha["observacao"],
            criado_em=_para_hora(linha["criado_em"]),
            concluida_em=_para_hora(linha["concluida_em"]) if linha["concluida_em"] else None,
            cliente_nome=(linha["cliente_nome"] or "Consumidor")
            if "cliente_nome" in chaves
            else "",
            pago=int(linha["pago"]) if "pago" in chaves else 0,
            total_itens_listagem=int(linha["total_itens"]) if "total_itens" in chaves else 0,
            custo_listagem=int(linha["custo"]) if "custo" in chaves else 0,
            unidades_listagem=int(linha["unidades"]) if "unidades" in chaves else 0,
        )

    # ------------------------------------------------------- fornecedores

    def salvar_fornecedor(self, fornecedor: Fornecedor) -> int:
        campos = (
            fornecedor.nome.strip(),
            fornecedor.documento.strip(),
            fornecedor.telefone.strip(),
            fornecedor.email.strip(),
            fornecedor.endereco.strip(),
            fornecedor.observacoes.strip(),
        )
        with self.conexao:
            if fornecedor.id:
                self.conexao.execute(
                    """UPDATE fornecedores SET nome=?, documento=?, telefone=?, email=?,
                       endereco=?, observacoes=?, atualizado_em=datetime('now','localtime')
                       WHERE id=?""",
                    (*campos, fornecedor.id),
                )
                return fornecedor.id

            cursor = self.conexao.execute(
                """INSERT INTO fornecedores (nome, documento, telefone, email, endereco,
                   observacoes) VALUES (?,?,?,?,?,?)""",
                campos,
            )
            fornecedor.id = int(cursor.lastrowid)
            return fornecedor.id

    def obter_fornecedor(self, fornecedor_id: int) -> Fornecedor | None:
        linha = self.conexao.execute(
            "SELECT * FROM fornecedores WHERE id=?", (fornecedor_id,)
        ).fetchone()
        return self._monta_fornecedor(linha) if linha else None

    def listar_fornecedores(self, busca: str = "") -> list[Fornecedor]:
        linhas = self.conexao.execute(
            "SELECT * FROM fornecedores ORDER BY nome COLLATE NOCASE"
        ).fetchall()
        fornecedores = [self._monta_fornecedor(linha) for linha in linhas]

        termo = normalizar(busca.strip())
        if not termo:
            return fornecedores
        return [
            f
            for f in fornecedores
            if termo in normalizar(f"{f.nome} {f.documento} {f.telefone} {f.email}")
        ]

    def remover_fornecedor(self, fornecedor_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM fornecedores WHERE id=?", (fornecedor_id,))

    def entradas_por_fornecedor(self) -> dict[int, int]:
        """Quantas entradas cada fornecedor tem, de uma vez.

        A tela lista dezenas de fornecedores; perguntar um a um seria uma
        consulta por linha.
        """
        return {
            linha["fornecedor_id"]: int(linha["total"])
            for linha in self.conexao.execute(
                """SELECT fornecedor_id, COUNT(*) AS total FROM compras
                    WHERE fornecedor_id IS NOT NULL GROUP BY fornecedor_id"""
            )
        }

    def fornecedor_tem_compras(self, fornecedor_id: int) -> int:
        return int(
            self.conexao.execute(
                "SELECT COUNT(*) FROM compras WHERE fornecedor_id=?", (fornecedor_id,)
            ).fetchone()[0]
        )

    @staticmethod
    def _monta_fornecedor(linha: sqlite3.Row) -> Fornecedor:
        return Fornecedor(
            id=linha["id"],
            nome=linha["nome"],
            documento=linha["documento"],
            telefone=linha["telefone"],
            email=linha["email"],
            endereco=linha["endereco"],
            observacoes=linha["observacoes"],
        )

    # ------------------------------------------------------------ compras

    def proximo_numero_de_compra(self) -> int:
        atual = self.conexao.execute("SELECT COALESCE(MAX(numero), 0) FROM compras").fetchone()[0]
        return int(atual) + 1

    def registrar_compra(self, compra: Compra) -> int:
        """Entrada de mercadoria: soma no estoque e atualiza o custo do produto.

        O custo passa a ser o da última compra. É o que o balcão espera ver ao
        conferir a margem — e o custo antigo já ficou guardado nas vendas que
        aconteceram antes.
        """
        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO compras (numero, origem, fornecedor_id, cliente_id, documento,
                   data, frete, observacao) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    self.proximo_numero_de_compra(),
                    compra.origem.value,
                    compra.fornecedor_id,
                    compra.cliente_id,
                    compra.documento.strip(),
                    compra.data.isoformat(),
                    int(compra.frete),
                    compra.observacao.strip(),
                ),
            )
            compra.id = int(cursor.lastrowid)

        for item in compra.itens:
            self.adicionar_item_de_compra(compra.id, item)

        return compra.id

    def adicionar_item_de_compra(self, compra_id: int, item: ItemCompra) -> int:
        produto = self.obter_produto(item.produto_id)
        if produto is None:
            raise ValueError("Produto não encontrado.")

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO itens_compra (compra_id, produto_id, descricao, quantidade,
                   custo_unitario) VALUES (?,?,?,?,?)""",
                (
                    compra_id,
                    item.produto_id,
                    (item.descricao or produto.nome).strip(),
                    max(1, int(item.quantidade)),
                    int(item.custo_unitario),
                ),
            )
            item.id = int(cursor.lastrowid)
            item.compra_id = compra_id

            self.conexao.execute(
                "UPDATE produtos SET custo=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                (int(item.custo_unitario), item.produto_id),
            )

        if produto.controla_serie:
            # Aparelho entra um a um: o saldo vem da contagem dos IMEIs.
            for numero in item.series:
                self.registrar_serie(
                    SerieProduto(
                        produto_id=item.produto_id,
                        serie=numero,
                        custo=item.custo_unitario,
                        compra_id=compra_id,
                    )
                )
        elif produto.tipo.controla_estoque:
            self.movimentar_estoque(
                item.produto_id,
                TipoMovimento.ENTRADA,
                item.quantidade,
                motivo=f"Compra {compra_id}",
            )

        return item.id

    def obter_compra(self, compra_id: int) -> Compra | None:
        linha = self.conexao.execute(
            """SELECT c.*, COALESCE(f.nome, cl.nome, '') AS origem_nome
                 FROM compras c
                 LEFT JOIN fornecedores f ON f.id = c.fornecedor_id
                 LEFT JOIN clientes cl ON cl.id = c.cliente_id
                WHERE c.id=?""",
            (compra_id,),
        ).fetchone()
        if linha is None:
            return None

        compra = self._monta_compra(linha)
        compra.itens = [
            ItemCompra(
                id=item["id"],
                compra_id=item["compra_id"],
                produto_id=item["produto_id"],
                descricao=item["descricao"],
                quantidade=item["quantidade"],
                custo_unitario=item["custo_unitario"],
            )
            for item in self.conexao.execute(
                "SELECT * FROM itens_compra WHERE compra_id=? ORDER BY id", (compra_id,)
            )
        ]
        return compra

    def listar_compras(
        self, busca: str = "", de: date | None = None, ate: date | None = None
    ) -> list[Compra]:
        sql = """SELECT c.*, COALESCE(f.nome, cl.nome, '') AS origem_nome,
                        (SELECT COALESCE(SUM(quantidade*custo_unitario),0)
                           FROM itens_compra WHERE compra_id=c.id) AS total_itens,
                        (SELECT COUNT(*) FROM itens_compra WHERE compra_id=c.id) AS linhas
                   FROM compras c
                   LEFT JOIN fornecedores f ON f.id = c.fornecedor_id
                   LEFT JOIN clientes cl ON cl.id = c.cliente_id"""
        condicoes: list[str] = []
        parametros: list = []

        if de is not None:
            condicoes.append("c.data >= ?")
            parametros.append(de.isoformat())
        if ate is not None:
            condicoes.append("c.data <= ?")
            parametros.append(ate.isoformat())
        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY c.numero DESC"

        compras = [self._monta_compra(linha) for linha in self.conexao.execute(sql, parametros)]

        termo = normalizar(busca.strip())
        if not termo:
            return compras
        return [
            c
            for c in compras
            if termo in normalizar(f"{c.identificacao} {c.origem_nome} {c.documento}")
        ]

    @staticmethod
    def _monta_compra(linha: sqlite3.Row) -> Compra:
        chaves = linha.keys()
        return Compra(
            id=linha["id"],
            numero=linha["numero"],
            origem=OrigemCompra(linha["origem"]),
            fornecedor_id=linha["fornecedor_id"],
            cliente_id=linha["cliente_id"],
            documento=linha["documento"],
            data=_para_data(linha["data"]) or date.today(),
            frete=linha["frete"],
            observacao=linha["observacao"],
            criado_em=_para_hora(linha["criado_em"]),
            origem_nome=linha["origem_nome"] or "Sem origem",
            total_listagem=int(linha["total_itens"]) if "total_itens" in chaves else 0,
            linhas_listagem=int(linha["linhas"]) if "linhas" in chaves else 0,
        )

    # ----------------------------------------------------- contas a pagar

    def salvar_conta(self, conta: ContaAPagar) -> int:
        campos = (
            conta.descricao.strip(),
            conta.categoria.strip(),
            conta.fornecedor_id,
            conta.compra_id,
            int(conta.valor),
            conta.vencimento.isoformat(),
            _de_data(conta.pago_em),
            conta.forma or None,
            conta.observacao.strip(),
        )
        with self.conexao:
            if conta.id:
                self.conexao.execute(
                    """UPDATE contas_a_pagar SET descricao=?, categoria=?, fornecedor_id=?,
                       compra_id=?, valor=?, vencimento=?, pago_em=?, forma=?, observacao=?
                       WHERE id=?""",
                    (*campos, conta.id),
                )
                return conta.id

            cursor = self.conexao.execute(
                """INSERT INTO contas_a_pagar (descricao, categoria, fornecedor_id, compra_id,
                   valor, vencimento, pago_em, forma, observacao) VALUES (?,?,?,?,?,?,?,?,?)""",
                campos,
            )
            conta.id = int(cursor.lastrowid)
            return conta.id

    def quitar_conta(self, conta_id: int, forma: str, quando: date | None = None) -> None:
        with self.conexao:
            self.conexao.execute(
                "UPDATE contas_a_pagar SET pago_em=?, forma=? WHERE id=?",
                ((quando or date.today()).isoformat(), forma, conta_id),
            )

    def reabrir_conta(self, conta_id: int) -> None:
        """Desfaz a baixa — o pagamento foi lançado na conta errada."""
        with self.conexao:
            self.conexao.execute(
                "UPDATE contas_a_pagar SET pago_em=NULL, forma='' WHERE id=?", (conta_id,)
            )

    def remover_conta(self, conta_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM contas_a_pagar WHERE id=?", (conta_id,))

    def obter_conta(self, conta_id: int) -> ContaAPagar | None:
        linha = self.conexao.execute(
            """SELECT c.*, COALESCE(f.nome,'') AS fornecedor_nome FROM contas_a_pagar c
               LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE c.id=?""",
            (conta_id,),
        ).fetchone()
        return self._monta_conta(linha) if linha else None

    def listar_contas(
        self,
        apenas_abertas: bool = False,
        de: date | None = None,
        ate: date | None = None,
        busca: str = "",
    ) -> list[ContaAPagar]:
        sql = """SELECT c.*, COALESCE(f.nome,'') AS fornecedor_nome FROM contas_a_pagar c
                 LEFT JOIN fornecedores f ON f.id = c.fornecedor_id"""
        condicoes: list[str] = []
        parametros: list = []

        if apenas_abertas:
            condicoes.append("c.pago_em IS NULL")
        if de is not None:
            condicoes.append("c.vencimento >= ?")
            parametros.append(de.isoformat())
        if ate is not None:
            condicoes.append("c.vencimento <= ?")
            parametros.append(ate.isoformat())
        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY c.pago_em IS NOT NULL, c.vencimento"

        contas = [self._monta_conta(linha) for linha in self.conexao.execute(sql, parametros)]

        termo = normalizar(busca.strip())
        if not termo:
            return contas
        return [
            c
            for c in contas
            if termo in normalizar(f"{c.descricao} {c.categoria} {c.fornecedor_nome}")
        ]

    @staticmethod
    def _monta_conta(linha: sqlite3.Row) -> ContaAPagar:
        return ContaAPagar(
            id=linha["id"],
            descricao=linha["descricao"],
            categoria=linha["categoria"],
            fornecedor_id=linha["fornecedor_id"],
            compra_id=linha["compra_id"],
            valor=linha["valor"],
            vencimento=_para_data(linha["vencimento"]) or date.today(),
            pago_em=_para_data(linha["pago_em"]),
            forma=linha["forma"] or "",
            observacao=linha["observacao"],
            fornecedor_nome=linha["fornecedor_nome"],
        )

    # ------------------------------------------------------------- equipe

    #: Colunas da pessoa, na ordem em que entram na consulta.
    _CAMPOS_DA_PESSOA = (
        "nome",
        "apelido",
        "tecnico",
        "vendedor",
        "documento",
        "telefone",
        "whatsapp",
        "email",
        "nascimento",
        "endereco",
        "cidade",
        "admitido_em",
        "desligado_em",
        "observacoes",
        "comissao_venda",
        "comissao_servico",
        "meta_mensal",
    )

    def salvar_pessoa(self, pessoa: Pessoa) -> int:
        """Grava a pessoa e, se o nome mudou, arrasta o histórico junto.

        O nome é a chave que liga ordens e vendas a quem atendeu. Trocar só o
        cadastro deixaria as ordens antigas apontando para alguém que não
        existe — por isso a renomeação acontece na mesma transação.
        """
        nome = pessoa.nome.strip()
        if not nome:
            raise ValueError("A pessoa precisa de um nome.")

        anterior = self.obter_pessoa(pessoa.id) if pessoa.id else None

        campos = (
            nome,
            pessoa.apelido.strip(),
            int(bool(pessoa.tecnico)),
            int(bool(pessoa.vendedor)),
            pessoa.documento.strip(),
            pessoa.telefone.strip(),
            pessoa.whatsapp.strip(),
            pessoa.email.strip(),
            _de_data(pessoa.nascimento),
            pessoa.endereco.strip(),
            pessoa.cidade.strip(),
            _de_data(pessoa.admitido_em),
            _de_data(pessoa.desligado_em),
            pessoa.observacoes.strip(),
            float(pessoa.comissao_venda),
            float(pessoa.comissao_servico),
            int(pessoa.meta_mensal),
        )
        colunas = ", ".join(self._CAMPOS_DA_PESSOA)
        marcadores = ", ".join("?" * len(self._CAMPOS_DA_PESSOA))
        atribuicoes = ", ".join(f"{campo}=?" for campo in self._CAMPOS_DA_PESSOA)

        with self.conexao:
            if pessoa.id:
                self.conexao.execute(
                    f"""UPDATE pessoas SET {atribuicoes},
                        atualizado_em=datetime('now','localtime') WHERE id=?""",
                    (*campos, pessoa.id),
                )
                if anterior is not None and anterior.nome != nome:
                    self.conexao.execute(
                        "UPDATE ordens SET tecnico=? WHERE tecnico=?", (nome, anterior.nome)
                    )
                    self.conexao.execute(
                        "UPDATE vendas SET vendedor=? WHERE vendedor=?", (nome, anterior.nome)
                    )
                return pessoa.id

            cursor = self.conexao.execute(
                f"INSERT INTO pessoas ({colunas}) VALUES ({marcadores})", campos
            )
            pessoa.id = int(cursor.lastrowid)
            return pessoa.id

    def obter_pessoa(self, pessoa_id: int) -> Pessoa | None:
        linha = self.conexao.execute("SELECT * FROM pessoas WHERE id=?", (pessoa_id,)).fetchone()
        return self._monta_pessoa(linha) if linha else None

    def pessoa_por_nome(self, nome: str) -> Pessoa | None:
        linha = self.conexao.execute(
            "SELECT * FROM pessoas WHERE nome=?", (nome.strip(),)
        ).fetchone()
        return self._monta_pessoa(linha) if linha else None

    def listar_pessoas(
        self,
        busca: str = "",
        papel: Papel | None = None,
        apenas_ativas: bool = False,
    ) -> list[Pessoa]:
        linhas = self.conexao.execute(
            "SELECT * FROM pessoas ORDER BY desligado_em IS NOT NULL, nome COLLATE NOCASE"
        ).fetchall()
        pessoas = [self._monta_pessoa(linha) for linha in linhas]

        if apenas_ativas:
            pessoas = [p for p in pessoas if p.ativo]
        if papel is Papel.TECNICO:
            pessoas = [p for p in pessoas if p.tecnico]
        elif papel is Papel.VENDEDOR:
            pessoas = [p for p in pessoas if p.vendedor]

        termo = normalizar(busca.strip())
        if not termo:
            return pessoas
        return [
            p
            for p in pessoas
            if termo in normalizar(f"{p.nome} {p.apelido} {p.telefone} {p.email} {p.documento}")
        ]

    def nomes_por_papel(self, papel: Papel) -> list[str]:
        """Os nomes que vão nas listas de escolha da OS e do balcão."""
        return [p.nome for p in self.listar_pessoas(papel=papel, apenas_ativas=True)]

    def pessoa_tem_movimento(self, pessoa_id: int) -> int:
        """Quantas ordens e vendas passaram pela pessoa."""
        pessoa = self.obter_pessoa(pessoa_id)
        if pessoa is None:
            return 0

        ordens = self.conexao.execute(
            "SELECT COUNT(*) FROM ordens WHERE tecnico=?", (pessoa.nome,)
        ).fetchone()[0]
        vendas = self.conexao.execute(
            "SELECT COUNT(*) FROM vendas WHERE vendedor=?", (pessoa.nome,)
        ).fetchone()[0]
        return int(ordens) + int(vendas)

    def remover_pessoa(self, pessoa_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM pessoas WHERE id=?", (pessoa_id,))

    @staticmethod
    def _monta_pessoa(linha: sqlite3.Row) -> Pessoa:
        return Pessoa(
            id=linha["id"],
            nome=linha["nome"],
            apelido=linha["apelido"],
            tecnico=bool(linha["tecnico"]),
            vendedor=bool(linha["vendedor"]),
            documento=linha["documento"],
            telefone=linha["telefone"],
            whatsapp=linha["whatsapp"],
            email=linha["email"],
            nascimento=_para_data(linha["nascimento"]),
            endereco=linha["endereco"],
            cidade=linha["cidade"],
            admitido_em=_para_data(linha["admitido_em"]),
            desligado_em=_para_data(linha["desligado_em"]),
            observacoes=linha["observacoes"],
            comissao_venda=float(linha["comissao_venda"]),
            comissao_servico=float(linha["comissao_servico"]),
            meta_mensal=linha["meta_mensal"],
        )

    # ------------------------------------------------- comissão por aparelho

    def definir_comissao_por_tipo(self, pessoa_id: int, tipo: str, percentual: float) -> None:
        """Percentual do técnico para um tipo de aparelho. Zero apaga a regra."""
        tipo = tipo.strip()
        if not tipo:
            return

        with self.conexao:
            if percentual <= 0:
                self.conexao.execute(
                    "DELETE FROM comissoes_por_tipo WHERE pessoa_id=? AND tipo_aparelho=?",
                    (pessoa_id, tipo),
                )
                return

            self.conexao.execute(
                """INSERT INTO comissoes_por_tipo (pessoa_id, tipo_aparelho, percentual)
                   VALUES (?,?,?)
                   ON CONFLICT(pessoa_id, tipo_aparelho)
                   DO UPDATE SET percentual=excluded.percentual""",
                (pessoa_id, tipo, float(percentual)),
            )

    def listar_comissoes_por_tipo(self, pessoa_id: int) -> list[ComissaoPorTipo]:
        linhas = self.conexao.execute(
            """SELECT * FROM comissoes_por_tipo WHERE pessoa_id=?
                ORDER BY tipo_aparelho COLLATE NOCASE""",
            (pessoa_id,),
        ).fetchall()
        return [
            ComissaoPorTipo(
                id=linha["id"],
                pessoa_id=linha["pessoa_id"],
                tipo_aparelho=linha["tipo_aparelho"],
                percentual=float(linha["percentual"]),
            )
            for linha in linhas
        ]

    def percentual_do_servico(self, pessoa: Pessoa, tipo_aparelho: str) -> float:
        """O percentual que vale para esta pessoa neste tipo de aparelho.

        A regra por tipo manda; sem regra, vale o percentual padrão dela.
        """
        for regra in self.listar_comissoes_por_tipo(pessoa.id):
            if normalizar(regra.tipo_aparelho) == normalizar(tipo_aparelho):
                return regra.percentual
        return pessoa.comissao_servico

    # ------------------------------------------------- extrato de comissão

    def extrato_de_comissao(self, pessoa_id: int, de: date, ate: date) -> list[dict]:
        """Linha a linha, o que a pessoa ganhou no período.

        Serviço e venda entram com a base sobre a qual o percentual incidiu —
        a mão de obra da ordem e o total da venda —, para que ninguém precise
        aceitar o número final sem conferir de onde saiu.
        """
        pessoa = self.obter_pessoa(pessoa_id)
        if pessoa is None:
            return []

        linhas: list[dict] = []

        if pessoa.tecnico:
            for ordem in self.listar_ordens(status=Status.ENTREGUE):
                if ordem.tecnico.strip() != pessoa.nome:
                    continue
                if not (ordem.entregue_em and de <= ordem.entregue_em <= ate):
                    continue

                aparelho = self.obter_aparelho(ordem.aparelho_id)
                tipo = aparelho.tipo if aparelho else ""
                percentual = self.percentual_do_servico(pessoa, tipo)
                if percentual <= 0:
                    continue

                # A comissão do técnico é sobre a mão de obra: a peça é custo
                # da loja, não trabalho dele.
                base = ordem.valor_servico
                linhas.append(
                    {
                        "em": ordem.entregue_em,
                        "tipo": "servico",
                        "documento": ordem.identificacao,
                        "descricao": f"{ordem.aparelho_descricao} · {ordem.cliente_nome}",
                        "detalhe": tipo or "Aparelho",
                        "base": base,
                        "percentual": percentual,
                        "valor": round(base * percentual / 100),
                        "ordem_id": ordem.id,
                        "venda_id": None,
                    }
                )

        if pessoa.vendedor and pessoa.comissao_venda > 0:
            for venda in self.listar_vendas(de=de, ate=ate, status=StatusVenda.CONCLUIDA):
                if venda.vendedor.strip() != pessoa.nome:
                    continue

                base = venda.total
                linhas.append(
                    {
                        "em": (venda.concluida_em or venda.criado_em).date(),
                        "tipo": "venda",
                        "documento": venda.identificacao,
                        "descricao": venda.cliente_nome,
                        "detalhe": f"{venda.quantidade_de_itens} item(ns)",
                        "base": base,
                        "percentual": pessoa.comissao_venda,
                        "valor": round(base * pessoa.comissao_venda / 100),
                        "ordem_id": None,
                        "venda_id": venda.id,
                    }
                )

        return sorted(linhas, key=lambda linha: linha["em"], reverse=True)

    def comissao_acumulada(self, pessoa_id: int, ate: date | None = None) -> int:
        """Tudo que a pessoa já ganhou de comissão, desde sempre."""
        inicio = date(2000, 1, 1)
        extrato = self.extrato_de_comissao(pessoa_id, inicio, ate or date.today())
        return sum(linha["valor"] for linha in extrato)

    def saldo_de_comissao(self, pessoa_id: int) -> dict:
        """O que a pessoa tem a receber: o acumulado menos o que já foi pago."""
        acumulado = self.comissao_acumulada(pessoa_id)
        pago = int(
            self.conexao.execute(
                "SELECT COALESCE(SUM(valor),0) FROM pagamentos_comissao WHERE pessoa_id=?",
                (pessoa_id,),
            ).fetchone()[0]
        )
        return {"acumulado": acumulado, "pago": pago, "saldo": acumulado - pago}

    def registrar_pagamento_de_comissao(self, pagamento: PagamentoComissao) -> int:
        if pagamento.valor <= 0:
            raise ValueError("O valor precisa ser maior que zero.")

        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO pagamentos_comissao (pessoa_id, valor, pago_em, forma, observacao)
                   VALUES (?,?,?,?,?)""",
                (
                    pagamento.pessoa_id,
                    int(pagamento.valor),
                    _de_data(pagamento.pago_em or date.today()),
                    pagamento.forma.strip(),
                    pagamento.observacao.strip(),
                ),
            )
            return int(cursor.lastrowid)

    def listar_pagamentos_de_comissao(
        self, pessoa_id: int | None = None
    ) -> list[PagamentoComissao]:
        sql = """SELECT c.*, p.nome AS pessoa_nome FROM pagamentos_comissao c
                 JOIN pessoas p ON p.id = c.pessoa_id"""
        parametros: tuple = ()
        if pessoa_id is not None:
            sql += " WHERE c.pessoa_id=?"
            parametros = (pessoa_id,)
        sql += " ORDER BY c.pago_em DESC, c.id DESC"

        return [
            PagamentoComissao(
                id=linha["id"],
                pessoa_id=linha["pessoa_id"],
                valor=linha["valor"],
                pago_em=_para_data(linha["pago_em"]) or date.today(),
                forma=linha["forma"],
                observacao=linha["observacao"],
                criado_em=_para_hora(linha["criado_em"]),
                pessoa_nome=linha["pessoa_nome"],
            )
            for linha in self.conexao.execute(sql, parametros)
        ]

    def remover_pagamento_de_comissao(self, pagamento_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM pagamentos_comissao WHERE id=?", (pagamento_id,))

    # ------------------------------------------------- histórico de bancada

    def historico_de_bancada(self, pessoa_id: int) -> dict:
        """O que o técnico já fez e o que está com ele agora."""
        pessoa = self.obter_pessoa(pessoa_id)
        if pessoa is None:
            return {}

        minhas = [o for o in self.listar_ordens() if o.tecnico.strip() == pessoa.nome]
        entregues = [o for o in minhas if o.status is Status.ENTREGUE and o.entregue_em]
        abertas = [o for o in minhas if o.status.aberto]

        dias = [(o.entregue_em - o.entrada_em).days for o in entregues if o.entrada_em]

        return {
            "pessoa": pessoa,
            "ordens": minhas,
            "entregues": len(entregues),
            "abertas": len(abertas),
            "atrasadas": sum(1 for o in abertas if o.atrasada),
            "faturado": sum(o.total for o in entregues),
            "mao_de_obra": sum(o.valor_servico for o in entregues),
            "dias_medios": round(sum(dias) / len(dias), 1) if dias else 0.0,
            "primeira": min((o.entrada_em for o in minhas), default=None),
            "ultima": max((o.entrada_em for o in minhas), default=None),
            "por_tipo": self._ordens_por_tipo(entregues),
        }

    def _ordens_por_tipo(self, ordens: list[OrdemServico]) -> dict[str, int]:
        """Quantos de cada tipo de aparelho o técnico entregou."""
        contagem: dict[str, int] = {}
        for ordem in ordens:
            aparelho = self.obter_aparelho(ordem.aparelho_id)
            tipo = aparelho.tipo if aparelho else "Outro"
            contagem[tipo] = contagem.get(tipo, 0) + 1
        return dict(sorted(contagem.items(), key=lambda par: -par[1]))

    def historico_de_vendas(self, pessoa_id: int) -> dict:
        """O que o vendedor já fechou no balcão."""
        pessoa = self.obter_pessoa(pessoa_id)
        if pessoa is None:
            return {}

        minhas = [
            v
            for v in self.listar_vendas(status=StatusVenda.CONCLUIDA)
            if v.vendedor.strip() == pessoa.nome
        ]
        faturado = sum(v.total for v in minhas)

        return {
            "pessoa": pessoa,
            "vendas": minhas,
            "quantidade": len(minhas),
            "faturado": faturado,
            "lucro": sum(v.lucro for v in minhas),
            "itens": sum(v.quantidade_de_itens for v in minhas),
            "ticket_medio": round(faturado / len(minhas)) if minhas else 0,
        }

    # ------------------------------------------------------------ histórico

    def listar_historico(self, ordem_id: int) -> list[EventoOS]:
        linhas = self.conexao.execute(
            "SELECT * FROM historico_os WHERE ordem_id=? ORDER BY id DESC", (ordem_id,)
        ).fetchall()
        return [
            EventoOS(
                id=linha["id"],
                ordem_id=linha["ordem_id"],
                de_status=Status(linha["de_status"]) if linha["de_status"] else None,
                para_status=Status(linha["para_status"]),
                em=_para_hora(linha["em"]),
                por=linha["por"],
                nota=linha["nota"],
            )
            for linha in linhas
        ]

    # ----------------------------------------------------------- pagamentos

    def registrar_pagamento(self, pagamento: Pagamento) -> int:
        """Grava o recebimento e o amarra ao caixa aberto.

        Sem essa amarração o fechamento não teria como saber o que passou pela
        gaveta naquele turno.
        """
        if pagamento.ordem_id is None and pagamento.venda_id is None:
            raise ValueError("O pagamento precisa pertencer a uma ordem ou a uma venda.")

        forma = self.obter_forma(pagamento.forma)
        if forma.a_prazo:
            # Crediário não é dinheiro que entrou: lançar como pagamento faria
            # a venda parecer quitada e inflaria o caixa do dia. O que fica é o
            # saldo em aberto, que a tela do financeiro cobra.
            raise ValueError(
                f"“{forma.rotulo}” é uma forma a prazo: não registre como recebida. "
                "Conclua a venda com o saldo em aberto e receba depois."
            )

        caixa = self.caixa_aberto()
        with self.conexao:
            cursor = self.conexao.execute(
                """INSERT INTO pagamentos (ordem_id, venda_id, caixa_id, valor, forma,
                   pago_em, observacao, parcelas) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    pagamento.ordem_id,
                    pagamento.venda_id,
                    pagamento.caixa_id or (caixa.id if caixa else None),
                    int(pagamento.valor),
                    forma.codigo,
                    _de_data(pagamento.pago_em or date.today()),
                    pagamento.observacao.strip(),
                    max(1, int(pagamento.parcelas)),
                ),
            )
            pagamento.id = int(cursor.lastrowid)
            return pagamento.id

    def remover_pagamento(self, pagamento_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM pagamentos WHERE id=?", (pagamento_id,))

    def listar_pagamentos(
        self,
        ordem_id: int | None = None,
        venda_id: int | None = None,
        de: date | None = None,
        ate: date | None = None,
        somente_ordens: bool = False,
    ) -> list[dict]:
        """Recebimentos de ordens **e** de vendas, na mesma lista.

        A origem vem em ``documento`` já pronta para a tela: "OS-00007" ou
        "V-00012". Quem só quer o lado da assistência passa ``somente_ordens``.
        """
        sql = """SELECT p.*, o.numero AS ordem_numero, v.numero AS venda_numero,
                        COALESCE(co.nome, cv.nome, '') AS cliente_nome
                   FROM pagamentos p
                   LEFT JOIN ordens o ON o.id = p.ordem_id
                   LEFT JOIN clientes co ON co.id = o.cliente_id
                   LEFT JOIN vendas v ON v.id = p.venda_id
                   LEFT JOIN clientes cv ON cv.id = v.cliente_id"""
        condicoes: list[str] = []
        parametros: list = []

        if ordem_id is not None:
            condicoes.append("p.ordem_id = ?")
            parametros.append(ordem_id)
        if venda_id is not None:
            condicoes.append("p.venda_id = ?")
            parametros.append(venda_id)
        if somente_ordens:
            condicoes.append("p.ordem_id IS NOT NULL")
        if de is not None:
            condicoes.append("p.pago_em >= ?")
            parametros.append(_de_data(de))
        if ate is not None:
            condicoes.append("p.pago_em <= ?")
            parametros.append(_de_data(ate))

        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY p.pago_em DESC, p.id DESC"

        return [
            {
                "id": linha["id"],
                "ordem_id": linha["ordem_id"],
                "ordem_numero": linha["ordem_numero"],
                "venda_id": linha["venda_id"],
                "venda_numero": linha["venda_numero"],
                "documento": (
                    f"OS-{linha['ordem_numero']:05d}"
                    if linha["ordem_numero"]
                    else f"V-{linha['venda_numero']:05d}"
                    if linha["venda_numero"]
                    else "—"
                ),
                "cliente_nome": linha["cliente_nome"] or "Consumidor",
                "valor": linha["valor"],
                "forma": self.obter_forma(linha["forma"]),
                "pago_em": _para_data(linha["pago_em"]),
                "observacao": linha["observacao"],
                "parcelas": linha["parcelas"],
            }
            for linha in self.conexao.execute(sql, parametros).fetchall()
        ]

    # --------------------------------------------------- painel e relatórios

    def indicadores(self) -> Indicadores:
        c = self.conexao
        marcador = ",".join("?" * len(_ABERTOS))
        sem_cobranca = ",".join("?" * len(_SEM_COBRANCA))
        hoje = date.today()
        inicio_mes = hoje.replace(day=1)

        abertas = c.execute(
            f"SELECT COUNT(*) FROM ordens WHERE status IN ({marcador})", _ABERTOS
        ).fetchone()[0]

        em_reparo = c.execute(
            "SELECT COUNT(*) FROM ordens WHERE status=?", (Status.EM_REPARO.value,)
        ).fetchone()[0]

        prontas = c.execute(
            "SELECT COUNT(*) FROM ordens WHERE status=?", (Status.PRONTO.value,)
        ).fetchone()[0]

        atrasadas = c.execute(
            f"""SELECT COUNT(*) FROM ordens
                WHERE status IN ({marcador}) AND previsao_em IS NOT NULL AND previsao_em < ?""",
            (*_ABERTOS, _de_data(hoje)),
        ).fetchone()[0]

        a_receber = c.execute(
            f"""SELECT COALESCE(SUM(saldo), 0) FROM (
                    SELECT MAX(0,
                        o.valor_servico
                        + COALESCE((SELECT SUM(quantidade * valor_unitario)
                                      FROM itens_os WHERE ordem_id = o.id), 0)
                        - o.desconto
                        - COALESCE((SELECT SUM(valor) FROM pagamentos WHERE ordem_id = o.id), 0)
                    ) AS saldo
                    FROM ordens o
                    WHERE o.status NOT IN ({sem_cobranca})
                )""",
            _SEM_COBRANCA,
        ).fetchone()[0]

        # O que o balcão fiou também é dinheiro a receber.
        a_receber = int(a_receber) + sum(v.saldo for v in self.vendas_com_saldo())

        recebido_mes = c.execute(
            "SELECT COALESCE(SUM(valor), 0) FROM pagamentos WHERE pago_em >= ?",
            (_de_data(inicio_mes),),
        ).fetchone()[0]

        # Serviço não tem saldo: cobrá-lo no alerta de reposição seria ruído.
        repor = c.execute(
            "SELECT COUNT(*) FROM produtos WHERE tipo <> 'SERVICO' AND ativo = 1 "
            "AND quantidade <= estoque_minimo"
        ).fetchone()[0]

        clientes = c.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]

        vendas_hoje = c.execute(
            "SELECT COUNT(*) FROM vendas WHERE status='CONCLUIDA' AND date(concluida_em)=?",
            (_de_data(hoje),),
        ).fetchone()[0]

        faturamento_vendas_hoje = c.execute(
            """SELECT COALESCE(SUM(valor),0) FROM pagamentos
                WHERE venda_id IS NOT NULL AND pago_em = ?""",
            (_de_data(hoje),),
        ).fetchone()[0]

        contas_vencidas = c.execute(
            "SELECT COUNT(*) FROM contas_a_pagar WHERE pago_em IS NULL AND vencimento < ?",
            (_de_data(hoje),),
        ).fetchone()[0]

        caixa = self.caixa_aberto()
        saldo_do_caixa = self.resumo_do_caixa(caixa.id)["esperado"] if caixa else 0

        return Indicadores(
            abertas=int(abertas),
            em_reparo=int(em_reparo),
            prontas=int(prontas),
            atrasadas=int(atrasadas),
            a_receber=int(a_receber),
            recebido_mes=int(recebido_mes),
            produtos_para_repor=int(repor),
            clientes=int(clientes),
            vendas_hoje=int(vendas_hoje),
            faturamento_vendas_hoje=int(faturamento_vendas_hoje),
            caixa_aberto=caixa is not None,
            saldo_do_caixa=int(saldo_do_caixa),
            contas_vencidas=int(contas_vencidas),
        )

    # -------------------------------------------------- relatórios da loja

    def produtos_mais_vendidos(self, de: date, ate: date, limite: int = 0) -> list[dict]:
        """Curva de giro: o que sai, quanto rende e quanto sobra em cada item.

        Só vendas concluídas entram — carrinho aberto ainda não é faturamento.
        """
        sql = """SELECT i.produto_id,
                        COALESCE(p.nome, i.descricao) AS nome,
                        COALESCE(p.categoria, '') AS categoria,
                        COALESCE(p.tipo, 'PECA') AS tipo,
                        SUM(i.quantidade) AS unidades,
                        SUM(i.quantidade * i.valor_unitario - i.desconto) AS faturado,
                        SUM(i.quantidade * i.custo_unitario) AS custo
                   FROM itens_venda i
                   JOIN vendas v ON v.id = i.venda_id
                   LEFT JOIN produtos p ON p.id = i.produto_id
                  WHERE v.status = 'CONCLUIDA' AND date(v.concluida_em) BETWEEN ? AND ?
                  GROUP BY COALESCE(i.produto_id, i.descricao)
                  ORDER BY faturado DESC"""
        if limite:
            sql += f" LIMIT {int(limite)}"

        linhas = self.conexao.execute(sql, (de.isoformat(), ate.isoformat())).fetchall()
        return [
            {
                "produto_id": linha["produto_id"],
                "nome": linha["nome"],
                "categoria": linha["categoria"] or "Sem categoria",
                "tipo": TipoProduto(linha["tipo"]),
                "unidades": int(linha["unidades"]),
                "faturado": int(linha["faturado"]),
                "custo": int(linha["custo"]),
                "lucro": int(linha["faturado"]) - int(linha["custo"]),
            }
            for linha in linhas
        ]

    def desempenho_por_vendedor(self, de: date, ate: date) -> list[dict]:
        """Quanto cada vendedor fez no período e quanto isso vira de comissão.

        O percentual de cada um vem das preferências da loja; quem não tem
        percentual cadastrado aparece com comissão zero, e não some da lista.
        """
        percentuais = self.percentuais_de_comissao()

        vendas = self.listar_vendas(de=de, ate=ate, status=StatusVenda.CONCLUIDA)

        nomes = {v.vendedor.strip() for v in vendas if v.vendedor.strip()}
        nomes.update(percentuais)
        if any(not v.vendedor.strip() for v in vendas):
            nomes.add("")

        relatorio: list[dict] = []
        for nome in sorted(nomes, key=lambda n: (n == "", n.lower())):
            minhas = [v for v in vendas if v.vendedor.strip() == nome]
            faturado = sum(v.total for v in minhas)
            custo = sum(v.custo for v in minhas)
            percentual = percentuais.get(nome, 0.0)

            relatorio.append(
                {
                    "vendedor": nome or SEM_VENDEDOR,
                    "vendas": len(minhas),
                    "faturado": faturado,
                    "custo": custo,
                    "lucro": faturado - custo,
                    "ticket_medio": round(faturado / len(minhas)) if minhas else 0,
                    "itens": sum(v.quantidade_de_itens for v in minhas),
                    "percentual": percentual,
                    "comissao": round(faturado * percentual / 100),
                }
            )

        return relatorio

    def percentuais_de_comissao(self) -> dict[str, float]:
        """Percentual de comissão por vendedor, como está nas preferências."""
        import json

        try:
            guardado = json.loads(self.ler_config("comissoes", "{}"))
        except (ValueError, TypeError):
            return {}
        return {str(k): float(v) for k, v in guardado.items()} if isinstance(guardado, dict) else {}

    def resumo_de_vendas(self, de: date, ate: date) -> dict:
        """Os números do balcão no período, em uma passada só."""
        vendas = self.listar_vendas(de=de, ate=ate, status=StatusVenda.CONCLUIDA)
        faturado = sum(v.total for v in vendas)
        custo = sum(v.custo for v in vendas)

        por_forma: dict[FormaPagamento, int] = {}
        for linha in self.conexao.execute(
            """SELECT p.forma, COALESCE(SUM(p.valor),0) AS total FROM pagamentos p
                WHERE p.venda_id IS NOT NULL AND p.pago_em BETWEEN ? AND ?
                GROUP BY p.forma""",
            (de.isoformat(), ate.isoformat()),
        ):
            por_forma[self.obter_forma(linha["forma"])] = int(linha["total"])

        return {
            "vendas": len(vendas),
            "faturado": faturado,
            "custo": custo,
            "lucro": faturado - custo,
            "ticket_medio": round(faturado / len(vendas)) if vendas else 0,
            "itens": sum(v.quantidade_de_itens for v in vendas),
            "por_forma": por_forma,
            "canceladas": len(self.listar_vendas(de=de, ate=ate, status=StatusVenda.CANCELADA)),
        }

    def valor_do_estoque(self) -> dict:
        """Quanto dinheiro está parado na prateleira, a custo e a preço de venda."""
        linha = self.conexao.execute(
            """SELECT COALESCE(SUM(quantidade * custo),0) AS custo,
                      COALESCE(SUM(quantidade * preco),0) AS venda,
                      COALESCE(SUM(quantidade),0) AS unidades,
                      COUNT(*) AS itens
                 FROM produtos WHERE ativo = 1 AND tipo <> 'SERVICO'"""
        ).fetchone()
        return {
            "custo": int(linha["custo"]),
            "venda": int(linha["venda"]),
            "unidades": int(linha["unidades"]),
            "itens": int(linha["itens"]),
            "lucro_potencial": int(linha["venda"]) - int(linha["custo"]),
        }

    def vendas_com_saldo(self) -> list[Venda]:
        """Vendas concluídas que o cliente ainda não pagou por inteiro.

        É o crediário do balcão: a venda saiu, o produto foi levado, e o que
        falta receber precisa aparecer em algum lugar — senão vira prejuízo
        silencioso.
        """
        pendentes = [v for v in self.listar_vendas(status=StatusVenda.CONCLUIDA) if v.saldo > 0]
        return sorted(pendentes, key=lambda v: v.saldo, reverse=True)

    def total_a_receber(self) -> int:
        """Tudo que a loja tem para receber: das ordens e do balcão."""
        das_ordens = sum(o.saldo for o in self.ordens_com_saldo())
        das_vendas = sum(v.saldo for v in self.vendas_com_saldo())
        return das_ordens + das_vendas

    def ordens_com_saldo(self) -> list[OrdemServico]:
        """Ordens que ainda têm valor a receber, da maior dívida para a menor."""
        pendentes = [
            o for o in self.listar_ordens() if o.status not in STATUS_SEM_COBRANCA and o.saldo > 0
        ]
        return sorted(pendentes, key=lambda o: o.saldo, reverse=True)

    def recebimentos_por_forma(self, de: date, ate: date) -> list[tuple[FormaPagamento, int]]:
        """Quanto entrou por forma no período, da maior para a menor."""
        linhas = self.conexao.execute(
            """SELECT forma, COALESCE(SUM(valor), 0) AS total FROM pagamentos
                WHERE pago_em BETWEEN ? AND ? GROUP BY forma ORDER BY total DESC""",
            (_de_data(de), _de_data(ate)),
        ).fetchall()
        return [(self.obter_forma(linha["forma"]), int(linha["total"])) for linha in linhas]

    def resumo_periodo(self, de: date, ate: date) -> dict[str, int]:
        """Recebido, faturado nas ordens entregues e custo das peças usadas."""
        c = self.conexao
        recebido = c.execute(
            "SELECT COALESCE(SUM(valor), 0) FROM pagamentos WHERE pago_em BETWEEN ? AND ?",
            (_de_data(de), _de_data(ate)),
        ).fetchone()[0]

        entregues = c.execute(
            """SELECT o.id, o.valor_servico, o.desconto,
                      COALESCE((SELECT SUM(quantidade * valor_unitario)
                                  FROM itens_os WHERE ordem_id = o.id), 0) AS produtos,
                      COALESCE((SELECT SUM(i.quantidade * p.custo)
                                  FROM itens_os i JOIN produtos p ON p.id = i.produto_id
                                 WHERE i.ordem_id = o.id), 0) AS custo
               FROM ordens o
               WHERE o.status = ? AND o.entregue_em BETWEEN ? AND ?""",
            (Status.ENTREGUE.value, _de_data(de), _de_data(ate)),
        ).fetchall()

        faturado = sum(
            max(0, linha["valor_servico"] + linha["produtos"] - linha["desconto"])
            for linha in entregues
        )
        custo = sum(linha["custo"] for linha in entregues)

        return {
            "recebido": int(recebido),
            "faturado": int(faturado),
            "custo_produtos": int(custo),
            "lucro": int(faturado - custo),
            "ordens_entregues": len(entregues),
        }

    # ------------------------------------------------ formas de recebimento

    def listar_formas(self, apenas_ativas: bool = False) -> list[FormaPagamento]:
        sql = "SELECT * FROM formas_pagamento"
        if apenas_ativas:
            sql += " WHERE ativo = 1"
        sql += " ORDER BY posicao, nome COLLATE NOCASE"
        return [self._monta_forma(linha) for linha in self.conexao.execute(sql)]

    def obter_forma(self, codigo: str) -> FormaPagamento:
        """A forma cadastrada, ou uma marcação de "apagada" com o mesmo código.

        Nunca devolve ``None``: um pagamento antigo cuja forma foi excluída
        precisa continuar aparecendo no histórico, e não sumir do relatório.
        """
        linha = self.conexao.execute(
            "SELECT * FROM formas_pagamento WHERE codigo=?", (codigo,)
        ).fetchone()
        return self._monta_forma(linha) if linha else forma_desconhecida(codigo)

    def forma_padrao(self) -> FormaPagamento:
        """A primeira forma ativa — a que o balcão sugere."""
        ativas = self.listar_formas(apenas_ativas=True)
        return ativas[0] if ativas else forma_desconhecida("DINHEIRO")

    def salvar_forma(self, forma: FormaPagamento, codigo_antigo: str = "") -> str:
        codigo = (forma.codigo or _codigo_de(forma.nome)).strip().upper()
        if not codigo:
            raise ValueError("A forma precisa de um nome.")

        with self.conexao:
            if codigo_antigo and codigo_antigo != codigo:
                # Renomear o código levaria o histórico junto; mais simples e
                # mais seguro é manter o código e trocar só o nome.
                raise ValueError("O código de uma forma já usada não pode mudar.")

            self.conexao.execute(
                """INSERT INTO formas_pagamento
                   (codigo, nome, em_especie, taxa, prazo_dias, parcelavel, a_prazo, ativo,
                    posicao)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(codigo) DO UPDATE SET
                     nome=excluded.nome, em_especie=excluded.em_especie, taxa=excluded.taxa,
                     prazo_dias=excluded.prazo_dias, parcelavel=excluded.parcelavel,
                     a_prazo=excluded.a_prazo, ativo=excluded.ativo, posicao=excluded.posicao""",
                (
                    codigo,
                    forma.nome.strip() or codigo,
                    int(forma.em_especie),
                    float(forma.taxa),
                    int(forma.prazo_dias),
                    int(forma.parcelavel),
                    int(forma.a_prazo),
                    int(forma.ativo),
                    int(forma.posicao),
                ),
            )
        return codigo

    def forma_foi_usada(self, codigo: str) -> int:
        """Quantos lançamentos apontam para esta forma."""
        pagamentos = self.conexao.execute(
            "SELECT COUNT(*) FROM pagamentos WHERE forma=?", (codigo,)
        ).fetchone()[0]
        contas = self.conexao.execute(
            "SELECT COUNT(*) FROM contas_a_pagar WHERE forma=?", (codigo,)
        ).fetchone()[0]
        return int(pagamentos) + int(contas)

    def remover_forma(self, codigo: str) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM formas_pagamento WHERE codigo=?", (codigo,))

    @staticmethod
    def _monta_forma(linha: sqlite3.Row) -> FormaPagamento:
        return FormaPagamento(
            codigo=linha["codigo"],
            nome=linha["nome"],
            em_especie=bool(linha["em_especie"]),
            taxa=float(linha["taxa"]),
            prazo_dias=linha["prazo_dias"],
            parcelavel=bool(linha["parcelavel"]),
            a_prazo=bool(linha["a_prazo"]),
            ativo=bool(linha["ativo"]),
            posicao=linha["posicao"],
        )

    # ------------------------------------------------------------ orçamentos

    def proximo_numero_de_orcamento(self) -> int:
        atual = self.conexao.execute("SELECT COALESCE(MAX(numero), 0) FROM orcamentos").fetchone()[
            0
        ]
        return int(atual) + 1

    def criar_orcamento(self, orcamento: Orcamento) -> int:
        """Abre a proposta. Nada sai do estoque: orçamento não é compromisso."""
        with self.conexao:
            numero = orcamento.numero or self.proximo_numero_de_orcamento()
            cursor = self.conexao.execute(
                """INSERT INTO orcamentos (numero, cliente_id, aparelho_id, vendedor, status,
                   desconto, validade_ate, prazo_entrega, observacao)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    numero,
                    orcamento.cliente_id,
                    orcamento.aparelho_id,
                    orcamento.vendedor.strip(),
                    orcamento.status.value,
                    max(0, int(orcamento.desconto)),
                    _de_data(orcamento.validade_ate),
                    orcamento.prazo_entrega.strip(),
                    orcamento.observacao.strip(),
                ),
            )
            orcamento.id = int(cursor.lastrowid)
            orcamento.numero = numero

        for item in orcamento.itens:
            item.orcamento_id = orcamento.id
            self.adicionar_item_de_orcamento(item)

        return orcamento.id

    def salvar_orcamento(self, orcamento: Orcamento) -> None:
        """Grava o cabeçalho. As linhas têm métodos próprios."""
        with self.conexao:
            self.conexao.execute(
                """UPDATE orcamentos SET cliente_id=?, aparelho_id=?, vendedor=?, desconto=?,
                   validade_ate=?, prazo_entrega=?, observacao=? WHERE id=?""",
                (
                    orcamento.cliente_id,
                    orcamento.aparelho_id,
                    orcamento.vendedor.strip(),
                    max(0, int(orcamento.desconto)),
                    _de_data(orcamento.validade_ate),
                    orcamento.prazo_entrega.strip(),
                    orcamento.observacao.strip(),
                    orcamento.id,
                ),
            )

    def adicionar_item_de_orcamento(self, item: ItemOrcamento) -> int:
        """Acrescenta uma linha — e nada mais.

        Diferente do balcão, aqui não há baixa de estoque: a proposta pode ser
        recusada, e peça reservada por orçamento que não fechou é peça parada.
        """
        if item.produto_id and item.tipo is TipoItemOrcamento.PRODUTO:
            produto = self.obter_produto(item.produto_id)
            if produto is not None:
                item.descricao = item.descricao or produto.nome
                if not item.valor_unitario:
                    item.valor_unitario = produto.preco
                item.custo_unitario = item.custo_unitario or produto.custo

        with self.conexao:
            posicao = (
                item.posicao
                or self.conexao.execute(
                    """SELECT COALESCE(MAX(posicao), 0) + 1 FROM itens_orcamento
                       WHERE orcamento_id=?""",
                    (item.orcamento_id,),
                ).fetchone()[0]
            )

            cursor = self.conexao.execute(
                """INSERT INTO itens_orcamento (orcamento_id, tipo, produto_id, descricao,
                   quantidade, valor_unitario, desconto, custo_unitario, posicao)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    item.orcamento_id,
                    item.tipo.value,
                    item.produto_id,
                    item.descricao.strip(),
                    max(1, int(item.quantidade)),
                    int(item.valor_unitario),
                    max(0, int(item.desconto)),
                    int(item.custo_unitario),
                    int(posicao),
                ),
            )
            item.id = int(cursor.lastrowid)
            item.posicao = int(posicao)

        return item.id

    def remover_item_de_orcamento(self, item_id: int) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM itens_orcamento WHERE id=?", (item_id,))

    def listar_itens_de_orcamento(self, orcamento_id: int) -> list[ItemOrcamento]:
        linhas = self.conexao.execute(
            "SELECT * FROM itens_orcamento WHERE orcamento_id=? ORDER BY posicao, id",
            (orcamento_id,),
        ).fetchall()
        return [
            ItemOrcamento(
                id=linha["id"],
                orcamento_id=linha["orcamento_id"],
                tipo=TipoItemOrcamento(linha["tipo"]),
                produto_id=linha["produto_id"],
                descricao=linha["descricao"],
                quantidade=linha["quantidade"],
                valor_unitario=linha["valor_unitario"],
                desconto=linha["desconto"],
                custo_unitario=linha["custo_unitario"],
                posicao=linha["posicao"],
            )
            for linha in linhas
        ]

    def obter_orcamento(self, orcamento_id: int) -> Orcamento | None:
        linha = self.conexao.execute(
            """SELECT o.*, c.nome AS cliente_nome, a.marca AS marca, a.modelo AS modelo
               FROM orcamentos o
               LEFT JOIN clientes c ON c.id = o.cliente_id
               LEFT JOIN aparelhos a ON a.id = o.aparelho_id
               WHERE o.id = ?""",
            (orcamento_id,),
        ).fetchone()
        if linha is None:
            return None

        orcamento = self._monta_orcamento(linha)
        orcamento.itens = self.listar_itens_de_orcamento(orcamento_id)
        return orcamento

    def listar_orcamentos(
        self,
        busca: str = "",
        status: StatusOrcamento | None = None,
        apenas_vencidos: bool = False,
        de: date | None = None,
        ate: date | None = None,
    ) -> list[Orcamento]:
        """A lista da tela. Os totais vêm somados do banco, não item a item."""
        sql = """SELECT o.*, c.nome AS cliente_nome, a.marca AS marca, a.modelo AS modelo,
                        (SELECT COALESCE(SUM(quantidade * valor_unitario - desconto), 0)
                           FROM itens_orcamento
                          WHERE orcamento_id = o.id AND tipo = 'PRODUTO') AS total_produtos,
                        (SELECT COALESCE(SUM(quantidade * valor_unitario - desconto), 0)
                           FROM itens_orcamento
                          WHERE orcamento_id = o.id AND tipo = 'SERVICO') AS total_servicos
                   FROM orcamentos o
                   LEFT JOIN clientes c ON c.id = o.cliente_id
                   LEFT JOIN aparelhos a ON a.id = o.aparelho_id
                  WHERE 1=1"""
        parametros: list[object] = []

        if status is not None:
            sql += " AND o.status = ?"
            parametros.append(status.value)

        if apenas_vencidos:
            sql += " AND o.status IN ('ABERTO','ENVIADO') AND o.validade_ate < ?"
            parametros.append(_de_data(date.today()))

        if de:
            sql += " AND date(o.criado_em) >= ?"
            parametros.append(_de_data(de))
        if ate:
            sql += " AND date(o.criado_em) <= ?"
            parametros.append(_de_data(ate))

        alvo = normalizar(busca)
        if alvo:
            sql += """ AND (o.numero = ?
                        OR LOWER(COALESCE(c.nome, '')) LIKE ?
                        OR LOWER(COALESCE(a.modelo, '')) LIKE ?
                        OR LOWER(o.observacao) LIKE ?)"""
            numero = int(alvo) if alvo.isdigit() else -1
            curinga = f"%{alvo}%"
            parametros += [numero, curinga, curinga, curinga]

        sql += " ORDER BY o.numero DESC"

        return [
            self._monta_orcamento(linha)
            for linha in self.conexao.execute(sql, parametros).fetchall()
        ]

    def remover_orcamento(self, orcamento_id: int) -> None:
        """Some com a proposta e suas linhas. Aprovado não some."""
        linha = self.conexao.execute(
            "SELECT status FROM orcamentos WHERE id=?", (orcamento_id,)
        ).fetchone()
        if linha is None:
            return
        if StatusOrcamento(linha["status"]) is StatusOrcamento.APROVADO:
            raise ValueError(
                "Este orçamento já virou documento: apagá-lo deixaria a venda "
                "ou a ordem sem a proposta que a originou."
            )

        with self.conexao:
            self.conexao.execute("DELETE FROM orcamentos WHERE id=?", (orcamento_id,))

    def mudar_status_do_orcamento(self, orcamento_id: int, novo: StatusOrcamento) -> None:
        """Entregue ao cliente, recusado, ou de volta à elaboração."""
        if novo is StatusOrcamento.APROVADO:
            raise ValueError("A aprovação passa por aprovar_orcamento: ela gera o documento.")

        respondido = novo is StatusOrcamento.RECUSADO
        with self.conexao:
            self.conexao.execute(
                """UPDATE orcamentos SET status=?,
                   respondido_em=CASE WHEN ? THEN datetime('now','localtime') ELSE NULL END
                   WHERE id=? AND status <> 'APROVADO'""",
                (novo.value, respondido, orcamento_id),
            )

    def duplicar_orcamento(self, orcamento_id: int) -> int:
        """Cria uma nova proposta a partir desta — o caso da revisão de preço."""
        original = self.obter_orcamento(orcamento_id)
        if original is None:
            raise ValueError("Orçamento não encontrado.")

        copia = Orcamento(
            cliente_id=original.cliente_id,
            aparelho_id=original.aparelho_id,
            vendedor=original.vendedor,
            desconto=original.desconto,
            validade_ate=original.validade_ate,
            prazo_entrega=original.prazo_entrega,
            observacao=original.observacao,
            itens=[
                ItemOrcamento(
                    tipo=item.tipo,
                    produto_id=item.produto_id,
                    descricao=item.descricao,
                    quantidade=item.quantidade,
                    valor_unitario=item.valor_unitario,
                    desconto=item.desconto,
                    custo_unitario=item.custo_unitario,
                    posicao=item.posicao,
                )
                for item in original.itens
            ],
        )
        return self.criar_orcamento(copia)

    def destinos_do_orcamento(self, orcamento: Orcamento) -> list[str]:
        """Em que documento esta proposta pode virar, do mais provável ao menos.

        Quem abre a porta da bancada é o **aparelho**: sem ele a ordem de
        serviço não teria o que consertar, e o serviço é vendido no balcão como
        qualquer item — é o caso da película colocada na hora.

        Havendo aparelho, os dois caminhos servem; o serviço só decide qual
        vem primeiro na pergunta. Uma proposta de peça para um aparelho que já
        está na loja continua podendo virar ordem.
        """
        if not (orcamento.aparelho_id and orcamento.cliente_id):
            return ["VENDA"]
        return ["ORDEM", "VENDA"] if orcamento.tem_servico else ["VENDA", "ORDEM"]

    def aprovar_orcamento(self, orcamento_id: int, destino: str = "", tecnico: str = "") -> dict:
        """O cliente disse sim: a proposta vira venda ou ordem de serviço.

        A partir daqui o orçamento não manda mais em nada — ele guarda o que
        foi combinado, e o documento gerado é que move estoque e dinheiro.
        """
        orcamento = self.obter_orcamento(orcamento_id)
        if orcamento is None:
            raise ValueError("Orçamento não encontrado.")
        if orcamento.status is StatusOrcamento.APROVADO:
            raise ValueError(
                f"{orcamento.identificacao} já foi aprovado e virou {orcamento.virou}."
            )
        if not orcamento.itens:
            raise ValueError("Um orçamento sem nenhuma linha não tem o que aprovar.")

        possiveis = self.destinos_do_orcamento(orcamento)
        escolhido = destino or possiveis[0]
        if escolhido not in possiveis:
            raise ValueError(
                "Para virar ordem de serviço o orçamento precisa de cliente e "
                "aparelho — é o que a bancada recebe."
            )

        if escolhido == "ORDEM":
            gerado = self._orcamento_vira_ordem(orcamento, tecnico)
            coluna = "ordem_id"
        else:
            gerado = self._orcamento_vira_venda(orcamento)
            coluna = "venda_id"

        with self.conexao:
            self.conexao.execute(
                f"""UPDATE orcamentos SET status='APROVADO',
                    respondido_em=datetime('now','localtime'), {coluna}=?
                    WHERE id=?""",
                (gerado, orcamento_id),
            )

        return {"destino": escolhido, "id": gerado}

    def _orcamento_vira_ordem(self, orcamento: Orcamento, tecnico: str) -> int:
        """Serviço vira mão de obra da ordem; produto vira peça usada nela."""
        servicos = [i for i in orcamento.itens if i.tipo is TipoItemOrcamento.SERVICO]
        defeito = orcamento.observacao.strip() or "; ".join(i.descricao for i in servicos)

        ordem_id = self.criar_ordem(
            OrdemServico(
                cliente_id=orcamento.cliente_id,
                aparelho_id=orcamento.aparelho_id,
                defeito=defeito,
                solucao="; ".join(i.descricao for i in servicos),
                status=Status.APROVADO,
                tecnico=tecnico.strip(),
                valor_servico=orcamento.total_servicos,
                desconto=orcamento.desconto,
                observacoes=f"Aprovado do {orcamento.identificacao}.",
            )
        )

        for item in orcamento.itens:
            if item.tipo is TipoItemOrcamento.PRODUTO:
                self.adicionar_item(
                    ItemOS(
                        ordem_id=ordem_id,
                        produto_id=item.produto_id,
                        descricao=item.descricao,
                        quantidade=item.quantidade,
                        valor_unitario=item.valor_unitario,
                    )
                )

        return ordem_id

    def _orcamento_vira_venda(self, orcamento: Orcamento) -> int:
        """Vira carrinho aberto no balcão: quem recebe é o operador, como sempre."""
        venda_id = self.abrir_venda(orcamento.vendedor, orcamento.cliente_id)

        for item in orcamento.itens:
            self.adicionar_item_de_venda(
                ItemVenda(
                    venda_id=venda_id,
                    produto_id=item.produto_id if item.tipo is TipoItemOrcamento.PRODUTO else None,
                    descricao=item.descricao,
                    quantidade=item.quantidade,
                    valor_unitario=item.valor_unitario,
                    desconto=item.desconto,
                    custo_unitario=item.custo_unitario,
                )
            )

        venda = self.obter_venda(venda_id)
        venda.desconto = orcamento.desconto
        venda.observacao = f"Aprovado do {orcamento.identificacao}."
        self.salvar_venda(venda)
        return venda_id

    def resumo_de_orcamentos(self, de: date | None = None, ate: date | None = None) -> dict:
        """Quanto está esperando resposta e quanto virou documento.

        A taxa de conversão é o número que diz se o preço está espantando o
        cliente — e é a razão de guardar o orçamento recusado.
        """
        orcamentos = self.listar_orcamentos(de=de, ate=ate)

        esperando = [o for o in orcamentos if o.status.esperando and not o.expirado]
        vencidos = [o for o in orcamentos if o.expirado]
        aprovados = [o for o in orcamentos if o.status is StatusOrcamento.APROVADO]
        recusados = [o for o in orcamentos if o.status is StatusOrcamento.RECUSADO]

        respondidos = len(aprovados) + len(recusados)
        return {
            "total": len(orcamentos),
            "esperando": len(esperando),
            "valor_esperando": sum(o.total for o in esperando),
            "vencidos": len(vencidos),
            "valor_vencido": sum(o.total for o in vencidos),
            "aprovados": len(aprovados),
            "valor_aprovado": sum(o.total for o in aprovados),
            "recusados": len(recusados),
            "conversao": (len(aprovados) / respondidos * 100) if respondidos else 0.0,
        }

    @staticmethod
    def _monta_orcamento(linha: sqlite3.Row) -> Orcamento:
        chaves = linha.keys()
        aparelho = " ".join(
            filter(None, [linha["marca"] if "marca" in chaves else "", linha["modelo"] or ""])
        )
        return Orcamento(
            id=linha["id"],
            numero=linha["numero"],
            cliente_id=linha["cliente_id"],
            aparelho_id=linha["aparelho_id"],
            vendedor=linha["vendedor"],
            status=StatusOrcamento(linha["status"]),
            desconto=linha["desconto"],
            validade_ate=_para_data(linha["validade_ate"]),
            prazo_entrega=linha["prazo_entrega"],
            observacao=linha["observacao"],
            criado_em=_para_hora(linha["criado_em"]),
            respondido_em=_para_hora(linha["respondido_em"]) if linha["respondido_em"] else None,
            venda_id=linha["venda_id"],
            ordem_id=linha["ordem_id"],
            cliente_nome=(linha["cliente_nome"] or "") if "cliente_nome" in chaves else "",
            aparelho_descricao=aparelho.strip(),
            total_produtos_listagem=linha["total_produtos"] if "total_produtos" in chaves else 0,
            total_servicos_listagem=linha["total_servicos"] if "total_servicos" in chaves else 0,
        )

    # ------------------------------------------------------------- contratos

    def listar_modelos_de_contrato(self, tipo: TipoContrato | None = None) -> list[ModeloContrato]:
        sql = "SELECT * FROM modelos_contrato"
        parametros: list[object] = []
        if tipo is not None:
            sql += " WHERE tipo = ?"
            parametros.append(tipo.value)
        sql += " ORDER BY tipo, padrao DESC, nome COLLATE NOCASE"

        return [
            ModeloContrato(
                id=linha["id"],
                tipo=TipoContrato(linha["tipo"]),
                nome=linha["nome"],
                corpo=linha["corpo"],
                padrao=bool(linha["padrao"]),
            )
            for linha in self.conexao.execute(sql, parametros).fetchall()
        ]

    def obter_modelo_de_contrato(self, modelo_id: int) -> ModeloContrato | None:
        linha = self.conexao.execute(
            "SELECT * FROM modelos_contrato WHERE id=?", (modelo_id,)
        ).fetchone()
        if linha is None:
            return None
        return ModeloContrato(
            id=linha["id"],
            tipo=TipoContrato(linha["tipo"]),
            nome=linha["nome"],
            corpo=linha["corpo"],
            padrao=bool(linha["padrao"]),
        )

    def modelo_padrao(self, tipo: TipoContrato) -> ModeloContrato | None:
        """O modelo oferecido primeiro para este tipo."""
        modelos = self.listar_modelos_de_contrato(tipo)
        return modelos[0] if modelos else None

    def salvar_modelo_de_contrato(self, modelo: ModeloContrato) -> int:
        """Grava o texto. Marcar como padrão tira o padrão do irmão anterior."""
        with self.conexao:
            if modelo.id:
                self.conexao.execute(
                    "UPDATE modelos_contrato SET tipo=?, nome=?, corpo=?, padrao=? WHERE id=?",
                    (
                        modelo.tipo.value,
                        modelo.nome.strip(),
                        modelo.corpo,
                        int(modelo.padrao),
                        modelo.id,
                    ),
                )
            else:
                cursor = self.conexao.execute(
                    "INSERT INTO modelos_contrato (tipo, nome, corpo, padrao) VALUES (?,?,?,?)",
                    (
                        modelo.tipo.value,
                        modelo.nome.strip(),
                        modelo.corpo,
                        int(modelo.padrao),
                    ),
                )
                modelo.id = int(cursor.lastrowid)

            if modelo.padrao:
                self.conexao.execute(
                    "UPDATE modelos_contrato SET padrao=0 WHERE tipo=? AND id<>?",
                    (modelo.tipo.value, modelo.id),
                )

        return modelo.id

    def remover_modelo_de_contrato(self, modelo_id: int) -> None:
        """Apaga o modelo. Os contratos já gerados não sentem: o texto é deles."""
        with self.conexao:
            self.conexao.execute("DELETE FROM modelos_contrato WHERE id=?", (modelo_id,))

    def proximo_numero_de_contrato(self) -> int:
        atual = self.conexao.execute("SELECT COALESCE(MAX(numero), 0) FROM contratos").fetchone()[0]
        return int(atual) + 1

    def criar_contrato(self, contrato: Contrato) -> int:
        with self.conexao:
            numero = contrato.numero or self.proximo_numero_de_contrato()
            cursor = self.conexao.execute(
                """INSERT INTO contratos (numero, tipo, modelo_id, cliente_id, aparelho_id,
                   ordem_id, venda_id, titulo, corpo, valor, entrada, parcelas,
                   primeiro_vencimento, inicio, fim, observacao, assinado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    numero,
                    contrato.tipo.value,
                    contrato.modelo_id,
                    contrato.cliente_id,
                    contrato.aparelho_id,
                    contrato.ordem_id,
                    contrato.venda_id,
                    contrato.titulo.strip(),
                    contrato.corpo,
                    int(contrato.valor),
                    int(contrato.entrada),
                    max(0, int(contrato.parcelas)),
                    _de_data(contrato.primeiro_vencimento),
                    _de_data(contrato.inicio),
                    _de_data(contrato.fim),
                    contrato.observacao.strip(),
                    _de_data(contrato.assinado_em),
                ),
            )
            contrato.id = int(cursor.lastrowid)
            contrato.numero = numero

        return contrato.id

    def salvar_contrato(self, contrato: Contrato) -> None:
        with self.conexao:
            self.conexao.execute(
                """UPDATE contratos SET cliente_id=?, aparelho_id=?, ordem_id=?, venda_id=?,
                   titulo=?, corpo=?, valor=?, entrada=?, parcelas=?, primeiro_vencimento=?,
                   inicio=?, fim=?, observacao=? WHERE id=?""",
                (
                    contrato.cliente_id,
                    contrato.aparelho_id,
                    contrato.ordem_id,
                    contrato.venda_id,
                    contrato.titulo.strip(),
                    contrato.corpo,
                    int(contrato.valor),
                    int(contrato.entrada),
                    max(0, int(contrato.parcelas)),
                    _de_data(contrato.primeiro_vencimento),
                    _de_data(contrato.inicio),
                    _de_data(contrato.fim),
                    contrato.observacao.strip(),
                    contrato.id,
                ),
            )

    def assinar_contrato(self, contrato_id: int, quando: date | None = None) -> None:
        """Registra a assinatura. Sem data, some a marca — é o desfazer."""
        with self.conexao:
            self.conexao.execute(
                "UPDATE contratos SET assinado_em=? WHERE id=?",
                (_de_data(quando), contrato_id),
            )

    def remover_contrato(self, contrato_id: int) -> None:
        """Apaga o documento. Assinado não se apaga: guarda o que foi acordado."""
        linha = self.conexao.execute(
            "SELECT assinado_em FROM contratos WHERE id=?", (contrato_id,)
        ).fetchone()
        if linha is None:
            return
        if linha["assinado_em"]:
            raise ValueError(
                "Este contrato já foi assinado. Apagar um documento assinado "
                "deixaria o atendimento sem o que foi acordado — se ele foi "
                "cancelado, tire a assinatura antes."
            )

        with self.conexao:
            self.conexao.execute("DELETE FROM contratos WHERE id=?", (contrato_id,))

    def obter_contrato(self, contrato_id: int) -> Contrato | None:
        linha = self.conexao.execute(
            """SELECT c.*, cl.nome AS cliente_nome, a.marca AS marca, a.modelo AS modelo
               FROM contratos c
               LEFT JOIN clientes cl ON cl.id = c.cliente_id
               LEFT JOIN aparelhos a ON a.id = c.aparelho_id
               WHERE c.id = ?""",
            (contrato_id,),
        ).fetchone()
        return self._monta_contrato(linha) if linha else None

    def listar_contratos(
        self,
        busca: str = "",
        tipo: TipoContrato | None = None,
        apenas_sem_assinatura: bool = False,
        apenas_vigentes: bool = False,
        cliente_id: int | None = None,
    ) -> list[Contrato]:
        sql = """SELECT c.*, cl.nome AS cliente_nome, a.marca AS marca, a.modelo AS modelo
                   FROM contratos c
                   LEFT JOIN clientes cl ON cl.id = c.cliente_id
                   LEFT JOIN aparelhos a ON a.id = c.aparelho_id
                  WHERE 1=1"""
        parametros: list[object] = []

        if tipo is not None:
            sql += " AND c.tipo = ?"
            parametros.append(tipo.value)
        if apenas_sem_assinatura:
            sql += " AND c.assinado_em IS NULL"
        if apenas_vigentes:
            sql += " AND c.fim IS NOT NULL AND c.fim >= ?"
            parametros.append(_de_data(date.today()))
        if cliente_id is not None:
            sql += " AND c.cliente_id = ?"
            parametros.append(cliente_id)

        alvo = normalizar(busca)
        if alvo:
            sql += """ AND (c.numero = ?
                        OR LOWER(COALESCE(cl.nome, '')) LIKE ?
                        OR LOWER(COALESCE(a.modelo, '')) LIKE ?
                        OR LOWER(c.titulo) LIKE ?)"""
            numero = int(alvo) if alvo.isdigit() else -1
            curinga = f"%{alvo}%"
            parametros += [numero, curinga, curinga, curinga]

        sql += " ORDER BY c.numero DESC"

        return [
            self._monta_contrato(linha)
            for linha in self.conexao.execute(sql, parametros).fetchall()
        ]

    def garantias_a_vencer(self, dias: int = 30) -> list[Contrato]:
        """Coberturas que acabam em breve — é a hora de oferecer a renovação."""
        limite = date.today() + timedelta(days=dias)
        return [
            contrato
            for contrato in self.listar_contratos(apenas_vigentes=True)
            if contrato.fim and contrato.fim <= limite
        ]

    def dados_para_contrato(self, contrato: Contrato, loja: dict) -> dict[str, str]:
        """Monta o dicionário que preenche os campos do modelo.

        Recebe os dados da loja prontos para não depender do módulo de
        configuração, que por sua vez depende deste aqui.
        """
        cliente = self.obter_cliente(contrato.cliente_id) if contrato.cliente_id else None
        aparelho = self.obter_aparelho(contrato.aparelho_id) if contrato.aparelho_id else None
        ordem = self.obter_ordem(contrato.ordem_id) if contrato.ordem_id else None
        venda = self.obter_venda(contrato.venda_id) if contrato.venda_id else None

        if aparelho is None and ordem is not None:
            aparelho = self.obter_aparelho(ordem.aparelho_id)

        parcelas = contrato.vencimentos
        tabela = "\n".join(
            f"Parcela {numero}/{len(parcelas)} — {data_curta(quando)} — {reais(valor)}"
            for numero, (quando, valor) in enumerate(parcelas, start=1)
        )

        prazo = ""
        if contrato.inicio and contrato.fim:
            prazo = str((contrato.fim - contrato.inicio).days)
        elif contrato.fim:
            prazo = str((contrato.fim - date.today()).days)

        # CPF e telefone entram formatados: o contrato é lido por gente, e
        # "12345678901" numa cláusula de identificação parece erro de digitação.
        return {
            "loja": loja.get("nome", ""),
            "loja_documento": _documento(loja.get("documento", "")),
            "loja_endereco": loja.get("endereco", ""),
            "loja_telefone": _telefone(loja.get("telefone", "")),
            "cidade": loja.get("cidade", ""),
            "cliente": cliente.nome if cliente else "",
            "cliente_documento": _documento(cliente.documento) if cliente else "",
            "cliente_endereco": (cliente.endereco_completo if cliente else "") or "",
            "cliente_telefone": _telefone(cliente.telefone) if cliente else "",
            "aparelho": aparelho.descricao if aparelho else "",
            "imei": aparelho.serie if aparelho else "",
            "defeito": ordem.defeito if ordem else "",
            "servico": (ordem.solucao or ordem.defeito) if ordem else "",
            "os": ordem.identificacao if ordem else "",
            "venda": venda.identificacao if venda else "",
            "tecnico": ordem.tecnico if ordem else "",
            "vendedor": venda.vendedor if venda else "",
            "valor": reais(contrato.valor),
            "entrada": reais(contrato.entrada),
            "financiado": reais(max(0, contrato.valor - contrato.entrada)),
            "parcelas": str(contrato.parcelas),
            "valor_parcela": reais(contrato.valor_da_parcela),
            "primeiro_vencimento": data_curta(contrato.primeiro_vencimento),
            "tabela_parcelas": tabela,
            "inicio": data_curta(contrato.inicio),
            "fim": data_curta(contrato.fim),
            "prazo_dias": prazo,
            "data": data_curta(date.today()),
        }

    @staticmethod
    def _monta_contrato(linha: sqlite3.Row) -> Contrato:
        chaves = linha.keys()
        aparelho = " ".join(
            filter(None, [linha["marca"] or "", linha["modelo"] or ""]) if "marca" in chaves else []
        )
        return Contrato(
            id=linha["id"],
            numero=linha["numero"],
            tipo=TipoContrato(linha["tipo"]),
            modelo_id=linha["modelo_id"],
            cliente_id=linha["cliente_id"],
            aparelho_id=linha["aparelho_id"],
            ordem_id=linha["ordem_id"],
            venda_id=linha["venda_id"],
            titulo=linha["titulo"],
            corpo=linha["corpo"],
            valor=linha["valor"],
            entrada=linha["entrada"],
            parcelas=linha["parcelas"],
            primeiro_vencimento=_para_data(linha["primeiro_vencimento"]),
            inicio=_para_data(linha["inicio"]),
            fim=_para_data(linha["fim"]),
            observacao=linha["observacao"],
            criado_em=_para_hora(linha["criado_em"]),
            assinado_em=_para_data(linha["assinado_em"]),
            cliente_nome=(linha["cliente_nome"] or "") if "cliente_nome" in chaves else "",
            aparelho_descricao=aparelho.strip(),
        )

    # -------------------------------------------------------- arquivos da loja

    #: A chave do logotipo em :meth:`obter_arquivo_da_loja`.
    LOGOTIPO = "logotipo"

    def salvar_arquivo_da_loja(self, chave: str, dado: bytes, tipo: str = "image/png") -> None:
        with self.conexao:
            self.conexao.execute(
                """INSERT INTO arquivos_loja (chave, tipo, dado) VALUES (?,?,?)
                   ON CONFLICT(chave) DO UPDATE SET
                       tipo=excluded.tipo,
                       dado=excluded.dado,
                       atualizado_em=datetime('now','localtime')""",
                (chave, tipo, sqlite3.Binary(dado)),
            )

    def obter_arquivo_da_loja(self, chave: str) -> bytes | None:
        linha = self.conexao.execute(
            "SELECT dado FROM arquivos_loja WHERE chave=?", (chave,)
        ).fetchone()
        return bytes(linha["dado"]) if linha else None

    def remover_arquivo_da_loja(self, chave: str) -> None:
        with self.conexao:
            self.conexao.execute("DELETE FROM arquivos_loja WHERE chave=?", (chave,))

    def salvar_logotipo(self, dado: bytes) -> None:
        """A imagem que aparece na barra lateral e no alto dos documentos."""
        self.salvar_arquivo_da_loja(self.LOGOTIPO, dado)

    def obter_logotipo(self) -> bytes | None:
        return self.obter_arquivo_da_loja(self.LOGOTIPO)

    def remover_logotipo(self) -> None:
        self.remover_arquivo_da_loja(self.LOGOTIPO)

    # ---------------------------------------------------------- notas fiscais

    def salvar_nota(self, nota: NotaFiscal) -> int:
        """Grava pela referência: reenviar a mesma nota atualiza, não duplica.

        A Focus trata a referência como a identidade do documento, e aqui vale
        o mesmo — é o que torna seguro consultar de novo depois de uma queda de
        internet no meio da emissão.
        """
        with self.conexao:
            self.conexao.execute(
                """INSERT INTO notas_fiscais (referencia, tipo, venda_id, ordem_id, status,
                   numero, serie, chave, mensagem, caminho_xml, caminho_pdf, ambiente,
                   valor, atualizada_em, cancelada_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(referencia) DO UPDATE SET
                       status=excluded.status,
                       numero=excluded.numero,
                       serie=excluded.serie,
                       chave=excluded.chave,
                       mensagem=excluded.mensagem,
                       caminho_xml=excluded.caminho_xml,
                       caminho_pdf=excluded.caminho_pdf,
                       valor=excluded.valor,
                       atualizada_em=datetime('now','localtime'),
                       cancelada_em=excluded.cancelada_em""",
                (
                    nota.referencia,
                    nota.tipo.value,
                    nota.venda_id,
                    nota.ordem_id,
                    nota.status,
                    str(nota.numero or ""),
                    str(nota.serie or ""),
                    nota.chave,
                    nota.mensagem,
                    nota.caminho_xml,
                    nota.caminho_pdf,
                    nota.ambiente,
                    int(nota.valor),
                    _de_hora(nota.atualizada_em),
                    _de_data(nota.cancelada_em),
                ),
            )

        guardada = self.nota_por_referencia(nota.referencia)
        nota.id = guardada.id if guardada else None
        return nota.id or 0

    def nota_por_referencia(self, referencia: str) -> NotaFiscal | None:
        linha = self.conexao.execute(
            f"{self._SQL_DE_NOTAS} WHERE n.referencia = ?", (referencia,)
        ).fetchone()
        return self._monta_nota(linha) if linha else None

    def obter_nota(self, nota_id: int) -> NotaFiscal | None:
        linha = self.conexao.execute(f"{self._SQL_DE_NOTAS} WHERE n.id = ?", (nota_id,)).fetchone()
        return self._monta_nota(linha) if linha else None

    def listar_notas(
        self,
        busca: str = "",
        tipo: TipoNota | None = None,
        status: str = "",
        de: date | None = None,
        ate: date | None = None,
    ) -> list[NotaFiscal]:
        sql = f"{self._SQL_DE_NOTAS} WHERE 1=1"
        parametros: list[object] = []

        if tipo is not None:
            sql += " AND n.tipo = ?"
            parametros.append(tipo.value)
        if status:
            sql += " AND n.status = ?"
            parametros.append(status)
        if de:
            sql += " AND date(n.enviada_em) >= ?"
            parametros.append(_de_data(de))
        if ate:
            sql += " AND date(n.enviada_em) <= ?"
            parametros.append(_de_data(ate))

        alvo = normalizar(busca)
        if alvo:
            sql += """ AND (LOWER(n.numero) LIKE ?
                        OR LOWER(n.chave) LIKE ?
                        OR LOWER(COALESCE(c.nome, cc.nome, '')) LIKE ?
                        OR LOWER(n.mensagem) LIKE ?)"""
            curinga = f"%{alvo}%"
            parametros += [curinga, curinga, curinga, curinga]

        sql += " ORDER BY n.enviada_em DESC, n.id DESC"

        return [self._monta_nota(linha) for linha in self.conexao.execute(sql, parametros)]

    def nota_da_venda(self, venda_id: int) -> NotaFiscal | None:
        linha = self.conexao.execute(
            f"{self._SQL_DE_NOTAS} WHERE n.venda_id = ? ORDER BY n.id DESC LIMIT 1",
            (venda_id,),
        ).fetchone()
        return self._monta_nota(linha) if linha else None

    def nota_da_ordem(self, ordem_id: int) -> NotaFiscal | None:
        linha = self.conexao.execute(
            f"{self._SQL_DE_NOTAS} WHERE n.ordem_id = ? ORDER BY n.id DESC LIMIT 1",
            (ordem_id,),
        ).fetchone()
        return self._monta_nota(linha) if linha else None

    def remover_nota(self, nota_id: int) -> None:
        """Some com o registro. Nota autorizada não se apaga: cancela-se."""
        linha = self.conexao.execute(
            "SELECT status FROM notas_fiscais WHERE id=?", (nota_id,)
        ).fetchone()
        if linha is None:
            return
        if linha["status"] == "autorizado":
            raise ValueError(
                "Esta nota está autorizada na SEFAZ. Apagar o registro aqui não "
                "a desfaz lá — o caminho é cancelar."
            )

        with self.conexao:
            self.conexao.execute("DELETE FROM notas_fiscais WHERE id=?", (nota_id,))

    #: A consulta com os nomes que a listagem mostra, para não repetir o JOIN.
    _SQL_DE_NOTAS = """
        SELECT n.*,
               COALESCE(c.nome, cc.nome, '') AS cliente_nome,
               v.numero AS numero_venda,
               o.numero AS numero_ordem
          FROM notas_fiscais n
          LEFT JOIN vendas v ON v.id = n.venda_id
          LEFT JOIN clientes c ON c.id = v.cliente_id
          LEFT JOIN ordens o ON o.id = n.ordem_id
          LEFT JOIN clientes cc ON cc.id = o.cliente_id
    """

    @staticmethod
    def _monta_nota(linha: sqlite3.Row) -> NotaFiscal:
        chaves = linha.keys()
        origem = ""
        if "numero_venda" in chaves and linha["numero_venda"]:
            origem = f"V-{linha['numero_venda']:05d}"
        elif "numero_ordem" in chaves and linha["numero_ordem"]:
            origem = f"OS-{linha['numero_ordem']:05d}"

        return NotaFiscal(
            id=linha["id"],
            referencia=linha["referencia"],
            tipo=TipoNota(linha["tipo"]),
            venda_id=linha["venda_id"],
            ordem_id=linha["ordem_id"],
            status=linha["status"],
            numero=linha["numero"],
            serie=linha["serie"],
            chave=linha["chave"],
            mensagem=linha["mensagem"],
            caminho_xml=linha["caminho_xml"],
            caminho_pdf=linha["caminho_pdf"],
            ambiente=linha["ambiente"],
            valor=linha["valor"],
            enviada_em=_para_hora(linha["enviada_em"]),
            atualizada_em=(_para_hora(linha["atualizada_em"]) if linha["atualizada_em"] else None),
            cancelada_em=_para_data(linha["cancelada_em"]),
            cliente_nome=linha["cliente_nome"] if "cliente_nome" in chaves else "",
            documento_origem=origem,
        )

    # ----------------------------------------------------------- preferências

    def ler_config(self, chave: str, padrao: str = "") -> str:
        linha = self.conexao.execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
        return linha["valor"] if linha else padrao

    def gravar_config(self, chave: str, valor: str) -> None:
        with self.conexao:
            self.conexao.execute(
                """INSERT INTO config (chave, valor) VALUES (?,?)
                   ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor""",
                (chave, valor),
            )

    def vazio(self) -> bool:
        total = self.conexao.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        return int(total) == 0
