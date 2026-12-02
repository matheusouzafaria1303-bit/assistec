"""Testes das funções acrescentadas depois da primeira versão.

Cobrem: previsão de entrega opcional, ordenação das tabelas, exclusão de ordem e
de aparelho, controle de garantia e cópias de segurança automáticas.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import Qt

from assistec import backup, banco, demonstracao
from assistec.dominio import Aparelho, Cliente, OrdemServico, Produto, Status
from assistec.repositorio import Repositorio
from assistec.ui.editor_os import EditorOS
from assistec.ui.nova_os import DialogoNovaOS
from assistec.ui.widgets import campo_data, celula_data, celula_valor, data_do_campo, definir_data
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface, montar_aplicativo


class TestPrevisaoOpcional(BaseInterface):
    def test_ordem_sem_previsao_continua_sem_previsao(self) -> None:
        """Antes, abrir e salvar uma OS sem previsão gravava a data mínima do
        campo (1752) e a ordem passava a contar como atrasada."""
        cliente = self.repo.salvar_cliente(Cliente(nome="Sem Previsão", telefone="11900000000"))
        aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Marca", modelo="Modelo")
        )
        ordem_id = self.repo.criar_ordem(
            OrdemServico(cliente_id=cliente, aparelho_id=aparelho, defeito="teste")
        )

        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem_id, self.janela.loja, self.caminho_banco)
        )
        editor._salvar()

        depois = self.repo.obter_ordem(ordem_id)
        self.assertIsNone(depois.previsao_em)
        self.assertFalse(depois.atrasada)
        editor.close()

    def test_previsao_escolhida_e_gravada(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        alvo = date.today() + timedelta(days=5)
        definir_data(editor.previsao, alvo)
        editor._salvar()

        self.assertEqual(self.repo.obter_ordem(ordem.id).previsao_em, alvo)
        editor.close()

    def test_campo_que_nao_aceita_vazio_nunca_devolve_none(self) -> None:
        campo = campo_data()
        definir_data(campo, None)
        self.assertEqual(data_do_campo(campo), date.today())


class TestOrdenacaoDasTabelas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    def test_valores_ordenam_pelo_numero_e_nao_pelo_texto(self) -> None:
        # Como texto, "R$ 1.000,00" viria antes de "R$ 90,00".
        maior = celula_valor(100000)
        menor = celula_valor(9000)
        self.assertTrue(menor < maior)
        self.assertFalse(maior < menor)

    def test_datas_ordenam_cronologicamente(self) -> None:
        # Como texto, "02/01/2027" viria antes de "10/12/2026".
        antes = celula_data(date(2026, 12, 10))
        depois = celula_data(date(2027, 1, 2))
        self.assertTrue(antes < depois)

    def test_data_vazia_vai_para_o_fim(self) -> None:
        com_data = celula_data(date(2026, 1, 1))
        sem_data = celula_data(None)
        self.assertTrue(com_data < sem_data)

    def test_texto_ordena_sem_depender_de_acento(self) -> None:
        from assistec.ui.widgets import celula

        avila = celula("Ávila")
        bento = celula("Bento")
        self.assertTrue(avila < bento)


class TestOrdenacaoNaTela(BaseInterface):
    def test_clicar_no_cabecalho_reordena_a_lista(self) -> None:
        self.janela.ir_para("ordens")
        self.processar()

        grade = self.janela.ordens.grade
        self.assertTrue(grade.isSortingEnabled())

        # Coluna 6 é o total: ordena crescente e confere que os valores sobem.
        grade.sortItems(6, Qt.SortOrder.AscendingOrder)
        self.processar()

        valores = [grade.item(linha, 6).chave for linha in range(grade.rowCount())]
        self.assertEqual(valores, sorted(valores))

        grade.sortItems(6, Qt.SortOrder.DescendingOrder)
        self.processar()
        valores = [grade.item(linha, 6).chave for linha in range(grade.rowCount())]
        self.assertEqual(valores, sorted(valores, reverse=True))

    def test_cliente_recem_cadastrado_fica_selecionado(self) -> None:
        """Com a ordenação ligada, a linha só ganha posição final depois de o Qt
        reordenar — a seleção precisa procurar pelo identificador."""
        self.janela.ir_para("clientes")
        self.processar()

        novo = self.repo.salvar_cliente(Cliente(nome="Zzz Último", telefone="11900001111"))
        self.janela.clientes.atualizar(selecionar=novo)
        self.processar()

        self.assertEqual(self.janela.clientes.cliente_atual.id, novo)


class TestExclusaoDeOrdem(BaseInterface):
    def test_ordem_sem_pagamento_e_excluida_e_devolve_as_produtos(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 5)
        self.assertEqual(self.repo.ordem_tem_pagamentos(ordem.id), 0)

        item = self.repo.listar_itens(ordem.id)[0]
        saldo_antes = self.repo.obter_produto(item.produto_id).quantidade

        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )
        with silenciar_avisos():
            editor._excluir_ordem()

        self.assertIsNone(self.repo.obter_ordem(ordem.id))
        self.assertEqual(
            self.repo.obter_produto(item.produto_id).quantidade, saldo_antes + item.quantidade
        )

    def test_ordem_com_pagamento_e_preservada(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        self.assertGreater(self.repo.ordem_tem_pagamentos(ordem.id), 0)

        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )
        with silenciar_avisos():
            editor._excluir_ordem()

        self.assertIsNotNone(self.repo.obter_ordem(ordem.id))
        editor.close()


class TestExclusaoDeAparelho(BaseInterface):
    def test_aparelho_sem_ordens_pode_ser_removido(self) -> None:
        cliente = self.repo.listar_clientes()[0]
        novo = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente.id, marca="Nokia", modelo="3310")
        )

        self.janela.ir_para("clientes")
        self.janela.clientes.atualizar(selecionar=cliente.id)
        self.processar()

        pagina = self.janela.clientes
        for linha in range(pagina.grade_aparelhos.rowCount()):
            if pagina.grade_aparelhos.item(linha, 0).data(Qt.ItemDataRole.UserRole) == novo:
                pagina.grade_aparelhos.selectRow(linha)
                break

        with silenciar_avisos():
            pagina._remover_aparelho()

        self.assertIsNone(self.repo.obter_aparelho(novo))

    def test_aparelho_com_historico_e_preservado(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        self.assertGreater(self.repo.aparelho_tem_ordens(ordem.aparelho_id), 0)

        self.janela.ir_para("clientes")
        self.janela.clientes.atualizar(selecionar=ordem.cliente_id)
        self.processar()

        pagina = self.janela.clientes
        for linha in range(pagina.grade_aparelhos.rowCount()):
            item = pagina.grade_aparelhos.item(linha, 0)
            if item.data(Qt.ItemDataRole.UserRole) == ordem.aparelho_id:
                pagina.grade_aparelhos.selectRow(linha)
                break

        with silenciar_avisos():
            pagina._remover_aparelho()

        self.assertIsNotNone(self.repo.obter_aparelho(ordem.aparelho_id))


class TestGarantia(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        cliente = self.repo.salvar_cliente(Cliente(nome="Cliente", telefone="11900000000"))
        self.aparelho = self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Marca", modelo="Modelo")
        )
        self.cliente = cliente

    def tearDown(self) -> None:
        self.conexao.close()

    def _entregar(self, dias_atras: int, garantia: int = 90) -> int:
        ordem_id = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=self.cliente,
                aparelho_id=self.aparelho,
                defeito="defeito",
                garantia_dias=garantia,
            )
        )
        self.repo.mudar_status(ordem_id, Status.ENTREGUE)
        entrega = (date.today() - timedelta(days=dias_atras)).isoformat()
        with self.repo.conexao:
            self.repo.conexao.execute(
                "UPDATE ordens SET entregue_em=? WHERE id=?", (entrega, ordem_id)
            )
        return ordem_id

    def test_garantia_conta_da_entrega(self) -> None:
        ordem = self.repo.obter_ordem(self._entregar(dias_atras=10, garantia=90))

        self.assertEqual(ordem.garantia_ate, ordem.entregue_em + timedelta(days=90))
        self.assertTrue(ordem.em_garantia)
        self.assertEqual(ordem.dias_de_garantia_restantes, 80)

    def test_garantia_expirada_nao_conta(self) -> None:
        ordem = self.repo.obter_ordem(self._entregar(dias_atras=100, garantia=90))

        self.assertFalse(ordem.em_garantia)
        self.assertEqual(ordem.dias_de_garantia_restantes, 0)
        self.assertIsNone(self.repo.garantia_vigente(self.aparelho))

    def test_ordem_ainda_nao_entregue_nao_tem_garantia_correndo(self) -> None:
        ordem_id = self.repo.criar_ordem(
            OrdemServico(cliente_id=self.cliente, aparelho_id=self.aparelho, defeito="x")
        )
        ordem = self.repo.obter_ordem(ordem_id)

        self.assertIsNone(ordem.garantia_ate)
        self.assertFalse(ordem.em_garantia)

    def test_garantia_zero_nao_gera_cobertura(self) -> None:
        ordem = self.repo.obter_ordem(self._entregar(dias_atras=1, garantia=0))
        self.assertIsNone(ordem.garantia_ate)
        self.assertFalse(ordem.em_garantia)

    def test_aparelho_que_volta_na_garantia_e_identificado(self) -> None:
        anterior = self._entregar(dias_atras=10)

        vigente = self.repo.garantia_vigente(self.aparelho)
        self.assertIsNotNone(vigente)
        self.assertEqual(vigente.id, anterior)

    def test_a_propria_ordem_nao_conta_como_garantia_anterior(self) -> None:
        ordem_id = self._entregar(dias_atras=5)
        self.assertIsNone(self.repo.garantia_vigente(self.aparelho, ignorar_ordem=ordem_id))

    def test_vale_a_garantia_mais_recente(self) -> None:
        self._entregar(dias_atras=80)
        recente = self._entregar(dias_atras=5)

        self.assertEqual(self.repo.garantia_vigente(self.aparelho).id, recente)


class TestAvisoDeGarantiaNaTela(BaseInterface):
    def test_abertura_avisa_quando_o_aparelho_esta_na_garantia(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 1)
        self.assertTrue(ordem.em_garantia)

        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        dialogo.busca.setText("Ana")
        self.processar()
        dialogo.lista_clientes.setCurrentRow(0)
        self.processar()

        # Escolhe justamente o aparelho que tem serviço na garantia.
        for linha in range(dialogo.lista_aparelhos.count()):
            item = dialogo.lista_aparelhos.item(linha)
            if item.data(Qt.ItemDataRole.UserRole) == ordem.aparelho_id:
                dialogo.lista_aparelhos.setCurrentRow(linha)
                break
        self.processar()

        self.assertTrue(dialogo.aviso_garantia.isVisible())
        self.assertIn("OS-00001", dialogo.aviso_garantia.text())
        dialogo.close()

    def test_aparelho_sem_servico_anterior_nao_mostra_aviso(self) -> None:
        cliente = self.repo.salvar_cliente(Cliente(nome="Aaa Novo", telefone="11911112222"))
        self.repo.salvar_aparelho(Aparelho(cliente_id=cliente, marca="Novo", modelo="Aparelho"))

        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        dialogo.busca.setText("Aaa Novo")
        self.processar()
        dialogo.lista_clientes.setCurrentRow(0)
        self.processar()
        dialogo.lista_aparelhos.setCurrentRow(0)
        self.processar()

        self.assertFalse(dialogo.aviso_garantia.isVisible())
        dialogo.close()


class TestCopiasAutomaticas(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())
        self.caminho = self.pasta / "loja.db"
        self.conexao = banco.conectar(self.caminho)
        demonstracao.carregar(Repositorio(self.conexao))

    def tearDown(self) -> None:
        self.conexao.close()

    def test_grava_a_copia_do_dia(self) -> None:
        gravado = backup.copia_diaria(self.conexao, self.caminho)

        self.assertIsNotNone(gravado)
        self.assertTrue(gravado.exists())
        self.assertEqual(gravado.name, backup.nome_do_dia())

    def test_copia_guarda_os_mesmos_registros(self) -> None:
        gravado = backup.copia_diaria(self.conexao, self.caminho)

        conferencia = banco.conectar(gravado)
        repo_copia = Repositorio(conferencia)
        self.assertEqual(len(repo_copia.listar_ordens()), 5)
        conferencia.close()

    def test_nao_repete_a_copia_no_mesmo_dia(self) -> None:
        primeira = backup.copia_diaria(self.conexao, self.caminho)
        segunda = backup.copia_diaria(self.conexao, self.caminho)

        self.assertIsNotNone(primeira)
        self.assertIsNone(segunda)
        self.assertEqual(len(backup.listar(self.caminho)), 1)

    def test_mantem_apenas_as_copias_mais_recentes(self) -> None:
        pasta = backup.pasta_de_backups(self.caminho)
        pasta.mkdir(parents=True, exist_ok=True)

        # Doze dias de cópias antigas, já existentes.
        for dias in range(1, 13):
            dia = date.today() - timedelta(days=dias)
            backup.gravar_copia(self.conexao, pasta / backup.nome_do_dia(dia))

        backup.copia_diaria(self.conexao, self.caminho, manter=10)

        copias = backup.listar(self.caminho)
        self.assertEqual(len(copias), 10)
        # A do dia é a mais recente e continua lá.
        self.assertEqual(copias[0].name, backup.nome_do_dia())

    def test_banco_em_memoria_nao_gera_copia(self) -> None:
        memoria = banco.conectar(":memory:")
        self.assertIsNone(backup.copia_diaria(memoria, Path(":memory:")))
        memoria.close()

    def test_falha_ao_gravar_nao_interrompe_o_fechamento(self) -> None:
        # Caminho impossível: a função devolve None em vez de levantar erro.
        invalido = Path("Z:/pasta-que-nao-existe/loja.db")
        self.assertIsNone(backup.copia_diaria(self.conexao, invalido))


class TestPecaAvulsaNaOrdemExcluida(BaseInterface):
    def test_excluir_ordem_com_produto_avulsa_nao_mexe_no_estoque(self) -> None:
        from assistec.dominio import ItemOS

        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 4)
        self.repo.adicionar_item(
            ItemOS(ordem_id=ordem.id, descricao="Cola", quantidade=1, valor_unitario=500)
        )
        movimentos_antes = len(self.repo.listar_movimentos())

        self.repo.remover_ordem(ordem.id)

        self.assertEqual(len(self.repo.listar_movimentos()), movimentos_antes)


class TestPecaMinimaContinuaAlertando(BaseInterface):
    def test_devolucao_por_exclusao_de_ordem_tira_a_produto_do_alerta(self) -> None:
        produto = self.repo.obter_produto(
            self.repo.salvar_produto(
                Produto(codigo="ALERTA-1", nome="Peça limite", quantidade=3, estoque_minimo=2)
            )
        )
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 4)

        from assistec.dominio import ItemOS

        self.repo.adicionar_item(
            ItemOS(
                ordem_id=ordem.id,
                produto_id=produto.id,
                descricao=produto.nome,
                quantidade=2,
                valor_unitario=1000,
            )
        )
        self.assertTrue(self.repo.obter_produto(produto.id).precisa_repor)

        self.repo.remover_ordem(ordem.id)
        self.assertFalse(self.repo.obter_produto(produto.id).precisa_repor)


if __name__ == "__main__":
    unittest.main()
