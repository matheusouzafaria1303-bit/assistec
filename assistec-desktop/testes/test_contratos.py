"""Contratos: o texto da loja, os dados do atendimento e o que fica gravado."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from PySide6.QtCore import Qt

from assistec import banco
from assistec import contratos as modelo_de_texto
from assistec.dominio import (
    Aparelho,
    Cliente,
    Contrato,
    ModeloContrato,
    TipoContrato,
)
from assistec.repositorio import Repositorio
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface

LOJA = {
    "nome": "TecnoFix",
    "documento": "12345678000199",
    "endereco": "Rua das Oficinas, 45",
    "telefone": "1133224455",
    "cidade": "São Paulo",
}


class TestTextoDoModelo(unittest.TestCase):
    """A substituição é só texto: nada aqui depende de banco nem de tela."""

    def test_campo_conhecido_e_trocado(self) -> None:
        resolvido = modelo_de_texto.resolver(
            "Eu, {cliente}, autorizo {loja}.", {"cliente": "Ana", "loja": "TecnoFix"}
        )
        self.assertEqual(resolvido, "Eu, Ana, autorizo TecnoFix.")

    def test_campo_errado_sai_como_foi_escrito(self) -> None:
        """Some silenciosamente seria pior: ninguém veria o engano."""
        resolvido = modelo_de_texto.resolver("Cliente: {clientte}", {"cliente": "Ana"})
        self.assertEqual(resolvido, "Cliente: {clientte}")

    def test_chave_solta_nao_derruba_a_geracao(self) -> None:
        texto = "Valor de R$ 100 { e mais nada"
        self.assertEqual(modelo_de_texto.resolver(texto, {"valor": "x"}), texto)

    def test_campos_desconhecidos_sao_apontados(self) -> None:
        corpo = "{cliente} pagou {valor} pelo {aparelhoo} em {dataa}."
        self.assertEqual(modelo_de_texto.campos_desconhecidos(corpo), ["aparelhoo", "dataa"])

    def test_campos_usados_nao_repetem(self) -> None:
        self.assertEqual(
            modelo_de_texto.campos_usados("{cliente} e {cliente} e {loja}"),
            ["cliente", "loja"],
        )

    def test_os_modelos_de_fabrica_so_usam_campos_conhecidos(self) -> None:
        for tipo, nome, corpo in modelo_de_texto.MODELOS_PADRAO:
            with self.subTest(modelo=nome):
                self.assertEqual(modelo_de_texto.campos_desconhecidos(corpo), [])
                self.assertIn(tipo, {t.value for t in TipoContrato})


class BaseContrato(unittest.TestCase):
    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

        self.cliente = self.repo.salvar_cliente(
            Cliente(
                nome="Ana Paula",
                documento="12345678901",
                telefone="11999998888",
                endereco="Rua A, 10",
                cidade="São Paulo",
            )
        )
        self.aparelho = self.repo.salvar_aparelho(
            Aparelho(
                cliente_id=self.cliente,
                tipo="Celular",
                marca="Samsung",
                modelo="Galaxy S22",
                serie="356938035643809",
            )
        )

    def tearDown(self) -> None:
        self.conexao.close()

    def gerar(self, tipo: TipoContrato, **campos) -> int:
        modelo = self.repo.modelo_padrao(tipo)
        contrato = Contrato(
            tipo=tipo,
            modelo_id=modelo.id if modelo else None,
            cliente_id=self.cliente,
            aparelho_id=self.aparelho,
            titulo=modelo.nome if modelo else "",
            **campos,
        )
        contrato.corpo = modelo_de_texto.resolver(
            modelo.corpo if modelo else "", self.repo.dados_para_contrato(contrato, LOJA)
        )
        return self.repo.criar_contrato(contrato)


class TestModelosNoBanco(BaseContrato):
    def test_a_loja_comeca_com_um_modelo_de_cada_tipo(self) -> None:
        tipos = {m.tipo for m in self.repo.listar_modelos_de_contrato()}
        self.assertEqual(
            tipos,
            {
                TipoContrato.SERVICO,
                TipoContrato.GARANTIA,
                TipoContrato.GARANTIA_ESTENDIDA,
                TipoContrato.VENDA_PARCELADA,
            },
        )

    def test_cada_tipo_tem_um_padrao(self) -> None:
        for tipo in TipoContrato:
            with self.subTest(tipo=tipo.rotulo):
                modelo = self.repo.modelo_padrao(tipo)
                if tipo is TipoContrato.OUTRO:
                    self.assertIsNone(modelo)
                else:
                    self.assertIsNotNone(modelo)
                    self.assertTrue(modelo.padrao)

    def test_marcar_um_padrao_tira_o_padrao_do_outro(self) -> None:
        antigo = self.repo.modelo_padrao(TipoContrato.SERVICO)
        novo = ModeloContrato(
            tipo=TipoContrato.SERVICO, nome="Serviço enxuto", corpo="{cliente}", padrao=True
        )
        self.repo.salvar_modelo_de_contrato(novo)

        self.assertFalse(self.repo.obter_modelo_de_contrato(antigo.id).padrao)
        self.assertEqual(self.repo.modelo_padrao(TipoContrato.SERVICO).id, novo.id)

    def test_modelo_apagado_nao_volta_na_proxima_abertura(self) -> None:
        """A semeadura olha o que já foi semeado, não a tabela vazia."""
        import shutil
        import tempfile
        from pathlib import Path

        pasta = Path(tempfile.mkdtemp())
        try:
            caminho = pasta / "loja.db"
            primeira = banco.conectar(caminho)
            repo = Repositorio(primeira)
            repo.remover_modelo_de_contrato(repo.modelo_padrao(TipoContrato.GARANTIA_ESTENDIDA).id)
            primeira.close()

            segunda = banco.conectar(caminho)
            tipos = {m.tipo for m in Repositorio(segunda).listar_modelos_de_contrato()}
            self.assertNotIn(TipoContrato.GARANTIA_ESTENDIDA, tipos)
            segunda.close()
        finally:
            shutil.rmtree(pasta, ignore_errors=True)


class TestContratoNoBanco(BaseContrato):
    def test_o_contrato_guarda_o_texto_resolvido(self) -> None:
        contrato_id = self.gerar(TipoContrato.SERVICO, valor=45000)
        corpo = self.repo.obter_contrato(contrato_id).corpo

        self.assertIn("Ana Paula", corpo)
        self.assertIn("Galaxy S22", corpo)
        self.assertIn("TecnoFix", corpo)
        self.assertNotIn("{cliente}", corpo)

    def test_mexer_no_modelo_nao_reescreve_o_que_foi_assinado(self) -> None:
        contrato_id = self.gerar(TipoContrato.SERVICO, valor=45000)
        antes = self.repo.obter_contrato(contrato_id).corpo

        modelo = self.repo.modelo_padrao(TipoContrato.SERVICO)
        modelo.corpo = "Texto novo, completamente diferente."
        self.repo.salvar_modelo_de_contrato(modelo)

        self.assertEqual(self.repo.obter_contrato(contrato_id).corpo, antes)

    def test_apagar_o_modelo_nao_apaga_o_contrato(self) -> None:
        contrato_id = self.gerar(TipoContrato.GARANTIA, fim=date.today() + timedelta(days=90))
        modelo = self.repo.modelo_padrao(TipoContrato.GARANTIA)

        self.repo.remover_modelo_de_contrato(modelo.id)

        guardado = self.repo.obter_contrato(contrato_id)
        self.assertIsNotNone(guardado)
        self.assertIn("Ana Paula", guardado.corpo)

    def test_parcelas_fecham_com_o_financiado(self) -> None:
        contrato_id = self.gerar(
            TipoContrato.VENDA_PARCELADA,
            valor=100000,
            entrada=20000,
            parcelas=3,
            primeiro_vencimento=date(2026, 1, 31),
        )
        contrato = self.repo.obter_contrato(contrato_id)

        parcelas = contrato.vencimentos
        self.assertEqual(len(parcelas), 3)
        self.assertEqual(sum(valor for _, valor in parcelas), 80000)
        # Os centavos que não dividem ficam na primeira, e não somem.
        self.assertEqual(parcelas[0][1], 26668)

    def test_o_vencimento_cai_no_ultimo_dia_do_mes_curto(self) -> None:
        contrato = Contrato(
            tipo=TipoContrato.VENDA_PARCELADA,
            valor=90000,
            parcelas=3,
            primeiro_vencimento=date(2026, 1, 31),
        )
        datas = [quando for quando, _ in contrato.vencimentos]
        self.assertEqual(datas, [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)])

    def test_a_tabela_de_parcelas_entra_no_texto(self) -> None:
        contrato_id = self.gerar(
            TipoContrato.VENDA_PARCELADA,
            valor=100000,
            entrada=20000,
            parcelas=4,
            primeiro_vencimento=date.today() + timedelta(days=30),
        )
        corpo = self.repo.obter_contrato(contrato_id).corpo

        self.assertIn("Parcela 1/4", corpo)
        self.assertIn("Parcela 4/4", corpo)

    def test_vigencia_e_situacao(self) -> None:
        vigente = self.repo.obter_contrato(
            self.gerar(
                TipoContrato.GARANTIA_ESTENDIDA,
                valor=19900,
                inicio=date.today(),
                fim=date.today() + timedelta(days=30),
            )
        )
        vencido = self.repo.obter_contrato(
            self.gerar(
                TipoContrato.GARANTIA_ESTENDIDA,
                valor=19900,
                inicio=date.today() - timedelta(days=400),
                fim=date.today() - timedelta(days=1),
            )
        )

        self.assertEqual(vigente.situacao, "Sem assinatura")
        self.repo.assinar_contrato(vigente.id, date.today())
        self.repo.assinar_contrato(vencido.id, date.today())

        self.assertEqual(self.repo.obter_contrato(vigente.id).situacao, "Em vigor")
        self.assertEqual(self.repo.obter_contrato(vencido.id).situacao, "Vencido")

    def test_garantias_a_vencer(self) -> None:
        perto = self.gerar(TipoContrato.GARANTIA_ESTENDIDA, fim=date.today() + timedelta(days=10))
        self.gerar(TipoContrato.GARANTIA_ESTENDIDA, fim=date.today() + timedelta(days=200))

        avisos = [c.id for c in self.repo.garantias_a_vencer(30)]
        self.assertEqual(avisos, [perto])

    def test_assinado_nao_se_apaga(self) -> None:
        contrato_id = self.gerar(TipoContrato.SERVICO, valor=1000)
        self.repo.assinar_contrato(contrato_id, date.today())

        with self.assertRaises(ValueError):
            self.repo.remover_contrato(contrato_id)

        # Tirando a assinatura, o documento volta a ser um rascunho.
        self.repo.assinar_contrato(contrato_id, None)
        self.repo.remover_contrato(contrato_id)
        self.assertIsNone(self.repo.obter_contrato(contrato_id))

    def test_filtros_da_listagem(self) -> None:
        servico = self.gerar(TipoContrato.SERVICO, valor=1000)
        garantia = self.gerar(
            TipoContrato.GARANTIA_ESTENDIDA, fim=date.today() + timedelta(days=60)
        )
        self.repo.assinar_contrato(garantia, date.today())

        so_servico = self.repo.listar_contratos(tipo=TipoContrato.SERVICO)
        self.assertEqual([c.id for c in so_servico], [servico])

        self.assertEqual(
            [c.id for c in self.repo.listar_contratos(apenas_sem_assinatura=True)], [servico]
        )
        self.assertEqual(
            [c.id for c in self.repo.listar_contratos(apenas_vigentes=True)], [garantia]
        )
        self.assertEqual(len(self.repo.listar_contratos(busca="ana")), 2)
        self.assertEqual(len(self.repo.listar_contratos(busca="ninguém")), 0)

    def test_dados_sem_ordem_nem_venda_ficam_vazios_sem_quebrar(self) -> None:
        contrato = Contrato(tipo=TipoContrato.OUTRO, cliente_id=self.cliente)
        dados = self.repo.dados_para_contrato(contrato, LOJA)

        self.assertEqual(dados["os"], "")
        self.assertEqual(dados["venda"], "")
        self.assertEqual(dados["cliente"], "Ana Paula")


class TestContratoNaTela(BaseInterface):
    def setUp(self) -> None:
        super().setUp()
        self.janela.ir_para("contratos")
        self.processar()
        self.tela = self.janela.contratos

    def _selecionar(self, contrato_id: int) -> None:
        linha = next(
            i
            for i in range(self.tela.grade.rowCount())
            if self.tela.grade.item(i, 0).data(Qt.ItemDataRole.UserRole) == contrato_id
        )
        self.tela.grade.selectRow(linha)
        self.processar()

    def _um(self, tipo: TipoContrato):
        return next(c for c in self.repo.listar_contratos() if c.tipo is tipo)

    def _dialogo(self, contrato=None):
        from assistec.ui.dialogos_contrato import DialogoContrato

        return self.sem_pai(DialogoContrato(None, self.repo, self.janela.loja, contrato))

    def test_a_lista_mostra_os_contratos(self) -> None:
        self.assertEqual(self.tela.grade.rowCount(), len(self.repo.listar_contratos()))

    def test_a_aba_de_modelos_mostra_os_textos(self) -> None:
        self.assertEqual(
            self.tela.grade_modelos.rowCount(), len(self.repo.listar_modelos_de_contrato())
        )

    def test_gerar_um_contrato_de_cada_tipo(self) -> None:
        for tipo in TipoContrato:
            if tipo is TipoContrato.OUTRO:
                continue  # sem modelo de fábrica: nada a compor
            with self.subTest(tipo=tipo.rotulo):
                antes = len(self.repo.listar_contratos())
                dialogo = self._dialogo()
                dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(tipo))
                dialogo.cliente.setCurrentIndex(1)
                self.processar()

                if tipo.tem_parcelamento:
                    dialogo.valor.setValue(1000.0)
                    dialogo.entrada.setValue(200.0)
                    dialogo.parcelas.setValue(4)

                self.assertNotEqual(dialogo.corpo.toPlainText().strip(), "")
                dialogo._ao_confirmar()

                self.assertEqual(len(self.repo.listar_contratos()), antes + 1)
                gerado = self.repo.obter_contrato(dialogo.id_salvo)
                self.assertIs(gerado.tipo, tipo)
                self.assertNotIn("{cliente}", gerado.corpo)

    def test_o_tipo_mostra_so_os_campos_que_ele_usa(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoContrato

        dialogo = self.sem_pai(DialogoContrato(None, self.repo, self.janela.loja))

        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.VENDA_PARCELADA))
        self.processar()
        self.assertTrue(dialogo.parcelas.isVisible())
        self.assertFalse(dialogo.fim.isVisible())

        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.GARANTIA_ESTENDIDA))
        self.processar()
        self.assertFalse(dialogo.parcelas.isVisible())
        self.assertTrue(dialogo.fim.isVisible())

    def test_texto_ajustado_a_mao_nao_e_reescrito(self) -> None:
        dialogo = self._dialogo()
        dialogo.cliente.setCurrentIndex(1)
        self.processar()

        dialogo.corpo.setPlainText("Escrevi este contrato à mão.")
        self.processar()

        # Mexer nos campos não pode apagar o que o operador escreveu.
        dialogo.valor.setValue(999.0)
        self.processar()
        self.assertEqual(dialogo.corpo.toPlainText(), "Escrevi este contrato à mão.")

        dialogo._forcar_recomposicao()
        self.processar()
        self.assertIn("CONTRATANTE", dialogo.corpo.toPlainText())

    def test_contrato_sem_texto_e_recusado(self) -> None:
        dialogo = self._dialogo()
        dialogo.corpo.setPlainText("")
        self.processar()

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_parcelamento_sem_parcelas_e_recusado(self) -> None:
        dialogo = self._dialogo()
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.VENDA_PARCELADA))
        dialogo.valor.setValue(1000.0)
        dialogo.parcelas.setValue(0)
        self.processar()

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_entrada_maior_que_o_total_e_recusada(self) -> None:
        dialogo = self._dialogo()
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.VENDA_PARCELADA))
        dialogo.valor.setValue(1000.0)
        dialogo.entrada.setValue(1000.0)
        dialogo.parcelas.setValue(3)
        self.processar()

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_cobertura_que_termina_antes_de_comecar_e_recusada(self) -> None:
        from assistec.ui.widgets import definir_data

        dialogo = self._dialogo()
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.GARANTIA_ESTENDIDA))
        self.processar()

        dialogo.fim.blockSignals(True)
        definir_data(dialogo.fim, date.today() - timedelta(days=10))
        dialogo.fim.blockSignals(False)

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_o_aviso_aponta_campo_sem_dado(self) -> None:
        """Campo citado no modelo e sem dado é buraco no papel."""
        dialogo = self._dialogo()
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.SERVICO))
        dialogo.cliente.setCurrentIndex(0)  # sem cliente
        self.processar()

        self.assertIn("{cliente}", dialogo.aviso.text())

    def test_escolher_a_ordem_traz_o_aparelho_junto(self) -> None:
        dialogo = self._dialogo()
        cliente = next(c for c in self.repo.listar_clientes() if c.nome.startswith("Ana"))
        dialogo.cliente.setCurrentIndex(dialogo.cliente.findData(cliente.id))
        self.processar()

        if dialogo.ordem.count() > 1:
            dialogo.ordem.setCurrentIndex(1)
            self.processar()
            ordem = self.repo.obter_ordem(dialogo.ordem.currentData())
            self.assertEqual(dialogo.aparelho.currentData(), ordem.aparelho_id)

    def test_assinar_e_desassinar_pela_tela(self) -> None:
        alvo = self._um(TipoContrato.SERVICO)
        self.assertFalse(alvo.assinado)
        self._selecionar(alvo.id)

        self.tela._assinar()
        self.assertTrue(self.repo.obter_contrato(alvo.id).assinado)

        self._selecionar(alvo.id)
        with silenciar_avisos():
            self.tela._assinar()
        self.assertFalse(self.repo.obter_contrato(alvo.id).assinado)

    def test_excluir_assinado_e_recusado_pela_tela(self) -> None:
        assinado = self._um(TipoContrato.VENDA_PARCELADA)
        self._selecionar(assinado.id)

        with silenciar_avisos():
            self.tela._excluir()

        self.assertIsNotNone(self.repo.obter_contrato(assinado.id))

    def test_modelo_novo_pela_tela(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoModeloContrato

        antes = len(self.repo.listar_modelos_de_contrato())
        dialogo = self.sem_pai(DialogoModeloContrato(None, self.repo))
        dialogo.nome.setText("Termo de retirada")
        dialogo.tipo.setCurrentIndex(dialogo.tipo.findData(TipoContrato.OUTRO))
        dialogo.corpo.setPlainText("Eu, {cliente}, retirei o {aparelho} em {data}.")
        dialogo._ao_confirmar()

        self.assertEqual(len(self.repo.listar_modelos_de_contrato()), antes + 1)
        salvo = self.repo.obter_modelo_de_contrato(dialogo.id_salvo)
        self.assertIs(salvo.tipo, TipoContrato.OUTRO)

    def test_o_editor_avisa_sobre_campo_escrito_errado(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoModeloContrato

        dialogo = self.sem_pai(DialogoModeloContrato(None, self.repo))
        dialogo.corpo.setPlainText("Cliente: {clientte}")
        self.processar()

        self.assertIn("{clientte}", dialogo.aviso.text())

    def test_inserir_campo_escreve_no_texto(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoModeloContrato

        dialogo = self.sem_pai(DialogoModeloContrato(None, self.repo))
        dialogo.corpo.setPlainText("")
        dialogo.campo.setCurrentIndex(dialogo.campo.findData("cliente"))
        dialogo._inserir_campo()

        self.assertEqual(dialogo.corpo.toPlainText(), "{cliente}")

    def test_modelo_sem_nome_e_recusado(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoModeloContrato

        dialogo = self.sem_pai(DialogoModeloContrato(None, self.repo))
        dialogo.corpo.setPlainText("Texto")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_a_folha_impressa_sai_com_o_texto_gravado(self) -> None:
        from assistec.ui.impressao import html_contrato

        contrato = self.repo.obter_contrato(self._um(TipoContrato.VENDA_PARCELADA).id)
        html = html_contrato(contrato, self.janela.loja)

        self.assertIn(contrato.identificacao, html)
        self.assertIn("Parcela 1/6", html)
        self.assertIn(self.janela.loja.nome, html)

    def test_nenhum_controle_da_tela_e_decorativo(self) -> None:
        from testes.test_acoes import controles_sem_acao

        self.assertEqual(controles_sem_acao(self.tela), [])

    def test_nenhum_controle_dos_dialogos_e_decorativo(self) -> None:
        from assistec.ui.dialogos_contrato import DialogoContrato, DialogoModeloContrato
        from testes.test_acoes import controles_sem_acao

        dialogos = [
            DialogoContrato(None, self.repo, self.janela.loja),
            DialogoModeloContrato(None, self.repo),
        ]
        for dialogo in dialogos:
            with self.subTest(dialogo=type(dialogo).__name__):
                self.sem_pai(dialogo)
                self.assertEqual(controles_sem_acao(dialogo), [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
