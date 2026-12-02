"""As fotos e o relatório na tela do sistema.

Aqui o teste clica onde o usuário clicaria: escolhe arquivos (a caixa do sistema
é substituída), remove, edita legenda e confere o que a tela passa a mostrar.
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QLineEdit, QPushButton

from assistec import fotos as arquivo_de_fotos
from assistec.dominio import Foto, MomentoFoto, Status
from assistec.repositorio import SEM_TECNICO
from assistec.ui.editor_os import EditorOS
from assistec.ui.fotos import CartaoFoto, PainelFotos, VisorDeFoto
from testes.test_controles import silenciar_avisos
from testes.test_fotos import imagem_de_teste
from testes.test_interface import BaseInterface


class escolhendo_arquivos:
    """Faz a caixa “abrir arquivo” devolver os caminhos que o teste quiser."""

    def __init__(self, *caminhos: Path) -> None:
        self.caminhos = [str(c) for c in caminhos]

    def __enter__(self):
        self._original = QFileDialog.getOpenFileNames
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (self.caminhos, ""))
        return self

    def __exit__(self, *erro):
        QFileDialog.getOpenFileNames = self._original
        return False


class BasePainel(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.ordem = self.repo.listar_ordens()[0]
        self.painel = self.sem_pai(
            PainelFotos(self.repo, self.caminho_banco, self.ordem.id, autor="Rafael")
        )

    def _arquivo(self, nome: str = "foto.jpg") -> Path:
        return imagem_de_teste(self.pasta_temporaria / "origem" / nome)

    def _cartoes(self) -> list[CartaoFoto]:
        return self.painel.findChildren(CartaoFoto)

    def _botao(self, texto: str) -> QPushButton:
        return next(b for b in self.painel.findChildren(QPushButton) if b.text() == texto)


class TestPainelDeFotos(BasePainel):
    def test_comeca_vazio_e_explica_o_que_fazer(self) -> None:
        self.assertEqual(self._cartoes(), [])
        self.assertEqual(self.painel.resumo.text(), "")

    def test_cada_momento_tem_seu_botao(self) -> None:
        for momento in MomentoFoto:
            with self.subTest(momento=momento):
                self._botao(f"+ {momento.rotulo}")

    def test_botao_da_entrada_guarda_a_foto_e_mostra_o_cartao(self) -> None:
        with escolhendo_arquivos(self._arquivo()):
            self._botao("+ Entrada").click()
        self.processar()

        self.assertEqual(len(self._cartoes()), 1)
        guardada = self.repo.listar_fotos(self.ordem.id)[0]
        self.assertIs(guardada.momento, MomentoFoto.ENTRADA)
        self.assertEqual(guardada.por, "Rafael")
        self.assertTrue(
            arquivo_de_fotos.caminho_da_foto(self.caminho_banco, guardada.arquivo).is_file()
        )

    def test_varias_fotos_de_uma_vez(self) -> None:
        arquivos = [self._arquivo(f"{i}.jpg") for i in range(3)]
        with escolhendo_arquivos(*arquivos):
            self._botao("+ Bancada").click()
        self.processar()

        self.assertEqual(len(self._cartoes()), 3)

    def test_cancelar_a_escolha_nao_guarda_nada(self) -> None:
        with escolhendo_arquivos():
            self._botao("+ Entrada").click()
        self.processar()

        self.assertEqual(self.repo.listar_fotos(self.ordem.id), [])

    def test_arquivo_que_nao_e_imagem_avisa_e_nao_entra(self) -> None:
        texto = self.pasta_temporaria / "recibo.txt"
        texto.write_text("nada", encoding="utf-8")

        with silenciar_avisos(), escolhendo_arquivos(texto):
            self._botao("+ Orçamento").click()
        self.processar()

        self.assertEqual(self.repo.listar_fotos(self.ordem.id), [])

    def test_filtro_mostra_so_o_momento_escolhido(self) -> None:
        with escolhendo_arquivos(self._arquivo("a.jpg")):
            self._botao("+ Entrada").click()
        with escolhendo_arquivos(self._arquivo("b.jpg")):
            self._botao("+ Bancada").click()
        self.processar()
        self.assertEqual(len(self._cartoes()), 2)

        self.painel.filtro.setCurrentIndex(self.painel.filtro.findData(MomentoFoto.BANCADA))
        self.processar()

        cartoes = self._cartoes()
        self.assertEqual(len(cartoes), 1)
        self.assertIs(cartoes[0].foto.momento, MomentoFoto.BANCADA)

    def test_resumo_conta_as_fotos_por_momento(self) -> None:
        with escolhendo_arquivos(self._arquivo("a.jpg"), self._arquivo("b.jpg")):
            self._botao("+ Entrada").click()
        self.processar()

        self.assertIn("2 foto(s)", self.painel.resumo.text())
        self.assertIn("entrada", self.painel.resumo.text().lower())

    def test_legenda_digitada_e_gravada(self) -> None:
        with escolhendo_arquivos(self._arquivo()):
            self._botao("+ Bancada").click()
        self.processar()

        cartao = self._cartoes()[0]
        cartao.descricao.setText("Oxidação no conector de carga")
        cartao.descricao.editingFinished.emit()

        self.assertEqual(
            self.repo.obter_foto(cartao.foto.id).descricao, "Oxidação no conector de carga"
        )

    def test_remover_apaga_registro_e_arquivo(self) -> None:
        with escolhendo_arquivos(self._arquivo()):
            self._botao("+ Entrada").click()
        self.processar()

        cartao = self._cartoes()[0]
        caminho = arquivo_de_fotos.caminho_da_foto(self.caminho_banco, cartao.foto.arquivo)
        remover = next(b for b in cartao.findChildren(QPushButton) if b.text() == "Remover")

        with silenciar_avisos():
            remover.click()
        self.processar()

        self.assertEqual(self.repo.listar_fotos(self.ordem.id), [])
        self.assertFalse(caminho.exists())
        self.assertEqual(self._cartoes(), [])

    def test_clicar_na_miniatura_abre_o_visor(self) -> None:
        with escolhendo_arquivos(self._arquivo()):
            self._botao("+ Entrada").click()
        self.processar()

        foto = self.repo.listar_fotos(self.ordem.id)[0]
        visor = self.sem_pai(
            VisorDeFoto(
                None, arquivo_de_fotos.caminho_da_foto(self.caminho_banco, foto.arquivo), foto
            )
        )
        self.assertIn("Entrada", visor.windowTitle())
        visor.close()

    def test_modo_consulta_nao_deixa_alterar(self) -> None:
        arquivo = arquivo_de_fotos.guardar(self.caminho_banco, self.ordem.id, self._arquivo())
        self.repo.registrar_foto(
            Foto(ordem_id=self.ordem.id, momento=MomentoFoto.ENTRADA, arquivo=arquivo)
        )

        painel = self.sem_pai(
            PainelFotos(self.repo, self.caminho_banco, self.ordem.id, somente_leitura=True)
        )

        botoes = [b.text() for b in painel.findChildren(QPushButton)]
        self.assertNotIn("Remover", botoes)
        self.assertNotIn("+ Entrada", botoes)
        self.assertTrue(painel.findChildren(CartaoFoto)[0].descricao.isReadOnly())
        painel.close()

    def test_foto_sem_arquivo_no_disco_nao_derruba_a_tela(self) -> None:
        """O banco veio de outro computador e as imagens ficaram para trás."""
        self.repo.registrar_foto(
            Foto(
                ordem_id=self.ordem.id,
                momento=MomentoFoto.ENTRADA,
                arquivo=f"{self.ordem.id}/sumiu.jpg",
            )
        )
        self.painel.recarregar()
        self.processar()

        cartao = self._cartoes()[0]
        self.assertEqual(cartao.miniatura.text(), "sem prévia")


class TestFotosNaOrdem(BaseInterface):
    def test_a_ordem_tem_aba_de_fotos_ligada_a_pasta_certa(self) -> None:
        ordem = self.repo.listar_ordens()[0]
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        self.assertEqual(editor.abas.tabText(3), "Fotos")
        self.assertEqual(editor.painel_fotos.caminho_banco, self.caminho_banco)
        editor.close()

    def test_titulo_da_aba_mostra_quantas_fotos_existem(self) -> None:
        ordem = self.repo.listar_ordens()[0]
        editor = self.sem_pai(
            EditorOS(None, self.repo, ordem.id, self.janela.loja, self.caminho_banco)
        )

        arquivo = arquivo_de_fotos.guardar(
            self.caminho_banco, ordem.id, imagem_de_teste(self.pasta_temporaria / "x.jpg")
        )
        self.repo.registrar_foto(
            Foto(ordem_id=ordem.id, momento=MomentoFoto.ENTRADA, arquivo=arquivo)
        )
        editor.painel_fotos.recarregar()
        editor.painel_fotos.alterado.emit()
        self.processar()

        self.assertEqual(editor.abas.tabText(3), "Fotos 1")
        editor.close()


class TestPaginaDeRelatorios(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("relatorios")
        self.processar()
        self.pagina = self.janela.relatorios

    def _tecnicos_na_tabela(self) -> list[str]:
        grade = self.pagina.grade
        return [grade.item(linha, 0).text() for linha in range(grade.rowCount())]

    def _entregar(self, tecnico: str, valor: int) -> int:
        cliente = self.repo.listar_clientes()[0]
        aparelho = self.repo.listar_aparelhos(cliente.id)[0]
        from assistec.dominio import OrdemServico

        ordem = self.repo.criar_ordem(
            OrdemServico(
                cliente_id=cliente.id,
                aparelho_id=aparelho.id,
                defeito="teste",
                tecnico=tecnico,
                entrada_em=date.today() - timedelta(days=2),
                valor_servico=valor,
            )
        )
        self.repo.mudar_status(ordem, Status.ENTREGUE, tecnico)
        return ordem

    def test_o_periodo_comeca_no_mes_atual(self) -> None:
        from assistec.ui.widgets import data_do_campo

        self.assertEqual(data_do_campo(self.pagina.de), date.today().replace(day=1))
        self.assertEqual(data_do_campo(self.pagina.ate), date.today())

    def test_entrega_aparece_na_tabela_e_nos_indicadores(self) -> None:
        # A demonstração já tem entregas no mês; o que importa é o que muda.
        antes = int(self.pagina.metricas["entregues"]._valor.text())

        # Nome que a demonstração não usa: a linha fica só com esta entrega.
        self._entregar("Zuleica", 30000)
        self.pagina.atualizar()
        self.processar()

        self.assertIn("Zuleica", self._tecnicos_na_tabela())
        self.assertEqual(int(self.pagina.metricas["entregues"]._valor.text()), antes + 1)

        linha = self._tecnicos_na_tabela().index("Zuleica")
        self.assertEqual(self.pagina.grade.item(linha, 2).text(), "R$ 300,00")
        self.assertEqual(self.pagina.grade.item(linha, 6).text(), "2,0 dias")

    def test_botao_do_ano_amplia_o_periodo(self) -> None:
        from assistec.ui.widgets import data_do_campo

        botao = next(b for b in self.pagina.findChildren(QPushButton) if b.text() == "Ano")
        botao.click()
        self.processar()

        self.assertEqual(data_do_campo(self.pagina.de), date(date.today().year, 1, 1))

    def test_periodo_invertido_nao_quebra_a_tela(self) -> None:
        from assistec.ui.widgets import definir_data

        self._entregar("Rafael", 10000)
        definir_data(self.pagina.de, date.today())
        definir_data(self.pagina.ate, date.today() - timedelta(days=30))
        self.processar()

        self.assertIn("Rafael", self._tecnicos_na_tabela())

    def test_dois_cliques_no_tecnico_levam_as_ordens_dele(self) -> None:
        self._entregar("Marina", 10000)
        self.pagina.atualizar()
        self.processar()

        linha = self._tecnicos_na_tabela().index("Marina")
        self.pagina.grade.itemDoubleClicked.emit(self.pagina.grade.item(linha, 0))
        self.processar()

        self.assertIs(self.janela.pilha.currentWidget(), self.janela.ordens)
        self.assertEqual(self.janela.ordens.busca.text(), "Marina")
        self.assertGreater(self.janela.ordens.grade.rowCount(), 0)

    def test_linha_sem_dono_nao_tenta_abrir_busca(self) -> None:
        self._entregar("", 10000)
        self.pagina.atualizar()
        self.processar()

        linha = self._tecnicos_na_tabela().index(SEM_TECNICO)
        self.pagina.grade.itemDoubleClicked.emit(self.pagina.grade.item(linha, 0))
        self.processar()

        self.assertIs(self.janela.pilha.currentWidget(), self.pagina)

    def test_tabela_some_quando_nao_ha_movimento(self) -> None:
        from assistec.ui.widgets import definir_data

        # Um intervalo antigo: nenhuma entrega, mas as abertas de hoje seguem lá.
        for ordem in self.repo.listar_ordens(apenas_abertas=True):
            self.repo.mudar_status(ordem.id, Status.CANCELADO, "teste")

        definir_data(self.pagina.de, date(2000, 1, 1))
        definir_data(self.pagina.ate, date(2000, 1, 31))
        self.processar()

        self.assertFalse(self.pagina.grade.isVisible())
        self.assertTrue(self.pagina.vazio.isVisible())

    def test_nenhum_campo_do_relatorio_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.pagina), [])
        for campo in self.pagina.findChildren(QLineEdit):
            self.assertTrue(campo.isReadOnly() or campo.isEnabled())


if __name__ == "__main__":
    unittest.main()
