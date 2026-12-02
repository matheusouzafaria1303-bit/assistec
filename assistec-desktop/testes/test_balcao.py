"""O executável do caixa: onde ele acha o banco e o que ele mostra."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt

from assistec import banco, demonstracao, local
from assistec.repositorio import Repositorio
from assistec.ui.balcao import TELAS, DialogoOndeEstaOBanco, JanelaBalcao
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface


class TestOndeEstaOBanco(unittest.TestCase):
    """A escolha do banco mora fora do banco — senão não haveria como abri-lo."""

    def setUp(self) -> None:
        self.pasta = Path(tempfile.mkdtemp())
        self.ambiente = {chave: os.environ.get(chave) for chave in ("LOCALAPPDATA", local.VARIAVEL)}
        os.environ["LOCALAPPDATA"] = str(self.pasta)
        os.environ.pop(local.VARIAVEL, None)

    def tearDown(self) -> None:
        for chave, valor in self.ambiente.items():
            if valor is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = valor
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_sem_escolha_ninguem_decide_pelo_operador(self) -> None:
        self.assertIsNone(local.banco_escolhido())

    def test_a_escolha_sobrevive_ao_fechamento(self) -> None:
        alvo = self.pasta / "rede" / "assistec.db"
        local.gravar_banco(alvo)

        self.assertEqual(local.banco_escolhido(), alvo)
        self.assertTrue(local.arquivo_de_preferencia().is_file())

    def test_a_variavel_de_ambiente_manda_mais_que_a_tela(self) -> None:
        local.gravar_banco(self.pasta / "escolhido.db")
        os.environ[local.VARIAVEL] = str(self.pasta / "do_ambiente.db")

        self.assertEqual(local.banco_escolhido(), self.pasta / "do_ambiente.db")

    def test_arquivo_corrompido_vale_como_nenhuma_escolha(self) -> None:
        """Um json quebrado não pode impedir o caixa de abrir."""
        arquivo = local.arquivo_de_preferencia()
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text("isto não é json", encoding="utf-8")

        self.assertIsNone(local.banco_escolhido())

    def test_esquecer_faz_a_pergunta_voltar(self) -> None:
        local.gravar_banco(self.pasta / "x.db")
        local.esquecer_banco()

        self.assertIsNone(local.banco_escolhido())
        self.assertFalse(local.arquivo_de_preferencia().is_file())


class TestDialogoDoBanco(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.guardado = local.arquivo_de_preferencia()
        self.copia = self.guardado.read_bytes() if self.guardado.is_file() else None

    def tearDown(self) -> None:
        if self.copia is None:
            local.esquecer_banco()
        else:
            self.guardado.write_bytes(self.copia)
        super().tearDown()

    def test_a_rede_exige_escolher_a_pasta(self) -> None:
        dialogo = self.sem_pai(DialogoOndeEstaOBanco(None))
        dialogo.onde.setCurrentIndex(dialogo.onde.findData("REDE"))
        self.processar()

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_neste_computador_usa_o_banco_padrao(self) -> None:
        dialogo = self.sem_pai(DialogoOndeEstaOBanco(None))
        dialogo.onde.setCurrentIndex(dialogo.onde.findData("LOCAL"))
        self.processar()

        self.assertTrue(dialogo.validar())
        self.assertEqual(dialogo._alvo(), banco.caminho_padrao())

    def test_pasta_sem_banco_avisa_antes_de_seguir(self) -> None:
        """Apontar para a pasta errada cria uma loja vazia — o pior engano."""
        pasta = Path(tempfile.mkdtemp())
        try:
            dialogo = self.sem_pai(DialogoOndeEstaOBanco(None))
            dialogo.onde.setCurrentIndex(dialogo.onde.findData("REDE"))
            dialogo.escolhida = pasta
            dialogo._atualizar_aviso()
            self.processar()

            self.assertIn("banco vazio", dialogo.aviso.text())

            # Com o aviso silenciado a resposta é "sim": o operador confirmou.
            with silenciar_avisos():
                self.assertTrue(dialogo.validar())
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_pasta_com_banco_e_confirmada(self) -> None:
        pasta = Path(tempfile.mkdtemp())
        try:
            conexao = banco.conectar(pasta / "assistec.db")
            conexao.close()

            dialogo = self.sem_pai(DialogoOndeEstaOBanco(None))
            dialogo.onde.setCurrentIndex(dialogo.onde.findData("REDE"))
            dialogo.escolhida = pasta
            dialogo._atualizar_aviso()
            self.processar()

            self.assertIn("Banco encontrado", dialogo.aviso.text())
            self.assertTrue(dialogo.validar())

            dialogo.salvar()
            self.assertEqual(local.banco_escolhido(), pasta / "assistec.db")
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_nenhum_controle_do_dialogo_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        dialogo = self.sem_pai(DialogoOndeEstaOBanco(None))
        self.assertEqual(controles_sem_acao(dialogo), [])


class TestJanelaDoBalcao(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from testes.test_interface import montar_aplicativo

        cls.aplicativo = montar_aplicativo()

    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)
        demonstracao.carregar(self.repo)

        self.janela = JanelaBalcao(self.repo, Path("rede/assistec.db"))
        self.janela.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.janela.show()
        self.aplicativo.processEvents()

    def tearDown(self) -> None:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication

        self.janela.close()
        self.janela.setParent(None)
        self.janela.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.conexao.close()

    def test_so_tem_o_balcao_e_a_gaveta(self) -> None:
        """O caixa não é o escritório: relatório e cadastro ficam de fora."""
        self.assertEqual(list(self.janela.paginas), [chave for chave, _ in TELAS])
        self.assertEqual(len(self.janela.paginas), 2)

    def test_troca_entre_as_duas_telas(self) -> None:
        for chave, _ in TELAS:
            with self.subTest(tela=chave):
                self.janela.ir_para(chave)
                self.aplicativo.processEvents()
                self.assertIs(self.janela.pilha.currentWidget(), self.janela.paginas[chave])
                self.assertTrue(self.janela.botoes[chave].isChecked())

    def test_a_barra_mostra_onde_estao_os_dados(self) -> None:
        mensagem = self.janela._mensagem_status()
        self.assertIn("assistec.db", mensagem)
        self.assertIn(self.janela.loja.nome, mensagem)

    def test_vende_sobre_o_mesmo_banco_do_sistema(self) -> None:
        produto = next(p for p in self.repo.listar_produtos() if p.quantidade > 0)
        antes = len(self.repo.listar_vendas())

        self.janela.pdv._acrescentar(produto.id)
        self.aplicativo.processEvents()

        self.assertEqual(len(self.repo.listar_vendas()), antes + 1)
        self.assertEqual(self.repo.obter_produto(produto.id).quantidade, produto.quantidade - 1)

    def test_nenhum_controle_da_janela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.janela), [])


class TestBancoNaRede(unittest.TestCase):
    """SQLite numa pasta compartilhada tem regra própria — e ela é grave.

    O WAL coordena os programas por memória compartilhada, que não atravessa a
    rede: um banco em WAL aberto por dois computadores corrompe. Por isso o
    modo de diário depende de onde o arquivo está, e a decisão fica gravada no
    próprio banco.
    """

    BARRA = chr(92)

    def test_reconhece_o_caminho_de_rede(self) -> None:
        unc = self.BARRA * 2 + "SERVIDOR" + self.BARRA + "AssisTec" + self.BARRA + "loja.db"

        self.assertTrue(banco.em_rede(unc))
        self.assertTrue(banco.em_rede(Path(unc)))
        self.assertTrue(banco.em_rede("//servidor/AssisTec/loja.db"))

    def test_o_disco_da_maquina_nao_e_rede(self) -> None:
        self.assertFalse(banco.em_rede(banco.caminho_padrao()))

    def test_no_disco_local_o_banco_usa_wal(self) -> None:
        pasta = Path(tempfile.mkdtemp())
        try:
            conexao = banco.conectar(pasta / "loja.db")
            self.assertEqual(conexao.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            conexao.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_todo_banco_espera_o_outro_programa_antes_de_desistir(self) -> None:
        """Sem espera, a segunda gravação morre com "database is locked"."""
        pasta = Path(tempfile.mkdtemp())
        try:
            conexao = banco.conectar(pasta / "loja.db")
            self.assertEqual(conexao.execute("PRAGMA busy_timeout").fetchone()[0], banco.ESPERA_MS)
            conexao.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_banco_ja_aberto_pela_rede_nao_volta_ao_wal(self) -> None:
        """Voltar ao WAL deixaria o computador da rede sem conseguir abrir."""
        pasta = Path(tempfile.mkdtemp())
        try:
            caminho = pasta / "loja.db"
            primeira = banco.conectar(caminho)
            banco._marcar_compartilhado(primeira)
            primeira.close()

            segunda = banco.conectar(caminho)
            self.assertEqual(segunda.execute("PRAGMA journal_mode").fetchone()[0], "delete")
            segunda.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_dois_programas_gravam_no_mesmo_banco(self) -> None:
        """É o que acontece de verdade: o sistema e o caixa, ao mesmo tempo."""
        from assistec.dominio import Cliente

        pasta = Path(tempfile.mkdtemp())
        try:
            caminho = pasta / "loja.db"
            escritorio = Repositorio(banco.conectar(caminho))
            caixa = Repositorio(banco.conectar(caminho))

            escritorio.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
            caixa.salvar_cliente(Cliente(nome="Bruno", telefone="11988887777"))

            # Cada um enxerga o que o outro gravou, porque o arquivo é um só.
            nomes = {c.nome for c in caixa.listar_clientes()}
            self.assertEqual(nomes, {"Ana", "Bruno"})
            self.assertEqual(len(escritorio.listar_clientes()), 2)

            escritorio.conexao.close()
            caixa.conexao.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)


class TestGeradorDosDoisExecutaveis(unittest.TestCase):
    def test_conhece_os_dois_alvos(self) -> None:
        from ferramentas.gerar_executavel import ALVOS

        self.assertEqual(set(ALVOS), {"sistema", "balcao", "admin"})
        for _, entrada in ALVOS.values():
            with self.subTest(entrada=entrada):
                self.assertTrue((Path(__file__).parent.parent / entrada).is_file())

    def test_alvo_desconhecido_e_recusado(self) -> None:
        from ferramentas.gerar_executavel import main

        self.assertEqual(main(["telefone"]), 1)

    def test_geracao_que_nao_gerou_nada_e_reprovada(self) -> None:
        """O empacotador sai com sucesso mesmo sem conseguir gravar o arquivo.

        É o que acontece com o programa aberto: o Windows tranca as bibliotecas
        do Qt e a versão antiga fica no lugar. Sem esta conferência, a loja era
        avisada de que estava atualizada quando não estava.
        """
        import time

        from ferramentas.gerar_executavel import foi_regravado

        pasta = Path(tempfile.mkdtemp())
        try:
            exe = pasta / "AssisTec.exe"
            exe.write_bytes(b"binario antigo")

            # Um arquivo de antes do começo da geração não conta como gerado.
            self.assertFalse(foi_regravado(exe, time.time() + 1))
            self.assertTrue(foi_regravado(exe, 0))
            self.assertFalse(foi_regravado(pasta / "NaoExiste.exe", 0))
        finally:
            shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
