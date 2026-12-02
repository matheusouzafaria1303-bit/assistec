"""Regras da loja: venda, estoque por IMEI, caixa, compra e contas a pagar.

Estes testes ficam na camada de dados. O que acontece na tela — bipar, receber,
fechar o caixa — está em :mod:`testes.test_loja_interface`.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from assistec import banco, demonstracao
from assistec.dominio import (
    Cliente,
    Compra,
    ContaAPagar,
    Fornecedor,
    ItemCompra,
    ItemVenda,
    MovimentoCaixa,
    OrigemCompra,
    Pagamento,
    Produto,
    SerieProduto,
    SituacaoSerie,
    StatusVenda,
    TipoMovimentoCaixa,
    TipoProduto,
)
from assistec.repositorio import SEM_VENDEDOR, Repositorio


class BaseLoja(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.capa = self.repo.salvar_produto(
            Produto(
                codigo="CAP",
                nome="Capa silicone",
                tipo=TipoProduto.ACESSORIO,
                codigo_barras="7890000000017",
                quantidade=10,
                estoque_minimo=3,
                custo=1000,
                preco=3000,
            )
        )
        self.servico = self.repo.salvar_produto(
            Produto(codigo="SRV", nome="Aplicar película", tipo=TipoProduto.SERVICO, preco=2000)
        )
        self.aparelho = self.repo.salvar_produto(
            Produto(
                codigo="APR",
                nome="Galaxy A15",
                tipo=TipoProduto.APARELHO,
                controla_serie=True,
                custo=90000,
                preco=139900,
            )
        )
        self.cliente = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))

    def tearDown(self) -> None:
        self.conexao.close()

    def _imei(self, numero: str, custo: int = 90000) -> int:
        return self.repo.registrar_serie(
            SerieProduto(produto_id=self.aparelho, serie=numero, custo=custo)
        )


class TestCatalogo(BaseLoja):
    def test_produto_e_encontrado_pelo_codigo_de_barras(self) -> None:
        self.assertEqual(self.repo.produto_por_codigo("7890000000017").id, self.capa)

    def test_produto_e_encontrado_pelo_codigo_interno(self) -> None:
        """Muita loja etiqueta com o próprio código, não com o EAN."""
        self.assertEqual(self.repo.produto_por_codigo("CAP").id, self.capa)

    def test_codigo_que_nao_existe_devolve_nada(self) -> None:
        self.assertIsNone(self.repo.produto_por_codigo("0000000000000"))
        self.assertIsNone(self.repo.produto_por_codigo("   "))

    def test_produto_inativo_nao_e_bipado_no_balcao(self) -> None:
        produto = self.repo.obter_produto(self.capa)
        produto.ativo = False
        self.repo.salvar_produto(produto)

        self.assertIsNone(self.repo.produto_por_codigo("7890000000017"))

    def test_servico_nunca_entra_no_alerta_de_reposicao(self) -> None:
        """Prestar de novo não consome nada da prateleira."""
        servico = self.repo.obter_produto(self.servico)
        self.assertEqual(servico.quantidade, 0)
        self.assertFalse(servico.precisa_repor)

    def test_margem_e_calculada_sobre_o_preco_de_venda(self) -> None:
        capa = self.repo.obter_produto(self.capa)
        self.assertEqual(capa.margem, 2000)
        self.assertAlmostEqual(capa.margem_percentual, 66.7, places=1)

    def test_filtro_por_tipo_separa_o_catalogo(self) -> None:
        acessorios = self.repo.listar_produtos(tipo=TipoProduto.ACESSORIO)
        self.assertEqual([p.id for p in acessorios], [self.capa])

    def test_busca_alcanca_marca_e_codigo_de_barras(self) -> None:
        encontrados = self.repo.listar_produtos("789000")
        self.assertIn(self.capa, [p.id for p in encontrados])


class TestSeriesEImei(BaseLoja):
    def test_saldo_do_aparelho_vem_da_contagem_de_imeis(self) -> None:
        self._imei("351000000000001")
        self._imei("351000000000002")

        self.assertEqual(self.repo.obter_produto(self.aparelho).quantidade, 2)

    def test_imei_repetido_e_recusado_pelo_banco(self) -> None:
        self._imei("351000000000001")
        with self.assertRaises(sqlite3.IntegrityError):
            self._imei("351000000000001")

    def test_imei_em_branco_e_recusado(self) -> None:
        with self.assertRaises(ValueError):
            self.repo.registrar_serie(SerieProduto(produto_id=self.aparelho, serie="  "))

    def test_aparelho_com_defeito_sai_do_saldo(self) -> None:
        serie = self._imei("351000000000001")
        self._imei("351000000000002")

        self.repo.mudar_situacao_da_serie(serie, SituacaoSerie.DEFEITO)

        self.assertEqual(self.repo.obter_produto(self.aparelho).quantidade, 1)
        self.assertEqual(len(self.repo.listar_series(self.aparelho, SituacaoSerie.ESTOQUE)), 1)

    def test_serie_guarda_o_custo_daquela_unidade(self) -> None:
        """Duas unidades do mesmo modelo podem ter custado diferente."""
        barato = self._imei("351000000000001", custo=85000)
        caro = self._imei("351000000000002", custo=95000)

        self.assertEqual(self.repo.obter_serie(barato).custo, 85000)
        self.assertEqual(self.repo.obter_serie(caro).custo, 95000)

    def test_serie_e_encontrada_pelo_numero(self) -> None:
        self._imei("351000000000001")
        self.assertEqual(self.repo.serie_por_numero("351000000000001").produto_id, self.aparelho)


class TestVenda(BaseLoja):
    def _venda_com_capa(self, quantidade: int = 1) -> int:
        venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.capa, quantidade=quantidade)
        )
        return venda

    def test_item_puxa_preco_e_custo_do_cadastro(self) -> None:
        venda = self._venda_com_capa()
        item = self.repo.obter_venda(venda).itens[0]

        self.assertEqual(item.valor_unitario, 3000)
        self.assertEqual(item.custo_unitario, 1000)
        self.assertEqual(item.descricao, "Capa silicone")

    def test_estoque_sai_ao_entrar_no_carrinho(self) -> None:
        """Enquanto está no carrinho, o produto não pode ser vendido de novo."""
        self._venda_com_capa(3)
        self.assertEqual(self.repo.obter_produto(self.capa).quantidade, 7)

    def test_retirar_item_devolve_ao_estoque(self) -> None:
        venda = self._venda_com_capa(2)
        item = self.repo.obter_venda(venda).itens[0]

        self.repo.remover_item_de_venda(item.id)

        self.assertEqual(self.repo.obter_produto(self.capa).quantidade, 10)
        self.assertEqual(self.repo.obter_venda(venda).itens, [])

    def test_servico_nao_mexe_no_estoque(self) -> None:
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.servico, quantidade=3)
        )
        self.assertEqual(self.repo.obter_produto(self.servico).quantidade, 0)

    def test_total_desconta_e_calcula_lucro(self) -> None:
        venda_id = self._venda_com_capa(2)
        venda = self.repo.obter_venda(venda_id)
        venda.desconto = 500
        self.repo.salvar_venda(venda)

        venda = self.repo.obter_venda(venda_id)
        self.assertEqual(venda.total_bruto, 6000)
        self.assertEqual(venda.total, 5500)
        self.assertEqual(venda.custo, 2000)
        self.assertEqual(venda.lucro, 3500)

    def test_desconto_maior_que_o_total_nao_gera_valor_negativo(self) -> None:
        venda_id = self._venda_com_capa()
        venda = self.repo.obter_venda(venda_id)
        venda.desconto = 999999
        self.repo.salvar_venda(venda)

        self.assertEqual(self.repo.obter_venda(venda_id).total, 0)

    def test_aparelho_sai_pelo_imei_escolhido(self) -> None:
        primeiro = self._imei("351000000000001")
        self._imei("351000000000002")

        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.aparelho, serie_id=primeiro)
        )

        serie = self.repo.obter_serie(primeiro)
        self.assertIs(serie.situacao, SituacaoSerie.VENDIDO)
        self.assertEqual(serie.venda_id, venda)
        self.assertEqual(self.repo.obter_produto(self.aparelho).quantidade, 1)

    def test_imei_ja_vendido_nao_entra_em_outra_venda(self) -> None:
        serie = self._imei("351000000000001")
        primeira = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=primeira, produto_id=self.aparelho, serie_id=serie)
        )

        segunda = self.repo.abrir_venda()
        with self.assertRaises(ValueError):
            self.repo.adicionar_item_de_venda(
                ItemVenda(venda_id=segunda, produto_id=self.aparelho, serie_id=serie)
            )

    def test_descricao_do_aparelho_guarda_o_imei(self) -> None:
        serie = self._imei("351000000000001")
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.aparelho, serie_id=serie)
        )

        self.assertIn("351000000000001", self.repo.obter_venda(venda).itens[0].descricao)

    def test_venda_concluida_marca_a_data(self) -> None:
        venda = self._venda_com_capa()
        self.repo.concluir_venda(venda)

        gravada = self.repo.obter_venda(venda)
        self.assertIs(gravada.status, StatusVenda.CONCLUIDA)
        self.assertEqual(gravada.concluida_em.date(), date.today())

    def test_devolucao_volta_estoque_imei_e_estorna_pagamento(self) -> None:
        serie = self._imei("351000000000001")
        venda = self.repo.abrir_venda(vendedor="Bia")
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.capa, quantidade=2)
        )
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.aparelho, serie_id=serie)
        )
        total = self.repo.obter_venda(venda).total
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=total, forma="PIX"))
        self.repo.concluir_venda(venda)

        self.repo.cancelar_venda(venda, "cliente desistiu")

        self.assertEqual(self.repo.obter_produto(self.capa).quantidade, 10)
        self.assertIs(self.repo.obter_serie(serie).situacao, SituacaoSerie.ESTOQUE)
        self.assertEqual(self.repo.listar_pagamentos(venda_id=venda), [])
        self.assertIs(self.repo.obter_venda(venda).status, StatusVenda.CANCELADA)

    def test_devolver_duas_vezes_nao_infla_o_estoque(self) -> None:
        venda = self._venda_com_capa(2)
        self.repo.cancelar_venda(venda, "engano")
        self.repo.cancelar_venda(venda, "de novo")

        self.assertEqual(self.repo.obter_produto(self.capa).quantidade, 10)

    def test_saldo_da_venda_acompanha_o_recebido(self) -> None:
        venda = self._venda_com_capa(2)
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=2000, forma="DINHEIRO"))

        gravada = self.repo.obter_venda(venda)
        self.assertEqual(gravada.pago, 2000)
        self.assertEqual(gravada.saldo, 4000)

    def test_pagamento_precisa_de_uma_origem(self) -> None:
        with self.assertRaises(ValueError):
            self.repo.registrar_pagamento(Pagamento(valor=1000, forma="PIX"))

    def test_numero_da_venda_nao_se_repete(self) -> None:
        numeros = {self.repo.obter_venda(self.repo.abrir_venda()).numero for _ in range(3)}
        self.assertEqual(len(numeros), 3)


class TestCaixa(BaseLoja):
    def test_abrir_duas_vezes_devolve_o_mesmo_caixa(self) -> None:
        """Dois caixas abertos dividiriam o movimento do dia."""
        primeiro = self.repo.abrir_caixa(fundo=10000, por="Bia")
        segundo = self.repo.abrir_caixa(fundo=50000, por="Rafael")

        self.assertEqual(primeiro, segundo)
        self.assertEqual(self.repo.obter_caixa(primeiro).fundo, 10000)

    def test_pagamento_cai_no_caixa_aberto(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000)
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.capa))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=3000, forma="DINHEIRO"))

        self.assertEqual(self.repo.resumo_do_caixa(caixa)["em_especie"], 3000)

    def test_so_o_dinheiro_conta_na_gaveta(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000)
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.capa))

        for forma, valor in (
            ("DINHEIRO", 3000),
            ("PIX", 5000),
            ("CREDITO", 7000),
        ):
            self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=valor, forma=forma))

        resumo = self.repo.resumo_do_caixa(caixa)
        self.assertEqual(resumo["recebido"], 15000)
        self.assertEqual(resumo["em_especie"], 3000)
        self.assertEqual(resumo["esperado"], 13000)  # fundo + dinheiro

    def test_sangria_e_suprimento_mexem_no_esperado(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000)
        self.repo.registrar_movimento_de_caixa(
            MovimentoCaixa(caixa_id=caixa, tipo=TipoMovimentoCaixa.SUPRIMENTO, valor=5000)
        )
        self.repo.registrar_movimento_de_caixa(
            MovimentoCaixa(caixa_id=caixa, tipo=TipoMovimentoCaixa.SANGRIA, valor=2000)
        )

        self.assertEqual(self.repo.resumo_do_caixa(caixa)["esperado"], 13000)

    def test_movimento_sem_valor_e_recusado(self) -> None:
        caixa = self.repo.abrir_caixa()
        with self.assertRaises(ValueError):
            self.repo.registrar_movimento_de_caixa(
                MovimentoCaixa(caixa_id=caixa, tipo=TipoMovimentoCaixa.SANGRIA, valor=0)
            )

    def test_fechamento_guarda_a_diferenca(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000, por="Bia")
        self.repo.fechar_caixa(caixa, contado=9500, por="Bia", observacao="faltou troco")

        resumo = self.repo.resumo_do_caixa(caixa)
        self.assertEqual(resumo["diferenca"], -500)
        self.assertFalse(resumo["caixa"].aberto)
        self.assertIsNone(self.repo.caixa_aberto())

    def test_caixa_ja_fechado_nao_fecha_de_novo(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000)
        self.repo.fechar_caixa(caixa, contado=10000)
        self.repo.fechar_caixa(caixa, contado=999)

        self.assertEqual(self.repo.obter_caixa(caixa).contado, 10000)

    def test_venda_sem_caixa_aberto_nao_quebra(self) -> None:
        """A loja pode ter esquecido de abrir; a venda não pode ser perdida."""
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.capa))
        pagamento = self.repo.registrar_pagamento(
            Pagamento(venda_id=venda, valor=3000, forma="DINHEIRO")
        )

        self.assertGreater(pagamento, 0)
        self.assertEqual(self.repo.obter_venda(venda).pago, 3000)


class TestCompras(BaseLoja):
    def setUp(self) -> None:
        super().setUp()
        self.fornecedor = self.repo.salvar_fornecedor(Fornecedor(nome="Mobile SP"))

    def test_entrada_soma_no_estoque_e_atualiza_o_custo(self) -> None:
        self.repo.registrar_compra(
            Compra(
                fornecedor_id=self.fornecedor,
                documento="NF 10",
                itens=[ItemCompra(produto_id=self.capa, quantidade=5, custo_unitario=1400)],
            )
        )

        produto = self.repo.obter_produto(self.capa)
        self.assertEqual(produto.quantidade, 15)
        self.assertEqual(produto.custo, 1400)

    def test_entrada_de_aparelho_cria_um_imei_por_unidade(self) -> None:
        self.repo.registrar_compra(
            Compra(
                fornecedor_id=self.fornecedor,
                itens=[
                    ItemCompra(
                        produto_id=self.aparelho,
                        quantidade=2,
                        custo_unitario=88000,
                        series=["351000000000001", "351000000000002"],
                    )
                ],
            )
        )

        series = self.repo.listar_series(self.aparelho)
        self.assertEqual(len(series), 2)
        self.assertEqual({s.custo for s in series}, {88000})
        self.assertEqual(self.repo.obter_produto(self.aparelho).quantidade, 2)

    def test_total_da_compra_soma_o_frete(self) -> None:
        compra_id = self.repo.registrar_compra(
            Compra(
                fornecedor_id=self.fornecedor,
                frete=3000,
                itens=[ItemCompra(produto_id=self.capa, quantidade=2, custo_unitario=1000)],
            )
        )

        self.assertEqual(self.repo.obter_compra(compra_id).total, 5000)

    def test_aparelho_usado_entra_pelo_cliente(self) -> None:
        """A troca é uma compra: o aparelho do cliente vira estoque."""
        compra_id = self.repo.registrar_compra(
            Compra(
                origem=OrigemCompra.CLIENTE,
                cliente_id=self.cliente,
                itens=[
                    ItemCompra(
                        produto_id=self.aparelho,
                        quantidade=1,
                        custo_unitario=70000,
                        series=["351000000000009"],
                    )
                ],
            )
        )

        compra = self.repo.obter_compra(compra_id)
        self.assertEqual(compra.origem_nome, "Ana")
        self.assertEqual(self.repo.serie_por_numero("351000000000009").custo, 70000)

    def test_fornecedor_com_entrada_e_detectado_antes_da_exclusao(self) -> None:
        self.repo.registrar_compra(
            Compra(
                fornecedor_id=self.fornecedor,
                itens=[ItemCompra(produto_id=self.capa, quantidade=1, custo_unitario=1000)],
            )
        )

        self.assertEqual(self.repo.fornecedor_tem_compras(self.fornecedor), 1)
        self.assertEqual(self.repo.entradas_por_fornecedor()[self.fornecedor], 1)

    def test_produto_inexistente_na_entrada_e_recusado(self) -> None:
        with self.assertRaises(ValueError):
            self.repo.adicionar_item_de_compra(1, ItemCompra(produto_id=99999, quantidade=1))


class TestContasAPagar(BaseLoja):
    def test_conta_vencida_e_identificada(self) -> None:
        conta_id = self.repo.salvar_conta(
            ContaAPagar(descricao="Energia", valor=20000, vencimento=date.today() - timedelta(2))
        )

        conta = self.repo.obter_conta(conta_id)
        self.assertTrue(conta.vencida)
        self.assertFalse(conta.paga)
        self.assertEqual(conta.dias_para_vencer, -2)

    def test_baixa_grava_forma_e_data(self) -> None:
        conta_id = self.repo.salvar_conta(ContaAPagar(descricao="Aluguel", valor=280000))
        self.repo.quitar_conta(conta_id, "TRANSFERENCIA")

        conta = self.repo.obter_conta(conta_id)
        self.assertTrue(conta.paga)
        self.assertEqual(conta.forma, "TRANSFERENCIA")
        self.assertFalse(conta.vencida)

    def test_desfazer_baixa_devolve_a_conta_para_a_lista(self) -> None:
        conta_id = self.repo.salvar_conta(ContaAPagar(descricao="Internet", valor=19900))
        self.repo.quitar_conta(conta_id, "PIX")
        self.repo.reabrir_conta(conta_id)

        conta = self.repo.obter_conta(conta_id)
        self.assertFalse(conta.paga)
        self.assertEqual(conta.forma, "")

    def test_filtro_traz_apenas_as_que_faltam_pagar(self) -> None:
        aberta = self.repo.salvar_conta(ContaAPagar(descricao="Aberta", valor=100))
        paga = self.repo.salvar_conta(ContaAPagar(descricao="Paga", valor=100))
        self.repo.quitar_conta(paga, "PIX")

        abertas = [c.id for c in self.repo.listar_contas(apenas_abertas=True)]
        self.assertEqual(abertas, [aberta])

    def test_conta_da_compra_some_junto_com_ela(self) -> None:
        fornecedor = self.repo.salvar_fornecedor(Fornecedor(nome="Mobile SP"))
        compra_id = self.repo.registrar_compra(
            Compra(
                fornecedor_id=fornecedor,
                itens=[ItemCompra(produto_id=self.capa, quantidade=1, custo_unitario=1000)],
            )
        )
        self.repo.salvar_conta(ContaAPagar(descricao="Entrada", valor=1000, compra_id=compra_id))

        with self.repo.conexao:
            self.repo.conexao.execute("DELETE FROM compras WHERE id=?", (compra_id,))

        self.assertEqual(self.repo.listar_contas(), [])


class TestRelatoriosDaLoja(BaseLoja):
    def _vender(self, vendedor: str, quantidade: int, forma="PIX") -> int:
        venda = self.repo.abrir_venda(vendedor=vendedor)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.capa, quantidade=quantidade)
        )
        total = self.repo.obter_venda(venda).total
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=total, forma=forma))
        self.repo.concluir_venda(venda)
        return venda

    def test_mais_vendidos_soma_unidades_e_lucro(self) -> None:
        self._vender("Bia", 2)
        self._vender("Rafael", 3)

        hoje = date.today()
        linha = self.repo.produtos_mais_vendidos(hoje, hoje)[0]

        self.assertEqual(linha["unidades"], 5)
        self.assertEqual(linha["faturado"], 15000)
        self.assertEqual(linha["custo"], 5000)
        self.assertEqual(linha["lucro"], 10000)

    def test_carrinho_aberto_nao_conta_como_faturamento(self) -> None:
        venda = self.repo.abrir_venda(vendedor="Bia")
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.capa))

        hoje = date.today()
        self.assertEqual(self.repo.produtos_mais_vendidos(hoje, hoje), [])
        self.assertEqual(self.repo.resumo_de_vendas(hoje, hoje)["vendas"], 0)

    def test_desempenho_por_vendedor_separa_cada_um(self) -> None:
        self._vender("Bia", 2)
        self._vender("Bia", 1)
        self._vender("Rafael", 4)

        hoje = date.today()
        relatorio = {d["vendedor"]: d for d in self.repo.desempenho_por_vendedor(hoje, hoje)}

        self.assertEqual(relatorio["Bia"]["vendas"], 2)
        self.assertEqual(relatorio["Bia"]["itens"], 3)
        self.assertEqual(relatorio["Rafael"]["faturado"], 12000)

    def test_comissao_usa_o_percentual_das_preferencias(self) -> None:
        self.repo.gravar_config("comissoes", '{"Bia": 5}')
        self._vender("Bia", 10)

        hoje = date.today()
        linha = next(
            d for d in self.repo.desempenho_por_vendedor(hoje, hoje) if d["vendedor"] == "Bia"
        )

        self.assertEqual(linha["faturado"], 30000)
        self.assertEqual(linha["percentual"], 5.0)
        self.assertEqual(linha["comissao"], 1500)

    def test_vendedor_sem_percentual_aparece_com_comissao_zero(self) -> None:
        self._vender("Rafael", 1)

        hoje = date.today()
        linha = next(
            d for d in self.repo.desempenho_por_vendedor(hoje, hoje) if d["vendedor"] == "Rafael"
        )
        self.assertEqual(linha["comissao"], 0)

    def test_venda_sem_vendedor_aparece_separada(self) -> None:
        self._vender("", 1)

        hoje = date.today()
        nomes = [d["vendedor"] for d in self.repo.desempenho_por_vendedor(hoje, hoje)]
        self.assertIn(SEM_VENDEDOR, nomes)

    def test_comissao_com_percentual_invalido_e_ignorada(self) -> None:
        self.repo.gravar_config("comissoes", "isto não é json")
        self.assertEqual(self.repo.percentuais_de_comissao(), {})

    def test_resumo_separa_as_formas_de_pagamento(self) -> None:
        self._vender("Bia", 1, "PIX")
        self._vender("Bia", 1, "DINHEIRO")

        hoje = date.today()
        formas = {
            forma.codigo: valor
            for forma, valor in self.repo.resumo_de_vendas(hoje, hoje)["por_forma"].items()
        }

        self.assertEqual(formas["PIX"], 3000)
        self.assertEqual(formas["DINHEIRO"], 3000)

    def test_valor_do_estoque_ignora_servico(self) -> None:
        valores = self.repo.valor_do_estoque()

        # 10 capas a R$ 10,00 de custo; o serviço não tem saldo.
        self.assertEqual(valores["custo"], 10000)
        self.assertEqual(valores["venda"], 30000)
        self.assertEqual(valores["lucro_potencial"], 20000)

    def test_indicadores_trazem_o_lado_loja(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=10000)
        self._vender("Bia", 1, "DINHEIRO")
        self.repo.salvar_conta(
            ContaAPagar(descricao="Vencida", valor=100, vencimento=date.today() - timedelta(1))
        )

        indicadores = self.repo.indicadores()

        self.assertEqual(indicadores.vendas_hoje, 1)
        self.assertEqual(indicadores.faturamento_vendas_hoje, 3000)
        self.assertTrue(indicadores.caixa_aberto)
        self.assertEqual(indicadores.saldo_do_caixa, 13000)
        self.assertEqual(indicadores.contas_vencidas, 1)
        self.assertEqual(self.repo.resumo_do_caixa(caixa)["vendas"], 1)


class TestPagamentosDosDoisLados(BaseLoja):
    def test_listagem_traz_ordem_e_venda_com_o_documento_pronto(self) -> None:
        from assistec.dominio import Aparelho, OrdemServico

        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Samsung", modelo="A54")
        )
        ordem = self.repo.criar_ordem(
            OrdemServico(cliente_id=self.cliente, aparelho_id=aparelho, defeito="x")
        )
        self.repo.registrar_pagamento(Pagamento(ordem_id=ordem, valor=5000, forma="PIX"))

        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.capa))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=3000, forma="DINHEIRO"))

        documentos = {p["documento"] for p in self.repo.listar_pagamentos()}
        self.assertEqual(documentos, {"OS-00001", "V-00001"})

        somente_os = self.repo.listar_pagamentos(somente_ordens=True)
        self.assertEqual([p["documento"] for p in somente_os], ["OS-00001"])


class TestMigracaoDaLoja(unittest.TestCase):
    """Um banco da versão anterior precisa virar loja sem perder registro."""

    ESQUEMA_ANTIGO = """
    CREATE TABLE clientes (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL,
        documento TEXT NOT NULL DEFAULT '', telefone TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '', endereco TEXT NOT NULL DEFAULT '',
        cidade TEXT NOT NULL DEFAULT '', observacoes TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE aparelhos (id INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL DEFAULT 'Celular', marca TEXT NOT NULL DEFAULT '',
        modelo TEXT NOT NULL DEFAULT '', serie TEXT NOT NULL DEFAULT '',
        cor TEXT NOT NULL DEFAULT '', acessorios TEXT NOT NULL DEFAULT '',
        senha TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE pecas (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT NOT NULL UNIQUE,
        nome TEXT NOT NULL, categoria TEXT NOT NULL DEFAULT '',
        quantidade INTEGER NOT NULL DEFAULT 0, estoque_minimo INTEGER NOT NULL DEFAULT 0,
        custo INTEGER NOT NULL DEFAULT 0, preco INTEGER NOT NULL DEFAULT 0,
        fornecedor TEXT NOT NULL DEFAULT '', localizacao TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE ordens (id INTEGER PRIMARY KEY AUTOINCREMENT, numero INTEGER NOT NULL UNIQUE,
        cliente_id INTEGER NOT NULL REFERENCES clientes(id),
        aparelho_id INTEGER NOT NULL REFERENCES aparelhos(id),
        defeito TEXT NOT NULL DEFAULT '', laudo TEXT NOT NULL DEFAULT '',
        solucao TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'ORCAMENTO',
        prioridade TEXT NOT NULL DEFAULT 'NORMAL', tecnico TEXT NOT NULL DEFAULT '',
        entrada_em TEXT NOT NULL, previsao_em TEXT, entregue_em TEXT,
        valor_servico INTEGER NOT NULL DEFAULT 0, desconto INTEGER NOT NULL DEFAULT 0,
        garantia_dias INTEGER NOT NULL DEFAULT 90, observacoes TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE itens_os (id INTEGER PRIMARY KEY AUTOINCREMENT,
        ordem_id INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
        peca_id INTEGER REFERENCES pecas(id) ON DELETE SET NULL,
        descricao TEXT NOT NULL, quantidade INTEGER NOT NULL DEFAULT 1,
        valor_unitario INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE movimentos (id INTEGER PRIMARY KEY AUTOINCREMENT,
        peca_id INTEGER NOT NULL REFERENCES pecas(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL, quantidade INTEGER NOT NULL, motivo TEXT NOT NULL DEFAULT '',
        ordem_id INTEGER REFERENCES ordens(id) ON DELETE SET NULL,
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE pagamentos (id INTEGER PRIMARY KEY AUTOINCREMENT,
        ordem_id INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
        valor INTEGER NOT NULL, forma TEXT NOT NULL, pago_em TEXT NOT NULL,
        observacao TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')));

    CREATE TABLE historico_os (id INTEGER PRIMARY KEY AUTOINCREMENT,
        ordem_id INTEGER NOT NULL REFERENCES ordens(id) ON DELETE CASCADE,
        de_status TEXT, para_status TEXT NOT NULL,
        em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        por TEXT NOT NULL DEFAULT '', nota TEXT NOT NULL DEFAULT '');

    CREATE TABLE config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
    PRAGMA user_version = 3;
    """

    def setUp(self) -> None:
        self.caminho = Path(tempfile.mkdtemp()) / "antigo.db"

        antigo = sqlite3.connect(self.caminho)
        antigo.executescript(self.ESQUEMA_ANTIGO)
        antigo.execute("INSERT INTO clientes (nome, telefone) VALUES ('Ana', '11999')")
        antigo.execute(
            """INSERT INTO pecas (codigo, nome, quantidade, custo, preco)
               VALUES ('TL-1', 'Tela', 4, 40000, 78000)"""
        )
        antigo.execute(
            """INSERT INTO aparelhos (cliente_id, marca, modelo)
               VALUES (1, 'Samsung', 'A54')"""
        )
        antigo.execute(
            """INSERT INTO ordens (numero, cliente_id, aparelho_id, defeito, entrada_em,
               valor_servico) VALUES (1, 1, 1, 'Não liga', date('now'), 15000)"""
        )
        antigo.execute(
            """INSERT INTO itens_os (ordem_id, peca_id, descricao, quantidade, valor_unitario)
               VALUES (1, 1, 'Tela', 1, 78000)"""
        )
        antigo.execute(
            """INSERT INTO pagamentos (ordem_id, valor, forma, pago_em)
               VALUES (1, 5000, 'PIX', date('now'))"""
        )
        antigo.commit()
        antigo.close()

    def test_banco_antigo_vira_loja_sem_perder_registros(self) -> None:
        conexao = banco.conectar(self.caminho)
        repo = Repositorio(conexao)

        # O banco antigo é levado até a versão atual, seja qual for.
        self.assertEqual(conexao.execute("PRAGMA user_version").fetchone()[0], banco.VERSAO_ESQUEMA)

        produtos = repo.listar_produtos()
        self.assertEqual(len(produtos), 1)
        self.assertEqual(produtos[0].nome, "Tela")
        self.assertEqual(produtos[0].quantidade, 4)
        # Quem não tinha tipo vira peça de reparo.
        self.assertIs(produtos[0].tipo, TipoProduto.PECA)

        ordem = repo.listar_ordens()[0]
        self.assertEqual(ordem.total_itens, 78000)
        self.assertEqual(ordem.pago, 5000)

        # O item da ordem continua ligado ao mesmo produto.
        self.assertEqual(repo.listar_itens(ordem.id)[0].produto_id, produtos[0].id)

        conexao.close()

    def test_o_banco_migrado_guarda_a_avaliacao_do_seminovo(self) -> None:
        """A versão 5 acrescentou grau, bateria e laudo nas unidades."""
        conexao = banco.conectar(self.caminho)
        repo = Repositorio(conexao)

        produto = repo.salvar_produto(
            Produto(
                codigo="APR-USADO",
                nome="Galaxy S21",
                tipo=TipoProduto.APARELHO,
                controla_serie=True,
            )
        )
        repo.registrar_serie(
            SerieProduto(
                produto_id=produto,
                serie="351555000099000",
                custo=110000,
                grau="B",
                saude_bateria=87,
                avaliacao="Tela com marca leve.",
            )
        )

        gravada = repo.serie_por_numero("351555000099000")
        self.assertEqual(gravada.grau, "B")
        self.assertEqual(gravada.saude_bateria, 87)
        self.assertIn("Grau B", gravada.descricao_do_estado)
        conexao.close()

    def test_a_tabela_antiga_de_pecas_e_removida(self) -> None:
        conexao = banco.conectar(self.caminho)
        tabelas = {
            linha["name"]
            for linha in conexao.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }

        self.assertNotIn("pecas", tabelas)
        self.assertNotIn("pagamentos_antigos", tabelas)
        self.assertIn("produtos", tabelas)
        conexao.close()

    def test_a_loja_funciona_no_banco_migrado(self) -> None:
        conexao = banco.conectar(self.caminho)
        repo = Repositorio(conexao)

        produto = repo.listar_produtos()[0]
        venda = repo.abrir_venda(vendedor="Bia")
        repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=produto.id))
        repo.registrar_pagamento(Pagamento(venda_id=venda, valor=78000, forma="DINHEIRO"))
        repo.concluir_venda(venda)

        self.assertEqual(repo.obter_produto(produto.id).quantidade, 3)
        self.assertEqual(len(repo.listar_pagamentos()), 2)
        conexao.close()

    def test_abrir_duas_vezes_nao_migra_de_novo(self) -> None:
        banco.conectar(self.caminho).close()
        conexao = banco.conectar(self.caminho)

        self.assertEqual(len(Repositorio(conexao).listar_produtos()), 1)
        conexao.close()


class TestDemonstracaoDaLoja(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        demonstracao.carregar(self.repo)

    def tearDown(self) -> None:
        self.conexao.close()

    def test_a_loja_de_exemplo_tem_venda_caixa_e_conta(self) -> None:
        self.assertGreater(len(self.repo.listar_vendas(status=StatusVenda.CONCLUIDA)), 0)
        self.assertIsNotNone(self.repo.caixa_aberto())
        self.assertGreater(len(self.repo.listar_contas(apenas_abertas=True)), 0)
        self.assertGreater(len(self.repo.listar_fornecedores()), 0)

    def test_o_exemplo_cobre_os_quatro_tipos_de_produto(self) -> None:
        tipos = {p.tipo for p in self.repo.listar_produtos()}
        self.assertEqual(tipos, set(TipoProduto))

    def test_carregar_duas_vezes_nao_duplica_a_loja(self) -> None:
        antes = len(self.repo.listar_vendas()), len(self.repo.listar_produtos())
        demonstracao.carregar(self.repo)

        self.assertEqual((len(self.repo.listar_vendas()), len(self.repo.listar_produtos())), antes)

    def test_limpar_apaga_tambem_o_que_a_loja_criou(self) -> None:
        demonstracao.limpar(self.repo)

        self.assertEqual(self.repo.listar_vendas(), [])
        self.assertEqual(self.repo.listar_compras(), [])
        self.assertEqual(self.repo.listar_caixas(), [])
        self.assertEqual(self.repo.listar_series(), [])
        self.assertEqual(self.repo.listar_contas(), [])
        self.assertEqual(self.repo.listar_fornecedores(), [])

    def test_o_caixa_do_exemplo_fecha_com_o_que_foi_recebido(self) -> None:
        caixa = self.repo.caixa_aberto()
        resumo = self.repo.resumo_do_caixa(caixa.id)

        esperado = (
            resumo["fundo"] + resumo["em_especie"] + resumo["suprimentos"] - resumo["sangrias"]
        )
        self.assertEqual(resumo["esperado"], esperado)
        self.assertGreater(resumo["vendas"], 0)


if __name__ == "__main__":
    unittest.main()
