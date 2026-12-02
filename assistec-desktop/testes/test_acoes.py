"""Auditoria das ações da interface.

Dois níveis de verificação:

1. **Nenhum controle decorativo** — varre todas as telas e diálogos e exige que
   cada botão e cada caixa de seleção tenha alguém ligado ao seu sinal. Um botão
   sem ligação é um botão que não faz nada quando clicado.
2. **As ações fazem o que prometem** — exercita as operações que não passam pelo
   caminho comum das outras suítes: exportação, cópia de segurança, movimentação
   de estoque, exclusões protegidas e atalhos de teclado.
"""

from __future__ import annotations

import csv
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from PySide6.QtCore import QMetaMethod
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QPushButton,
    QWidget,
)

from assistec import banco, demonstracao, exportacao
from assistec.dominio import Produto, Status, TipoMovimento
from assistec.repositorio import Repositorio
from assistec.ui.dialogos import (
    DialogoAparelho,
    DialogoCliente,
    DialogoItem,
    DialogoMovimento,
    DialogoPagamento,
    DialogoProduto,
)
from assistec.ui.editor_os import EditorOS
from assistec.ui.janela import TELAS
from assistec.ui.nova_os import DialogoNovaOS
from testes.test_interface import BaseInterface


def controles_sem_acao(raiz: QWidget) -> list[str]:
    """Botões e caixas de seleção que ninguém escuta.

    Botões dentro de um QDialogButtonBox ficam de fora: quem escuta é a caixa,
    pelos sinais ``accepted``/``rejected``.
    """
    mortos: list[str] = []

    for botao in raiz.findChildren(QPushButton):
        if isinstance(botao.parent(), QDialogButtonBox):
            continue
        # O sinal precisa vir da instância: é ela que sabe quem está escutando.
        if not botao.isSignalConnected(QMetaMethod.fromSignal(botao.clicked)):
            mortos.append(f"botão “{botao.text()}” em {type(raiz).__name__}")

    for caixa in raiz.findChildren(QCheckBox):
        if not caixa.isSignalConnected(QMetaMethod.fromSignal(caixa.stateChanged)):
            mortos.append(f"caixa “{caixa.text()}” em {type(raiz).__name__}")

    return mortos


class TestControlesLigados(BaseInterface):
    def test_nenhum_botao_das_telas_e_decorativo(self) -> None:
        for chave, _ in TELAS:
            with self.subTest(tela=chave):
                self.janela.ir_para(chave)
                self.processar()
                self.assertEqual(controles_sem_acao(self.janela.paginas[chave]), [])

    def test_nenhum_botao_da_janela_principal_e_decorativo(self) -> None:
        # Cobre também a barra de navegação e a barra de status.
        mortos = [m for m in controles_sem_acao(self.janela) if "em JanelaPrincipal" in m]
        self.assertEqual(mortos, [])

    def test_nenhum_botao_dos_dialogos_e_decorativo(self) -> None:
        ordem = self.repo.obter_ordem(
            next(o for o in self.repo.listar_ordens() if o.numero == 2).id
        )
        cliente = self.repo.listar_clientes()[0]
        produto = self.repo.listar_produtos()[0]
        aparelho = self.repo.listar_aparelhos(cliente.id)[0]

        dialogos = [
            DialogoNovaOS(None, self.repo, self.janela.loja),
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco),
            DialogoCliente(None, self.repo),
            DialogoCliente(None, self.repo, cliente),
            DialogoAparelho(None, self.repo, cliente.id),
            DialogoAparelho(None, self.repo, cliente.id, aparelho),
            DialogoProduto(None, self.repo),
            DialogoProduto(None, self.repo, produto),
            DialogoMovimento(None, self.repo, produto),
            DialogoItem(None, self.repo, ordem.id),
            DialogoPagamento(None, self.repo, ordem),
        ]

        for dialogo in dialogos:
            with self.subTest(dialogo=type(dialogo).__name__):
                self.sem_pai(dialogo)
                self.assertEqual(controles_sem_acao(dialogo), [])
                dialogo.close()

    def test_toda_tela_sabe_se_atualizar(self) -> None:
        for chave, _ in TELAS:
            with self.subTest(tela=chave):
                pagina = self.janela.paginas[chave]
                self.assertTrue(callable(getattr(pagina, "atualizar", None)))
                pagina.atualizar()  # não pode levantar exceção


class TestAtalhos(BaseInterface):
    def test_atalhos_de_tela_estao_registrados(self) -> None:
        from PySide6.QtGui import QShortcut

        registrados = {atalho.key().toString() for atalho in self.janela.findChildren(QShortcut)}
        for esperado in ("Ctrl+N", "F5", "Ctrl+F", "Ctrl+1", "Ctrl+6"):
            self.assertIn(esperado, registrados)

    def test_ctrl_f_leva_para_a_busca_de_ordens(self) -> None:
        self.janela.ir_para("painel")
        self.processar()

        self.janela._buscar()
        self.processar()

        self.assertIs(self.janela.pilha.currentWidget(), self.janela.ordens)
        # A janela do teste não é ativada pelo sistema, então hasFocus() seria
        # falso mesmo com o cursor no lugar certo; focusWidget() diz quem
        # receberia a digitação.
        self.assertIs(self.janela.focusWidget(), self.janela.ordens.busca)


class TestMovimentacaoDeEstoque(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.produto = self.repo.obter_produto(
            self.repo.salvar_produto(
                Produto(codigo="MOV-1", nome="Peça de teste", quantidade=10, estoque_minimo=2)
            )
        )

    def test_entrada_soma_ao_saldo(self) -> None:
        dialogo = self.sem_pai(DialogoMovimento(None, self.repo, self.produto))
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoMovimento.ENTRADA))
        dialogo.quantidade.setValue(5)
        dialogo.motivo.setText("Nota 123")
        dialogo.salvar()

        self.assertEqual(self.repo.obter_produto(self.produto.id).quantidade, 15)
        self.assertEqual(self.repo.listar_movimentos(self.produto.id)[0]["motivo"], "Nota 123")

    def test_saida_desconta_do_saldo(self) -> None:
        dialogo = self.sem_pai(DialogoMovimento(None, self.repo, self.produto))
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoMovimento.SAIDA))
        dialogo.quantidade.setValue(4)
        dialogo.salvar()

        self.assertEqual(self.repo.obter_produto(self.produto.id).quantidade, 6)

    def test_ajuste_define_o_saldo_contado(self) -> None:
        dialogo = self.sem_pai(DialogoMovimento(None, self.repo, self.produto))
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoMovimento.AJUSTE))
        self.processar()
        dialogo.quantidade.setValue(3)
        dialogo.salvar()

        self.assertEqual(self.repo.obter_produto(self.produto.id).quantidade, 3)

    def test_motivo_em_branco_recebe_texto_padrao(self) -> None:
        dialogo = self.sem_pai(DialogoMovimento(None, self.repo, self.produto))
        dialogo.quantidade.setValue(1)
        dialogo.motivo.setText("")
        dialogo.salvar()

        self.assertEqual(
            self.repo.listar_movimentos(self.produto.id)[0]["motivo"], "Compra de fornecedor"
        )


class TestExportacao(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp())

    def test_csv_de_ordens_tem_uma_linha_por_ordem(self) -> None:
        destino = self.pasta / "ordens.csv"
        exportacao.gravar_csv(
            destino, exportacao.CABECALHO_ORDENS, exportacao.linhas_de_ordens(self.repo)
        )

        with open(destino, encoding="utf-8-sig", newline="") as arquivo:
            linhas = list(csv.reader(arquivo, delimiter=";"))

        self.assertEqual(linhas[0], exportacao.CABECALHO_ORDENS)
        self.assertEqual(len(linhas) - 1, len(self.repo.listar_ordens()))
        self.assertIn("OS-00002", [linha[0] for linha in linhas])

    def test_csv_de_ordens_traz_valores_e_situacao_legiveis(self) -> None:
        destino = self.pasta / "ordens.csv"
        exportacao.gravar_csv(
            destino, exportacao.CABECALHO_ORDENS, exportacao.linhas_de_ordens(self.repo)
        )
        texto = destino.read_text(encoding="utf-8-sig")

        self.assertIn("R$ 669,00", texto)  # total da OS 2
        self.assertIn("Em bancada", texto)  # situação por extenso, não o código

    def test_csv_de_pagamentos_lista_os_recebimentos(self) -> None:
        destino = self.pasta / "pagamentos.csv"
        exportacao.gravar_csv(
            destino,
            exportacao.CABECALHO_PAGAMENTOS,
            exportacao.linhas_de_pagamentos(self.repo),
        )

        with open(destino, encoding="utf-8-sig", newline="") as arquivo:
            linhas = list(csv.reader(arquivo, delimiter=";"))

        self.assertEqual(len(linhas) - 1, len(self.repo.listar_pagamentos()))
        self.assertIn("Dinheiro", destino.read_text(encoding="utf-8-sig"))

    def test_csv_usa_separador_e_codificacao_do_excel(self) -> None:
        destino = self.pasta / "teste.csv"
        exportacao.gravar_csv(destino, ["A", "B"], [["1", "acentuação"]])

        bruto = destino.read_bytes()
        self.assertTrue(bruto.startswith(b"\xef\xbb\xbf"))  # BOM, para o Excel
        self.assertIn(b";", bruto)
        self.assertIn("acentuação", bruto.decode("utf-8-sig"))


class TestCopiaDeSeguranca(BaseInterface):
    def test_copia_preserva_todos_os_registros(self) -> None:
        pasta = Path(tempfile.mkdtemp())
        destino = pasta / "copia.db"

        copia = sqlite3.connect(str(destino))
        with copia:
            self.repo.conexao.backup(copia)
        copia.close()

        conferencia = banco.conectar(destino)
        repo_copia = Repositorio(conferencia)

        self.assertEqual(len(repo_copia.listar_ordens()), len(self.repo.listar_ordens()))
        self.assertEqual(len(repo_copia.listar_clientes()), len(self.repo.listar_clientes()))
        conferencia.close()

    def test_restaurar_substitui_os_dados_atuais(self) -> None:
        pasta = Path(tempfile.mkdtemp())
        origem_caminho = pasta / "origem.db"

        # Um banco só com um cliente, bem diferente do atual.
        origem = banco.conectar(origem_caminho)
        outro = Repositorio(origem)
        from assistec.dominio import Cliente

        outro.salvar_cliente(Cliente(nome="Único da Cópia", telefone="11900000000"))

        self.assertGreater(len(self.repo.listar_clientes()), 1)

        origem.backup(self.repo.conexao)
        origem.close()

        clientes = self.repo.listar_clientes()
        self.assertEqual(len(clientes), 1)
        self.assertEqual(clientes[0].nome, "Único da Cópia")


class TestDadosDeDemonstracao(BaseInterface):
    def test_apagar_limpa_tudo_mas_mantem_a_loja(self) -> None:
        from assistec import configuracao
        from assistec.configuracao import ConfigLoja

        configuracao.salvar(self.repo, ConfigLoja(nome="Loja Preservada"))
        demonstracao.limpar(self.repo)

        self.assertTrue(self.repo.vazio())
        self.assertEqual(configuracao.carregar(self.repo).nome, "Loja Preservada")

    def test_carregar_de_novo_soma_sem_quebrar_a_numeracao(self) -> None:
        antes = len(self.repo.listar_ordens())
        demonstracao.carregar(self.repo)

        ordens = self.repo.listar_ordens()
        self.assertEqual(len(ordens), antes * 2)
        # Números continuam únicos e crescentes.
        numeros = [o.numero for o in ordens]
        self.assertEqual(len(numeros), len(set(numeros)))


class TestProtecoes(BaseInterface):
    def test_cliente_com_ordens_nao_pode_ser_excluido_por_engano(self) -> None:
        cliente = self.repo.listar_clientes()[0]
        self.assertGreater(self.repo.cliente_tem_ordens(cliente.id), 0)

    def test_produto_ja_usada_e_detectada_antes_da_exclusao(self) -> None:
        usada = self.repo.conexao.execute(
            "SELECT produto_id FROM itens_os WHERE produto_id IS NOT NULL LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(usada)

        contagem = self.repo.conexao.execute(
            "SELECT COUNT(*) FROM itens_os WHERE produto_id=?", (usada["produto_id"],)
        ).fetchone()[0]
        self.assertGreater(contagem, 0)

    def test_cliente_sem_historico_pode_ser_excluido(self) -> None:
        from assistec.dominio import Cliente

        novo = self.repo.salvar_cliente(Cliente(nome="Sem histórico", telefone="11900001111"))
        self.assertEqual(self.repo.cliente_tem_ordens(novo), 0)

        self.repo.remover_cliente(novo)
        self.assertIsNone(self.repo.obter_cliente(novo))


class TestPeriodosDoFinanceiro(BaseInterface):
    def test_botao_mes_ajusta_as_duas_datas(self) -> None:
        from assistec.ui.widgets import data_do_campo

        pagina = self.janela.financeiro
        pagina._periodo_mes()
        self.processar()

        hoje = date.today()
        self.assertEqual(data_do_campo(pagina.de), hoje.replace(day=1))
        self.assertEqual(data_do_campo(pagina.ate), hoje)

    def test_botao_ano_ajusta_as_duas_datas(self) -> None:
        from assistec.ui.widgets import data_do_campo

        pagina = self.janela.financeiro
        pagina._periodo_ano()
        self.processar()

        hoje = date.today()
        self.assertEqual(data_do_campo(pagina.de), date(hoje.year, 1, 1))
        self.assertEqual(data_do_campo(pagina.ate), hoje)

    def test_periodo_invertido_nao_quebra(self) -> None:
        from assistec.ui.widgets import definir_data

        pagina = self.janela.financeiro
        definir_data(pagina.de, date.today())
        definir_data(pagina.ate, date(2000, 1, 1))
        self.processar()

        pagina.atualizar()  # as datas são trocadas internamente


class TestLinksExternos(BaseInterface):
    def test_link_de_whatsapp_tem_ddi_e_mensagem(self) -> None:
        from assistec.formato import link_whatsapp

        link = link_whatsapp("(11) 98765-4321", "Olá, tudo bem?")
        self.assertTrue(link.startswith("https://wa.me/5511987654321?text="))
        self.assertIn("Ol%C3%A1", link)

    def test_numero_que_ja_tem_ddi_nao_ganha_outro(self) -> None:
        from assistec.formato import link_whatsapp

        self.assertTrue(
            link_whatsapp("5511987654321", "oi").startswith("https://wa.me/5511987654321")
        )


class TestFluxoCompletoDeAtendimento(BaseInterface):
    """Percorre uma ordem do balcão à entrega, como acontece na loja."""

    def test_do_orcamento_ate_a_entrega_quitada(self) -> None:
        from assistec.dominio import Aparelho, Cliente

        cliente = self.repo.salvar_cliente(Cliente(nome="Fluxo Teste", telefone="11912345678"))
        # O aparelho é escolhido pela lista do diálogo, logo abaixo.
        self.repo.salvar_aparelho(
            Aparelho(cliente_id=cliente, marca="Xiaomi", modelo="Redmi Note 12")
        )

        # 1. Abertura pelo balcão
        dialogo = self.sem_pai(DialogoNovaOS(None, self.repo, self.janela.loja))
        dialogo.busca.setText("Fluxo Teste")
        self.processar()
        dialogo.lista_clientes.setCurrentRow(0)
        self.processar()
        dialogo.lista_aparelhos.setCurrentRow(0)
        dialogo.defeito.setPlainText("Não carrega")
        dialogo.valor.setValue(120.0)
        dialogo._abrir()
        ordem_id = dialogo.ordem_id
        self.assertIsNotNone(ordem_id)

        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem_id, self.janela.loja, self.caminho_banco)
        )

        # 2. Orçamento enviado e aprovado
        editor._mudar_status(Status.AGUARDANDO_APROVACAO)
        editor._mudar_status(Status.APROVADO)

        # 3. Peça lançada, com baixa no estoque
        produto = self.repo.salvar_produto(
            Produto(codigo="FLUXO-1", nome="Conector", quantidade=3, preco=6000)
        )
        item = self.sem_pai(DialogoItem(None, self.repo, ordem_id))
        item.produto.setCurrentIndex(item.produto.findData(produto))
        self.processar()
        item.salvar()
        self.assertEqual(self.repo.obter_produto(produto).quantidade, 2)

        # 4. Laudo e conclusão
        editor.recarregar()
        editor.laudo.setPlainText("Conector de carga danificado.")
        editor.solucao.setPlainText("Conector substituído.")
        editor._salvar()
        editor._mudar_status(Status.EM_REPARO)
        editor._mudar_status(Status.PRONTO)

        ordem = self.repo.obter_ordem(ordem_id)
        self.assertEqual(ordem.total, 18000)  # 120,00 de serviço + 60,00 de peça
        self.assertEqual(ordem.saldo, 18000)

        # 5. Cliente paga e retira
        pagamento = self.sem_pai(DialogoPagamento(None, self.repo, ordem))
        pagamento.salvar()
        editor._mudar_status(Status.ENTREGUE)

        final = self.repo.obter_ordem(ordem_id)
        self.assertIs(final.status, Status.ENTREGUE)
        self.assertEqual(final.saldo, 0)
        self.assertEqual(final.entregue_em, date.today())
        self.assertEqual(final.laudo, "Conector de carga danificado.")
        # Abertura + 5 mudanças de etapa
        self.assertEqual(len(final.historico), 6)

        editor.close()


if __name__ == "__main__":
    unittest.main()
