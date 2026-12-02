"""Idioma da interface e o cadastro de cliente em dois níveis."""

from __future__ import annotations

import unittest
from datetime import date

from PySide6.QtCore import QLibraryInfo, QLocale
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox

from assistec import banco
from assistec.dominio import Cliente
from assistec.repositorio import Repositorio
from assistec.ui import idioma
from assistec.ui.dialogos import DialogoCliente
from testes.test_controles import silenciar_avisos
from testes.test_interface import BaseInterface, montar_aplicativo


class TestIdioma(unittest.TestCase):
    """O que o Qt escreve sozinho precisa sair em português."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.aplicativo = montar_aplicativo()

    def test_a_traducao_do_qt_esta_carregada(self) -> None:
        """Sem ela, as caixas de pergunta voltam a dizer Yes/No."""
        caixa = QMessageBox(
            QMessageBox.Icon.Question,
            "t",
            "m",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        textos = [b.text().replace("&", "") for b in caixa.buttons()]

        self.assertEqual(textos, ["Sim", "Não"])

    def test_os_botoes_padrao_saem_em_portugues(self) -> None:
        caixa = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Close
        )
        textos = {b.text().replace("&", "") for b in caixa.buttons()}

        self.assertEqual(textos, {"Salvar", "Cancelar", "Fechar"})

    def test_o_idioma_do_sistema_e_o_brasileiro(self) -> None:
        """Um computador em inglês mostraria 1,500.00 na tela e 1.500,00 no papel."""
        self.assertEqual(QLocale().name(), "pt_BR")

    def test_os_arquivos_de_traducao_sao_encontrados(self) -> None:
        pastas = idioma.pastas_de_traducao()

        self.assertTrue(pastas)
        self.assertTrue(
            any((pasta / "qtbase_pt_BR.qm").is_file() for pasta in pastas),
            "o catálogo qtbase_pt_BR.qm precisa estar em alguma das pastas",
        )

    def test_a_pasta_do_qt_instalado_entra_na_busca(self) -> None:
        from pathlib import Path

        # O Qt devolve o caminho com barra normal; comparar como Path resolve.
        do_qt = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
        self.assertIn(do_qt, idioma.pastas_de_traducao())

    def test_o_executavel_leva_as_traducoes_junto(self) -> None:
        """Sem esta linha no build, o .exe perde o português do Qt."""
        from pathlib import Path

        receita = (
            Path(__file__).resolve().parent.parent / "ferramentas" / "gerar_executavel.py"
        ).read_text(encoding="utf-8")

        self.assertIn("_traducoes(", receita)
        self.assertIn("--add-data", receita)
        self.assertIn("traducoes", receita)

    def test_aplicar_duas_vezes_nao_quebra(self) -> None:
        """A tela de testes monta o aplicativo uma vez; o de verdade, outra."""
        entraram = idioma.aplicar(QApplication.instance())
        self.assertIn("qtbase_pt_BR", entraram)

    def test_o_sistema_oferece_os_dois_idiomas(self) -> None:
        codigos = [i.codigo for i in idioma.IDIOMAS]
        self.assertEqual(codigos, ["pt_BR", "en"])

    def test_trocar_para_ingles_muda_o_que_o_qt_escreve(self) -> None:
        aplicativo = QApplication.instance()
        try:
            idioma.aplicar(aplicativo, "en")
            caixa = QMessageBox(
                QMessageBox.Icon.Question,
                "t",
                "m",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            self.assertEqual([b.text().replace("&", "") for b in caixa.buttons()], ["Yes", "No"])
            self.assertTrue(QLocale().name().startswith("en"))
        finally:
            # Os outros testes contam com o sistema em português.
            idioma.aplicar(aplicativo, "pt_BR")

    def test_voltar_ao_portugues_desfaz_a_troca(self) -> None:
        aplicativo = QApplication.instance()
        idioma.aplicar(aplicativo, "en")
        idioma.aplicar(aplicativo, "pt_BR")

        caixa = QMessageBox(
            QMessageBox.Icon.Question,
            "t",
            "m",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        self.assertEqual([b.text().replace("&", "") for b in caixa.buttons()], ["Sim", "Não"])

    def test_codigo_desconhecido_cai_no_padrao(self) -> None:
        self.assertIs(idioma.por_codigo("klingon"), idioma.PADRAO)

    def test_so_o_portugues_tem_o_sistema_traduzido(self) -> None:
        """O inglês troca o que o Qt escreve; as telas seguem em português."""
        traduzidos = [i.codigo for i in idioma.IDIOMAS if i.sistema_traduzido]
        self.assertEqual(traduzidos, ["pt_BR"])

    def test_os_dois_idiomas_vao_para_o_executavel(self) -> None:
        from pathlib import Path

        receita = (
            Path(__file__).resolve().parent.parent / "ferramentas" / "gerar_executavel.py"
        ).read_text(encoding="utf-8")

        self.assertIn("IDIOMAS", receita)
        self.assertIn("idioma.catalogos", receita)

    def test_os_catalogos_dos_dois_idiomas_existem(self) -> None:
        pastas = idioma.pastas_de_traducao()

        for cada in idioma.IDIOMAS:
            with self.subTest(idioma=cada.codigo):
                principal = cada.catalogos[0]
                self.assertTrue(
                    any((pasta / f"{principal}.qm").is_file() for pasta in pastas),
                    f"falta o catálogo {principal}.qm",
                )


class TestCadastroDeCliente(unittest.TestCase):
    """As regras do cadastro, sem a tela."""

    def setUp(self) -> None:
        self.conexao = banco.conectar(":memory:")
        self.repo = Repositorio(self.conexao)

    def tearDown(self) -> None:
        self.conexao.close()

    def _completo(self, **mudancas) -> Cliente:
        dados = {
            "nome": "Carlos Menezes",
            "documento": "12345678901",
            "telefone": "1133445566",
            "endereco": "Rua das Acácias",
            "numero": "120",
            "bairro": "Centro",
            "cidade": "São Paulo",
            "estado": "SP",
            "cep": "01000-000",
        }
        dados.update(mudancas)
        return Cliente(**dados)

    # ------------------------------------------------------ cadastro simples

    def test_o_simples_basta_para_atender(self) -> None:
        cliente_id = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
        gravado = self.repo.obter_cliente(cliente_id)

        self.assertEqual(gravado.nome, "Ana")
        self.assertEqual(gravado.contato, "11999998888")

    def test_o_simples_nao_emite_nota_e_diz_o_que_falta(self) -> None:
        simples = Cliente(nome="Ana", telefone="11999998888")

        self.assertFalse(simples.pronto_para_nota)
        self.assertIn("CPF ou CNPJ", simples.falta_para_nota)
        self.assertIn("CEP", simples.falta_para_nota)

    # ----------------------------------------------------- cadastro completo

    def test_o_completo_fica_pronto_para_nota(self) -> None:
        self.assertTrue(self._completo().pronto_para_nota)
        self.assertEqual(self._completo().falta_para_nota, [])

    def test_cada_campo_que_falta_e_apontado(self) -> None:
        for campo, rotulo in Cliente.OBRIGATORIOS_PARA_NOTA:
            with self.subTest(campo=campo):
                incompleto = self._completo(**{campo: ""})
                self.assertIn(rotulo, incompleto.falta_para_nota)

    def test_empresa_sem_inscricao_estadual_e_apontada(self) -> None:
        empresa = self._completo(juridica=True)
        self.assertIn("inscrição estadual", empresa.falta_para_nota)

        empresa.inscricao_estadual = "ISENTO"
        self.assertTrue(empresa.pronto_para_nota)

    def test_pessoa_fisica_nao_precisa_de_inscricao(self) -> None:
        self.assertTrue(self._completo(juridica=False).pronto_para_nota)

    def test_o_endereco_sai_em_uma_linha(self) -> None:
        cliente = self._completo(complemento="Apto 42")
        self.assertEqual(
            cliente.endereco_completo,
            "Rua das Acácias, 120 — Apto 42 · Centro · São Paulo/SP",
        )

    def test_endereco_vazio_nao_vira_pontuacao_solta(self) -> None:
        self.assertEqual(Cliente(nome="Ana").endereco_completo, "")

    def test_o_whatsapp_tem_precedencia_sobre_o_telefone(self) -> None:
        cliente = self._completo(whatsapp="11988887777")
        self.assertEqual(cliente.contato, "11988887777")

    def test_sem_whatsapp_o_contato_e_o_telefone(self) -> None:
        self.assertEqual(self._completo().contato, "1133445566")

    # --------------------------------------------------------- persistência

    def test_todos_os_campos_do_completo_sao_gravados(self) -> None:
        cliente_id = self.repo.salvar_cliente(
            self._completo(
                whatsapp="11988887777",
                whatsapp_secundario="11977776666",
                nascimento=date(1988, 5, 12),
                email="carlos@email.com",
                complemento="Apto 42",
                razao_social="Carlos M. ME",
                juridica=True,
                inscricao_estadual="123456789",
            )
        )
        gravado = self.repo.obter_cliente(cliente_id)

        self.assertEqual(gravado.whatsapp, "11988887777")
        self.assertEqual(gravado.whatsapp_secundario, "11977776666")
        self.assertEqual(gravado.nascimento, date(1988, 5, 12))
        self.assertEqual(gravado.email, "carlos@email.com")
        self.assertEqual(gravado.complemento, "Apto 42")
        self.assertEqual(gravado.razao_social, "Carlos M. ME")
        self.assertTrue(gravado.juridica)
        self.assertEqual(gravado.inscricao_estadual, "123456789")

    def test_a_uf_e_gravada_em_maiuscula(self) -> None:
        cliente_id = self.repo.salvar_cliente(self._completo(estado="sp"))
        self.assertEqual(self.repo.obter_cliente(cliente_id).estado, "SP")

    def test_completar_depois_nao_recadastra(self) -> None:
        """Quem começou simples termina o cadastro no mesmo registro."""
        cliente_id = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))

        cliente = self.repo.obter_cliente(cliente_id)
        cliente.documento = "12345678901"
        cliente.endereco = "Rua A"
        cliente.numero = "10"
        cliente.bairro = "Centro"
        cliente.cidade = "São Paulo"
        cliente.estado = "SP"
        cliente.cep = "01000-000"
        self.repo.salvar_cliente(cliente)

        self.assertEqual(len(self.repo.listar_clientes()), 1)
        self.assertTrue(self.repo.obter_cliente(cliente_id).pronto_para_nota)

    def test_a_busca_encontra_pelo_whatsapp_e_pelo_bairro(self) -> None:
        self.repo.salvar_cliente(self._completo(whatsapp="11988887777", bairro="Vila Mariana"))

        self.assertEqual(len(self.repo.listar_clientes("11988887777")), 1)
        self.assertEqual(len(self.repo.listar_clientes("Vila Mariana")), 1)

    def test_a_lista_de_incompletos_separa_os_dois_niveis(self) -> None:
        self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999"))
        self.repo.salvar_cliente(self._completo())

        incompletos = [c.nome for c in self.repo.clientes_sem_cadastro_completo()]
        self.assertEqual(incompletos, ["Ana"])

    def test_o_banco_antigo_ganha_os_campos_novos(self) -> None:
        """Cadastros de antes desta versão continuam válidos, como simples."""
        self.assertEqual(
            self.conexao.execute("PRAGMA user_version").fetchone()[0], banco.VERSAO_ESQUEMA
        )

        colunas = {linha["name"] for linha in self.conexao.execute("PRAGMA table_info(clientes)")}
        for campo in ("whatsapp", "whatsapp_secundario", "nascimento", "cep", "estado"):
            self.assertIn(campo, colunas)


class TestCadastroNaTela(BaseInterface):
    def _dialogo(self, cliente=None) -> DialogoCliente:
        return self.sem_pai(DialogoCliente(None, self.repo, cliente))

    def test_o_novo_cliente_abre_no_simples(self) -> None:
        """O balcão não pode virar preenchimento de formulário."""
        dialogo = self._dialogo()

        self.assertFalse(dialogo.mostrar_completo.isChecked())
        self.assertFalse(dialogo.completo.isVisible())

    def test_marcar_completo_mostra_o_resto(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)
        self.processar()

        self.assertTrue(dialogo.completo.isVisible())
        self.assertTrue(dialogo.aviso.isVisible())

    def test_o_aviso_lista_o_que_falta_para_a_nota(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)
        dialogo.nome.setText("Ana")
        dialogo.telefone.setText("11999998888")
        self.processar()

        self.assertIn("CPF ou CNPJ", dialogo.aviso.text())
        self.assertIn("CEP", dialogo.aviso.text())

    def test_o_aviso_confirma_quando_completa(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)
        self._preencher_completo(dialogo)

        self.assertIn("pronto para emitir nota", dialogo.aviso.text())

    def test_cliente_ja_completo_reabre_completo(self) -> None:
        cliente_id = self.repo.salvar_cliente(
            Cliente(
                nome="Carlos",
                telefone="1133445566",
                documento="12345678901",
                endereco="Rua A",
                numero="10",
                bairro="Centro",
                cidade="São Paulo",
                estado="SP",
                cep="01000-000",
            )
        )
        dialogo = self._dialogo(self.repo.obter_cliente(cliente_id))

        self.assertTrue(dialogo.mostrar_completo.isChecked())

    def test_gravar_pelo_simples_nao_apaga_o_que_ja_havia(self) -> None:
        """Editar o telefone de um cliente completo não pode zerar o endereço."""
        cliente_id = self.repo.salvar_cliente(
            Cliente(
                nome="Carlos",
                telefone="1133445566",
                documento="12345678901",
                endereco="Rua A",
                numero="10",
                bairro="Centro",
                cidade="São Paulo",
                estado="SP",
                cep="01000-000",
                whatsapp="11988887777",
            )
        )

        dialogo = self._dialogo(self.repo.obter_cliente(cliente_id))
        dialogo.mostrar_completo.setChecked(False)
        dialogo.telefone.setText("1199990000")
        dialogo._ao_confirmar()

        depois = self.repo.obter_cliente(cliente_id)
        self.assertEqual(depois.telefone, "1199990000")
        self.assertEqual(depois.endereco, "Rua A")
        self.assertEqual(depois.whatsapp, "11988887777")
        self.assertTrue(depois.pronto_para_nota)

    def test_empresa_liga_a_inscricao_e_desliga_o_nascimento(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)

        dialogo.juridica.setChecked(True)
        self.assertTrue(dialogo.inscricao_estadual.isEnabled())
        self.assertFalse(dialogo.nascimento.isEnabled())

        dialogo.juridica.setChecked(False)
        self.assertFalse(dialogo.inscricao_estadual.isEnabled())
        self.assertTrue(dialogo.nascimento.isEnabled())

    def test_endereco_sem_uf_e_recusado(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)
        dialogo.nome.setText("Ana")
        dialogo.telefone.setText("11999998888")
        dialogo.endereco.setText("Rua A")
        dialogo.numero.setText("10")

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

    def test_sem_nome_ou_telefone_nao_grava(self) -> None:
        dialogo = self._dialogo()

        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

        dialogo.nome.setText("Ana")
        with silenciar_avisos():
            self.assertFalse(dialogo.validar())

        dialogo.telefone.setText("11999998888")
        self.assertTrue(dialogo.validar())

    def test_o_cadastro_completo_grava_tudo(self) -> None:
        dialogo = self._dialogo()
        dialogo.mostrar_completo.setChecked(True)
        self._preencher_completo(dialogo)
        dialogo.whatsapp.setText("11988887777")
        dialogo.whatsapp_secundario.setText("11977776666")
        dialogo.email.setText("carlos@email.com")
        dialogo._ao_confirmar()

        gravado = self.repo.obter_cliente(dialogo.id_salvo)
        self.assertTrue(gravado.pronto_para_nota)
        self.assertEqual(gravado.whatsapp, "11988887777")
        self.assertEqual(gravado.whatsapp_secundario, "11977776666")
        self.assertEqual(gravado.email, "carlos@email.com")

    def test_o_perfil_mostra_o_segundo_whatsapp(self) -> None:
        cliente_id = self.repo.salvar_cliente(
            Cliente(
                nome="Carlos",
                telefone="1133445566",
                whatsapp="11988887777",
                whatsapp_secundario="11977776666",
            )
        )
        self.janela.ir_para("clientes")
        self.processar()
        self.janela.clientes.atualizar(selecionar=cliente_id)
        self.processar()

        texto = self.janela.clientes.texto_dados.text()
        self.assertIn("WhatsApp", texto)
        self.assertIn("2º WhatsApp", texto)

    def test_o_perfil_avisa_o_que_falta_para_a_nota(self) -> None:
        cliente_id = self.repo.salvar_cliente(Cliente(nome="Ana", telefone="11999998888"))
        self.janela.ir_para("clientes")
        self.processar()
        self.janela.clientes.atualizar(selecionar=cliente_id)
        self.processar()

        self.assertIn("Para nota fiscal, falta", self.janela.clientes.texto_dados.text())

    @staticmethod
    def _preencher_completo(dialogo: DialogoCliente) -> None:
        dialogo.nome.setText("Carlos Menezes")
        dialogo.telefone.setText("1133445566")
        dialogo.documento.setText("12345678901")
        dialogo.endereco.setText("Rua das Acácias")
        dialogo.numero.setText("120")
        dialogo.bairro.setText("Centro")
        dialogo.cidade.setText("São Paulo")
        dialogo.cep.setText("01000-000")
        dialogo.estado.setCurrentIndex(dialogo.estado.findData("SP"))


class TestFichaImpressaComEndereco(BaseInterface):
    def test_a_ficha_usa_o_endereco_completo(self) -> None:
        from assistec.ui.impressao import html_ordem

        ordem = self.repo.listar_ordens()[0]
        cliente = self.repo.obter_cliente(ordem.cliente_id)
        cliente.endereco = "Rua das Acácias"
        cliente.numero = "120"
        cliente.complemento = "Apto 42"
        cliente.bairro = "Centro"
        cliente.cidade = "São Paulo"
        cliente.estado = "SP"
        cliente.cep = "01000-000"
        self.repo.salvar_cliente(cliente)

        html = html_ordem(self.repo, self.repo.obter_ordem(ordem.id), self.janela.loja)

        self.assertIn("Rua das Acácias, 120", html)
        self.assertIn("Apto 42", html)
        self.assertIn("São Paulo/SP", html)
        self.assertIn("CEP 01000-000", html)


if __name__ == "__main__":
    unittest.main()
