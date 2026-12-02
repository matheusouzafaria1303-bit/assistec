"""O que a auditoria do sistema encontrou — e o que impede de voltar.

Reúne três coisas: as regras de dinheiro que estavam erradas, as funções que
faltavam, e uma varredura que falha se algum controle novo nascer solto.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QMetaMethod, Qt

from assistec import banco, demonstracao, exportacao, importacao
from assistec.dominio import (
    Cliente,
    FormaPagamento,
    ItemVenda,
    Pagamento,
    Produto,
    TipoProduto,
)
from assistec.repositorio import Repositorio
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface


class BaseAuditoria(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.cliente = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
        self.produto = self.repo.salvar_produto(
            Produto(
                codigo="CAP",
                nome="Capa",
                tipo=TipoProduto.ACESSORIO,
                quantidade=10,
                custo=1000,
                preco=10000,
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()

    def _venda(self, com_cliente: bool = True) -> int:
        venda = self.repo.abrir_venda(
            vendedor="Bia", cliente_id=self.cliente if com_cliente else None
        )
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=self.produto))
        return venda


# ==================================================== formas de recebimento


class TestCadastroDeFormas(BaseAuditoria):
    def test_a_loja_ja_abre_com_as_formas_do_dia_a_dia(self) -> None:
        codigos = {f.codigo for f in self.repo.listar_formas()}
        self.assertIn("DINHEIRO", codigos)
        self.assertIn("PIX", codigos)
        self.assertIn("CREDITO", codigos)

    def test_a_loja_pode_criar_a_forma_dela(self) -> None:
        codigo = self.repo.salvar_forma(
            FormaPagamento(nome="Stone Débito", taxa=1.79, prazo_dias=1)
        )

        gravada = self.repo.obter_forma(codigo)
        self.assertEqual(codigo, "STONE_DEBITO")
        self.assertEqual(gravada.nome, "Stone Débito")
        self.assertAlmostEqual(gravada.taxa, 1.79)

    def test_a_taxa_diz_quanto_sobra(self) -> None:
        codigo = self.repo.salvar_forma(FormaPagamento(nome="Crédito 12x", taxa=6.49))
        forma = self.repo.obter_forma(codigo)

        self.assertEqual(forma.custo_da_taxa(100000), 6490)
        self.assertEqual(forma.liquido(100000), 93510)

    def test_desativar_tira_do_balcao_sem_apagar_o_historico(self) -> None:
        forma = self.repo.obter_forma("BOLETO")
        forma.ativo = False
        self.repo.salvar_forma(forma)

        ativas = {f.codigo for f in self.repo.listar_formas(apenas_ativas=True)}
        self.assertNotIn("BOLETO", ativas)
        self.assertIn("BOLETO", {f.codigo for f in self.repo.listar_formas()})

    def test_forma_usada_e_detectada_antes_da_exclusao(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="PIX"))
        self.assertEqual(self.repo.forma_foi_usada("PIX"), 1)
        self.assertEqual(self.repo.forma_foi_usada("BOLETO"), 0)

    def test_pagamento_de_forma_apagada_continua_no_historico(self) -> None:
        """Excluir a forma não pode fazer o dinheiro sumir do relatório."""
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="PIX"))
        self.repo.remover_forma("PIX")

        pagamentos = self.repo.listar_pagamentos(venda_id=venda)
        self.assertEqual(len(pagamentos), 1)
        self.assertEqual(pagamentos[0]["valor"], 10000)
        self.assertEqual(pagamentos[0]["forma"].codigo, "PIX")

    def test_a_gaveta_conta_o_que_a_loja_marcou_como_especie(self) -> None:
        caixa = self.repo.abrir_caixa(fundo=0)
        vale = self.repo.salvar_forma(FormaPagamento(nome="Vale da loja", em_especie=True))

        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=4000, forma="DINHEIRO"))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=3000, forma=vale))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=3000, forma="PIX"))

        resumo = self.repo.resumo_do_caixa(caixa)
        self.assertEqual(resumo["recebido"], 10000)
        self.assertEqual(resumo["em_especie"], 7000)

    def test_a_forma_padrao_e_a_primeira_ativa(self) -> None:
        self.assertEqual(self.repo.forma_padrao().codigo, "DINHEIRO")

    def test_duas_leituras_da_mesma_forma_sao_a_mesma_coisa(self) -> None:
        """Sem isso o relatório agruparia a mesma forma em linhas separadas."""
        self.assertEqual(self.repo.obter_forma("PIX"), self.repo.obter_forma("PIX"))
        self.assertEqual(len({self.repo.obter_forma("PIX"), self.repo.obter_forma("PIX")}), 1)


# =============================================== crediário e a receber


class TestVendaFiada(BaseAuditoria):
    def test_forma_a_prazo_nao_pode_ser_lancada_como_recebida(self) -> None:
        """Era o erro: a venda ficava quitada e o dinheiro nunca entrou."""
        venda = self._venda()

        with self.assertRaises(ValueError) as caso:
            self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="CREDIARIO"))

        self.assertIn("a prazo", str(caso.exception))
        self.assertEqual(self.repo.obter_venda(venda).pago, 0)

    def test_venda_concluida_com_saldo_vira_conta_a_receber(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=4000, forma="DINHEIRO"))
        self.repo.concluir_venda(venda)

        fiadas = self.repo.vendas_com_saldo()
        self.assertEqual([v.id for v in fiadas], [venda])
        self.assertEqual(fiadas[0].saldo, 6000)

    def test_venda_quitada_some_da_cobranca(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="PIX"))
        self.repo.concluir_venda(venda)

        self.assertEqual(self.repo.vendas_com_saldo(), [])

    def test_carrinho_aberto_nao_e_cobranca(self) -> None:
        """Enquanto não foi concluída, ninguém levou nada."""
        self._venda()
        self.assertEqual(self.repo.vendas_com_saldo(), [])

    def test_a_receber_soma_ordens_e_vendas(self) -> None:
        from assistec.dominio import Aparelho, OrdemServico

        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Samsung", modelo="A54")
        )
        self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=aparelho,
                defeito="x",
                valor_servico=20000,
            )
        )

        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=4000, forma="PIX"))
        self.repo.concluir_venda(venda)

        self.assertEqual(self.repo.total_a_receber(), 20000 + 6000)
        self.assertEqual(self.repo.indicadores().a_receber, 26000)

    def test_receber_depois_quita_a_venda(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=4000, forma="DINHEIRO"))
        self.repo.concluir_venda(venda)

        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=6000, forma="PIX"))

        self.assertEqual(self.repo.obter_venda(venda).saldo, 0)
        self.assertEqual(self.repo.vendas_com_saldo(), [])


# ============================================ perfil do cliente completo


class TestPerfilComCompras(BaseAuditoria):
    def test_o_perfil_traz_o_que_o_cliente_comprou(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="PIX"))
        self.repo.concluir_venda(venda)

        perfil = self.repo.perfil_do_cliente(self.cliente)

        self.assertEqual(len(perfil["vendas"]), 1)
        self.assertEqual(perfil["total_compras"], 10000)
        self.assertEqual(perfil["compras_concluidas"], 1)

    def test_o_total_geral_soma_servico_e_balcao(self) -> None:
        from assistec.dominio import Aparelho, OrdemServico, Status

        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Samsung", modelo="A54")
        )
        ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=aparelho,
                defeito="x",
                valor_servico=15000,
            )
        )
        self.repo.mudar_status(ordem, Status.ENTREGUE, "Rafael")

        venda = self._venda()
        self.repo.concluir_venda(venda)

        perfil = self.repo.perfil_do_cliente(self.cliente)
        self.assertEqual(perfil["total_geral"], 15000 + 10000)

    def test_os_pagamentos_do_perfil_incluem_os_do_balcao(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=10000, forma="PIX"))
        self.repo.concluir_venda(venda)

        perfil = self.repo.perfil_do_cliente(self.cliente)
        documentos = [p["documento"] for p in perfil["pagamentos"]]

        self.assertIn("V-00001", documentos)

    def test_o_saldo_fiado_entra_no_que_o_cliente_deve(self) -> None:
        venda = self._venda()
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=4000, forma="PIX"))
        self.repo.concluir_venda(venda)

        self.assertEqual(self.repo.perfil_do_cliente(self.cliente)["em_aberto"], 6000)


# ================================================= importação de planilha


class TestImportacaoDeEstoque(BaseAuditoria):
    def setUp(self) -> None:
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp())

    def _planilha(self, conteudo: str, nome: str = "lista.csv") -> Path:
        caminho = self.pasta / nome
        caminho.write_text(conteudo, encoding="utf-8-sig")
        return caminho

    def test_le_o_cabecalho_que_o_fornecedor_mandou(self) -> None:
        """Cada planilha vem com um nome de coluna diferente."""
        arquivo = self._planilha(
            "SKU;Descricao;Fabricante;Qtde;Preco de custo;Preco de venda\n"
            "CAB-1;Cabo USB-C;Baseus;30;9,00;29,90\n"
        )
        leitura = importacao.ler(arquivo, self.repo)

        self.assertEqual(leitura.erro, "")
        self.assertEqual(len(leitura.novos), 1)
        produto = leitura.novos[0].produto
        self.assertEqual(produto.nome, "Cabo USB-C")
        self.assertEqual(produto.marca, "Baseus")
        self.assertEqual(produto.preco, 2990)
        self.assertEqual(produto.custo, 900)

    def test_entende_o_dinheiro_como_a_planilha_escreve(self) -> None:
        arquivo = self._planilha("Nome;Preco\nUm;R$ 1.234,56\nDois;89,90\nTres;150.75\nQuatro;\n")
        precos = [linha.produto.preco for linha in importacao.ler(arquivo, self.repo).novos]

        self.assertEqual(precos, [123456, 8990, 15075, 0])

    def test_aceita_virgula_como_separador(self) -> None:
        arquivo = self._planilha("Nome,Preco\nCabo,29.90\n")
        self.assertEqual(len(importacao.ler(arquivo, self.repo).novos), 1)

    def test_planilha_sem_nome_de_produto_e_recusada(self) -> None:
        arquivo = self._planilha("Coluna A;Coluna B\n1;2\n")
        leitura = importacao.ler(arquivo, self.repo)

        self.assertIn("nome do produto", leitura.erro)

    def test_produto_ja_cadastrado_e_marcado_para_atualizar(self) -> None:
        arquivo = self._planilha("Codigo;Nome;Preco\nCAP;Capa nova;120,00\n")
        leitura = importacao.ler(arquivo, self.repo)

        self.assertEqual(len(leitura.atualizados), 1)
        self.assertEqual(len(leitura.novos), 0)

    def test_o_saldo_do_estoque_nao_e_sobrescrito(self) -> None:
        """Quem manda no saldo é a movimentação, não uma planilha antiga."""
        arquivo = self._planilha("Codigo;Nome;Quantidade;Preco\nCAP;Capa;999;120,00\n")
        importacao.gravar(importacao.ler(arquivo, self.repo), self.repo)

        produto = self.repo.obter_produto(self.produto)
        self.assertEqual(produto.quantidade, 10)
        self.assertEqual(produto.preco, 12000)

    def test_custo_acima_do_preco_e_recusado_com_motivo(self) -> None:
        arquivo = self._planilha("Nome;Custo;Preco\nErrado;100,00;50,00\n")
        recusados = importacao.ler(arquivo, self.repo).recusados

        self.assertEqual(len(recusados), 1)
        self.assertIn("Custo maior", recusados[0].problema)

    def test_codigo_repetido_na_planilha_e_recusado(self) -> None:
        arquivo = self._planilha("Codigo;Nome;Preco\nX;Um;10,00\nX;Outro;20,00\n")
        recusados = importacao.ler(arquivo, self.repo).recusados

        self.assertEqual(len(recusados), 1)
        self.assertIn("repetido", recusados[0].problema)

    def test_linha_em_branco_nao_vira_erro(self) -> None:
        arquivo = self._planilha("Nome;Preco\nCabo;29,90\n;\n\n")
        leitura = importacao.ler(arquivo, self.repo)

        self.assertEqual(len(leitura.novos), 1)
        self.assertEqual(leitura.recusados, [])

    def test_planilha_sem_codigo_gera_um(self) -> None:
        arquivo = self._planilha("Nome;Preco\nCabo USB-C 1m;29,90\n")
        produto = importacao.ler(arquivo, self.repo).novos[0].produto

        self.assertTrue(produto.codigo)
        self.assertNotIn(" ", produto.codigo)

    def test_o_tipo_vem_da_planilha_quando_existe(self) -> None:
        arquivo = self._planilha(
            "Nome;Tipo;Preco\nTela;Peça;780,00\nCapa;Acessório;59,00\n"
            "Limpeza;Serviço;50,00\niPhone;Aparelho;3500,00\n"
        )
        tipos = [linha.produto.tipo for linha in importacao.ler(arquivo, self.repo).novos]

        self.assertEqual(
            tipos,
            [
                TipoProduto.PECA,
                TipoProduto.ACESSORIO,
                TipoProduto.SERVICO,
                TipoProduto.APARELHO,
            ],
        )

    def test_gravar_cria_e_atualiza_e_conta_o_que_fez(self) -> None:
        arquivo = self._planilha(
            "Codigo;Nome;Preco\nCAP;Capa atualizada;150,00\nNOVO;Produto novo;30,00\n"
        )
        resultado = importacao.gravar(importacao.ler(arquivo, self.repo), self.repo)

        self.assertEqual(resultado["criados"], 1)
        self.assertEqual(resultado["atualizados"], 1)
        self.assertEqual(self.repo.obter_produto(self.produto).nome, "Capa atualizada")

    def test_pode_importar_so_os_novos(self) -> None:
        arquivo = self._planilha("Codigo;Nome;Preco\nCAP;Nao mexer;1,00\nNOVO;Entrar;30,00\n")
        importacao.gravar(importacao.ler(arquivo, self.repo), self.repo, atualizar_existentes=False)

        self.assertEqual(self.repo.obter_produto(self.produto).nome, "Capa")
        self.assertIsNotNone(self.repo.produto_por_codigo("NOVO"))

    def test_o_que_a_planilha_nao_traz_fica_como_estava(self) -> None:
        produto = self.repo.obter_produto(self.produto)
        produto.categoria = "Capas"
        produto.fornecedor = "Prime"
        self.repo.salvar_produto(produto)

        arquivo = self._planilha("Codigo;Nome;Preco\nCAP;Capa;150,00\n")
        importacao.gravar(importacao.ler(arquivo, self.repo), self.repo)

        depois = self.repo.obter_produto(self.produto)
        self.assertEqual(depois.categoria, "Capas")
        self.assertEqual(depois.fornecedor, "Prime")

    def test_o_modelo_gerado_e_lido_de_volta(self) -> None:
        """A planilha que o sistema oferece precisa servir para importar."""
        cabecalho, exemplo = importacao.modelo_csv()
        arquivo = self.pasta / "modelo.csv"
        exportacao.gravar_csv(arquivo, cabecalho, exemplo)

        leitura = importacao.ler(arquivo, self.repo)
        self.assertEqual(leitura.erro, "")
        self.assertEqual(len(leitura.novos), 1)
        self.assertEqual(leitura.novos[0].produto.nome, "Capa antichoque Galaxy S22")

    def test_o_que_o_sistema_exporta_ele_reimporta(self) -> None:
        """Exportar e importar de volta é como se muda de computador."""
        demonstracao.carregar(self.repo)
        arquivo = self.pasta / "produtos.csv"
        exportacao.gravar_csv(
            arquivo, exportacao.CABECALHO_PRODUTOS, exportacao.linhas_de_produtos(self.repo)
        )

        leitura = importacao.ler(arquivo, self.repo)
        self.assertEqual(leitura.erro, "")
        self.assertEqual(leitura.recusados, [])
        # Tudo já existe, então tudo cai em "atualizar".
        self.assertEqual(len(leitura.novos), 0)
        self.assertGreater(len(leitura.atualizados), 0)


# ======================================================= telas e ligações


class TestLigacoesDaInterface(BaseInterface):
    """Nenhum fio solto: sinal sem ouvinte, tela sem atualizar, botão sem ação."""

    def test_todo_sinal_das_telas_tem_ouvinte(self) -> None:
        """Só os sinais que a própria tela declara — os herdados do Qt são dele."""
        from PySide6.QtCore import Signal

        soltos: list[str] = []
        for chave, pagina in self.janela.paginas.items():
            classe = type(pagina)
            proprios = [nome for nome, valor in vars(classe).items() if isinstance(valor, Signal)]
            for nome in proprios:
                sinal = getattr(pagina, nome)
                if not pagina.isSignalConnected(QMetaMethod.fromSignal(sinal)):
                    soltos.append(f"{chave}.{nome}")

        self.assertEqual(soltos, [])

    def test_toda_tela_do_menu_tem_pagina_e_atualiza(self) -> None:
        from assistec.ui.janela import TELAS

        for chave, rotulo in TELAS:
            with self.subTest(tela=rotulo):
                pagina = self.janela.paginas.get(chave)
                self.assertIsNotNone(pagina, f"{chave} não tem página montada")
                self.assertTrue(callable(getattr(pagina, "atualizar", None)))
                pagina.atualizar()

    def test_o_menu_cabe_sem_rolagem(self) -> None:
        """Uma tela escondida atrás da barra de rolagem é uma tela perdida."""
        self.assertFalse(self.janela.menu.verticalScrollBar().isVisible())

    def test_nenhuma_aba_de_nenhuma_tela_fica_sem_conteudo(self) -> None:
        from PySide6.QtWidgets import QTabWidget

        for chave, pagina in self.janela.paginas.items():
            for abas in pagina.findChildren(QTabWidget):
                for indice in range(abas.count()):
                    with self.subTest(tela=chave, aba=abas.tabText(indice)):
                        self.assertIsNotNone(abas.widget(indice))
                        self.assertTrue(abas.tabText(indice).strip())


class TestBalcaoComCliente(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("pdv")
        self.processar()
        self.pdv = self.janela.pdv

    def test_o_balcao_comeca_sem_cliente(self) -> None:
        self.assertIsNone(self.pdv.cliente_id)
        self.assertEqual(self.pdv.cliente.text(), "Consumidor")

    def test_escolher_o_cliente_grava_na_venda(self) -> None:
        cliente = self.repo.listar_clientes()[0]
        self.pdv.cliente_id = cliente.id

        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        self.pdv.busca.setText(capa.codigo_barras)
        self.pdv.busca.returnPressed.emit()
        self.processar()

        self.assertEqual(self.repo.obter_venda(self.pdv.venda.id).cliente_id, cliente.id)
        self.assertEqual(self.pdv.cliente.text(), cliente.nome)

    def test_a_busca_de_cliente_filtra_pelo_que_se_digita(self) -> None:
        from assistec.ui.dialogos_importacao import DialogoBuscaDeCliente

        dialogo = self.sem_pai(DialogoBuscaDeCliente(None, self.repo))
        total = dialogo.grade.rowCount()

        dialogo.busca.setText("Carlos")
        self.processar()

        self.assertLess(dialogo.grade.rowCount(), total)
        self.assertIn("Carlos", dialogo.grade.item(0, 0).text())

    def test_a_busca_encontra_pelo_telefone(self) -> None:
        from assistec.ui.dialogos_importacao import DialogoBuscaDeCliente

        cliente = next(c for c in self.repo.listar_clientes() if c.telefone)
        dialogo = self.sem_pai(DialogoBuscaDeCliente(None, self.repo))
        dialogo.busca.setText(cliente.telefone)
        self.processar()

        self.assertEqual(dialogo.grade.item(0, 0).text(), cliente.nome)

    def test_consumidor_limpa_o_cliente(self) -> None:
        from assistec.ui.dialogos_importacao import DialogoBuscaDeCliente

        dialogo = self.sem_pai(DialogoBuscaDeCliente(None, self.repo))
        dialogo._sem_cliente()

        self.assertIsNone(dialogo.cliente_id)

    def test_concluir_a_venda_solta_o_cliente_para_o_proximo(self) -> None:
        self.pdv.cliente_id = self.repo.listar_clientes()[0].id
        self.pdv.atualizar()
        self.processar()

        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        self.pdv.busca.setText(capa.codigo_barras)
        self.pdv.busca.returnPressed.emit()
        self.processar()

        venda = self.pdv.venda.id
        self.repo.registrar_pagamento(
            Pagamento(venda_id=venda, valor=self.pdv.venda.total, forma="DINHEIRO")
        )
        self.repo.concluir_venda(venda)
        self.pdv.venda = None
        self.pdv.cliente_id = None
        self.pdv.atualizar()

        self.assertEqual(self.pdv.cliente.text(), "Consumidor")


class TestFiarNaTela(BaseInterface):
    def _venda_com_cliente(self) -> int:
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        cliente = self.repo.listar_clientes()[0]
        venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=cliente.id)
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))
        return venda

    def test_sem_cliente_nao_da_para_fiar(self) -> None:
        from assistec.ui.dialogos_loja import DialogoRecebimento

        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        venda = self.repo.abrir_venda(vendedor="Bia")
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))

        dialogo = self.sem_pai(DialogoRecebimento(None, self.repo, self.repo.obter_venda(venda)))
        self.assertFalse(dialogo.fiar.isEnabled())

    def test_fiar_fecha_a_venda_com_saldo(self) -> None:
        from assistec.ui.dialogos_loja import DialogoRecebimento

        venda = self._venda_com_cliente()
        gravada = self.repo.obter_venda(venda)

        dialogo = self.sem_pai(DialogoRecebimento(None, self.repo, gravada))
        dialogo.valor.setValue(10.0)
        dialogo.fiar.setChecked(True)
        dialogo._ao_confirmar()

        self.repo.concluir_venda(venda)
        depois = self.repo.obter_venda(venda)

        self.assertEqual(depois.pago, 1000)
        self.assertEqual(depois.saldo, gravada.total - 1000)
        self.assertIn(venda, [v.id for v in self.repo.vendas_com_saldo()])

    def test_fiar_sem_sobrar_nada_e_recusado(self) -> None:
        from assistec.ui.dialogos_loja import DialogoRecebimento

        venda = self._venda_com_cliente()
        gravada = self.repo.obter_venda(venda)

        dialogo = self.sem_pai(DialogoRecebimento(None, self.repo, gravada))
        dialogo.fiar.setChecked(True)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_a_forma_a_prazo_nao_aparece_para_receber(self) -> None:
        from assistec.ui.dialogos_loja import DialogoRecebimento

        venda = self._venda_com_cliente()
        dialogo = self.sem_pai(DialogoRecebimento(None, self.repo, self.repo.obter_venda(venda)))

        codigos = [dialogo.forma.itemData(i) for i in range(dialogo.forma.count())]
        self.assertNotIn("CREDIARIO", codigos)
        self.assertIn("DINHEIRO", codigos)


class TestFinanceiroCobraOFiado(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        cliente = self.repo.listar_clientes()[0]

        self.venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=cliente.id)
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=self.venda, produto_id=capa.id))
        self.repo.registrar_pagamento(Pagamento(venda_id=self.venda, valor=1000, forma="DINHEIRO"))
        self.repo.concluir_venda(self.venda)

        self.janela.ir_para("financeiro")
        self.processar()
        self.tela = self.janela.financeiro
        self.tela.atualizar()
        self.processar()

    def test_a_venda_fiada_aparece_na_cobranca(self) -> None:
        self.assertEqual(self.tela.grade_fiado.rowCount(), 1)
        self.assertIn("V-", self.tela.grade_fiado.item(0, 0).text())

    def test_o_indicador_soma_ordens_e_vendas(self) -> None:
        esperado = self.repo.total_a_receber()
        from assistec.formato import reais

        self.assertEqual(self.tela.metricas["receber"]._valor.text(), reais(esperado))

    def test_receber_o_restante_tira_da_lista(self) -> None:
        venda = self.repo.obter_venda(self.venda)
        self.repo.registrar_pagamento(
            Pagamento(venda_id=self.venda, valor=venda.saldo, forma="PIX")
        )
        self.tela.atualizar()
        self.processar()

        self.assertEqual(self.tela.grade_fiado.rowCount(), 0)

    def test_a_aba_de_cobranca_existe(self) -> None:
        titulos = [self.tela.abas.tabText(i) for i in range(self.tela.abas.count())]
        self.assertEqual(titulos, ["Entradas", "Vendas a receber", "Contas a pagar"])


class TestFormasNaTelaDeConfiguracoes(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("config")
        self.processar()
        self.tela = self.janela.config

    def test_a_lista_mostra_as_formas_cadastradas(self) -> None:
        self.assertEqual(self.tela.grade_formas.rowCount(), len(self.repo.listar_formas()))

    def test_criar_uma_forma_pela_tela(self) -> None:
        from assistec.ui.dialogos_loja import DialogoForma

        dialogo = self.sem_pai(DialogoForma(None, self.repo))
        dialogo.nome.setText("Pix Nubank")
        dialogo.prazo.setValue(0)
        dialogo._ao_confirmar()

        codigos = {f.codigo for f in self.repo.listar_formas()}
        self.assertIn("PIX_NUBANK", codigos)

    def test_forma_a_prazo_desliga_taxa_e_gaveta(self) -> None:
        from assistec.ui.dialogos_loja import DialogoForma

        dialogo = self.sem_pai(DialogoForma(None, self.repo))
        dialogo.a_prazo.setChecked(True)

        self.assertFalse(dialogo.em_especie.isEnabled())
        self.assertFalse(dialogo.taxa.isEnabled())

    def test_nome_repetido_e_recusado(self) -> None:
        from assistec.ui.dialogos_loja import DialogoForma

        dialogo = self.sem_pai(DialogoForma(None, self.repo))
        dialogo.nome.setText("Pix")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_forma_usada_nao_e_excluida_direto(self) -> None:
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=100, forma="PIX"))

        linha = next(
            i
            for i in range(self.tela.grade_formas.rowCount())
            if self.tela.grade_formas.item(i, 0).data(Qt.ItemDataRole.UserRole) == "PIX"
        )
        self.tela.grade_formas.selectRow(linha)

        with silenciar_avisos():
            self.tela._excluir_forma()

        # Com aviso silenciado a resposta é "sim": desativa, não apaga.
        self.assertIsNotNone(self.repo.obter_forma("PIX"))
        self.assertFalse(self.repo.obter_forma("PIX").ativo)


class TestExportacaoCobreTudo(BaseInterface):
    def test_a_exportacao_de_entradas_aceita_venda_e_ordem(self) -> None:
        """O erro antigo: pagamento de venda quebrava a exportação."""
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        venda = self.repo.abrir_venda()
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=5900, forma="DINHEIRO"))

        linhas = exportacao.linhas_de_pagamentos(self.repo)
        documentos = {linha[1] for linha in linhas}

        self.assertTrue(any(d.startswith("OS-") for d in documentos))
        self.assertTrue(any(d.startswith("V-") for d in documentos))

    def test_todas_as_exportacoes_geram_linhas(self) -> None:
        for nome, cabecalho, linhas in (
            ("ordens", exportacao.CABECALHO_ORDENS, exportacao.linhas_de_ordens(self.repo)),
            (
                "pagamentos",
                exportacao.CABECALHO_PAGAMENTOS,
                exportacao.linhas_de_pagamentos(self.repo),
            ),
            ("vendas", exportacao.CABECALHO_VENDAS, exportacao.linhas_de_vendas(self.repo)),
            (
                "produtos",
                exportacao.CABECALHO_PRODUTOS,
                exportacao.linhas_de_produtos(self.repo),
            ),
        ):
            with self.subTest(exportacao=nome):
                self.assertGreater(len(linhas), 0)
                for linha in linhas:
                    self.assertEqual(len(linha), len(cabecalho))


class TestCaixaDoInicioAoFim(BaseInterface):
    """O ciclo completo da gaveta, como o dia da loja acontece."""

    def test_abrir_vender_sangrar_e_fechar(self) -> None:
        # A demonstração deixa um caixa aberto; fecha para começar do zero.
        atual = self.repo.caixa_aberto()
        if atual is not None:
            esperado = self.repo.resumo_do_caixa(atual.id)["esperado"]
            self.repo.fechar_caixa(atual.id, contado=esperado)

        caixa = self.repo.abrir_caixa(fundo=10000, por="Bia")
        self.assertIsNotNone(self.repo.caixa_aberto())

        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        venda = self.repo.abrir_venda(vendedor="Bia")
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))
        total = self.repo.obter_venda(venda).total
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=total, forma="DINHEIRO"))
        self.repo.concluir_venda(venda)

        from assistec.dominio import MovimentoCaixa, TipoMovimentoCaixa

        self.repo.registrar_movimento_de_caixa(
            MovimentoCaixa(
                caixa_id=caixa, tipo=TipoMovimentoCaixa.SANGRIA, valor=5000, motivo="Depósito"
            )
        )

        resumo = self.repo.resumo_do_caixa(caixa)
        self.assertEqual(resumo["esperado"], 10000 + total - 5000)

        self.repo.fechar_caixa(caixa, contado=resumo["esperado"], por="Bia")
        self.assertIsNone(self.repo.caixa_aberto())
        self.assertEqual(self.repo.resumo_do_caixa(caixa)["diferenca"], 0)


class TestCodigoSemFioSolto(unittest.TestCase):
    """Varredura estática: o que existe no código precisa ser usado."""

    RAIZ = Path(__file__).resolve().parent.parent / "assistec"

    @classmethod
    def setUpClass(cls) -> None:
        cls.fontes = {p: p.read_text(encoding="utf-8") for p in cls.RAIZ.rglob("*.py")}
        cls.tudo = "\n".join(cls.fontes.values())

    def test_nenhum_sinal_declarado_fica_sem_ouvinte(self) -> None:
        soltos: list[str] = []
        for caminho, texto in self.fontes.items():
            for nome in re.findall(r"^\s*(\w+)\s*=\s*Signal\(", texto, re.M):
                if not re.search(rf"\.{nome}\.connect\(", self.tudo):
                    soltos.append(f"{caminho.name}: {nome}")

        self.assertEqual(soltos, [])

    def test_toda_tabela_do_banco_e_lida_em_algum_lugar(self) -> None:
        esquema = self.fontes[self.RAIZ / "banco.py"]
        repositorio = self.fontes[self.RAIZ / "repositorio.py"]

        sem_uso = [
            tabela
            for tabela in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", esquema)
            if not re.search(rf"\b{tabela}\b", repositorio)
        ]
        self.assertEqual(sem_uso, [])

    def test_o_menu_e_as_paginas_dizem_a_mesma_coisa(self) -> None:
        """Toda entrada do menu tem uma página montada para ela.

        As ferramentas não aparecem uma a uma no dicionário: entram de uma vez,
        vindas da peça que as monta. Por isso a conferência delas é contra essa
        lista, e não contra o texto do arquivo.
        """
        from assistec.ui.ferramentas import PaginaFerramentas
        from assistec.ui.janela import TELAS

        janela = self.fontes[self.RAIZ / "ui" / "janela.py"]
        das_ferramentas = {chave for chave, _, _ in PaginaFerramentas.FERRAMENTAS}
        self.assertIn("**self.ferramentas.telas", janela)

        for chave, _ in TELAS:
            with self.subTest(tela=chave):
                if chave in das_ferramentas:
                    continue
                self.assertIn(f'"{chave}": self.', janela)


# ================================================= devolução de um item só


class TestDevolucaoParcial(BaseAuditoria):
    def _venda_paga(self, quantidade: int = 3) -> int:
        venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.produto, quantidade=quantidade)
        )
        total = self.repo.obter_venda(venda).total
        self.repo.registrar_pagamento(Pagamento(venda_id=venda, valor=total, forma="DINHEIRO"))
        self.repo.concluir_venda(venda)
        return venda

    def test_uma_unidade_volta_e_o_resto_fica(self) -> None:
        venda = self._venda_paga(3)
        item = self.repo.obter_venda(venda).itens[0]

        abatido = self.repo.devolver_item_de_venda(item.id, quantidade=1)

        depois = self.repo.obter_venda(venda)
        self.assertEqual(abatido, 10000)
        self.assertEqual(depois.itens[0].quantidade, 2)
        self.assertEqual(depois.total, 20000)
        # 10 no estoque, 3 vendidas, 1 devolvida.
        self.assertEqual(self.repo.obter_produto(self.produto).quantidade, 8)

    def test_devolver_tudo_tira_o_item_da_venda(self) -> None:
        venda = self._venda_paga(2)
        item = self.repo.obter_venda(venda).itens[0]

        self.repo.devolver_item_de_venda(item.id)

        self.assertEqual(self.repo.obter_venda(venda).itens, [])
        self.assertEqual(self.repo.obter_produto(self.produto).quantidade, 10)

    def test_o_troco_a_devolver_aparece_no_saldo(self) -> None:
        """Pago mais do que passou a valer: a diferença é do cliente."""
        venda = self._venda_paga(3)
        item = self.repo.obter_venda(venda).itens[0]

        self.repo.devolver_item_de_venda(item.id, quantidade=1)

        depois = self.repo.obter_venda(venda)
        self.assertEqual(depois.pago - depois.total, 10000)

    def test_o_desconto_acompanha_a_proporcao(self) -> None:
        venda = self.repo.abrir_venda(cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=self.produto, quantidade=4, desconto=4000)
        )
        self.repo.concluir_venda(venda)
        item = self.repo.obter_venda(venda).itens[0]

        # Metade das unidades leva metade do desconto.
        abatido = self.repo.devolver_item_de_venda(item.id, quantidade=2)

        self.assertEqual(abatido, 2 * 10000 - 2000)
        self.assertEqual(self.repo.obter_venda(venda).itens[0].desconto, 2000)

    def test_devolver_mais_do_que_levou_devolve_o_que_tem(self) -> None:
        venda = self._venda_paga(2)
        item = self.repo.obter_venda(venda).itens[0]

        self.repo.devolver_item_de_venda(item.id, quantidade=99)

        self.assertEqual(self.repo.obter_produto(self.produto).quantidade, 10)
        self.assertEqual(self.repo.obter_venda(venda).itens, [])

    def test_quantidade_zero_ou_item_inexistente_nao_faz_nada(self) -> None:
        venda = self._venda_paga(2)
        item = self.repo.obter_venda(venda).itens[0]
        antes = self.repo.obter_produto(self.produto).quantidade

        self.assertEqual(self.repo.devolver_item_de_venda(99999), 0)
        self.assertEqual(self.repo.devolver_item_de_venda(item.id, quantidade=-1), 0)
        self.assertEqual(self.repo.obter_produto(self.produto).quantidade, antes)

    def test_aparelho_devolvido_sai_como_devolvido_e_nao_como_novo(self) -> None:
        """A unidade que voltou precisa ser conferida antes de revender."""
        from assistec.dominio import SerieProduto, SituacaoSerie

        aparelho = self.repo.salvar_produto(
            Produto(
                codigo="APR",
                nome="Galaxy A15",
                tipo=TipoProduto.APARELHO,
                controla_serie=True,
                custo=90000,
                preco=139900,
            )
        )
        serie = self.repo.registrar_serie(
            SerieProduto(produto_id=aparelho, serie="490154203237518", custo=90000)
        )

        venda = self.repo.abrir_venda(cliente_id=self.cliente)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=aparelho, serie_id=serie)
        )
        self.repo.concluir_venda(venda)

        item = self.repo.obter_venda(venda).itens[0]
        self.repo.devolver_item_de_venda(item.id)

        self.assertIs(self.repo.obter_serie(serie).situacao, SituacaoSerie.DEVOLVIDO)


# ============================================== venda ligada à ordem


class TestVendaJuntoDaOrdem(BaseAuditoria):
    def _ordem(self) -> int:
        from assistec.dominio import Aparelho, OrdemServico

        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=self.cliente, marca="Samsung", modelo="A54")
        )
        return self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=aparelho,
                defeito="Tela trincada",
                valor_servico=20000,
            )
        )

    def test_a_ordem_mostra_o_que_saiu_junto(self) -> None:
        ordem = self._ordem()
        venda = self._venda()
        self.repo.ligar_venda_a_ordem(venda, ordem)
        self.repo.concluir_venda(venda)

        ligadas = self.repo.vendas_da_ordem(ordem)
        self.assertEqual([v.id for v in ligadas], [venda])
        self.assertEqual(ligadas[0].total, 10000)

    def test_venda_sem_ligacao_nao_aparece_na_ordem(self) -> None:
        ordem = self._ordem()
        self._venda()

        self.assertEqual(self.repo.vendas_da_ordem(ordem), [])

    def test_venda_devolvida_some_da_ordem(self) -> None:
        ordem = self._ordem()
        venda = self._venda()
        self.repo.ligar_venda_a_ordem(venda, ordem)
        self.repo.concluir_venda(venda)
        self.repo.cancelar_venda(venda, "devolvida")

        self.assertEqual(self.repo.vendas_da_ordem(ordem), [])

    def test_desligar_a_venda_da_ordem(self) -> None:
        ordem = self._ordem()
        venda = self._venda()
        self.repo.ligar_venda_a_ordem(venda, ordem)
        self.repo.ligar_venda_a_ordem(venda, None)

        self.assertEqual(self.repo.vendas_da_ordem(ordem), [])


class TestDevolucaoNaTela(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")
        cliente = self.repo.listar_clientes()[0]

        self.capa = capa
        self.venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=cliente.id)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=self.venda, produto_id=capa.id, quantidade=3)
        )
        total = self.repo.obter_venda(self.venda).total
        self.repo.registrar_pagamento(Pagamento(venda_id=self.venda, valor=total, forma="DINHEIRO"))
        self.repo.concluir_venda(self.venda)

    def test_o_dialogo_lista_os_itens_e_devolve_a_quantidade_escolhida(self) -> None:
        from assistec.ui.dialogos_loja import DialogoDevolucao

        antes = self.repo.obter_produto(self.capa.id).quantidade
        gravada = self.repo.obter_venda(self.venda)

        dialogo = self.sem_pai(DialogoDevolucao(None, self.repo, gravada))
        self.assertEqual(dialogo.item.count(), 1)

        dialogo.quantidade.setValue(1)
        dialogo._ao_confirmar()

        self.assertEqual(self.repo.obter_produto(self.capa.id).quantidade, antes + 1)
        self.assertEqual(self.repo.obter_venda(self.venda).itens[0].quantidade, 2)

    def test_aparelho_por_imei_nao_deixa_escolher_quantidade(self) -> None:
        from assistec.ui.dialogos_loja import DialogoDevolucao

        aparelho = next(
            p for p in self.repo.listar_produtos(tipo=TipoProduto.APARELHO) if p.controla_serie
        )
        from assistec.dominio import SituacaoSerie

        serie = self.repo.listar_series(aparelho.id, SituacaoSerie.ESTOQUE)[0]

        venda = self.repo.abrir_venda(cliente_id=self.repo.listar_clientes()[0].id)
        self.repo.adicionar_item_de_venda(
            ItemVenda(venda_id=venda, produto_id=aparelho.id, serie_id=serie.id)
        )
        self.repo.concluir_venda(venda)

        dialogo = self.sem_pai(DialogoDevolucao(None, self.repo, self.repo.obter_venda(venda)))
        self.assertFalse(dialogo.quantidade.isEnabled())

    def test_a_tela_de_vendas_tem_os_dois_caminhos(self) -> None:
        from PySide6.QtWidgets import QPushButton

        self.janela.ir_para("vendas")
        self.processar()

        textos = {b.text() for b in self.janela.vendas.findChildren(QPushButton)}
        self.assertIn("Devolver um item", textos)
        self.assertIn("Devolver venda inteira", textos)


class TestOrdemMostraAVenda(BaseInterface):
    def test_a_ordem_lista_a_venda_ligada(self) -> None:
        from assistec.ui.editor_os import EditorOS

        ordem = self.repo.listar_ordens(apenas_abertas=True)[0]
        capa = next(p for p in self.repo.listar_produtos() if p.codigo == "CAP-S22")

        venda = self.repo.abrir_venda(vendedor="Bia", cliente_id=ordem.cliente_id)
        self.repo.adicionar_item_de_venda(ItemVenda(venda_id=venda, produto_id=capa.id))
        self.repo.ligar_venda_a_ordem(venda, ordem.id)
        self.repo.concluir_venda(venda)

        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        self.assertTrue(editor.cartao_vendas.isVisible())
        self.assertEqual(editor.grade_vendas.rowCount(), 1)

    def test_sem_venda_ligada_o_cartao_nao_aparece(self) -> None:
        from assistec.ui.editor_os import EditorOS

        ordem = self.repo.listar_ordens(apenas_abertas=True)[0]
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        self.assertFalse(editor.cartao_vendas.isVisible())


if __name__ == "__main__":
    unittest.main()
