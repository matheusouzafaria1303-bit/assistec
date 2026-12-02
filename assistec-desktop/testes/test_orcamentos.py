"""Orçamento de produto, de serviço e misto — e o que a aprovação gera."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from PySide6.QtCore import Qt

from assistec import banco
from assistec.dominio import (
    Aparelho,
    Cliente,
    ItemOrcamento,
    Orcamento,
    Papel,
    Pessoa,
    Produto,
    Status,
    StatusOrcamento,
    StatusVenda,
    TipoItemOrcamento,
    TipoProduto,
)
from assistec.repositorio import Repositorio
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface


class BaseOrcamento(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.repo.salvar_pessoa(Pessoa(nome="Bia", vendedor=True, comissao_venda=3.0))
        self.repo.salvar_pessoa(Pessoa(nome="Rafael", tecnico=True, comissao_servico=10.0))

        self.cliente = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
        self.aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, tipo="Celular", marca="Samsung", modelo="A54")
        )
        self.tela = self.repo.salvar_produto(
            Produto(
                codigo="TELA-A54",
                nome="Tela A54",
                tipo=TipoProduto.PECA,
                preco=45000,
                custo=28000,
                quantidade=5,
            )
        )
        self.capa = self.repo.salvar_produto(
            Produto(
                codigo="CAPA",
                nome="Capa",
                tipo=TipoProduto.ACESSORIO,
                preco=4000,
                custo=1500,
                quantidade=10,
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()

    # ------------------------------------------------------------- ajudantes

    def orcar(
        self,
        linhas: list[tuple[TipoItemOrcamento, int | None, str, int, int]],
        aparelho: int | None = None,
        cliente: int | None = -1,
        vale_por: int = 7,
        desconto: int = 0,
    ) -> int:
        orcamento_id = self.repo.criar_orcamento(
            Orcamento(
                cliente_id=self.cliente if cliente == -1 else cliente,
                aparelho_id=aparelho,
                vendedor="Bia",
                desconto=desconto,
                validade_ate=date.today() + timedelta(days=vale_por),
            )
        )
        for tipo, produto, descricao, quantidade, valor in linhas:
            self.repo.adicionar_item_de_orcamento(
                ItemOrcamento(
                    orcamento_id=orcamento_id,
                    tipo=tipo,
                    produto_id=produto,
                    descricao=descricao,
                    quantidade=quantidade,
                    valor_unitario=valor,
                )
            )
        return orcamento_id

    def misto(self, **extras) -> int:
        return self.orcar(
            [
                (TipoItemOrcamento.PRODUTO, self.tela, "", 1, 0),
                (TipoItemOrcamento.SERVICO, None, "Troca de tela", 1, 15000),
            ],
            aparelho=self.aparelho,
            **extras,
        )


class TestOrcamentoNoBanco(BaseOrcamento):
    def test_produto_do_catalogo_traz_preco_e_nome(self) -> None:
        orcamento_id = self.orcar([(TipoItemOrcamento.PRODUTO, self.tela, "", 1, 0)])
        item = self.repo.obter_orcamento(orcamento_id).itens[0]

        self.assertEqual(item.descricao, "Tela A54")
        self.assertEqual(item.valor_unitario, 45000)
        self.assertEqual(item.custo_unitario, 28000)

    def test_os_tres_tipos_de_orcamento(self) -> None:
        so_produto = self.orcar([(TipoItemOrcamento.PRODUTO, self.capa, "", 2, 0)])
        so_servico = self.orcar(
            [(TipoItemOrcamento.SERVICO, None, "Limpeza", 1, 8000)], aparelho=self.aparelho
        )
        misto = self.misto()

        self.assertEqual(self.repo.obter_orcamento(so_produto).composicao, "Produto")
        self.assertEqual(self.repo.obter_orcamento(so_servico).composicao, "Serviço")
        self.assertEqual(self.repo.obter_orcamento(misto).composicao, "Misto")

    def test_a_listagem_separa_produto_de_servico_sem_carregar_item(self) -> None:
        self.misto()
        listado = self.repo.listar_orcamentos()[0]

        # A listagem não traz as linhas; os totais vêm somados do banco.
        self.assertEqual(listado.itens, [])
        self.assertEqual(listado.total_produtos, 45000)
        self.assertEqual(listado.total_servicos, 15000)
        self.assertEqual(listado.composicao, "Misto")

    def test_desconto_sai_do_total_e_nunca_deixa_negativo(self) -> None:
        orcamento = self.repo.obter_orcamento(self.misto(desconto=6000))
        self.assertEqual(orcamento.total, 54000)

        orcamento.desconto = 999_999
        self.assertEqual(orcamento.total, 0)

    def test_orcamento_vence_pela_data_e_nao_por_um_estado_guardado(self) -> None:
        vencido = self.repo.obter_orcamento(self.misto(vale_por=-1))
        self.assertTrue(vencido.expirado)
        self.assertEqual(vencido.situacao, "Vencido")

        # Guardar "vencido" exigiria uma rotina diária; aqui é só uma conta.
        self.assertIs(vencido.status, StatusOrcamento.ABERTO)

    def test_aprovado_e_recusado_nao_vencem(self) -> None:
        recusado_id = self.misto(vale_por=-30)
        self.repo.mudar_status_do_orcamento(recusado_id, StatusOrcamento.RECUSADO)

        self.assertFalse(self.repo.obter_orcamento(recusado_id).expirado)

    def test_filtro_de_vencidos(self) -> None:
        self.misto(vale_por=-3)
        self.orcar([(TipoItemOrcamento.PRODUTO, self.capa, "", 1, 0)], vale_por=10)

        vencidos = self.repo.listar_orcamentos(apenas_vencidos=True)
        self.assertEqual(len(vencidos), 1)
        self.assertTrue(vencidos[0].expirado)

    def test_busca_por_numero_e_por_cliente(self) -> None:
        orcamento_id = self.misto()
        numero = self.repo.obter_orcamento(orcamento_id).numero

        self.assertEqual(len(self.repo.listar_orcamentos(busca=str(numero))), 1)
        self.assertEqual(len(self.repo.listar_orcamentos(busca="ana")), 1)
        self.assertEqual(len(self.repo.listar_orcamentos(busca="ninguém")), 0)

    def test_orcamento_nao_mexe_no_estoque(self) -> None:
        antes = self.repo.obter_produto(self.tela).quantidade
        self.misto()
        self.assertEqual(self.repo.obter_produto(self.tela).quantidade, antes)


class TestDestinoDaAprovacao(BaseOrcamento):
    def test_servico_com_aparelho_pode_virar_ordem_ou_venda(self) -> None:
        orcamento = self.repo.obter_orcamento(self.misto())
        self.assertEqual(self.repo.destinos_do_orcamento(orcamento), ["ORDEM", "VENDA"])

    def test_so_produto_com_aparelho_prefere_o_balcao_mas_aceita_a_ordem(self) -> None:
        orcamento = self.repo.obter_orcamento(
            self.orcar([(TipoItemOrcamento.PRODUTO, self.tela, "", 1, 0)], aparelho=self.aparelho)
        )
        self.assertEqual(self.repo.destinos_do_orcamento(orcamento), ["VENDA", "ORDEM"])

    def test_sem_aparelho_o_destino_e_o_balcao(self) -> None:
        orcamento = self.repo.obter_orcamento(
            self.orcar([(TipoItemOrcamento.SERVICO, None, "Película aplicada", 1, 2000)])
        )
        self.assertEqual(self.repo.destinos_do_orcamento(orcamento), ["VENDA"])

    def test_pedir_ordem_sem_aparelho_e_recusado(self) -> None:
        orcamento_id = self.orcar([(TipoItemOrcamento.PRODUTO, self.capa, "", 1, 0)])
        with self.assertRaises(ValueError):
            self.repo.aprovar_orcamento(orcamento_id, "ORDEM")

    def test_aprovar_como_ordem_leva_servico_para_a_mao_de_obra(self) -> None:
        orcamento_id = self.misto()
        gerado = self.repo.aprovar_orcamento(orcamento_id, "ORDEM", tecnico="Rafael")

        ordem = self.repo.obter_ordem(gerado["id"])
        self.assertEqual(ordem.valor_servico, 15000)
        self.assertEqual(ordem.total_itens, 45000)
        self.assertEqual(ordem.total, 60000)
        self.assertEqual(ordem.tecnico, "Rafael")
        self.assertIs(ordem.status, Status.APROVADO)

        # A peça saiu do estoque ao entrar na ordem, como qualquer peça usada.
        self.assertEqual(self.repo.obter_produto(self.tela).quantidade, 4)

    def test_aprovar_como_venda_abre_carrinho_com_tudo(self) -> None:
        orcamento_id = self.misto()
        gerado = self.repo.aprovar_orcamento(orcamento_id, "VENDA")

        venda = self.repo.obter_venda(gerado["id"])
        self.assertIs(venda.status, StatusVenda.ABERTA)
        self.assertEqual(len(venda.itens), 2)
        self.assertEqual(venda.total, 60000)

        # O serviço entra como linha sem produto: não tem estoque a baixar.
        servico = next(i for i in venda.itens if i.descricao == "Troca de tela")
        self.assertIsNone(servico.produto_id)
        self.assertEqual(self.repo.obter_produto(self.tela).quantidade, 4)

    def test_o_orcamento_aponta_para_o_que_gerou(self) -> None:
        orcamento_id = self.misto()
        self.repo.aprovar_orcamento(orcamento_id, "VENDA")

        aprovado = self.repo.obter_orcamento(orcamento_id)
        self.assertIs(aprovado.status, StatusOrcamento.APROVADO)
        self.assertIsNotNone(aprovado.venda_id)
        self.assertIsNone(aprovado.ordem_id)
        self.assertEqual(aprovado.virou, "venda")
        self.assertIsNotNone(aprovado.respondido_em)

    def test_item_avulso_nao_procura_estoque(self) -> None:
        orcamento_id = self.orcar(
            [(TipoItemOrcamento.PRODUTO, None, "Tela original sob encomenda", 1, 68000)],
            aparelho=self.aparelho,
        )
        gerado = self.repo.aprovar_orcamento(orcamento_id, "ORDEM")

        ordem = self.repo.obter_ordem(gerado["id"])
        self.assertEqual(ordem.total_itens, 68000)
        self.assertIsNone(ordem.itens[0].produto_id)

    def test_aprovar_duas_vezes_e_recusado(self) -> None:
        orcamento_id = self.misto()
        self.repo.aprovar_orcamento(orcamento_id, "VENDA")

        with self.assertRaises(ValueError):
            self.repo.aprovar_orcamento(orcamento_id, "VENDA")

    def test_orcamento_vazio_nao_aprova(self) -> None:
        orcamento_id = self.repo.criar_orcamento(Orcamento(cliente_id=self.cliente))
        with self.assertRaises(ValueError):
            self.repo.aprovar_orcamento(orcamento_id)

    def test_aprovado_nao_pode_ser_apagado(self) -> None:
        orcamento_id = self.misto()
        self.repo.aprovar_orcamento(orcamento_id, "VENDA")

        with self.assertRaises(ValueError):
            self.repo.remover_orcamento(orcamento_id)
        self.assertIsNotNone(self.repo.obter_orcamento(orcamento_id))

    def test_aprovacao_nao_passa_por_mudar_status(self) -> None:
        """Aprovar gera documento; deixar isso num setter esconderia o efeito."""
        orcamento_id = self.misto()
        with self.assertRaises(ValueError):
            self.repo.mudar_status_do_orcamento(orcamento_id, StatusOrcamento.APROVADO)

    def test_recusado_continua_no_banco(self) -> None:
        orcamento_id = self.misto()
        self.repo.mudar_status_do_orcamento(orcamento_id, StatusOrcamento.RECUSADO)

        recusado = self.repo.obter_orcamento(orcamento_id)
        self.assertIs(recusado.status, StatusOrcamento.RECUSADO)
        self.assertIsNotNone(recusado.respondido_em)

    def test_duplicar_copia_as_linhas_sem_tocar_no_original(self) -> None:
        original_id = self.misto(desconto=2000)
        self.repo.mudar_status_do_orcamento(original_id, StatusOrcamento.ENVIADO)

        copia_id = self.repo.duplicar_orcamento(original_id)
        copia = self.repo.obter_orcamento(copia_id)
        original = self.repo.obter_orcamento(original_id)

        self.assertNotEqual(copia.numero, original.numero)
        self.assertIs(copia.status, StatusOrcamento.ABERTO)
        self.assertEqual(copia.total, original.total)
        self.assertEqual(
            [(i.tipo, i.descricao) for i in copia.itens],
            [(i.tipo, i.descricao) for i in original.itens],
        )
        self.assertIs(original.status, StatusOrcamento.ENVIADO)

    def test_resumo_conta_conversao_sobre_os_respondidos(self) -> None:
        aprovado = self.misto()
        self.repo.aprovar_orcamento(aprovado, "VENDA")

        recusado = self.orcar([(TipoItemOrcamento.PRODUTO, self.capa, "", 1, 0)])
        self.repo.mudar_status_do_orcamento(recusado, StatusOrcamento.RECUSADO)

        self.orcar([(TipoItemOrcamento.PRODUTO, self.capa, "", 1, 0)])

        resumo = self.repo.resumo_de_orcamentos()
        self.assertEqual(resumo["aprovados"], 1)
        self.assertEqual(resumo["recusados"], 1)
        self.assertEqual(resumo["esperando"], 1)
        # Quem não respondeu ainda não conta: a conversão é sobre os decididos.
        self.assertEqual(resumo["conversao"], 50.0)


class TestBancoAntigoGanhaOrcamentos(unittest.TestCase):
    """Quem já usava o sistema não perde nada ao atualizar."""

    def test_banco_na_versao_8_abre_com_as_tabelas_novas(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path

        pasta = Path(tempfile.mkdtemp())
        try:
            caminho = pasta / "antigo.db"
            antigo = banco.conectar(caminho)
            antigo.execute("DROP TABLE itens_orcamento")
            antigo.execute("DROP TABLE orcamentos")
            antigo.execute("PRAGMA user_version = 8")
            antigo.commit()
            antigo.close()

            conexao = banco.conectar(caminho)
            repo = Repositorio(conexao)

            self.assertEqual(
                conexao.execute("PRAGMA user_version").fetchone()[0], banco.VERSAO_ESQUEMA
            )
            self.assertEqual(repo.listar_orcamentos(), [])
            self.assertEqual(repo.proximo_numero_de_orcamento(), 1)
            conexao.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)


class TestOrcamentoNaTela(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("orcamentos")
        self.processar()
        self.tela = self.janela.orcamentos
        self.tela._periodo_tudo()
        self.processar()

    def _selecionar(self, orcamento_id: int) -> None:
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == orcamento_id
        )
        self.tela.grade.selectRow(linha)
        self.processar()

    def _um(self, composicao: str):
        return next(o for o in self.repo.listar_orcamentos() if o.composicao == composicao)

    def test_a_lista_mostra_os_orcamentos_da_demonstracao(self) -> None:
        self.assertEqual(self.tela.grade.rowCount(), len(self.repo.listar_orcamentos()))

    def test_o_filtro_de_vencidos_reduz_a_lista(self) -> None:
        vencidos = len(self.repo.listar_orcamentos(apenas_vencidos=True))
        self.assertGreater(vencidos, 0)

        self.tela.filtro.setCurrentIndex(self.tela.filtro.findData("VENCIDOS"))
        self.processar()
        self.assertEqual(self.tela.grade.rowCount(), vencidos)

    def test_escolher_um_orcamento_mostra_as_linhas(self) -> None:
        misto = self._um("Misto")
        self._selecionar(misto.id)

        self.assertTrue(self.tela.detalhe.isVisible())
        self.assertEqual(
            self.tela.grade_itens.rowCount(), len(self.repo.obter_orcamento(misto.id).itens)
        )

    def test_criar_um_orcamento_pela_tela(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        antes = len(self.repo.listar_orcamentos())
        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        dialogo.itens.append(
            ItemOrcamento(
                tipo=TipoItemOrcamento.SERVICO,
                descricao="Diagnóstico",
                quantidade=1,
                valor_unitario=5000,
            )
        )
        dialogo._ao_confirmar()

        self.assertEqual(len(self.repo.listar_orcamentos()), antes + 1)
        criado = self.repo.obter_orcamento(dialogo.orcamento_id)
        self.assertEqual(criado.composicao, "Serviço")
        self.assertEqual(criado.total, 5000)

    def test_orcamento_sem_linha_e_recusado(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_validade_no_passado_e_recusada(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento
        from assistec.ui.widgets import definir_data

        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        dialogo.itens.append(ItemOrcamento(descricao="Capa", quantidade=1, valor_unitario=4000))
        definir_data(dialogo.validade, date.today() - timedelta(days=1))

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_desconto_maior_que_o_total_e_recusado(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        dialogo.itens.append(ItemOrcamento(descricao="Capa", quantidade=1, valor_unitario=4000))
        dialogo.desconto.setValue(100.0)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_editar_reescreve_as_linhas(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        misto = self._um("Misto")
        original = self.repo.obter_orcamento(misto.id)
        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo, original))
        dialogo.itens = [
            ItemOrcamento(
                tipo=TipoItemOrcamento.SERVICO,
                descricao="Só o diagnóstico",
                quantidade=1,
                valor_unitario=3000,
            )
        ]
        dialogo._ao_confirmar()

        alterado = self.repo.obter_orcamento(misto.id)
        self.assertEqual(len(alterado.itens), 1)
        self.assertEqual(alterado.total, 3000)
        self.assertEqual(alterado.composicao, "Serviço")

    def test_o_aparelho_oferecido_e_o_do_cliente_escolhido(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        ana = next(c for c in self.repo.listar_clientes() if c.nome.startswith("Ana"))

        dialogo.cliente.setCurrentIndex(dialogo.cliente.findData(ana.id))
        self.processar()

        oferecidos = {dialogo.aparelho.itemData(i) for i in range(1, dialogo.aparelho.count())}
        self.assertEqual(oferecidos, {a.id for a in self.repo.listar_aparelhos(ana.id)})

    def test_servico_nao_escolhe_produto_do_catalogo(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoItemDeOrcamento

        dialogo = self.sem_pai(DialogoItemDeOrcamento(None, self.repo))
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoItemOrcamento.SERVICO))
        self.processar()

        self.assertFalse(dialogo.produto.isVisible())
        self.assertFalse(dialogo._e_produto())

    def test_linha_sem_valor_e_recusada(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoItemDeOrcamento

        dialogo = self.sem_pai(DialogoItemDeOrcamento(None, self.repo))
        dialogo.descricao.setText("Alguma coisa")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_aprovar_como_venda_leva_para_o_balcao(self) -> None:
        recebidos: list[int] = []
        self.tela.abrir_venda.connect(recebidos.append)

        produto = self._um("Produto")
        self._selecionar(produto.id)

        with silenciar_avisos():
            self.tela._aprovar()

        aprovado = self.repo.obter_orcamento(produto.id)
        self.assertIs(aprovado.status, StatusOrcamento.APROVADO)
        self.assertEqual(recebidos, [aprovado.venda_id])
        self.assertIs(self.janela.pdv.venda.id, aprovado.venda_id)

    def test_aprovar_como_ordem_abre_a_os(self) -> None:
        misto = self._um("Misto")
        self._selecionar(misto.id)

        # Sem responder ao diálogo de destino, o teste escolhe direto.
        with silenciar_avisos():
            self.tela.repo.aprovar_orcamento(misto.id, "ORDEM", tecnico="Rafael")
        self.tela.atualizar(selecionar=misto.id)
        self.processar()

        aprovado = self.repo.obter_orcamento(misto.id)
        self.assertIsNotNone(aprovado.ordem_id)
        self.assertTrue(self.tela.ir_para_documento.isVisible())

    def test_orcamento_aprovado_nao_abre_para_edicao(self) -> None:
        produto = self._um("Produto")
        self.repo.aprovar_orcamento(produto.id, "VENDA")
        self.tela.atualizar(selecionar=produto.id)
        self.processar()

        antes = self.repo.obter_orcamento(produto.id).total
        with silenciar_avisos():
            self.tela._editar()

        self.assertEqual(self.repo.obter_orcamento(produto.id).total, antes)
        self.assertFalse(self.tela.aprovar.isEnabled())

    def test_duplicar_cria_outra_proposta(self) -> None:
        antes = len(self.repo.listar_orcamentos())
        self._selecionar(self._um("Misto").id)

        with silenciar_avisos():
            self.tela._duplicar()

        self.assertEqual(len(self.repo.listar_orcamentos()), antes + 1)

    def test_excluir_apaga_o_que_nao_foi_aprovado(self) -> None:
        alvo = self._um("Serviço")
        self._selecionar(alvo.id)

        with silenciar_avisos():
            self.tela._excluir()

        self.assertIsNone(self.repo.obter_orcamento(alvo.id))

    def test_a_folha_impressa_separa_produto_de_servico(self) -> None:
        from assistec.ui.impressao import html_orcamento

        misto = self.repo.obter_orcamento(self._um("Misto").id)
        html = html_orcamento(self.repo, misto, self.janela.loja)

        self.assertIn("PRODUTOS E PEÇAS", html)
        self.assertIn("SERVIÇOS", html)
        self.assertIn(misto.identificacao, html)
        for item in misto.itens:
            self.assertIn(item.descricao.split(" (")[0], html)

    def test_o_balcao_recusa_retomar_venda_que_nao_esta_aberta(self) -> None:
        concluidas = [v for v in self.repo.listar_vendas() if v.status is StatusVenda.CONCLUIDA]
        self.assertFalse(self.janela.pdv.retomar(concluidas[0].id))

    def test_nenhum_controle_da_tela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.tela), [])

    def test_nenhum_controle_do_dialogo_e_decorativo(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoItemDeOrcamento, DialogoOrcamento
        from testes.test_acoes import controles_sem_acao

        for classe in (DialogoOrcamento, DialogoItemDeOrcamento):
            with self.subTest(dialogo=classe.__name__):
                dialogo = self.sem_pai(classe(None, self.repo))
                self.assertEqual(controles_sem_acao(dialogo), [])

    def test_a_tela_oferece_os_vendedores_cadastrados(self) -> None:
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        dialogo = self.sem_pai(DialogoOrcamento(None, self.repo))
        oferecidos = {dialogo.vendedor.itemData(i) for i in range(1, dialogo.vendedor.count())}
        self.assertEqual(oferecidos, set(self.repo.nomes_por_papel(Papel.VENDEDOR)))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
