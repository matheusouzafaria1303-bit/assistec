"""Testes das regras de negócio: ordens, estoque, financeiro."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from assistec import banco, demonstracao
from assistec.dominio import (
    Aparelho,
    Cliente,
    ItemOS,
    OrdemServico,
    Pagamento,
    Produto,
    Status,
    TipoMovimento,
)
from assistec.repositorio import Repositorio


class BaseComBanco(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

    def tearDown(self) -> None:
        self.conexao.close()

    def _cliente_com_aparelho(self) -> tuple[int, int]:
        cliente = self.repo.salvar_cliente(Cliente(nome="Fulano", telefone="11999999999"))
        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Samsung", modelo="A54")
        )
        return cliente, aparelho

    def _ordem(self, **extras) -> int:
        cliente, aparelho = self._cliente_com_aparelho()
        dados = {
            "cliente_id": cliente,
            "aparelho_id": aparelho,
            "defeito": "Não liga",
            "valor_servico": 10000,
        }
        dados.update(extras)
        return self.repo.criar_ordem(OrdemServico(**dados))


class TestOrdens(BaseComBanco):
    def test_numeracao_e_sequencial_e_comeca_em_um(self) -> None:
        primeira = self.repo.obter_ordem(self._ordem())
        segunda = self.repo.obter_ordem(self._ordem())

        self.assertEqual(primeira.numero, 1)
        self.assertEqual(segunda.numero, 2)
        self.assertEqual(primeira.identificacao, "OS-00001")

    def test_abertura_registra_primeiro_evento(self) -> None:
        ordem = self.repo.obter_ordem(self._ordem())

        self.assertEqual(len(ordem.historico), 1)
        self.assertIsNone(ordem.historico[0].de_status)
        self.assertIs(ordem.historico[0].para_status, Status.ORCAMENTO)

    def test_mudanca_de_status_guarda_a_passagem(self) -> None:
        ordem_id = self._ordem()
        self.repo.mudar_status(ordem_id, Status.APROVADO, "Rafael")
        self.repo.mudar_status(ordem_id, Status.EM_REPARO, "Rafael")

        ordem = self.repo.obter_ordem(ordem_id)
        self.assertIs(ordem.status, Status.EM_REPARO)
        self.assertEqual(len(ordem.historico), 3)
        # O histórico vem do mais recente para o mais antigo.
        self.assertIs(ordem.historico[0].de_status, Status.APROVADO)

    def test_status_repetido_nao_duplica_historico(self) -> None:
        ordem_id = self._ordem()
        self.repo.mudar_status(ordem_id, Status.APROVADO)
        self.repo.mudar_status(ordem_id, Status.APROVADO)

        self.assertEqual(len(self.repo.obter_ordem(ordem_id).historico), 2)

    def test_entrega_carimba_a_data(self) -> None:
        ordem_id = self._ordem()
        self.repo.mudar_status(ordem_id, Status.ENTREGUE)

        self.assertEqual(self.repo.obter_ordem(ordem_id).entregue_em, date.today())

    def test_total_soma_produtos_e_desconta(self) -> None:
        ordem_id = self._ordem(desconto=2000)
        self.repo.adicionar_item(
            ItemOS(ordem_id=ordem_id, descricao="Película", quantidade=2, valor_unitario=2500)
        )

        ordem = self.repo.obter_ordem(ordem_id)
        # 100,00 de serviço + 50,00 de peças - 20,00 de desconto
        self.assertEqual(ordem.total, 13000)

    def test_total_nunca_fica_negativo(self) -> None:
        ordem = self.repo.obter_ordem(self._ordem(valor_servico=5000, desconto=90000))
        self.assertEqual(ordem.total, 0)

    def test_ordem_atrasada_so_conta_se_estiver_aberta(self) -> None:
        ontem = date.today() - timedelta(days=1)
        ordem_id = self._ordem(previsao_em=ontem)

        self.assertTrue(self.repo.obter_ordem(ordem_id).atrasada)

        self.repo.mudar_status(ordem_id, Status.ENTREGUE)
        self.assertFalse(self.repo.obter_ordem(ordem_id).atrasada)

    def test_busca_encontra_por_numero_cliente_e_defeito(self) -> None:
        self._ordem()

        self.assertEqual(len(self.repo.listar_ordens(busca="OS-00001")), 1)
        self.assertEqual(len(self.repo.listar_ordens(busca="fulano")), 1)
        self.assertEqual(len(self.repo.listar_ordens(busca="não liga")), 1)
        self.assertEqual(len(self.repo.listar_ordens(busca="inexistente")), 0)

    def test_busca_ignora_acento_e_caixa(self) -> None:
        self._ordem(defeito="Não carrega")
        self.assertEqual(len(self.repo.listar_ordens(busca="NAO CARREGA")), 1)

    def test_listagem_traz_total_das_produtos_sem_carregar_itens(self) -> None:
        ordem_id = self._ordem()
        self.repo.adicionar_item(
            ItemOS(ordem_id=ordem_id, descricao="Cabo", quantidade=3, valor_unitario=1000)
        )

        listada = self.repo.listar_ordens()[0]
        self.assertEqual(listada.itens, [])
        self.assertEqual(listada.total_itens, 3000)
        self.assertEqual(listada.total, 13000)


class TestEstoque(BaseComBanco):
    def setUp(self) -> None:
        super().setUp()
        self.produto_id = self.repo.salvar_produto(
            Produto(
                codigo="P1", nome="Tela", quantidade=5, estoque_minimo=2, custo=1000, preco=2500
            )
        )

    def test_usar_produto_na_ordem_da_baixa(self) -> None:
        ordem_id = self._ordem()
        self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem_id,
                produto_id=self.produto_id,
                descricao="Tela",
                quantidade=2,
                valor_unitario=2500,
            )
        )

        self.assertEqual(self.repo.obter_produto(self.produto_id).quantidade, 3)

    def test_remover_produto_da_ordem_devolve_ao_estoque(self) -> None:
        ordem_id = self._ordem()
        item_id = self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem_id,
                produto_id=self.produto_id,
                descricao="Tela",
                quantidade=2,
                valor_unitario=2500,
            )
        )
        self.repo.remover_item(item_id)

        self.assertEqual(self.repo.obter_produto(self.produto_id).quantidade, 5)

    def test_produto_avulsa_nao_mexe_no_estoque(self) -> None:
        ordem_id = self._ordem()
        self.repo.adicionar_item(
            ItemOS(ordem_id=ordem_id, descricao="Parafuso", quantidade=1, valor_unitario=500)
        )

        self.assertEqual(self.repo.listar_movimentos(), [])

    def test_saldo_nunca_fica_negativo(self) -> None:
        self.repo.movimentar_estoque(self.produto_id, TipoMovimento.SAIDA, 99, "Perda")
        self.assertEqual(self.repo.obter_produto(self.produto_id).quantidade, 0)

    def test_ajuste_define_o_saldo_em_vez_de_somar(self) -> None:
        self.repo.movimentar_estoque(self.produto_id, TipoMovimento.AJUSTE, 7, "Inventário")
        self.assertEqual(self.repo.obter_produto(self.produto_id).quantidade, 7)

    def test_alerta_de_reposicao_inclui_o_limite(self) -> None:
        self.repo.movimentar_estoque(self.produto_id, TipoMovimento.AJUSTE, 2, "Inventário")

        self.assertTrue(self.repo.obter_produto(self.produto_id).precisa_repor)
        self.assertEqual(len(self.repo.listar_produtos(apenas_repor=True)), 1)

    def test_movimento_registra_a_ordem_de_origem(self) -> None:
        ordem_id = self._ordem()
        self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem_id,
                produto_id=self.produto_id,
                descricao="Tela",
                quantidade=1,
                valor_unitario=2500,
            )
        )

        movimento = self.repo.listar_movimentos()[0]
        self.assertIs(movimento["tipo"], TipoMovimento.SAIDA)
        self.assertEqual(movimento["ordem_numero"], 1)


class TestFinanceiro(BaseComBanco):
    def test_saldo_desconta_pagamentos(self) -> None:
        ordem_id = self._ordem()
        self.repo.registrar_pagamento(Pagamento(ordem_id=ordem_id, valor=4000, forma="PIX"))

        ordem = self.repo.obter_ordem(ordem_id)
        self.assertEqual(ordem.pago, 4000)
        self.assertEqual(ordem.saldo, 6000)

    def test_ordem_quitada_sai_das_contas_a_receber(self) -> None:
        ordem_id = self._ordem()
        self.repo.registrar_pagamento(Pagamento(ordem_id=ordem_id, valor=10000, forma="PIX"))

        self.assertEqual(self.repo.ordens_com_saldo(), [])
        self.assertEqual(self.repo.indicadores().a_receber, 0)

    def test_ordem_cancelada_nao_entra_em_contas_a_receber(self) -> None:
        ordem_id = self._ordem()
        self.assertEqual(self.repo.indicadores().a_receber, 10000)

        self.repo.mudar_status(ordem_id, Status.CANCELADO)
        self.assertEqual(self.repo.indicadores().a_receber, 0)

    def test_resumo_do_periodo_calcula_lucro_pelo_custo_das_produtos(self) -> None:
        produto = self.repo.salvar_produto(
            Produto(codigo="P9", nome="Bateria", quantidade=10, custo=4000, preco=9000)
        )
        ordem_id = self._ordem()
        self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem_id,
                produto_id=produto,
                descricao="Bateria",
                quantidade=1,
                valor_unitario=9000,
            )
        )
        self.repo.mudar_status(ordem_id, Status.ENTREGUE)

        hoje = date.today()
        resumo = self.repo.resumo_periodo(hoje, hoje)

        self.assertEqual(resumo["faturado"], 19000)  # 100,00 de serviço + 90,00 de peça
        self.assertEqual(resumo["custo_produtos"], 4000)
        self.assertEqual(resumo["lucro"], 15000)
        self.assertEqual(resumo["ordens_entregues"], 1)

    def test_recebimentos_agrupados_por_forma(self) -> None:
        ordem_id = self._ordem()
        for valor, forma in (
            (3000, "PIX"),
            (2000, "PIX"),
            (1000, "DINHEIRO"),
        ):
            self.repo.registrar_pagamento(Pagamento(ordem_id=ordem_id, valor=valor, forma=forma))

        hoje = date.today()
        # A listagem devolve a forma cadastrada, não o código cru.
        resultado = {
            forma.codigo: valor for forma, valor in self.repo.recebimentos_por_forma(hoje, hoje)
        }

        self.assertEqual(resultado["PIX"], 5000)
        self.assertEqual(resultado["DINHEIRO"], 1000)

    def test_pagamento_fora_do_periodo_fica_de_fora(self) -> None:
        ordem_id = self._ordem()
        self.repo.registrar_pagamento(
            Pagamento(
                ordem_id=ordem_id,
                valor=5000,
                forma="PIX",
                pago_em=date.today() - timedelta(days=40),
            )
        )

        hoje = date.today()
        self.assertEqual(self.repo.resumo_periodo(hoje, hoje)["recebido"], 0)


class TestIndicadores(BaseComBanco):
    def test_painel_conta_cada_etapa(self) -> None:
        em_reparo = self._ordem()
        self.repo.mudar_status(em_reparo, Status.EM_REPARO)

        pronta = self._ordem()
        self.repo.mudar_status(pronta, Status.PRONTO)

        entregue = self._ordem()
        self.repo.mudar_status(entregue, Status.ENTREGUE)

        indicadores = self.repo.indicadores()
        self.assertEqual(indicadores.abertas, 2)
        self.assertEqual(indicadores.em_reparo, 1)
        self.assertEqual(indicadores.prontas, 1)


class TestDemonstracao(BaseComBanco):
    def test_dados_de_exemplo_formam_uma_loja_coerente(self) -> None:
        demonstracao.carregar(self.repo)

        indicadores = self.repo.indicadores()
        self.assertEqual(indicadores.clientes, 4)
        self.assertEqual(len(self.repo.listar_ordens()), 5)
        self.assertEqual(indicadores.abertas, 4)
        self.assertEqual(indicadores.prontas, 1)
        self.assertGreater(indicadores.a_receber, 0)
        self.assertGreater(indicadores.produtos_para_repor, 0)

    def test_produtos_usadas_sairam_do_estoque(self) -> None:
        demonstracao.carregar(self.repo)

        tela = next(p for p in self.repo.listar_produtos() if p.codigo == "TL-S22")
        self.assertEqual(tela.quantidade, 2)  # começou com 3, uma foi para a OS 1

    def test_limpar_apaga_registros_e_reinicia_numeracao(self) -> None:
        demonstracao.carregar(self.repo)
        demonstracao.limpar(self.repo)

        self.assertTrue(self.repo.vazio())
        self.assertEqual(self.repo.proximo_numero(), 1)


if __name__ == "__main__":
    unittest.main()
