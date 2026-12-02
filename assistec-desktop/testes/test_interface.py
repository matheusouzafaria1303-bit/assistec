"""Testes da interface: fiação entre telas, diálogos e banco.

As janelas são montadas de verdade, mas nunca vão para o monitor
(``WA_DontShowOnScreen``), e os diálogos são confirmados chamando a ação do
botão em vez de ``exec()`` — que bloquearia esperando alguém clicar.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from assistec import banco, demonstracao
from assistec.configuracao import ConfigLoja
from assistec.dominio import Produto, Status
from assistec.repositorio import Repositorio
from assistec.ui import idioma, tema
from assistec.ui.dialogos import DialogoCliente, DialogoItem, DialogoPagamento, DialogoProduto
from assistec.ui.editor_os import EditorOS
from assistec.ui.janela import MENU, TELAS, JanelaPrincipal
from assistec.ui.nova_os import DialogoNovaOS

APLICATIVO: QApplication | None = None


def montar_aplicativo() -> QApplication:
    global APLICATIVO
    if APLICATIVO is None:
        APLICATIVO = QApplication.instance() or QApplication([])
        # A mesma preparação do aplicativo de verdade: sem o idioma, os testes
        # veriam botões que o usuário não vê.
        idioma.aplicar(APLICATIVO)
        tema.aplicar(APLICATIVO)
    return APLICATIVO


class BaseInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        demonstracao.carregar(self.repo)

        # As fotos moram ao lado do banco. Uma pasta temporária garante que
        # nenhum teste escreva na pasta do projeto nem na do usuário.
        self.pasta_temporaria = Path(tempfile.mkdtemp())
        self.caminho_banco = self.pasta_temporaria / "memoria.db"

        self.janela = JanelaPrincipal(self.repo, self.caminho_banco)
        self.janela.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.janela.resize(1280, 820)
        self.janela.show()
        self.processar()

        #: Janelas abertas pelo teste, para serem destruídas ao final.
        self._abertas: list = [self.janela]

    def tearDown(self) -> None:
        # Fechar não destrói: o Qt mantém o widget vivo, e uma suíte com
        # centenas de testes acumularia milhares de janelas — o que deixa toda
        # busca por filhos e todo cálculo de estilo mais lento a cada teste.
        for janela in self._abertas:
            janela.close()
            janela.setParent(None)
            janela.deleteLater()
        self._abertas.clear()

        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.conexao.close()
        shutil.rmtree(self.pasta_temporaria, ignore_errors=True)

    def processar(self) -> None:
        self.aplicativo.processEvents()

    def sem_pai(self, dialogo):
        """Prepara um diálogo para uso no teste, sem exibi-lo.

        O diálogo entra na lista de destruição: quem esquecer de fechá-lo não
        deixa lixo para os testes seguintes.
        """
        dialogo.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        dialogo.show()
        self.processar()
        self._abertas.append(dialogo)
        return dialogo


def _luminosidade(cor: str) -> int:
    """Soma dos canais — basta para dizer qual dos dois tons é o mais claro."""
    return sum(int(cor.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))


class TestNavegacao(BaseInterface):
    def test_todas_as_telas_abrem_sem_erro(self) -> None:
        for chave, _ in TELAS:
            with self.subTest(tela=chave):
                self.janela.ir_para(chave)
                self.processar()
                self.assertIs(self.janela.pilha.currentWidget(), self.janela.paginas[chave])

    def test_menu_mostra_todas_as_telas(self) -> None:
        # A lista tem as telas mais um título por grupo.
        self.assertEqual(self.janela.menu.count(), len(TELAS) + len(MENU))

    def test_o_menu_e_separado_por_grupos(self) -> None:
        titulos = [t.upper() for t, _ in MENU]
        vistos = []

        for linha in range(self.janela.menu.count()):
            item = self.janela.menu.item(linha)
            chave = item.data(Qt.ItemDataRole.UserRole)
            if chave is None:
                # Título de grupo: clica para abrir e fechar, mas as setas do
                # teclado passam direto por ele, e ele não é uma tela.
                self.assertTrue(any(item.text().endswith(nome) for nome in titulos))
                self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsSelectable)
                self.assertTrue(item.flags() & Qt.ItemFlag.ItemIsEnabled)
            else:
                vistos.append(chave)

        self.assertEqual(vistos, [chave for chave, _ in TELAS])

    def test_cada_tela_aparece_em_um_grupo_so(self) -> None:
        chaves = [chave for _, grupo in MENU for chave, _ in grupo]
        self.assertEqual(len(chaves), len(set(chaves)))
        self.assertEqual(set(chaves), set(self.janela.paginas))

    def test_a_barra_nunca_passa_do_fim_da_janela(self) -> None:
        """Com dezenove telas a barra rola; o que ela não pode é ser cortada."""
        barra = self.janela.navegacao
        base = barra.mapTo(self.janela, barra.rect().bottomLeft()).y()

        self.assertLessEqual(base, self.janela.height())
        self.assertGreater(barra.verticalScrollBar().maximum(), 0)

    def test_fechar_grupos_dispensa_a_rolagem(self) -> None:
        """É para isso que os grupos fecham: caber a lista no monitor."""
        for titulo, _ in MENU[:2]:
            self.janela.alternar_grupo(titulo)
        self.processar()

        self.assertFalse(self.janela.navegacao.verticalScrollBar().isVisible())

    def test_numa_janela_baixa_a_barra_rola_em_vez_de_sumir(self) -> None:
        """Antes o menu tinha altura fixa: o fim da lista ficava atrás do rodapé."""
        self.janela.resize(1060, 660)
        self.processar()

        self.assertTrue(self.janela.navegacao.verticalScrollBar().isVisible())
        # Quem rola é a barra inteira; o menu nunca tem barra própria.
        self.assertFalse(self.janela.menu.verticalScrollBar().isVisible())

    def test_fechar_um_grupo_esconde_as_telas_dele(self) -> None:
        alvo, telas = MENU[1]
        chaves = {chave for chave, _ in telas}

        self.janela.alternar_grupo(alvo)
        self.processar()

        for linha in range(self.janela.menu.count()):
            item = self.janela.menu.item(linha)
            chave = item.data(Qt.ItemDataRole.UserRole)
            with self.subTest(linha=linha):
                if chave in chaves:
                    self.assertTrue(self.janela.menu.isRowHidden(linha))
                elif chave is not None:
                    self.assertFalse(self.janela.menu.isRowHidden(linha))

        # O título continua visível, com a seta virada.
        titulo = self.janela.menu.item(self._linha_do_grupo(alvo))
        self.assertTrue(titulo.text().startswith("\u25b8"))
        self.assertIn(alvo.upper(), titulo.text())

    def test_abrir_de_novo_traz_as_telas_de_volta(self) -> None:
        alvo = MENU[2][0]

        self.janela.alternar_grupo(alvo)
        self.janela.alternar_grupo(alvo)
        self.processar()

        escondidas = [
            linha
            for linha in range(self.janela.menu.count())
            if self.janela.menu.isRowHidden(linha)
        ]
        self.assertEqual(escondidas, [])
        self.assertTrue(
            self.janela.menu.item(self._linha_do_grupo(alvo)).text().startswith("\u25be")
        )

    def test_o_menu_encolhe_quando_um_grupo_fecha(self) -> None:
        antes = self.janela.menu.height()

        self.janela.alternar_grupo(MENU[0][0])
        self.processar()

        self.assertLess(self.janela.menu.height(), antes)

    def test_o_que_ficou_fechado_volta_fechado_na_proxima_abertura(self) -> None:
        alvo = MENU[3][0]
        self.janela.alternar_grupo(alvo)

        outra = JanelaPrincipal(self.repo, self.caminho_banco)
        outra.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        outra.show()
        self._abertas.append(outra)
        self.processar()

        self.assertIn(alvo, outra.recolhidos)

    def test_ir_para_uma_tela_de_grupo_fechado_abre_o_grupo(self) -> None:
        """Senão a tela trocaria sem nada no menu mostrar para onde."""
        alvo, telas = MENU[2]
        chave = telas[0][0]

        self.janela.alternar_grupo(alvo)
        self.processar()
        self.assertIn(alvo, self.janela.recolhidos)

        self.janela.ir_para(chave)
        self.processar()

        self.assertNotIn(alvo, self.janela.recolhidos)
        self.assertIs(self.janela.pilha.currentWidget(), self.janela.paginas[chave])

    def test_clicar_no_titulo_fecha_o_grupo(self) -> None:
        alvo = MENU[1][0]
        titulo = self.janela.menu.item(self._linha_do_grupo(alvo))

        self.janela.menu.itemClicked.emit(titulo)
        self.processar()

        self.assertIn(alvo, self.janela.recolhidos)

    def test_clicar_numa_tela_nao_fecha_grupo_nenhum(self) -> None:
        item = self.janela.menu.item(self._linha_da_tela("painel"))

        self.janela.menu.itemClicked.emit(item)
        self.processar()

        self.assertEqual(self.janela.recolhidos, set())

    def _linha_do_grupo(self, titulo: str) -> int:
        from assistec.ui.janela import PAPEL_GRUPO

        return next(
            linha
            for linha in range(self.janela.menu.count())
            if self.janela.menu.item(linha).data(Qt.ItemDataRole.UserRole) is None
            and self.janela.menu.item(linha).data(PAPEL_GRUPO) == titulo
        )

    def _linha_da_tela(self, chave: str) -> int:
        return next(
            linha
            for linha in range(self.janela.menu.count())
            if self.janela.menu.item(linha).data(Qt.ItemDataRole.UserRole) == chave
        )

    def test_o_botao_do_tema_fica_no_pe_da_barra(self) -> None:
        from assistec.ui import tema

        self.assertEqual(tema.modo, "claro")
        self.assertEqual(self.janela.botao_tema.text(), "Modo escuro")

    def test_o_botao_troca_o_tema_e_guarda_a_escolha(self) -> None:
        from assistec import configuracao
        from assistec.ui import tema

        try:
            self.janela.botao_tema.click()
            self.processar()

            self.assertEqual(tema.modo, "escuro")
            self.assertEqual(configuracao.carregar(self.repo).tema, "escuro")
            # O botão diz para onde vai, não onde está.
            self.assertEqual(self.janela.botao_tema.text(), "Modo claro")

            self.janela.botao_tema.click()
            self.processar()

            self.assertEqual(tema.modo, "claro")
            self.assertEqual(configuracao.carregar(self.repo).tema, "claro")
        finally:
            # O tema é do aplicativo inteiro: sem devolver, os testes seguintes
            # herdariam o escuro e mediriam cores erradas.
            tema.aplicar(self.aplicativo, "claro")

    def test_o_tema_escuro_troca_as_cores_de_verdade(self) -> None:
        from assistec.ui import tema

        claro = (tema.TELA, tema.TINTA, tema.MARCA, tema.CORES_STATUS["PRONTO"])
        try:
            self.janela.trocar_tema("escuro")
            self.processar()
            escuro = (tema.TELA, tema.TINTA, tema.MARCA, tema.CORES_STATUS["PRONTO"])

            self.assertNotEqual(claro, escuro)
            # No escuro o fundo é mais escuro que o texto; no claro, o contrário.
            self.assertLess(_luminosidade(tema.TELA), _luminosidade(tema.TINTA))
        finally:
            tema.aplicar(self.aplicativo, "claro")

        self.assertGreater(_luminosidade(tema.TELA), _luminosidade(tema.TINTA))

    def test_painel_lista_as_ordens_abertas(self) -> None:
        self.janela.ir_para("painel")
        self.processar()

        abertas = len(self.repo.listar_ordens(apenas_abertas=True))
        self.assertEqual(self.janela.painel.grade_bancada.rowCount(), abertas)

    def test_busca_de_ordens_filtra_a_tabela(self) -> None:
        self.janela.ir_para("ordens")
        self.processar()

        self.janela.ordens.busca.setText("Carlos")
        self.processar()
        self.assertEqual(self.janela.ordens.grade.rowCount(), 1)

        self.janela.ordens.busca.setText("xyz-inexistente")
        self.processar()
        self.assertEqual(self.janela.ordens.grade.rowCount(), 0)

    def test_filtro_por_situacao(self) -> None:
        self.janela.ir_para("ordens")
        self.processar()

        indice = self.janela.ordens.filtro.findData(Status.ENTREGUE.value)
        self.janela.ordens.filtro.setCurrentIndex(indice)
        self.processar()

        entregues = len(self.repo.listar_ordens(status=Status.ENTREGUE))
        self.assertEqual(self.janela.ordens.grade.rowCount(), entregues)


class TestAberturaDeOS(BaseInterface):
    def test_abrir_ordem_pelo_dialogo(self) -> None:
        antes = len(self.repo.listar_ordens())

        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        dialogo.lista_clientes.setCurrentRow(0)
        self.processar()
        dialogo.lista_aparelhos.setCurrentRow(0)
        dialogo.defeito.setPlainText("Tela piscando ao ligar")
        dialogo.valor.setValue(150.0)
        dialogo._abrir()

        self.assertIsNotNone(dialogo.ordem_id)
        self.assertEqual(len(self.repo.listar_ordens()), antes + 1)

        criada = self.repo.obter_ordem(dialogo.ordem_id)
        self.assertEqual(criada.defeito, "Tela piscando ao ligar")
        self.assertEqual(criada.valor_servico, 15000)
        self.assertIs(criada.status, Status.ORCAMENTO)

    def test_dialogo_recusa_ordem_sem_defeito(self) -> None:
        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        dialogo.lista_clientes.setCurrentRow(0)
        self.processar()
        dialogo.lista_aparelhos.setCurrentRow(0)
        dialogo.defeito.setPlainText("   ")

        antes = len(self.repo.listar_ordens())
        with self.assertLogs(level="DEBUG") if False else _sem_dialogos():
            dialogo._abrir()

        self.assertIsNone(dialogo.ordem_id)
        self.assertEqual(len(self.repo.listar_ordens()), antes)


class TestEditorDeOS(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.ordem = next(o for o in self.repo.listar_ordens() if o.numero == 2)
        self.editor = self.sem_pai(
            EditorOS(None, self.repo, self.ordem.id, self.janela.loja, self.caminho_banco)
        )

    def tearDown(self) -> None:
        self.editor.close()
        super().tearDown()

    def test_carrega_os_dados_da_ordem(self) -> None:
        self.assertIn("OS-00002", self.editor.titulo.text())
        self.assertEqual(self.editor.defeito.toPlainText(), self.ordem.defeito)
        self.assertEqual(self.editor.grade_produtos.rowCount(), 2)
        self.assertEqual(self.editor.grade_pagamentos.rowCount(), 1)

    def test_salvar_grava_os_campos_editados(self) -> None:
        self.editor.laudo.setPlainText("Trocado o SSD e a memória.")
        self.editor.solucao.setPlainText("Formatado e testado por 24h.")
        self.editor.valor_servico.setValue(250.0)
        self.editor.desconto.setValue(50.0)
        self.editor._salvar()

        recarregada = self.repo.obter_ordem(self.ordem.id)
        self.assertEqual(recarregada.laudo, "Trocado o SSD e a memória.")
        self.assertEqual(recarregada.valor_servico, 25000)
        self.assertEqual(recarregada.desconto, 5000)

    def test_avancar_etapa_registra_historico(self) -> None:
        antes = len(self.repo.obter_ordem(self.ordem.id).historico)

        self.editor._mudar_status(Status.PRONTO)
        self.processar()

        recarregada = self.repo.obter_ordem(self.ordem.id)
        self.assertIs(recarregada.status, Status.PRONTO)
        self.assertEqual(len(recarregada.historico), antes + 1)
        # A barra de ações passa a oferecer a entrega.
        self.assertIn("Entregar", self._textos_do_fluxo())

    def _textos_do_fluxo(self) -> str:
        textos = []
        for indice in range(self.editor.linha_fluxo.count()):
            widget = self.editor.linha_fluxo.itemAt(indice).widget()
            if widget is not None and hasattr(widget, "text"):
                textos.append(widget.text())
        return " ".join(textos)

    def test_adicionar_produto_do_estoque_da_baixa(self) -> None:
        produto = self.repo.salvar_produto(
            Produto(codigo="TESTE-1", nome="Cabo flat", quantidade=4, preco=3000)
        )

        dialogo = self.sem_pai(DialogoItem(None, self.repo, self.ordem.id))
        dialogo.produto.setCurrentIndex(dialogo.produto.findData(produto))
        self.processar()
        dialogo.quantidade.setValue(2)
        dialogo.salvar()

        self.assertEqual(self.repo.obter_produto(produto).quantidade, 2)
        itens = self.repo.listar_itens(self.ordem.id)
        self.assertEqual(itens[-1].descricao, "Cabo flat")
        self.assertEqual(itens[-1].valor_unitario, 3000)

    def test_produto_avulsa_nao_toca_no_estoque(self) -> None:
        movimentos_antes = len(self.repo.listar_movimentos())

        dialogo = self.sem_pai(DialogoItem(None, self.repo, self.ordem.id))
        dialogo.produto.setCurrentIndex(0)  # peça avulsa
        dialogo.descricao.setText("Parafuso especial")
        dialogo.valor.setValue(5.0)
        dialogo.salvar()

        self.assertEqual(len(self.repo.listar_movimentos()), movimentos_antes)
        self.assertEqual(self.repo.listar_itens(self.ordem.id)[-1].descricao, "Parafuso especial")

    def test_pagamento_ja_vem_com_o_saldo_devedor(self) -> None:
        ordem = self.repo.obter_ordem(self.ordem.id)
        dialogo = self.sem_pai(DialogoPagamento(None, self.repo, ordem))

        self.assertAlmostEqual(dialogo.valor.value(), ordem.saldo / 100, places=2)

        dialogo.salvar()
        self.assertEqual(self.repo.obter_ordem(self.ordem.id).saldo, 0)

    def test_remover_produto_devolve_ao_estoque(self) -> None:
        itens = self.repo.listar_itens(self.ordem.id)
        item = itens[0]
        saldo_antes = self.repo.obter_produto(item.produto_id).quantidade

        self.repo.remover_item(item.id)
        self.editor.recarregar()

        self.assertEqual(
            self.repo.obter_produto(item.produto_id).quantidade, saldo_antes + item.quantidade
        )
        self.assertEqual(self.editor.grade_produtos.rowCount(), len(itens) - 1)

    def test_mensagem_de_whatsapp_muda_com_a_etapa(self) -> None:
        self.editor._mudar_status(Status.PRONTO)
        mensagem = self.editor._mensagem_whatsapp("Carlos")
        self.assertIn("pronta para retirada", mensagem)

        self.editor._mudar_status(Status.AGUARDANDO_APROVACAO)
        mensagem = self.editor._mensagem_whatsapp("Carlos")
        self.assertIn("orçamento", mensagem)


class TestCadastros(BaseInterface):
    def test_cadastrar_cliente_pelo_dialogo(self) -> None:
        dialogo = self.sem_pai(DialogoCliente(None, self.repo))
        dialogo.nome.setText("Novo Cliente Teste")
        dialogo.telefone.setText("11955554444")
        dialogo.salvar()

        self.assertIsNotNone(dialogo.id_salvo)
        cliente = self.repo.obter_cliente(dialogo.id_salvo)
        self.assertEqual(cliente.nome, "Novo Cliente Teste")

    def test_produto_existente_nao_permite_editar_saldo_direto(self) -> None:
        produto = self.repo.listar_produtos()[0]
        dialogo = self.sem_pai(DialogoProduto(None, self.repo, produto))

        # O saldo só muda por movimentação, para deixar rastro.
        self.assertFalse(dialogo.quantidade.isEnabled())

        dialogo.preco.setValue(999.0)
        dialogo.salvar()
        self.assertEqual(self.repo.obter_produto(produto.id).quantidade, produto.quantidade)
        self.assertEqual(self.repo.obter_produto(produto.id).preco, 99900)

    def test_nova_produto_permite_saldo_inicial(self) -> None:
        dialogo = self.sem_pai(DialogoProduto(None, self.repo))
        self.assertTrue(dialogo.quantidade.isEnabled())

        dialogo.codigo.setText("NOVA-1")
        dialogo.nome.setText("Peça nova")
        dialogo.quantidade.setValue(7)
        dialogo.salvar()

        criada = next(p for p in self.repo.listar_produtos() if p.codigo == "NOVA-1")
        self.assertEqual(criada.quantidade, 7)


class TestFinanceiro(BaseInterface):
    def test_periodo_do_mes_traz_os_pagamentos(self) -> None:
        self.janela.ir_para("financeiro")
        self.processar()

        pagina = self.janela.financeiro
        pagina._periodo_mes()
        self.processar()

        hoje = date.today()
        esperados = self.repo.listar_pagamentos(de=hoje.replace(day=1), ate=hoje)
        self.assertEqual(pagina.grade_pagamentos.rowCount(), len(esperados))

    def test_saldos_em_aberto_batem_com_o_banco(self) -> None:
        self.janela.ir_para("financeiro")
        self.processar()

        self.assertEqual(
            self.janela.financeiro.grade_saldos.rowCount(), len(self.repo.ordens_com_saldo())
        )


class TestEstoque(BaseInterface):
    def test_filtro_de_reposicao(self) -> None:
        self.janela.ir_para("estoque")
        self.processar()

        pagina = self.janela.estoque
        total = len(self.repo.listar_produtos())
        self.assertEqual(pagina.grade.rowCount(), total)

        pagina.so_repor.setChecked(True)
        self.processar()
        self.assertEqual(pagina.grade.rowCount(), len(self.repo.listar_produtos(apenas_repor=True)))


class TestClientes(BaseInterface):
    def test_selecionar_cliente_mostra_aparelhos_e_ordens(self) -> None:
        self.janela.ir_para("clientes")
        self.processar()

        pagina = self.janela.clientes
        pagina.grade.selectRow(0)
        self.processar()

        cliente = pagina.cliente_atual
        self.assertIsNotNone(cliente)
        self.assertEqual(
            pagina.grade_aparelhos.rowCount(), len(self.repo.listar_aparelhos(cliente.id))
        )
        self.assertEqual(
            pagina.grade_ordens.rowCount(), len(self.repo.ordens_do_cliente(cliente.id))
        )


class TestImpressao(BaseInterface):
    def test_ficha_traz_os_dados_essenciais(self) -> None:
        from assistec.ui.impressao import html_ordem

        ordem = self.repo.obter_ordem(
            next(o for o in self.repo.listar_ordens() if o.numero == 2).id
        )
        loja = ConfigLoja(nome="Loja Teste", documento="12345678000199")
        html = html_ordem(self.repo, ordem, loja)

        self.assertIn("OS-00002", html)
        self.assertIn("Loja Teste", html)
        self.assertIn("Carlos Menezes", html)
        self.assertIn("SSD 480GB SATA", html)
        self.assertIn("TERMO DE GARANTIA", html)
        self.assertIn("R$ 669,00", html)  # total da ordem
        self.assertNotIn("{", html)  # nenhum campo de formatação sobrou


class _sem_dialogos:
    """Silencia as caixas de aviso do Qt durante uma verificação de validação."""

    def __enter__(self):
        from PySide6.QtWidgets import QMessageBox

        self._original = QMessageBox.warning
        QMessageBox.warning = staticmethod(lambda *args, **kwargs: None)
        return self

    def __exit__(self, *erro):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning = self._original
        return False


if __name__ == "__main__":
    unittest.main()
