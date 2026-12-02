"""Auditoria dos controles que não são botões e das ações que pedem confirmação.

Complementa ``test_acoes``: aqui entram combos, campos de busca, duplo clique em
tabelas e as operações que só acontecem depois de o usuário confirmar em uma
caixa de diálogo.
"""

from __future__ import annotations

import unittest

from PySide6.QtCore import QMetaMethod, Qt

from assistec.dominio import Produto
from assistec.ui.dialogos import DialogoAparelho, DialogoItem
from assistec.ui.editor_os import EditorOS
from testes.test_interface import BaseInterface


def sinal_tem_ouvinte(objeto, nome_do_sinal: str) -> bool:
    """Diz se alguém está escutando o sinal — ou seja, se o controle faz algo."""
    sinal = getattr(objeto, nome_do_sinal)
    return objeto.isSignalConnected(QMetaMethod.fromSignal(sinal))


class silenciar_avisos:
    """Substitui as caixas de mensagem do Qt durante um trecho do teste.

    ``question`` responde “sim”, que é o caminho que se quer exercitar; as
    demais viram silêncio para que nada fique esperando um clique.
    """

    def __enter__(self):
        from PySide6.QtWidgets import QMessageBox

        self._originais = {
            nome: getattr(QMessageBox, nome)
            for nome in ("information", "warning", "critical", "question")
        }
        for nome in ("information", "warning", "critical"):
            setattr(QMessageBox, nome, staticmethod(lambda *a, **k: None))
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        return self

    def __exit__(self, *erro):
        from PySide6.QtWidgets import QMessageBox

        for nome, original in self._originais.items():
            setattr(QMessageBox, nome, original)
        return False


class TestControlesQueNaoSaoBotoes(BaseInterface):
    def test_buscas_reagem_ao_que_e_digitado(self) -> None:
        campos = {
            "ordens": self.janela.ordens.busca,
            "clientes": self.janela.clientes.busca,
            "estoque": self.janela.estoque.busca,
        }
        for tela, campo in campos.items():
            with self.subTest(tela=tela):
                self.assertTrue(sinal_tem_ouvinte(campo, "textChanged"))

    def test_filtro_de_situacao_reage_a_escolha(self) -> None:
        self.assertTrue(sinal_tem_ouvinte(self.janela.ordens.filtro, "currentIndexChanged"))

    def test_datas_do_financeiro_reagem(self) -> None:
        for campo in (self.janela.financeiro.de, self.janela.financeiro.ate):
            self.assertTrue(sinal_tem_ouvinte(campo, "dateChanged"))

    def test_tabelas_abrem_com_duplo_clique(self) -> None:
        tabelas = {
            "bancada": self.janela.painel.grade_bancada,
            "ordens": self.janela.ordens.grade,
            "aparelhos do cliente": self.janela.clientes.grade_aparelhos,
            "ordens do cliente": self.janela.clientes.grade_ordens,
            "estoque": self.janela.estoque.grade,
            "saldos em aberto": self.janela.financeiro.grade_saldos,
            "pagamentos": self.janela.financeiro.grade_pagamentos,
        }
        for nome, grade in tabelas.items():
            with self.subTest(tabela=nome):
                self.assertTrue(sinal_tem_ouvinte(grade, "doubleClicked"))

    def test_lista_de_clientes_reage_a_selecao(self) -> None:
        self.assertTrue(sinal_tem_ouvinte(self.janela.clientes.grade, "itemSelectionChanged"))

    def test_menu_lateral_troca_de_tela(self) -> None:
        self.assertTrue(sinal_tem_ouvinte(self.janela.menu, "currentRowChanged"))

    def test_dialogo_de_item_reage_a_escolha_da_produto(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        dialogo = self.sem_pai(DialogoItem(None, self.repo, ordem.id))

        self.assertTrue(sinal_tem_ouvinte(dialogo.produto, "currentIndexChanged"))
        self.assertTrue(sinal_tem_ouvinte(dialogo.quantidade, "valueChanged"))
        dialogo.close()

    def test_escolher_produto_preenche_o_preco_e_esconde_a_descricao(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        produto = self.repo.listar_produtos()[0]
        dialogo = self.sem_pai(DialogoItem(None, self.repo, ordem.id))

        dialogo.produto.setCurrentIndex(dialogo.produto.findData(produto.id))
        self.processar()
        self.assertFalse(dialogo.caixa_descricao.isVisible())
        self.assertAlmostEqual(dialogo.valor.value(), produto.preco / 100, places=2)

        dialogo.produto.setCurrentIndex(0)  # volta para peça avulsa
        self.processar()
        self.assertTrue(dialogo.caixa_descricao.isVisible())
        dialogo.close()

    def test_aviso_de_estoque_insuficiente_aparece(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        produto = self.repo.obter_produto(
            self.repo.salvar_produto(Produto(codigo="POUCO-1", nome="Quase acabando", quantidade=1))
        )

        dialogo = self.sem_pai(DialogoItem(None, self.repo, ordem.id))
        dialogo.produto.setCurrentIndex(dialogo.produto.findData(produto.id))
        dialogo.quantidade.setValue(5)
        self.processar()

        self.assertIn("apenas 1", dialogo.aviso.text())
        dialogo.close()

    def test_valores_da_os_recalculam_ao_digitar(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        self.assertTrue(sinal_tem_ouvinte(editor.valor_servico, "valueChanged"))
        self.assertTrue(sinal_tem_ouvinte(editor.desconto, "valueChanged"))

        # O total acompanha a digitação, antes mesmo de salvar: 500 + 489 de peças.
        editor.valor_servico.setValue(500.0)
        self.processar()
        self.assertIn("R$ 989,00", editor.linha_total["valor"].text())
        self.assertIn("não salvas", editor.aviso.text())
        editor.close()


class TestAcoesComConfirmacao(BaseInterface):
    def test_salvar_dados_da_loja_persiste_e_atualiza_a_barra(self) -> None:
        from assistec import configuracao

        self.janela.ir_para("config")
        self.processar()

        pagina = self.janela.config
        pagina.nome.setText("Oficina do Zé")
        pagina.telefone.setText("1140028922")
        # Técnicos e vendedores agora vivem no cadastro da equipe.
        pagina.garantia.setValue(180)

        with silenciar_avisos():
            pagina._salvar_loja()

        salva = configuracao.carregar(self.repo)
        self.assertEqual(salva.nome, "Oficina do Zé")
        self.assertEqual(salva.garantia_padrao_dias, 180)
        self.assertEqual(self.janela.titulo_loja.text(), "Oficina do Zé")

    def test_excluir_cliente_sem_historico(self) -> None:
        from assistec.dominio import Cliente

        novo = self.repo.salvar_cliente(Cliente(nome="Zé Passageiro", telefone="11900002222"))
        self.janela.ir_para("clientes")
        self.janela.clientes.atualizar(selecionar=novo)
        self.processar()

        self.assertEqual(self.janela.clientes.cliente_atual.id, novo)

        with silenciar_avisos():
            self.janela.clientes._excluir_cliente()

        self.assertIsNone(self.repo.obter_cliente(novo))

    def test_cliente_com_historico_nao_e_excluido(self) -> None:
        self.janela.ir_para("clientes")
        self.processar()
        self.janela.clientes.grade.selectRow(0)
        self.processar()

        cliente = self.janela.clientes.cliente_atual
        self.assertGreater(self.repo.cliente_tem_ordens(cliente.id), 0)

        with silenciar_avisos():
            self.janela.clientes._excluir_cliente()

        self.assertIsNotNone(self.repo.obter_cliente(cliente.id))

    def _selecionar_produto(self, produto_id: int) -> None:
        pagina = self.janela.estoque
        for linha in range(pagina.grade.rowCount()):
            item = pagina.grade.item(linha, 0)
            if item.data(Qt.ItemDataRole.UserRole) == produto_id:
                pagina.grade.selectRow(linha)
                return
        self.fail(f"peça {produto_id} não apareceu na lista")

    def test_produto_nunca_usada_pode_ser_excluida(self) -> None:
        produto = self.repo.salvar_produto(Produto(codigo="SOBRA-1", nome="Peça sobrando"))
        self.janela.ir_para("estoque")
        self.processar()

        self._selecionar_produto(produto)
        with silenciar_avisos():
            self.janela.estoque._excluir_produto()

        self.assertIsNone(self.repo.obter_produto(produto))

    def test_produto_usada_em_os_nao_e_excluida(self) -> None:
        usada = self.repo.conexao.execute(
            "SELECT produto_id FROM itens_os WHERE produto_id IS NOT NULL LIMIT 1"
        ).fetchone()["produto_id"]

        self.janela.ir_para("estoque")
        self.processar()

        self._selecionar_produto(usada)
        with silenciar_avisos():
            self.janela.estoque._excluir_produto()

        self.assertIsNotNone(self.repo.obter_produto(usada))

    def test_remover_produto_da_os_pela_tela(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        antes = len(self.repo.listar_itens(ordem.id))
        editor.grade_produtos.selectRow(0)

        with silenciar_avisos():
            editor._remover_item()

        self.assertEqual(len(self.repo.listar_itens(ordem.id)), antes - 1)
        editor.close()

    def test_estornar_pagamento_pela_tela(self) -> None:
        ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        antes = len(self.repo.listar_pagamentos(ordem_id=ordem.id))
        editor.grade_pagamentos.selectRow(0)

        with silenciar_avisos():
            editor._estornar_pagamento()

        self.assertEqual(len(self.repo.listar_pagamentos(ordem_id=ordem.id)), antes - 1)
        editor.close()

    def test_editar_aparelho_pela_ficha_do_cliente(self) -> None:
        self.janela.ir_para("clientes")
        self.processar()
        self.janela.clientes.grade.selectRow(0)
        self.processar()

        pagina = self.janela.clientes
        self.assertGreater(pagina.grade_aparelhos.rowCount(), 0)

        aparelho_id = pagina.grade_aparelhos.item(0, 0).data(Qt.ItemDataRole.UserRole)
        aparelho = self.repo.obter_aparelho(aparelho_id)

        dialogo = self.sem_pai(DialogoAparelho(None, self.repo, aparelho.cliente_id, aparelho))
        dialogo.cor.setText("Vermelho")
        dialogo.salvar()

        self.assertEqual(self.repo.obter_aparelho(aparelho_id).cor, "Vermelho")
        dialogo.close()


class TestFormularioCabeNaTela(BaseInterface):
    """Formulário alto rola; nunca esconde o Salvar nem se redesenha torto.

    O sintoma que trouxe estes testes: trocar a função na ficha da pessoa
    redimensionava a janela, e o desenho anterior ficava para trás no espaço
    aberto — dois "Salvar" na mesma tela.
    """

    def _dialogos(self) -> dict:
        from assistec.ui.dialogos import DialogoCliente
        from assistec.ui.dialogos_equipe import DialogoPessoa
        from assistec.ui.dialogos_orcamento import DialogoOrcamento

        return {
            "pessoa": DialogoPessoa(None, self.repo),
            "cliente": DialogoCliente(None, self.repo),
            "orcamento": DialogoOrcamento(None, self.repo),
        }

    def test_nenhum_formulario_passa_da_altura_da_tela(self) -> None:
        for nome, dialogo in self._dialogos().items():
            with self.subTest(dialogo=nome):
                self.sem_pai(dialogo)
                self.assertLessEqual(dialogo.height(), dialogo.maximumHeight())

    def test_o_salvar_fica_dentro_da_janela(self) -> None:
        from PySide6.QtWidgets import QDialogButtonBox

        for nome, dialogo in self._dialogos().items():
            with self.subTest(dialogo=nome):
                self.sem_pai(dialogo)
                salvar = dialogo.botoes.button(QDialogButtonBox.StandardButton.Save)
                canto = salvar.mapTo(dialogo, salvar.rect().bottomRight())
                self.assertLessEqual(canto.y(), dialogo.height())

    def test_trocar_de_funcao_nao_redimensiona_a_ficha(self) -> None:
        from assistec.ui.dialogos_equipe import DialogoPessoa

        dialogo = self.sem_pai(DialogoPessoa(None, self.repo))
        altura = dialogo.height()

        for indice in range(dialogo.funcao.count()):
            with self.subTest(funcao=dialogo.funcao.itemText(indice)):
                dialogo.funcao.setCurrentIndex(indice)
                self.processar()
                self.assertEqual(dialogo.height(), altura)

    def test_o_cadastro_completo_cresce_e_volta_a_encolher(self) -> None:
        """Aqui a janela muda de tamanho de propósito — e continua cabendo."""
        from assistec.ui.dialogos import DialogoCliente

        dialogo = self.sem_pai(DialogoCliente(None, self.repo))
        simples = dialogo.height()

        dialogo.mostrar_completo.setChecked(True)
        self.processar()
        self.assertGreater(dialogo.height(), simples)
        self.assertLessEqual(dialogo.height(), dialogo.maximumHeight())

        dialogo.mostrar_completo.setChecked(False)
        self.processar()
        self.assertEqual(dialogo.height(), simples)


if __name__ == "__main__":
    unittest.main()
