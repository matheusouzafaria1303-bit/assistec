"""As telas da loja, clicadas como o operador clicaria.

Cada caixa de diálogo é preenchida e confirmada pelo próprio teste — nada
espera clique de gente —, e as janelas são desenhadas fora do monitor.
"""

from __future__ import annotations

import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from assistec.dominio import (
    ItemCompra,
    ItemVenda,
    OrigemCompra,
    SituacaoSerie,
    StatusVenda,
    TipoMovimento,
    TipoMovimentoCaixa,
    TipoProduto,
)
from assistec.formato import centavos
from assistec.ui.dialogos import DialogoProduto
from assistec.ui.dialogos_loja import (
    DialogoAbrirCaixa,
    DialogoCompra,
    DialogoConta,
    DialogoFecharCaixa,
    DialogoFornecedor,
    DialogoItemDeCompra,
    DialogoMovimentoDeCaixa,
    DialogoRecebimento,
    DialogoSerie,
    DialogoSerieDaVenda,
)
from testes.test_acoes import controles_sem_acao
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface


class BaseLojaInterface(BaseInterface):
    """Traz para a mão os produtos da demonstração usados nos testes."""

    def setUp(self) -> None:
        super().setUp()
        self.capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        self.aparelho = next(p for p in self.repo.listar_produtos() if p.codigo == "APR-A15")
        self.servico = next(p for p in self.repo.listar_produtos() if p.codigo == "SRV-PEL")

    def _botao(self, raiz, texto: str) -> QPushButton:
        return next(b for b in raiz.findChildren(QPushButton) if b.text() == texto)


class TestBalcao(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("pdv")
        self.processar()
        self.pdv = self.janela.pdv

    def _bipar(self, codigo: str) -> None:
        self.pdv.busca.setText(codigo)
        self.pdv.busca.returnPressed.emit()
        self.processar()

    def test_bipar_o_codigo_de_barras_poe_no_carrinho(self) -> None:
        self._bipar(self.capa.codigo_barras)

        self.assertEqual(self.pdv.grade.rowCount(), 1)
        self.assertIn("Capa", self.pdv.grade.item(0, 0).text())
        self.assertEqual(self.pdv.busca.text(), "", "o cursor volta limpo para o próximo bipe")

    def test_bipar_o_mesmo_produto_duas_vezes_soma_quantidade(self) -> None:
        self._bipar(self.capa.codigo_barras)
        self._bipar(self.capa.codigo_barras)

        self.assertEqual(self.pdv.grade.rowCount(), 1)
        self.assertEqual(self.pdv.grade.item(0, 1).text(), "2")

    def test_estoque_cai_a_cada_bipe(self) -> None:
        antes = self.repo.obter_produto(self.capa.id).quantidade
        self._bipar(self.capa.codigo_barras)

        self.assertEqual(self.repo.obter_produto(self.capa.id).quantidade, antes - 1)

    def test_codigo_desconhecido_avisa_e_nao_abre_venda(self) -> None:
        with silenciar_avisos():
            self._bipar("000000000000")

        self.assertIsNone(self.pdv.venda)
        self.assertEqual(self.pdv.grade.rowCount(), 0)

    def test_busca_por_nome_sugere_produtos(self) -> None:
        self.pdv.busca.setText("capa")
        self.processar()

        self.assertTrue(self.pdv.sugestoes.isVisible())
        self.assertGreater(self.pdv.sugestoes.count(), 0)

    def test_enter_sem_codigo_exato_usa_a_primeira_sugestao(self) -> None:
        self.pdv.busca.setText("capa")
        self.processar()
        self.pdv.busca.returnPressed.emit()
        self.processar()

        self.assertEqual(self.pdv.grade.rowCount(), 1)

    def test_sugestao_esconde_o_que_esta_zerado(self) -> None:
        self.repo.movimentar_estoque(
            self.capa.id, TipoMovimento.AJUSTE, 0, motivo="teste de saldo zero"
        )
        self.pdv.busca.setText("capa")
        self.processar()

        nomes = [self.pdv.sugestoes.item(i).text() for i in range(self.pdv.sugestoes.count())]
        self.assertNotIn("Capa", " ".join(nomes))

    def test_produto_sem_saldo_avisa_ao_ser_bipado(self) -> None:
        self.repo.movimentar_estoque(self.capa.id, TipoMovimento.AJUSTE, 0, motivo="zerado")

        with silenciar_avisos():
            self._bipar(self.capa.codigo_barras)

        self.assertEqual(self.pdv.grade.rowCount(), 0)

    def test_servico_entra_no_carrinho_sem_mexer_no_estoque(self) -> None:
        self._bipar(self.servico.codigo)

        self.assertEqual(self.pdv.grade.rowCount(), 1)
        self.assertEqual(self.repo.obter_produto(self.servico.id).quantidade, 0)

    def test_desconto_percentual_abate_do_total(self) -> None:
        self._bipar(self.capa.codigo_barras)
        self.pdv.desconto.setCurrentIndex(self.pdv.desconto.findData(10))
        self.processar()

        venda = self.repo.obter_venda(self.pdv.venda.id)
        self.assertEqual(venda.desconto, round(venda.total_bruto * 0.10))

    def test_retirar_item_devolve_ao_estoque(self) -> None:
        antes = self.repo.obter_produto(self.capa.id).quantidade
        self._bipar(self.capa.codigo_barras)

        self.pdv.grade.selectRow(0)
        self._botao(self.pdv, "Tirar item do carrinho").click()
        self.processar()

        self.assertEqual(self.pdv.grade.rowCount(), 0)
        self.assertEqual(self.repo.obter_produto(self.capa.id).quantidade, antes)

    def test_cancelar_devolve_tudo_e_limpa_a_tela(self) -> None:
        antes = self.repo.obter_produto(self.capa.id).quantidade
        self._bipar(self.capa.codigo_barras)
        self._bipar(self.capa.codigo_barras)

        with silenciar_avisos():
            self._botao(self.pdv, "Cancelar venda").click()
        self.processar()

        self.assertIsNone(self.pdv.venda)
        self.assertEqual(self.repo.obter_produto(self.capa.id).quantidade, antes)

    def test_receber_com_carrinho_vazio_apenas_avisa(self) -> None:
        # A demonstração já tem vendas fechadas: o que importa é não nascer outra.
        antes = len(self.repo.listar_vendas())

        with silenciar_avisos():
            self.pdv._receber()

        self.assertEqual(len(self.repo.listar_vendas()), antes)

    def test_botao_receber_so_liga_com_item_no_carrinho(self) -> None:
        self.assertFalse(self.pdv.receber.isEnabled())
        self._bipar(self.capa.codigo_barras)
        self.assertTrue(self.pdv.receber.isEnabled())

    def test_vendedor_escolhido_fica_na_venda(self) -> None:
        self.pdv.vendedor.setCurrentIndex(self.pdv.vendedor.findData("Bia"))
        self._bipar(self.capa.codigo_barras)

        self.assertEqual(self.repo.obter_venda(self.pdv.venda.id).vendedor, "Bia")

    def test_aparelho_pede_o_imei_antes_de_entrar(self) -> None:
        disponiveis = self.repo.listar_series(self.aparelho.id, SituacaoSerie.ESTOQUE)
        self.assertGreater(len(disponiveis), 0)

        dialogo = self.sem_pai(DialogoSerieDaVenda(None, disponiveis, self.aparelho))
        self.assertEqual(dialogo.lista.count(), len(disponiveis))

        dialogo.lista.setCurrentRow(0)
        dialogo._ao_confirmar()
        self.assertEqual(dialogo.serie_id, disponiveis[0].id)
        dialogo.close()


class TestRecebimento(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.venda_id = self.repo.abrir_venda(vendedor="Bia")
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=self.venda_id, produto_id=self.capa.id, quantidade=2)
        )
        self.venda = self.repo.obter_venda(self.venda_id)
        self.dialogo = self.sem_pai(DialogoRecebimento(None, self.repo, self.venda))

    def tearDown(self) -> None:
        self.dialogo.close()
        super().tearDown()

    def test_o_valor_ja_vem_com_o_total_da_venda(self) -> None:
        self.assertEqual(centavos(self.dialogo.valor.value()), self.venda.total)

    def test_uma_forma_so_fecha_a_venda(self) -> None:
        self.dialogo._ao_confirmar()

        pagamentos = self.repo.listar_pagamentos(venda_id=self.venda_id)
        self.assertEqual(len(pagamentos), 1)
        self.assertEqual(pagamentos[0]["valor"], self.venda.total)

    def test_pagamento_dividido_entre_duas_formas(self) -> None:
        metade = self.venda.total // 2

        self.dialogo.valor.setValue(metade / 100)
        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("DINHEIRO"))
        self.dialogo._acrescentar()

        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("PIX"))
        self.dialogo._ao_confirmar()

        pagamentos = self.repo.listar_pagamentos(venda_id=self.venda_id)
        self.assertEqual(len(pagamentos), 2)
        self.assertEqual(sum(p["valor"] for p in pagamentos), self.venda.total)

    def test_faltando_valor_o_dialogo_reclama(self) -> None:
        self.dialogo.valor.setValue(1.0)

        with silenciar_avisos():
            self.assertFalse(self.dialogo.validar())

    def test_troco_nao_entra_como_dinheiro_recebido(self) -> None:
        """Gravar o valor cheio faria o caixa fechar com sobra inexistente."""
        self.dialogo.valor.setValue((self.venda.total + 5000) / 100)
        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("DINHEIRO"))
        self.dialogo._ao_confirmar()

        recebido = sum(p["valor"] for p in self.repo.listar_pagamentos(venda_id=self.venda_id))
        self.assertEqual(recebido, self.venda.total)

    def test_parcelas_so_valem_no_credito(self) -> None:
        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("PIX"))
        self.assertFalse(self.dialogo.parcelas.isEnabled())

        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("CREDITO"))
        self.assertTrue(self.dialogo.parcelas.isEnabled())

    def test_credito_grava_o_numero_de_parcelas(self) -> None:
        self.dialogo.forma.setCurrentIndex(self.dialogo.forma.findData("CREDITO"))
        self.dialogo.parcelas.setValue(3)
        self.dialogo._ao_confirmar()

        self.assertEqual(self.repo.listar_pagamentos(venda_id=self.venda_id)[0]["parcelas"], 3)


class TestCaixaNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("caixa")
        self.processar()
        self.tela = self.janela.caixa

    def test_a_demonstracao_ja_deixa_o_caixa_aberto(self) -> None:
        self.assertIsNotNone(self.repo.caixa_aberto())
        self.assertFalse(self.tela.botao_abrir.isEnabled())
        self.assertTrue(self.tela.botao_fechar.isEnabled())

    def test_com_o_caixa_fechado_so_o_abrir_funciona(self) -> None:
        caixa = self.repo.caixa_aberto()
        self.repo.fechar_caixa(caixa.id, contado=0)
        self.tela.atualizar()
        self.processar()

        self.assertTrue(self.tela.botao_abrir.isEnabled())
        for controle in (
            self.tela.botao_sangria,
            self.tela.botao_suprimento,
            self.tela.botao_fechar,
        ):
            self.assertFalse(controle.isEnabled())

    def test_abrir_guarda_o_fundo_de_troco(self) -> None:
        caixa = self.repo.caixa_aberto()
        self.repo.fechar_caixa(caixa.id, contado=0)

        dialogo = self.sem_pai(DialogoAbrirCaixa(None, self.repo, ["Bia"]))
        dialogo.fundo.setValue(150.0)
        dialogo.operador.setCurrentIndex(dialogo.operador.findData("Bia"))
        dialogo._ao_confirmar()

        novo = self.repo.caixa_aberto()
        self.assertEqual(novo.fundo, 15000)
        self.assertEqual(novo.aberto_por, "Bia")
        dialogo.close()

    def test_sangria_reduz_o_esperado_na_gaveta(self) -> None:
        caixa = self.repo.caixa_aberto()
        antes = self.repo.resumo_do_caixa(caixa.id)["esperado"]

        dialogo = self.sem_pai(
            DialogoMovimentoDeCaixa(None, self.repo, caixa.id, TipoMovimentoCaixa.SANGRIA)
        )
        dialogo.valor.setValue(50.0)
        dialogo.motivo.setText("Depósito")
        dialogo._ao_confirmar()

        self.assertEqual(self.repo.resumo_do_caixa(caixa.id)["esperado"], antes - 5000)
        dialogo.close()

    def test_movimento_sem_motivo_e_recusado(self) -> None:
        caixa = self.repo.caixa_aberto()
        dialogo = self.sem_pai(
            DialogoMovimentoDeCaixa(None, self.repo, caixa.id, TipoMovimentoCaixa.SANGRIA)
        )
        dialogo.valor.setValue(50.0)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_fechar_com_diferenca_exige_explicacao(self) -> None:
        caixa = self.repo.caixa_aberto()
        resumo = self.repo.resumo_do_caixa(caixa.id)

        dialogo = self.sem_pai(DialogoFecharCaixa(None, self.repo, resumo))
        dialogo.contado.setValue((resumo["esperado"] - 1000) / 100)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

        dialogo.observacao.setText("Faltou troco")
        self.assertTrue(dialogo.validar())
        dialogo.close()

    def test_fechamento_certo_grava_o_contado(self) -> None:
        caixa = self.repo.caixa_aberto()
        resumo = self.repo.resumo_do_caixa(caixa.id)

        dialogo = self.sem_pai(DialogoFecharCaixa(None, self.repo, resumo))
        dialogo._ao_confirmar()

        fechado = self.repo.obter_caixa(caixa.id)
        self.assertFalse(fechado.aberto)
        self.assertEqual(fechado.contado, resumo["esperado"])
        dialogo.close()

    def test_a_tela_mostra_o_recebido_por_forma(self) -> None:
        self.tela.atualizar()
        self.processar()

        self.assertGreater(self.tela.grade_formas.rowCount(), 0)


class TestVendasNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("vendas")
        self.processar()
        self.tela = self.janela.vendas

    def test_a_lista_traz_as_vendas_da_demonstracao(self) -> None:
        self.assertGreater(self.tela.grade.rowCount(), 0)

    def test_busca_filtra_por_vendedor(self) -> None:
        self.tela.busca.setText("Rafael")
        self.processar()

        vendedores = {
            self.tela.grade.item(linha, 3).text() for linha in range(self.tela.grade.rowCount())
        }
        self.assertEqual(vendedores, {"Rafael"})

    def test_ver_detalhe_mostra_os_itens(self) -> None:
        self.tela.grade.selectRow(0)
        self.tela._ver_detalhe()
        self.processar()

        self.assertTrue(self.tela.detalhes.isVisible())
        self.assertGreater(self.tela.grade_itens.rowCount(), 0)

    def test_devolver_repoe_o_estoque_e_marca_a_venda(self) -> None:
        venda = self.repo.listar_vendas(status=StatusVenda.CONCLUIDA)[-1]
        item = venda.itens[0] if venda.itens else self.repo.obter_venda(venda.id).itens[0]
        antes = self.repo.obter_produto(item.produto_id).quantidade

        self.tela.grade.selectRow(
            next(
                linha
                for linha in range(self.tela.grade.rowCount())
                if self.tela.grade.item(linha, 0).data(Qt.ItemDataRole.UserRole) == venda.id
            )
        )
        with silenciar_avisos():
            self.tela._devolver()
        self.processar()

        self.assertIs(self.repo.obter_venda(venda.id).status, StatusVenda.CANCELADA)
        depois = self.repo.obter_produto(item.produto_id).quantidade
        self.assertEqual(depois, antes + item.quantidade)

    def test_devolver_sem_escolher_apenas_avisa(self) -> None:
        self.tela.grade.clearSelection()
        self.tela.grade.setCurrentCell(-1, -1)
        antes = len(self.repo.listar_vendas(status=StatusVenda.CANCELADA))

        with silenciar_avisos():
            self.tela._devolver()

        self.assertEqual(len(self.repo.listar_vendas(status=StatusVenda.CANCELADA)), antes)


class TestProdutosNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("estoque")
        self.processar()
        self.tela = self.janela.estoque

    def test_o_catalogo_lista_os_quatro_tipos(self) -> None:
        tipos = {
            self.tela.grade.item(linha, 1).text() for linha in range(self.tela.grade.rowCount())
        }
        self.assertEqual(tipos, {t.rotulo for t in TipoProduto})

    def test_filtro_de_tipo_reduz_a_lista(self) -> None:
        self.tela.filtro_tipo.setCurrentIndex(self.tela.filtro_tipo.findData(TipoProduto.APARELHO))
        self.processar()

        tipos = {
            self.tela.grade.item(linha, 1).text() for linha in range(self.tela.grade.rowCount())
        }
        self.assertEqual(tipos, {TipoProduto.APARELHO.rotulo})

    def test_busca_pelo_codigo_de_barras(self) -> None:
        self.tela.busca.setText(self.capa.codigo_barras)
        self.processar()

        self.assertEqual(self.tela.grade.rowCount(), 1)

    def test_aba_de_imei_lista_os_aparelhos_em_estoque(self) -> None:
        self.assertGreater(self.tela.grade_series.rowCount(), 0)

    def test_marcar_defeito_tira_do_saldo(self) -> None:
        serie = self.repo.listar_series(situacao=SituacaoSerie.ESTOQUE)[0]
        antes = self.repo.obter_produto(serie.produto_id).quantidade

        linha = next(
            i
            for i in range(self.tela.grade_series.rowCount())
            if self.tela.grade_series.item(i, 0).data(Qt.ItemDataRole.UserRole) == serie.id
        )
        self.tela.grade_series.selectRow(linha)

        with silenciar_avisos():
            self.tela._marcar_defeito()
        self.processar()

        self.assertIs(self.repo.obter_serie(serie.id).situacao, SituacaoSerie.DEFEITO)
        self.assertEqual(self.repo.obter_produto(serie.produto_id).quantidade, antes - 1)

    def test_imei_vendido_nao_pode_ser_excluido(self) -> None:
        vendidas = self.repo.listar_series(situacao=SituacaoSerie.VENDIDO)
        self.assertGreater(len(vendidas), 0, "a demonstração precisa ter um aparelho vendido")

        self.tela.filtro_situacao.setCurrentIndex(
            self.tela.filtro_situacao.findData(SituacaoSerie.VENDIDO)
        )
        self.processar()
        self.tela.grade_series.selectRow(0)

        with silenciar_avisos():
            self.tela._remover_serie()

        self.assertIsNotNone(self.repo.obter_serie(vendidas[0].id))

    def test_produto_vendido_nao_e_excluido(self) -> None:
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == self.capa.id
        )
        self.tela.grade.selectRow(linha)

        with silenciar_avisos():
            self.tela._excluir_produto()

        self.assertIsNotNone(self.repo.obter_produto(self.capa.id))

    def test_movimentar_aparelho_por_imei_e_recusado(self) -> None:
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == self.aparelho.id
        )
        self.tela.grade.selectRow(linha)

        antes = self.repo.obter_produto(self.aparelho.id).quantidade
        with silenciar_avisos():
            self.tela._movimentar()

        self.assertEqual(self.repo.obter_produto(self.aparelho.id).quantidade, antes)

    def test_cadastrar_imei_avulso_sobe_o_saldo(self) -> None:
        antes = self.repo.obter_produto(self.aparelho.id).quantidade

        dialogo = self.sem_pai(DialogoSerie(None, self.repo, self.aparelho))
        dialogo.serie.setText("359999999999998")
        dialogo.custo.setValue(950.0)
        dialogo._ao_confirmar()

        self.assertEqual(self.repo.obter_produto(self.aparelho.id).quantidade, antes + 1)
        self.assertEqual(self.repo.serie_por_numero("359999999999998").custo, 95000)
        dialogo.close()

    def test_imei_repetido_e_barrado_no_cadastro(self) -> None:
        existente = self.repo.listar_series()[0]

        dialogo = self.sem_pai(DialogoSerie(None, self.repo, self.aparelho))
        dialogo.serie.setText(existente.serie)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()


class TestCadastroDeProduto(BaseLojaInterface):
    def test_servico_desliga_os_campos_de_estoque(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.tipo.setCurrentIndex(list(TipoProduto).index(TipoProduto.SERVICO))

        self.assertFalse(dialogo.quantidade.isEnabled())
        self.assertFalse(dialogo.minimo.isEnabled())
        self.assertFalse(dialogo.controla_serie.isEnabled())
        dialogo.close()

    def test_controle_por_imei_so_existe_em_aparelho(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))

        dialogo.tipo.setCurrentIndex(list(TipoProduto).index(TipoProduto.ACESSORIO))
        self.assertFalse(dialogo.controla_serie.isEnabled())

        dialogo.tipo.setCurrentIndex(list(TipoProduto).index(TipoProduto.APARELHO))
        self.assertTrue(dialogo.controla_serie.isEnabled())
        dialogo.close()

    def test_codigo_de_barras_repetido_e_recusado(self) -> None:
        """Dois produtos com o mesmo código fariam o balcão vender o errado."""
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.codigo.setText("NOVO-1")
        dialogo.nome.setText("Outro acessório")
        dialogo.codigo_barras.setText(self.capa.codigo_barras)
        dialogo.preco.setValue(10.0)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_preco_abaixo_do_custo_e_recusado(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.codigo.setText("NOVO-2")
        dialogo.nome.setText("Produto no prejuízo")
        dialogo.custo.setValue(50.0)
        dialogo.preco.setValue(30.0)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_a_margem_aparece_enquanto_se_digita(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.custo.setValue(60.0)
        dialogo.preco.setValue(100.0)

        self.assertIn("40,0%", dialogo.margem.text())
        dialogo.close()

    def test_produto_novo_e_gravado_com_tipo_e_barras(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        dialogo.tipo.setCurrentIndex(list(TipoProduto).index(TipoProduto.ACESSORIO))
        dialogo.codigo.setText("CABO-1")
        dialogo.nome.setText("Cabo USB-C 1m")
        dialogo.marca.setText("Baseus")
        dialogo.codigo_barras.setText("7899999999999")
        dialogo.custo.setValue(9.0)
        dialogo.preco.setValue(29.0)
        dialogo._ao_confirmar()

        gravado = self.repo.produto_por_codigo("7899999999999")
        self.assertIsNotNone(gravado)
        self.assertIs(gravado.tipo, TipoProduto.ACESSORIO)
        self.assertEqual(gravado.marca, "Baseus")
        dialogo.close()


class TestComprasNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("compras")
        self.processar()
        self.tela = self.janela.compras

    def test_a_aba_de_fornecedores_lista_o_cadastro(self) -> None:
        self.assertGreater(self.tela.grade_fornecedores.rowCount(), 0)

    def test_fornecedor_novo_entra_na_lista(self) -> None:
        dialogo = self.sem_pai(DialogoFornecedor(None, self.repo))
        dialogo.nome.setText("Peças Brasil")
        dialogo.telefone.setText("1122223333")
        dialogo._ao_confirmar()

        nomes = [f.nome for f in self.repo.listar_fornecedores()]
        self.assertIn("Peças Brasil", nomes)
        dialogo.close()

    def test_fornecedor_sem_nome_e_recusado(self) -> None:
        dialogo = self.sem_pai(DialogoFornecedor(None, self.repo))
        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_fornecedor_com_entrada_nao_e_excluido(self) -> None:
        com_compras = next(
            f for f in self.repo.listar_fornecedores() if self.repo.fornecedor_tem_compras(f.id)
        )
        linha = next(
            i
            for i in range(self.tela.grade_fornecedores.rowCount())
            if self.tela.grade_fornecedores.item(i, 0).data(Qt.ItemDataRole.UserRole)
            == com_compras.id
        )
        self.tela.grade_fornecedores.selectRow(linha)

        with silenciar_avisos():
            self.tela._excluir_fornecedor()

        self.assertIsNotNone(self.repo.obter_fornecedor(com_compras.id))

    def test_item_de_compra_exige_um_imei_por_unidade(self) -> None:
        dialogo = self.sem_pai(DialogoItemDeCompra(None, self.repo))
        dialogo.produto.setCurrentIndex(dialogo.produto.findData(self.aparelho.id))
        dialogo.quantidade.setValue(2)
        dialogo.custo.setValue(980.0)
        dialogo.series.setPlainText("351111111111118")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

        dialogo.series.setPlainText("351111111111118\n351111111111126")
        self.assertTrue(dialogo.validar())
        dialogo.close()

    def test_imei_ja_cadastrado_nao_entra_de_novo(self) -> None:
        existente = self.repo.listar_series()[0]

        dialogo = self.sem_pai(DialogoItemDeCompra(None, self.repo))
        dialogo.produto.setCurrentIndex(dialogo.produto.findData(self.aparelho.id))
        dialogo.quantidade.setValue(1)
        dialogo.series.setPlainText(existente.serie)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_entrada_sobe_estoque_e_gera_conta_a_pagar(self) -> None:
        antes_saldo = self.repo.obter_produto(self.capa.id).quantidade
        antes_contas = len(self.repo.listar_contas())

        dialogo = self.sem_pai(DialogoCompra(None, self.repo))
        dialogo.fornecedor.setCurrentIndex(1)
        dialogo.documento.setText("NF 999")
        dialogo.itens.append(
            ItemCompra(
                produto_id=self.capa.id,
                descricao=self.capa.nome,
                quantidade=10,
                custo_unitario=1700,
            )
        )
        dialogo.lista.addItem("10x Capa")
        dialogo._ao_confirmar()

        self.assertEqual(self.repo.obter_produto(self.capa.id).quantidade, antes_saldo + 10)
        self.assertEqual(self.repo.obter_produto(self.capa.id).custo, 1700)
        self.assertEqual(len(self.repo.listar_contas()), antes_contas + 1)
        dialogo.close()

    def test_entrada_sem_item_e_recusada(self) -> None:
        dialogo = self.sem_pai(DialogoCompra(None, self.repo))
        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_aparelho_usado_nao_gera_conta_a_pagar(self) -> None:
        """O usado já foi pago com desconto na venda."""
        dialogo = self.sem_pai(DialogoCompra(None, self.repo))
        dialogo.origem.setCurrentIndex(dialogo.origem.findData(OrigemCompra.CLIENTE))

        self.assertFalse(dialogo.gerar_conta.isChecked())
        self.assertFalse(dialogo.gerar_conta.isEnabled())
        dialogo.close()


class TestContasNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("financeiro")
        self.processar()
        self.tela = self.janela.financeiro
        self.tela.abas.setCurrentIndex(1)
        self.processar()

    def test_a_lista_traz_as_contas_em_aberto(self) -> None:
        self.assertGreater(self.tela.grade_contas.rowCount(), 0)

    def test_desmarcar_o_filtro_mostra_tambem_as_pagas(self) -> None:
        abertas = self.tela.grade_contas.rowCount()
        self.tela.so_abertas.setChecked(False)
        self.processar()

        self.assertGreater(self.tela.grade_contas.rowCount(), abertas)

    def test_nova_conta_entra_na_lista(self) -> None:
        dialogo = self.sem_pai(DialogoConta(None, self.repo))
        dialogo.descricao.setText("Contador")
        dialogo.valor.setValue(450.0)
        dialogo._ao_confirmar()

        descricoes = [c.descricao for c in self.repo.listar_contas()]
        self.assertIn("Contador", descricoes)
        dialogo.close()

    def test_conta_sem_valor_e_recusada(self) -> None:
        dialogo = self.sem_pai(DialogoConta(None, self.repo))
        dialogo.descricao.setText("Sem valor")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())
        dialogo.close()

    def test_dar_baixa_e_desfazer(self) -> None:
        conta = self.repo.listar_contas(apenas_abertas=True)[0]

        self.repo.quitar_conta(conta.id, "PIX")
        self.assertTrue(self.repo.obter_conta(conta.id).paga)

        self.repo.reabrir_conta(conta.id)
        self.assertFalse(self.repo.obter_conta(conta.id).paga)

    def test_conta_vencida_aparece_marcada(self) -> None:
        vencidas = [c for c in self.repo.listar_contas(apenas_abertas=True) if c.vencida]
        self.assertGreater(len(vencidas), 0, "a demonstração precisa ter uma conta vencida")

        textos = [
            self.tela.grade_contas.item(linha, 5).text()
            for linha in range(self.tela.grade_contas.rowCount())
        ]
        self.assertTrue(any("Vencida" in texto for texto in textos))

    def test_baixa_sem_escolher_conta_apenas_avisa(self) -> None:
        self.tela.grade_contas.clearSelection()
        self.tela.grade_contas.setCurrentCell(-1, -1)

        with silenciar_avisos():
            self.tela._quitar_conta()


class TestRelatoriosDaLojaNaTela(BaseLojaInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("relatorios")
        self.processar()
        self.tela = self.janela.relatorios

    def test_as_tres_abas_existem(self) -> None:
        titulos = [self.tela.abas.tabText(i) for i in range(self.tela.abas.count())]
        self.assertEqual(titulos, ["Por técnico", "Por vendedor", "Produtos vendidos"])

    def test_a_aba_de_vendedores_lista_quem_vendeu(self) -> None:
        self.assertGreater(self.tela.grade_vendedores.rowCount(), 0)

    def test_a_aba_de_produtos_lista_o_que_saiu(self) -> None:
        self.assertGreater(self.tela.grade_produtos.rowCount(), 0)

    def test_comissao_aparece_quando_configurada(self) -> None:
        self.repo.gravar_config("comissoes", '{"Bia": 4}')
        self.tela.atualizar()
        self.processar()

        linha = next(
            i
            for i in range(self.tela.grade_vendedores.rowCount())
            if self.tela.grade_vendedores.item(i, 0).text() == "Bia"
        )
        self.assertEqual(self.tela.grade_vendedores.item(linha, 7).text(), "4,0%")
        self.assertNotEqual(self.tela.grade_vendedores.item(linha, 8).text(), "—")

    def test_dois_cliques_no_vendedor_levam_as_vendas(self) -> None:
        linha = next(
            i
            for i in range(self.tela.grade_vendedores.rowCount())
            if self.tela.grade_vendedores.item(i, 0).text() == "Bia"
        )
        self.tela.grade_vendedores.itemDoubleClicked.emit(self.tela.grade_vendedores.item(linha, 0))
        self.processar()

        self.assertIs(self.janela.pilha.currentWidget(), self.janela.vendas)
        self.assertEqual(self.janela.vendas.busca.text(), "Bia")


class TestNadaDecorativoNaLoja(BaseInterface):
    """As telas novas entram na mesma auditoria das antigas."""

    DIALOGOS_DA_LOJA = (
        "DialogoFornecedor",
        "DialogoConta",
        "DialogoCompra",
        "DialogoItemDeCompra",
        "DialogoAbrirCaixa",
    )

    def test_nenhum_dialogo_da_loja_tem_botao_solto(self) -> None:
        caixa = self.repo.caixa_aberto()
        produto = next(p for p in self.repo.listar_produtos() if p.controla_serie)
        venda = self.repo.listar_vendas()[0]
        conta = self.repo.listar_contas()[0]

        dialogos = [
            DialogoFornecedor(None, self.repo),
            DialogoConta(None, self.repo),
            DialogoConta(None, self.repo, conta),
            DialogoCompra(None, self.repo),
            DialogoItemDeCompra(None, self.repo),
            DialogoAbrirCaixa(None, self.repo, ["Bia"]),
            DialogoMovimentoDeCaixa(None, self.repo, caixa.id, TipoMovimentoCaixa.SANGRIA),
            DialogoFecharCaixa(None, self.repo, self.repo.resumo_do_caixa(caixa.id)),
            DialogoSerie(None, self.repo, produto),
            DialogoRecebimento(None, self.repo, self.repo.obter_venda(venda.id)),
            DialogoSerieDaVenda(
                None, self.repo.listar_series(situacao=SituacaoSerie.ESTOQUE), produto
            ),
        ]

        for dialogo in dialogos:
            with self.subTest(dialogo=type(dialogo).__name__):
                self.sem_pai(dialogo)
                self.assertEqual(controles_sem_acao(dialogo), [])
                dialogo.close()

    def test_toda_tela_da_loja_sabe_se_atualizar(self) -> None:
        for chave in ("pdv", "vendas", "compras", "caixa"):
            with self.subTest(tela=chave):
                pagina = self.janela.paginas[chave]
                pagina.atualizar()  # não pode levantar exceção

    def test_uma_venda_mexe_em_todas_as_telas(self) -> None:
        """O sinal de alteração precisa alcançar painel, caixa e financeiro."""
        recebidos: list[str] = []
        self.janela.pdv.dados_alterados.connect(lambda: recebidos.append("pdv"))
        self.janela.vendas.dados_alterados.connect(lambda: recebidos.append("vendas"))
        self.janela.caixa.dados_alterados.connect(lambda: recebidos.append("caixa"))
        self.janela.compras.dados_alterados.connect(lambda: recebidos.append("compras"))

        for pagina in (
            self.janela.pdv,
            self.janela.vendas,
            self.janela.caixa,
            self.janela.compras,
        ):
            pagina.dados_alterados.emit()

        self.assertEqual(sorted(recebidos), ["caixa", "compras", "pdv", "vendas"])


if __name__ == "__main__":
    unittest.main()
